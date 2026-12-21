import io
import logging
from collections.abc import Iterator

import pytest

from draftline.core.logs import redact_logs


@pytest.fixture
def written() -> Iterator[tuple[logging.Logger, io.StringIO]]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    logger = logging.getLogger("test-redaction")
    logger.propagate = False
    logger.addHandler(handler)
    redact_logs("test-redaction")
    redact_logs("test-redaction")  # Twice must not matter.
    yield logger, stream
    logger.removeHandler(handler)


def test_arguments_are_redacted_and_the_format_stays(
    written: tuple[logging.Logger, io.StringIO],
) -> None:
    logger, stream = written

    logger.warning("Notice %s from %s", "886473-2026", "jan@buyer.example")

    assert stream.getvalue() == "WARNING Notice 886473-2026 from [email]\n"


def test_a_traceback_is_redacted(written: tuple[logging.Logger, io.StringIO]) -> None:
    logger, stream = written

    try:
        raise ValueError("call +31 6 12345678 or pay NL91 ABNA 0417 1643 00")
    except ValueError:
        logger.exception("failed")

    assert "call [phone] or pay [iban]" in stream.getvalue()
