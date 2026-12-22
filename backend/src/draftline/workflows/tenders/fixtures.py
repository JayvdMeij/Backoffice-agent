"""Turn a contract notice into a test file that is small and has no contact details."""

from draftline.ted import fixtures
from draftline.workflows.tenders.notice import READ_PATHS, parse_notice


def make_fixture(xml: bytes, number: str) -> bytes:
    """Keep only what our parser reads."""
    return fixtures.reduce_notice(xml, number, keep=READ_PATHS, parse=parse_notice)


def possible_names(fixture: bytes) -> list[str]:
    """List text that may hold a name."""
    return fixtures.possible_names(parse_notice(fixture).all_segments())
