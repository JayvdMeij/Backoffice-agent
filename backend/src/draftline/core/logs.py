"""Keep personal data out of the logs."""

import logging

from draftline.core.redaction import redact_text


class RedactingFormatter(logging.Formatter):
    """Redacts the finished line, so also the arguments and the traceback."""

    def __init__(self, inner: logging.Formatter | None = None) -> None:
        super().__init__()
        self._inner = inner or logging.Formatter("%(message)s")

    def format(self, record: logging.LogRecord) -> str:
        """Let the original formatter do its work, then remove personal data."""
        return redact_text(self._inner.format(record))


def redact_logs(*names: str | None) -> None:
    """Redact everything these loggers write. ``None`` is the root logger."""
    for name in names:
        for handler in logging.getLogger(name).handlers:
            if not isinstance(handler.formatter, RedactingFormatter):
                handler.setFormatter(RedactingFormatter(handler.formatter))
