"""Persist OpenAI Agents SDK traces as trader-scoped SQLite activity."""

from __future__ import annotations

import logging
import secrets
import string

from agents import Span, Trace, TracingProcessor

from .database import write_log

logger = logging.getLogger(__name__)
ALPHANUM = string.ascii_lowercase + string.digits


def make_trace_id(tag: str) -> str:
    """Create an SDK trace id with a recoverable trader-name prefix."""
    normalized = "".join(character for character in tag.lower() if character in ALPHANUM)[:30]
    tagged = f"{normalized or 'agent'}0"
    suffix_length = max(0, 32 - len(tagged))
    return f"trace_{tagged}{''.join(secrets.choice(ALPHANUM) for _ in range(suffix_length))}"


class LogTracer(TracingProcessor):
    """Translate agent trace and span lifecycle events into activity rows."""

    @staticmethod
    def get_name(trace_or_span: Trace | Span) -> str | None:
        """Extract the trader identifier embedded in ``make_trace_id`` output."""
        trace_id = getattr(trace_or_span, "trace_id", "")
        if not trace_id.startswith("trace_"):
            return None
        encoded = trace_id[len("trace_") :].split("0", maxsplit=1)[0]
        return encoded or None

    def _write(self, name: str | None, kind: str, message: str) -> None:
        if not name:
            return
        try:
            write_log(name, kind, message)
        except Exception:
            # Tracing is observability; a logging outage must not abort an agent turn.
            logger.exception("Could not persist trace event for %s", name)

    def on_trace_start(self, trace: Trace) -> None:
        self._write(self.get_name(trace), "trace", f"Started: {trace.name}")

    def on_trace_end(self, trace: Trace) -> None:
        self._write(self.get_name(trace), "trace", f"Ended: {trace.name}")

    def _span_event(self, span: Span, event: str) -> None:
        data = getattr(span, "span_data", None)
        kind = getattr(data, "type", None) or "span"
        parts = [event]
        for attribute in ("type", "name", "server"):
            value = getattr(data, attribute, None)
            if value and (attribute != "type" or value != kind):
                parts.append(str(value))
        error = getattr(span, "error", None)
        if error:
            parts.append(str(error))
        self._write(self.get_name(span), kind, " ".join(parts))

    def on_span_start(self, span: Span) -> None:
        self._span_event(span, "Started")

    def on_span_end(self, span: Span) -> None:
        self._span_event(span, "Ended")

    def force_flush(self) -> None:
        """No buffered writes exist; each row is committed synchronously."""

    def shutdown(self) -> None:
        """No external resources need closing."""
