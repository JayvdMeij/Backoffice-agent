"""Read an email file. Nothing in it is opened: no attachment, no image and no link."""

import re
from datetime import datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from html.parser import HTMLParser
from typing import NamedTuple

from draftline.core.llm.untrusted import UntrustedData, without_invisible
from draftline.core.redaction import redact_text

MAX_BYTES = 10_000_000
MAX_TEXT = 30_000
_ADDRESS = re.compile(r"^[^\s@<>,;:\"()]+@[^\s@<>,;:\"()]+\.[^\s@<>,;:\"()]+$")
_MESSAGE_ID = re.compile(r"^<[^<>\s]{1,250}>$")
# The first line of an older email below the new one.
_OLDER = re.compile(
    r"^(?:-{2,} ?(?:original message|oorspronkelijk bericht|forwarded message) ?-{2,}"
    r"|(?:on|op) .{5,200}(?:wrote|schreef.*):)$",
    re.IGNORECASE,
)
_BLOCKS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "table", "ul", "ol", "blockquote"}


class MailError(Exception):
    """This file is not an email we can read."""


class Mail(NamedTuple):
    """What we use of an email."""

    sender: str
    sender_name: str
    reply_to_differs: bool
    subject: str
    message_id: str | None
    received: datetime | None
    attachments: list[str]
    body: str
    """Plain text, without what can be recognised as contact details."""

    def texts(self) -> list[UntrustedData]:
        """Return what the agent may read, in numbered pieces."""
        attachments = ", ".join(redact_text(name) for name in self.attachments) or "none"
        fields = f"Subject: {redact_text(self.subject)}\nAttachments (not opened): {attachments}"
        new, older = _split(self.body)
        return [
            UntrustedData("mail.fields", fields),
            *(UntrustedData(f"mail.text.{n}", part) for n, part in enumerate(new, 1)),
            *(UntrustedData(f"mail.older.{n}", part) for n, part in enumerate(older, 1)),
        ]


def read_mail(content: bytes) -> Mail:
    """Read the sender, the subject and the text."""
    if len(content) > MAX_BYTES:
        raise MailError("the email is too large")
    message = BytesParser(policy=policy.default).parsebytes(content)
    assert isinstance(message, EmailMessage)  # noqa: S101 - what this policy makes
    name, sender = _address(message, "From")
    if not _ADDRESS.match(sender):
        raise MailError("the email has no usable sender")
    _, reply_to = _address(message, "Reply-To")
    message_id = _header(message, "Message-ID")
    body = redact_text(_tidy(_text(message)))
    if len(body) > MAX_TEXT:
        raise MailError("the text of the email is too long")
    return Mail(
        sender=sender,
        sender_name=name,
        reply_to_differs=bool(reply_to) and reply_to.casefold() != sender.casefold(),
        subject=_header(message, "Subject")[:200] or "(no subject)",
        message_id=message_id if _MESSAGE_ID.match(message_id) else None,
        received=_date(message),
        attachments=_attachments(message),
        body=body,
    )


def _header(message: EmailMessage, name: str) -> str:
    """Return a header on one line. A broken header counts as empty."""
    try:
        value = message[name]
    except (ValueError, IndexError, AttributeError):  # The parser of Python fails on some.
        return ""
    return " ".join(without_invisible(str(value or "")).split())


def _address(message: EmailMessage, name: str) -> tuple[str, str]:
    try:
        found = message[name].addresses[0]
        return str(found.display_name), str(found.addr_spec)
    except (AttributeError, IndexError, TypeError, ValueError):
        return "", ""


def _date(message: EmailMessage) -> datetime | None:
    try:
        found: datetime | None = message["Date"].datetime
    except (AttributeError, TypeError, ValueError):
        return None
    return found


def _attachments(message: EmailMessage) -> list[str]:
    if not message.is_multipart():
        return []
    return [
        " ".join(without_invisible(part.get_filename() or part.get_content_type()).split())[:200]
        for part in message.iter_attachments()
    ]


def _text(message: EmailMessage) -> str:
    """Prefer the plain text. Only an email without it is read as HTML."""
    part = message.get_body(preferencelist=("plain", "html"))
    if not isinstance(part, EmailMessage):
        return ""
    try:
        content = str(part.get_content())
    except (LookupError, ValueError):  # An unknown character set.
        raw = part.get_payload(decode=True)
        content = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else ""
    if part.get_content_type() != "text/html":
        return content
    reader = _HtmlText()
    reader.feed(content)
    reader.close()
    return "".join(reader.found)


class _HtmlText(HTMLParser):
    """Keep the text, also when a style hides it: then the reviewer can see it."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in _BLOCKS:
            self.found.append("\n" if tag in ("br", "li", "tr") else "\n\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag in _BLOCKS:
            self.found.append("\n\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.found.append(re.sub(r"\s+", " ", data))


def _tidy(text: str) -> str:
    lines = [line.rstrip() for line in without_invisible(text).replace("\r", "").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _split(body: str) -> tuple[list[str], list[str]]:
    """Separate the new text from older emails below it, in paragraphs."""
    lines = body.split("\n")
    start = next(
        (n for n, line in enumerate(lines) if line.startswith(">") or _OLDER.match(line.strip())),
        len(lines),
    )
    return _paragraphs(lines[:start]), _paragraphs(lines[start:])


def _paragraphs(lines: list[str]) -> list[str]:
    return [part.strip() for part in "\n".join(lines).split("\n\n") if part.strip()]
