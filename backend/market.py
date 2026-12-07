"""Market quotes from Massive with a deterministic simulator fallback."""

from __future__ import annotations

import logging
import math
import os
from threading import Lock
from typing import Any

from dotenv import load_dotenv
from massive import RESTClient

from .market_simulator import simulated_price

load_dotenv(override=False)
logger = logging.getLogger(__name__)
massive_api_key = os.getenv("MASSIVE_API_KEY", "").strip() or None

_status_lock = Lock()
_status: dict[str, Any] = {
    "configured_provider": "massive" if massive_api_key else "simulator",
    "active_provider": None,
    "fallback_reason": None,
}


def _last_trade(client: RESTClient, symbol: str) -> float:
    return float(client.get_last_trade(symbol).price)


def _snapshot(client: RESTClient, symbol: str) -> float:
    snapshot = client.get_snapshot_ticker("stocks", symbol)
    value = snapshot.min.close or snapshot.prev_day.close
    return float(value)


def _previous_close(client: RESTClient, symbol: str) -> float:
    results = client.get_previous_close_agg(symbol)
    if not results:
        raise ValueError(f"Massive returned no previous close for {symbol}.")
    return float(results[0].close)


_PRICE_METHODS = (_last_trade, _snapshot, _previous_close)
_plan_tier = 0


def get_share_price(symbol: str) -> float:
    """Return a finite positive quote, falling back when Massive is unavailable."""
    ticker = symbol.strip().upper()
    if not ticker:
        raise ValueError("A ticker symbol is required.")
    if massive_api_key:
        try:
            price = get_share_price_massive(ticker)
            _set_status("massive", None)
            return price
        except Exception as exc:
            reason = f"Massive quote unavailable ({type(exc).__name__}); using simulated prices."
            logger.warning("%s symbol=%s", reason, ticker)
            _set_status("simulator", reason)
    price = float(simulated_price(ticker))
    _validate_price(price, ticker)
    if not massive_api_key:
        _set_status("simulator", None)
    return price


def get_share_price_massive(symbol: str) -> float:
    """Try supported Massive quote tiers and validate the returned price."""
    global _plan_tier
    client = RESTClient(massive_api_key)
    errors: list[Exception] = []
    for tier in range(_plan_tier, len(_PRICE_METHODS)):
        try:
            price = _PRICE_METHODS[tier](client, symbol)
            _validate_price(price, symbol)
            _plan_tier = tier
            return price
        except Exception as exc:
            errors.append(exc)
            logger.debug("Massive price tier %d failed for %s", tier, symbol, exc_info=True)
    detail = type(errors[-1]).__name__ if errors else "no quote methods available"
    raise RuntimeError(f"No valid Massive price available for {symbol} ({detail}).")


def _validate_price(price: float, symbol: str) -> None:
    if not math.isfinite(price) or price <= 0:
        raise ValueError(f"Market provider returned an invalid price for {symbol}.")


def _set_status(active: str, reason: str | None) -> None:
    with _status_lock:
        _status["active_provider"] = active
        _status["fallback_reason"] = reason


def get_market_status() -> dict[str, Any]:
    """Report configured and observed quote providers separately."""
    with _status_lock:
        status = dict(_status)
    is_open: bool | None
    if not massive_api_key:
        is_open = None
    else:
        try:
            client = RESTClient(massive_api_key)
            is_open = client.get_market_status().market == "open"
        except Exception as exc:
            logger.warning("Could not retrieve Massive market hours: %s", type(exc).__name__)
            is_open = None
    configured = "massive" if massive_api_key else "simulator"
    return {**status, "configured_provider": configured, "is_market_open": is_open}


def get_quote_provider_status() -> dict[str, Any]:
    """Read the last observed quote provider without another external request."""
    with _status_lock:
        status = dict(_status)
    status["configured_provider"] = "massive" if massive_api_key else "simulator"
    return status


def is_market_open() -> bool:
    """Return market hours when available; keep simulated mode runnable."""
    status = get_market_status()
    return status["is_market_open"] is not False
