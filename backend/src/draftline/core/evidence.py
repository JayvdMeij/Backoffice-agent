"""Check that a quote is really in the source, in plain code."""

from collections.abc import Iterable, Mapping

from draftline.core.drafts import SourceRef


def locate(ref: SourceRef, texts: Mapping[str, str]) -> SourceRef | None:
    """Find a quote in the source, without looking at line breaks and repeated spaces.

    A literal quote with a wrong segment id is still evidence, so the id is corrected.
    A quote that is nowhere in the source is not.
    """
    quote = _plain(ref.quote)
    if not quote:
        return None
    if quote in _plain(texts.get(ref.segment_id, "")):
        return ref
    for segment_id, text in texts.items():
        if quote in _plain(text):
            return ref.model_copy(update={"segment_id": segment_id})
    return None


def locate_all(refs: Iterable[SourceRef], texts: Mapping[str, str]) -> list[SourceRef] | None:
    """Find every quote, or return None when one of them is not in the source."""
    found = [locate(ref, texts) for ref in refs]
    known = [ref for ref in found if ref is not None]
    return known if len(known) == len(found) else None


def _plain(text: str) -> str:
    return " ".join(text.split())
