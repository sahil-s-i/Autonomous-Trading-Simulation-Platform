"""In-process health and autonomous-agent lifecycle state."""

from __future__ import annotations

from datetime import UTC, datetime
from threading import Lock
from typing import Any

_lock = Lock()
_agents: dict[str, dict[str, Any]] = {}


def set_agent_status(name: str, status: str, *, detail: str | None = None) -> None:
    """Record an agent state transition for the API and dashboard."""
    with _lock:
        previous = _agents.get(name, {})
        _agents[name] = {
            "name": name,
            "status": status,
            "detail": detail,
            "last_started_at": previous.get("last_started_at"),
            "last_completed_at": previous.get("last_completed_at"),
            "last_error": previous.get("last_error"),
        }
        if status == "running":
            _agents[name]["last_started_at"] = _now()
        elif status == "idle":
            _agents[name]["last_completed_at"] = _now()
        elif status == "error":
            _agents[name]["last_error"] = detail
            _agents[name]["last_completed_at"] = _now()


def get_agent_status(name: str | None = None) -> list[dict[str, Any]]:
    """Return copies of current in-process agent state."""
    with _lock:
        if name is not None:
            row = _agents.get(name)
            return [row.copy()] if row else []
        return [row.copy() for row in _agents.values()]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
