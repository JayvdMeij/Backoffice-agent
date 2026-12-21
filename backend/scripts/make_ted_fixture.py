"""Save TED notices as fixtures that are safe to publish.

Lists text that may contain a name. A person must read that list before committing.

Usage, from backend/: uv run python scripts/make_ted_fixture.py 886473-2026 ...
"""

import sys

from draftline.core.config import get_settings
from draftline.workflows.tenders.fixtures import make_fixture, possible_names
from draftline.workflows.tenders.ted_client import TedClient


def main() -> None:
    """Write a fixture for every notice number on the command line."""
    settings = get_settings()
    ted = TedClient(settings.cache_dir)
    folder = settings.fixtures_dir / "ted"
    folder.mkdir(parents=True, exist_ok=True)
    for number in sys.argv[1:]:
        original = ted.notice_xml(number)
        fixture = make_fixture(original, number)
        (folder / f"{number}.xml").write_bytes(fixture)
        print(f"{number}.xml: {len(original)} -> {len(fixture)} bytes")
        for text in possible_names(fixture):
            print(f"  check {text}")


if __name__ == "__main__":
    main()
