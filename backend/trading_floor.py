"""Scheduler for the four autonomous simulated-trading agents."""

from __future__ import annotations

import asyncio
import logging
import os

from agents import add_trace_processor
from dotenv import load_dotenv

from .config import env_bool, env_positive_int
from .market import is_market_open
from .tracers import LogTracer
from .traders import Trader

load_dotenv(override=False)
logger = logging.getLogger(__name__)

RUN_EVERY_N_MINUTES = env_positive_int("RUN_EVERY_N_MINUTES", 60)
RUN_EVEN_WHEN_MARKET_IS_CLOSED = env_bool("RUN_EVEN_WHEN_MARKET_IS_CLOSED", False)
USE_MANY_MODELS = env_bool("USE_MANY_MODELS", False)

names = ["Aarav", "Meera", "Vikram", "Ananya"]
lastnames = ["Value", "Macro", "Systematic", "Innovation"]

if USE_MANY_MODELS:
    model_names = ["gpt-5.5", "deepseek-v4-flash", "gemini-3.5-flash", "grok-4.3"]
    short_model_names = ["GPT 5.5", "DeepSeek V4", "Gemini 3.5 Flash", "Grok 4.3"]
else:
    model_names = ["gpt-5.4-mini"] * len(names)
    short_model_names = ["GPT 5.4 mini"] * len(names)


def create_traders() -> list[Trader]:
    """Create the India-focused roster with its distinct investment styles."""
    return [
        Trader(name, lastname, model_name)
        for name, lastname, model_name in zip(names, lastnames, model_names, strict=True)
    ]


async def run_every_n_minutes() -> None:
    """Run agent cycles concurrently on a configurable interval."""
    add_trace_processor(LogTracer())
    traders = create_traders()
    logger.info("Trading floor started; cycle interval is %d minutes", RUN_EVERY_N_MINUTES)
    while True:
        try:
            if RUN_EVEN_WHEN_MARKET_IS_CLOSED or is_market_open():
                results = await asyncio.gather(*(trader.run() for trader in traders), return_exceptions=True)
                for trader, result in zip(traders, results, strict=True):
                    if isinstance(result, BaseException):
                        logger.error("Unhandled scheduler error for %s", trader.name, exc_info=result)
            else:
                logger.info("External market is closed; skipping agent cycle")
        except asyncio.CancelledError:
            logger.info("Trading floor shutdown requested")
            raise
        except Exception:
            logger.exception("Trading-floor cycle failed; scheduler will continue")
        await asyncio.sleep(RUN_EVERY_N_MINUTES * 60)


if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper())
    asyncio.run(run_every_n_minutes())
