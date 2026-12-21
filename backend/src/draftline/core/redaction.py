"""Remove personal data that can be recognised by its shape.

This finds email addresses, phone numbers and bank account numbers (IBAN). It does not
find names, which is why traces never store source text. See docs/design.md.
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


_MAYBE_IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}")


def redact_text(text: str) -> str:
    """Replace email addresses, bank account numbers and phone numbers in a text."""
    text = _MAYBE_IBAN.sub(_without_iban, _EMAIL.sub("[email]", text))
    return _PHONE.sub("[phone]", text)


def _without_iban(match: re.Match[str]) -> str:
    """Replace only what has a valid check number. Words behind it may look like a part of it."""
    found = match[0]
    for end in range(len(found), 14, -1):
        if (end == len(found) or found[end] == " ") and _is_iban(found[:end].replace(" ", "")):
            return "[iban]" + found[end:]
    return found


def _is_iban(code: str) -> bool:
    digits = "".join(str(int(char, 36)) for char in code[4:] + code[:4])
    return len(code) >= 15 and int(digits) % 97 == 1


def redact(value: JsonValue) -> JsonValue:
    """Redact every text in JSON data, including the keys of objects."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, dict):
        return {redact_text(key): redact(item) for key, item in value.items()}
    return value
