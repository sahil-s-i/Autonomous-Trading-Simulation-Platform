"""OpenAI Agents SDK orchestration for autonomous simulated traders."""

from __future__ import annotations

import json
import logging
import os
from contextlib import AsyncExitStack
from typing import Any

from agents import Agent, OpenAIChatCompletionsModel, Runner, Tool, trace
from dotenv import load_dotenv
from openai import AsyncOpenAI

from .accounts import Account
from .accounts_client import read_accounts_resource, read_strategy_resource
from .config import env_positive_int
from .database import write_log
from .mcp_servers import researcher_mcp_servers, trader_mcp_servers
from .runtime import set_agent_status
from .templates import (
    rebalance_message,
    research_tool,
    researcher_instructions,
    trade_message,
    trader_instructions,
)
from .tracers import make_trace_id

load_dotenv(override=False)
logger = logging.getLogger(__name__)
MAX_TURNS = env_positive_int("AGENT_MAX_TURNS", 30)

_PROVIDERS: dict[str, tuple[str, str]] = {
    "deepseek": ("DEEPSEEK_API_KEY", "https://api.deepseek.com/v1"),
    "grok": ("GROK_API_KEY", "https://api.x.ai/v1"),
    "gemini": ("GOOGLE_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai/"),
    "openrouter": ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1"),
}
_clients: dict[str, AsyncOpenAI] = {}


def get_model(model_name: str) -> str | OpenAIChatCompletionsModel:
    """Resolve a model to the Agents SDK default provider or a compatible API."""
    if "/" in model_name:
        provider = "openrouter"
    elif "deepseek" in model_name.lower():
        provider = "deepseek"
    elif "grok" in model_name.lower():
        provider = "grok"
    elif "gemini" in model_name.lower():
        provider = "gemini"
    else:
        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError(
                f"Model {model_name!r} requires OPENAI_API_KEY; configure it in your environment."
            )
        return model_name

    key_name, base_url = _PROVIDERS[provider]
    api_key = os.getenv(key_name)
    if not api_key:
        raise RuntimeError(f"Model {model_name!r} requires {key_name}; configure it in your environment.")
    client = _clients.get(provider)
    if client is None:
        client = AsyncOpenAI(base_url=base_url, api_key=api_key)
        _clients[provider] = client
    return OpenAIChatCompletionsModel(model=model_name, openai_client=client)


async def get_researcher(mcp_servers: list[Any], model_name: str) -> Agent[Any]:
    """Create a researcher agent with its own search, fetch, and memory tools."""
    return Agent(
        name="Researcher",
        instructions=researcher_instructions(),
        model=get_model(model_name),
        mcp_servers=mcp_servers,
    )


async def get_researcher_tool(mcp_servers: list[Any], model_name: str) -> Tool:
    """Wrap the researcher as a callable tool so the trader retains control."""
    researcher = await get_researcher(mcp_servers, model_name)
    return researcher.as_tool(tool_name="research_financial_markets", tool_description=research_tool())


class Trader:
    """One named agent with a configured strategy identity and alternating cadence."""

    def __init__(self, name: str, lastname: str = "Trader", model_name: str = "gpt-5.4-mini") -> None:
        self.name = name
        self.lastname = lastname
        self.model_name = model_name
        self.agent: Agent[Any] | None = None
        self.do_trade = True

    async def create_agent(self, trader_servers: list[Any], researcher_servers: list[Any]) -> Agent[Any]:
        """Build the trader agent and attach the researcher tool."""
        research_tool_instance = await get_researcher_tool(researcher_servers, self.model_name)
        self.agent = Agent(
            name=self.name,
            instructions=trader_instructions(self.name),
            model=get_model(self.model_name),
            tools=[research_tool_instance],
            mcp_servers=trader_servers,
        )
        return self.agent

    async def get_account_report(self) -> str:
        """Read the trader resource and omit the potentially long price history."""
        raw_account = await read_accounts_resource(self.name)
        account_payload = json.loads(raw_account)
        account_payload.pop("portfolio_value_time_series", None)
        return json.dumps(account_payload)

    async def run_agent(self, trader_servers: list[Any], researcher_servers: list[Any]) -> None:
        """Run a single trade or rebalance turn through the Agents SDK."""
        agent = await self.create_agent(trader_servers, researcher_servers)
        account = await self.get_account_report()
        strategy = await read_strategy_resource(self.name)
        message = (
            trade_message(self.name, strategy, account)
            if self.do_trade
            else rebalance_message(self.name, strategy, account)
        )
        await Runner.run(agent, message, max_turns=MAX_TURNS)

    async def run_with_mcp_servers(self) -> None:
        """Start and close the trader's MCP processes for exactly one run."""
        async with AsyncExitStack() as stack:
            trader_servers = [
                await stack.enter_async_context(server) for server in trader_mcp_servers(self.name)
            ]
            researcher_servers = [
                await stack.enter_async_context(server) for server in researcher_mcp_servers(self.name)
            ]
            await self.run_agent(trader_servers, researcher_servers)

    async def run_with_trace(self) -> None:
        """Run under a trader-tagged Agents SDK trace."""
        trace_name = f"{self.name}-{'trading' if self.do_trade else 'rebalancing'}"
        with trace(trace_name, trace_id=make_trace_id(self.name.lower())):
            await self.run_with_mcp_servers()

    async def run(self) -> bool:
        """Run one cycle; preserve cadence and surface failures in logs/status."""
        set_agent_status(self.name, "running", detail="Trading cycle" if self.do_trade else "Rebalance cycle")
        try:
            await self.run_with_trace()
            account = Account.get(self.name, create=False)
            if account is not None:
                try:
                    account.record_portfolio_snapshot()
                except Exception:
                    logger.exception("Could not record portfolio snapshot for %s", self.name)
            self.do_trade = not self.do_trade
            set_agent_status(self.name, "idle")
            return True
        except Exception as exc:
            detail = f"{type(exc).__name__}: {exc}"
            logger.exception("Trader cycle failed for %s", self.name)
            try:
                write_log(self.name, "error", f"Trader cycle failed: {detail}")
            except Exception:
                logger.exception("Could not persist trader failure activity for %s", self.name)
            set_agent_status(self.name, "error", detail=detail)
            return False
