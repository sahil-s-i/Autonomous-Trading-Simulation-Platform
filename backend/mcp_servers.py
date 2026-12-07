"""Factories for the actual stdio MCP integrations used by each agent."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from agents.mcp import MCPServerStdio, create_static_tool_filter
from dotenv import load_dotenv

from .market import massive_api_key

load_dotenv(override=False)
logger = logging.getLogger(__name__)
PROJECT_DIR = Path(__file__).resolve().parent.parent
_DATA_DIR_SETTING = os.getenv("TRADER_SIMULATOR_DATA_DIR", "").strip()
DATA_DIR = Path(_DATA_DIR_SETTING).expanduser().resolve() if _DATA_DIR_SETTING else PROJECT_DIR / "data"
MEMORY_DIR = DATA_DIR / "memory"
TIMEOUT_SECONDS = 120


def _market_server() -> dict[str, object]:
    """Select Massive's MCP integration or the local simulated quote server."""
    if massive_api_key:
        return {
            "command": "uvx",
            "args": [
                "--with",
                "mcp<2",
                "--from",
                "git+https://github.com/massive-com/mcp_massive@v0.10.0",
                "mcp_massive",
            ],
            "env": {"MASSIVE_API_KEY": massive_api_key},
        }
    return {
        "command": "uv",
        "args": ["run", "-m", "backend.market_server"],
        "cwd": str(PROJECT_DIR),
    }


def trader_mcp_servers(name: str | None = None) -> list[MCPServerStdio]:
    """Build account, push, and market MCP servers for a trader."""
    account_server: dict[str, object] = {
        "command": "uv",
        "args": ["run", "-m", "backend.accounts_server"],
        "cwd": str(PROJECT_DIR),
    }
    if name:
        account_server["env"] = {**os.environ, "TRADER_ACCOUNT_NAME": name.strip().lower()}
    params = [
        account_server,
        {"command": "uv", "args": ["run", "-m", "backend.push_server"], "cwd": str(PROJECT_DIR)},
        _market_server(),
    ]
    return [MCPServerStdio(server, client_session_timeout_seconds=TIMEOUT_SECONDS) for server in params]


def researcher_mcp_servers(name: str) -> list[MCPServerStdio]:
    """Build web-fetch, optional Tavily search, and trader-specific memory servers.

    Fetch and memory remain real MCP servers. Tavily is included only when its
    key is configured, so startup does not claim a search service is available
    when authentication cannot work.
    """
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    servers = [
        MCPServerStdio(
            {"command": "uvx", "args": ["--with", "mcp<2", "mcp-server-fetch"]},
            client_session_timeout_seconds=TIMEOUT_SECONDS,
        )
    ]
    tavily_key = os.getenv("TAVILY_API_KEY", "").strip()
    if tavily_key:
        servers.append(
            MCPServerStdio(
                {
                    "command": "npx",
                    "args": ["-y", "tavily-mcp@latest"],
                    "env": {"TAVILY_API_KEY": tavily_key},
                },
                client_session_timeout_seconds=TIMEOUT_SECONDS,
                tool_filter=create_static_tool_filter(allowed_tool_names=["tavily_search"]),
            )
        )
    else:
        logger.warning("TAVILY_API_KEY is not configured; researcher web search is unavailable.")

    memory_path = (MEMORY_DIR / f"{name.strip().lower()}.db").resolve().as_uri()
    servers.append(
        MCPServerStdio(
            {"command": "npx", "args": ["-y", "mcp-memory-libsql"], "env": {"LIBSQL_URL": memory_path}},
            client_session_timeout_seconds=TIMEOUT_SECONDS,
        )
    )
    return servers
