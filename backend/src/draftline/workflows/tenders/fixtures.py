"""Turn a TED notice into a test file that is small and has no contact details."""

import io
import re
from xml.etree.ElementTree import Comment, Element, ElementTree, SubElement, indent

from defusedxml.ElementTree import fromstring

from draftline.core.redaction import redact_text
from draftline.workflows.tenders.notice import READ_PATHS, parse_notice, tidy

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


def make_fixture(xml: bytes, number: str) -> bytes:
    """Keep only the fields our parser reads, without email addresses and phone numbers."""
    if parse_notice(_write(_reduce(xml, redact=False), number)) != parse_notice(xml):
        raise ValueError(f"{number}: the reduced file does not read the same")
    return _write(_reduce(xml, redact=True), number)


def possible_names(fixture: bytes) -> list[str]:
    """List text that may hold a name. A person must read it before the file is published."""
    return [
        f"{segment.id}: {' '.join(match[0].split())}"
        for segment in parse_notice(fixture).all_segments()
        for match in _MAYBE_A_NAME.finditer(segment.text)
    ]


def _reduce(xml: bytes, *, redact: bool) -> Element:
    """Copy only the elements on the way to a field we read."""
    source = fromstring(xml, forbid_dtd=True)
    target = Element(source.tag.rsplit("}", 1)[-1])
    _copy(source, target, "", redact=redact)
    return target


def _copy(source: Element, target: Element, path: str, *, redact: bool) -> None:
    for child in source:
        if not isinstance(child.tag, str):
            continue  # A comment.
        name = child.tag.rsplit("}", 1)[-1]
        child_path = f"{path}/{name}".lstrip("/")
        if child_path not in _PREFIXES:
            continue
        kept = {k: v for k, v in child.attrib.items() if k in ("languageID", "currencyID")}
        copy = SubElement(target, name, kept)
        if child_path in READ_PATHS:
            text = tidy(child.text)
            copy.text = redact_text(text) if redact and "languageID" in kept else text
        _copy(child, copy, child_path, redact=redact)
        if child_path not in READ_PATHS and not len(copy):
            target.remove(copy)


def _write(root: Element, number: str) -> bytes:
    root.insert(0, Comment(f" Source: TED, notice {number}. Reduced and redacted by Draftline. "))
    indent(root)
    file = io.BytesIO()
    ElementTree(root).write(file, encoding="utf-8", xml_declaration=True)
    return file.getvalue().replace(b"\r\n", b"\n") + b"\n"
