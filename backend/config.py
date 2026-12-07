"""Small environment parsing helpers with actionable startup errors."""

from __future__ import annotations

import os


def env_bool(name: str, default: bool = False) -> bool:
    """Read a strict true/false environment value."""
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(f"{name} must be a boolean (true/false); received {value!r}.")


def env_positive_int(name: str, default: int, *, minimum: int = 1) -> int:
    """Read an integer setting and explain invalid or below-range values."""
    raw = os.getenv(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer; received {raw!r}.") from exc
    if value < minimum:
        raise RuntimeError(f"{name} must be at least {minimum}; received {value}.")
    return value
