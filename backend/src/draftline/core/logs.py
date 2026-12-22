"""Logs: without personal data, and as JSON where a machine reads them."""

import json
import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime

from draftline.core.redaction import redact_text

_context: ContextVar[Mapping[str, str]] = ContextVar("log_context", default={})  # noqa: B039


@contextmanager
def log_context(**ids: object) -> Iterator[None]:
    """Add ids, such as ``run_id``, to every line that is logged inside this block."""
    token = _context.set({**_context.get(), **{name: str(value) for name, value in ids.items()}})
    try:
        yield
    finally:
        _context.reset(token)


class RedactingFormatter(logging.Formatter):
    """Redacts the finished line, so also the arguments and the traceback."""

    def __init__(self, inner: logging.Formatter | None = None) -> None:
        super().__init__()
        self._inner = inner or logging.Formatter("%(message)s")

    def format(self, record: logging.LogRecord) -> str:
        """Let the original formatter do its work, then remove personal data."""
        return redact_text(self._inner.format(record))


class JsonFormatter(logging.Formatter):
    """One JSON object per line. ``event`` is a fixed word that an alert can look for."""

    def format(self, record: logging.LogRecord) -> str:
        """Redact the texts first, so the result is always valid JSON."""
        line = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
        }
        event = getattr(record, "event", None)
        if event:
            line["event"] = str(event)
        line |= _context.get()
        if record.exc_info:
            line["error"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(line, ensure_ascii=False)


def redact_logs(*names: str | None, as_json: bool = False) -> None:
    """Redact everything these loggers write. ``None`` is the root logger."""
    for name in names:
        for handler in logging.getLogger(name).handlers:
            if as_json:
                handler.setFormatter(JsonFormatter())
            elif not isinstance(handler.formatter, RedactingFormatter):
                handler.setFormatter(RedactingFormatter(handler.formatter))


def set_up_logs(*names: str, as_json: bool) -> None:
    """Send our own logs to the output, and redact those and the loggers with these names."""
    logging.basicConfig(format="%(message)s")
    logging.getLogger("draftline").setLevel(logging.INFO)
    redact_logs(None, *names, as_json=as_json)
