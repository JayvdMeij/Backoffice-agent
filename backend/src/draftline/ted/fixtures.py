"""Turn a TED notice into a test file that is small and has no contact details."""

import io
import re
from collections.abc import Callable, Collection, Iterable
from xml.etree.ElementTree import Comment, Element, ElementTree, SubElement, indent

from defusedxml.ElementTree import fromstring

from draftline.core.redaction import redact_text
from draftline.ted.xml import Segment, tidy

_MAYBE_A_NAME = re.compile(
    r"\b(?:Herrn?|Frau|dhr|mevr|de heer|mevrouw|Mme|Monsieur|Madame|Mr|Mrs|Ms)\b\.? ?\w*"
    r"|(?:groeten|Grüßen|cordialement|regards)[\s,]*[\w .-]{0,40}"
    r"|\b(?:[A-Z]\.\s?){1,3}(?:van |de |der |von )*[A-Z][a-zé]+",
)


def reduce_notice(
    xml: bytes,
    number: str,
    *,
    keep: Collection[str],
    parse: Callable[[bytes], object],
    clean: Callable[[str, str], str] = lambda _, text: text,
) -> bytes:
    """Keep only the fields a parser reads, without email addresses and phone numbers.

    ``clean`` gets the path and the text of a field, for what a workflow wants to change.
    """
    if parse(_write(_reduce(xml, keep, clean, redact=False), number)) != parse(xml):
        raise ValueError(f"{number}: the reduced file does not read the same")
    return _write(_reduce(xml, keep, clean, redact=True), number)


def possible_names(segments: Iterable[Segment]) -> list[str]:
    """List text that may hold a name. A person must read it before the file is published."""
    return [
        f"{segment.id}: {' '.join(match[0].split())}"
        for segment in segments
        for match in _MAYBE_A_NAME.finditer(segment.text)
    ]


def _reduce(
    xml: bytes, keep: Collection[str], clean: Callable[[str, str], str], *, redact: bool
) -> Element:
    """Copy only the elements on the way to a field we read."""
    source = fromstring(xml, forbid_dtd=True)
    target = Element(source.tag.rsplit("}", 1)[-1])
    on_the_way = {
        "/".join(path.split("/")[:length])
        for path in keep
        for length in range(1, path.count("/") + 2)
    }

    def copy(parent: Element, reduced: Element, path: str) -> None:
        for child in parent:
            if not isinstance(child.tag, str):
                continue  # A comment.
            name = child.tag.rsplit("}", 1)[-1]
            child_path = f"{path}/{name}".lstrip("/")
            if child_path not in on_the_way:
                continue
            kept = {k: v for k, v in child.attrib.items() if k in ("languageID", "currencyID")}
            element = SubElement(reduced, name, kept)
            if child_path in keep:
                text = clean(child_path, tidy(child.text))
                element.text = redact_text(text) if redact and "languageID" in kept else text
            copy(child, element, child_path)
            if child_path not in keep and not len(element):
                reduced.remove(element)

    copy(source, target, "")
    return target


def _write(root: Element, number: str) -> bytes:
    root.insert(0, Comment(f" Source: TED, notice {number}. Reduced and redacted by Draftline. "))
    indent(root)
    file = io.BytesIO()
    ElementTree(root).write(file, encoding="utf-8", xml_declaration=True)
    return file.getvalue().replace(b"\r\n", b"\n") + b"\n"
