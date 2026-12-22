import io
import json
import logging
import subprocess
import sys
from collections.abc import Iterator

import pytest

from draftline.core.logs import log_context, redact_logs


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


def test_json_lines_stay_valid_and_carry_the_ids() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logger = logging.getLogger("test-json")
    logger.propagate = False
    logger.addHandler(handler)
    redact_logs("test-json", as_json=True)

    try:
        with log_context(batch_id="b"), log_context(run_id="r"):
            try:
                raise ValueError('mail "anna@example.com"\nsecond line')
            except ValueError:
                logger.exception("Lost %s", "jan@buyer.example", extra={"event": "run_failed"})
        logger.warning("outside")
    finally:
        logger.removeHandler(handler)

    first, second = map(json.loads, stream.getvalue().splitlines())
    assert (first["message"], first["event"]) == ("Lost [email]", "run_failed")
    assert (first["batch_id"], first["run_id"]) == ("b", "r")
    assert 'mail "[email]"\nsecond line' in first["error"]
    assert "run_id" not in second


def test_the_api_redacts_its_own_logs() -> None:
    """Without a handler of our own, Python prints errors as they are."""
    code = (
        "import logging, draftline.api.app\n"
        "logging.getLogger('draftline.x').error('from anna@example.com')"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)  # noqa: S603

    assert done.stderr.strip() == "from [email]"
