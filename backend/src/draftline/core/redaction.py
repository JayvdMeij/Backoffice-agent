"""Remove personal data that can be recognised by its shape.

This finds email addresses and phone numbers. It does not find names, which is why
traces never store source text. See docs/design.md.
"""

import re

from pydantic import JsonValue

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

# International (+31 ..., 0031 ...) or national (0 followed by 8 to 10 digits).
# The lookbehind keeps notice numbers, dates and amounts intact.
_PHONE = re.compile(
    r"(?<![\w.,/-])"
    r"(?:(?:\+|00)[1-9](?:[\s().-]{0,2}\d){7,13}|\(?0[1-9](?:[\s()./-]{0,2}\d){7,9})"
    r"(?![\w-])"
)


def redact_text(text: str) -> str:
    """Replace email addresses and phone numbers in a text."""
    return _PHONE.sub("[phone]", _EMAIL.sub("[email]", text))


def redact(value: JsonValue) -> JsonValue:
    """Redact every text in JSON data, including the keys of objects."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, dict):
        return {redact_text(key): redact(item) for key, item in value.items()}
    return value
