import pytest

from draftline.core.drafts import SourceRef
from draftline.core.evidence import locate, locate_all

TEXTS = {"notice.description.1": "Onderhoud van\n pompen", "lot-1.title": "Gemalen"}


def ref(segment: str, quote: str) -> SourceRef:
    return SourceRef(segment_id=segment, quote=quote)


@pytest.mark.parametrize(
    ("segment", "quote", "found"),
    [
        ("lot-1.title", "Gemalen", "lot-1.title"),
        ("description.1", "van pompen", "notice.description.1"),
        ("lot-1.title", "Onderhoud", "notice.description.1"),
        ("lot-1.title", "gemalen", None),
        ("lot-1.title", " ", None),
    ],
)
def test_locate(segment: str, quote: str, found: str | None) -> None:
    located = locate(ref(segment, quote), TEXTS)

    assert (located and located.segment_id) == found


def test_one_invented_quote_spoils_the_evidence() -> None:
    good, bad = ref("lot-1.title", "Gemalen"), ref("lot-1.title", "Treinen")

    assert locate_all([good], TEXTS) == [good]
    assert locate_all([], TEXTS) == []
    assert locate_all([good, bad], TEXTS) is None
