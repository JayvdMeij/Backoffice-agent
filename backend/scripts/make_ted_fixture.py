"""Turn a TED notice into a fixture that is safe to publish.

Keeps only the fields our parser reads, removes email addresses and phone numbers, and
lists text that may contain a name. A person must read that list before committing.

Usage, from backend/: uv run python scripts/make_ted_fixture.py 886473-2026 ...
"""

import re
import sys
from pathlib import Path
from xml.etree.ElementTree import Comment, Element, ElementTree, SubElement, indent

from defusedxml.ElementTree import fromstring

from draftline.core.config import get_settings
from draftline.core.redaction import redact_text
from draftline.workflows.tenders.notice import READ_PATHS, parse_notice
from draftline.workflows.tenders.ted_client import TedClient

_PREFIXES = {
    "/".join(path.split("/")[:length])
    for path in READ_PATHS
    for length in range(1, path.count("/") + 2)
}
_MAYBE_A_NAME = re.compile(
    r"\b(?:Herrn?|Frau|dhr|mevr|de heer|mevrouw|Mme|Monsieur|Madame|Mr|Mrs|Ms)\b\.? ?\w*"
    r"|(?:groeten|Grüßen|cordialement|regards)[\s,]*[\w .-]{0,40}"
    r"|\b(?:[A-Z]\.\s?){1,3}(?:van |de |der |von )*[A-Z][a-zé]+",
)


def reduce_xml(xml: bytes, *, redact: bool) -> Element:
    """Copy only the elements on the way to a field we read."""
    source = fromstring(xml, forbid_dtd=True)
    target = Element(source.tag.rsplit("}", 1)[-1])
    _copy(source, target, "", redact=redact)
    return target


def _copy(source: Element, target: Element, path: str, *, redact: bool) -> None:
    for child in source:
        name = child.tag.rsplit("}", 1)[-1]
        child_path = f"{path}/{name}".lstrip("/")
        if child_path not in _PREFIXES:
            continue
        kept = {k: v for k, v in child.attrib.items() if k in ("languageID", "currencyID")}
        copy = SubElement(target, name, kept)
        if child_path in READ_PATHS:
            text = (child.text or "").strip()
            copy.text = redact_text(text) if redact and "languageID" in kept else text
        _copy(child, copy, child_path, redact=redact)
        if child_path not in READ_PATHS and not len(copy):
            target.remove(copy)


def main() -> None:
    """Write a fixture for every notice number on the command line."""
    settings = get_settings()
    ted = TedClient(settings.cache_dir)
    for number in sys.argv[1:]:
        original = ted.notice_xml(number)
        path = settings.fixtures_dir / "ted" / f"{number}.xml"
        path.parent.mkdir(parents=True, exist_ok=True)
        _write(reduce_xml(original, redact=False), path, number)
        if parse_notice(path.read_bytes()) != parse_notice(original):
            path.unlink()
            raise SystemExit(f"{number}: the reduced file does not read the same")
        _write(reduce_xml(original, redact=True), path, number)
        print(f"{path.name}: {len(original)} -> {path.stat().st_size} bytes")
        for segment in parse_notice(path.read_bytes()).all_segments():
            for match in _MAYBE_A_NAME.finditer(segment.text):
                print(f"  check {segment.id}: {' '.join(match[0].split())!r}")


def _write(root: Element, path: Path, number: str) -> None:
    root.insert(0, Comment(f" Source: TED, notice {number}. Reduced and redacted by Draftline. "))
    indent(root)
    ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n") + b"\n")


if __name__ == "__main__":
    main()
