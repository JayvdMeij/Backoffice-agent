"""Put the reply together from fixed sentences and checked answers, and write it as a draft email.

Everything that could be read as a promise is a fixed sentence, so the model cannot make one.
"""

from email import policy
from email.message import EmailMessage
from typing import Literal

from draftline.workflows.inbound.rules import Verdict
from draftline.workflows.inbound.schemas import Detail, InboundDraft, Kind

Language = Literal["dutch", "english"]

_HELLO: dict[Language, str] = {
    "dutch": "Goedendag,\n\nBedankt voor uw bericht.",
    "english": "Hello,\n\nThank you for your message.",
}
_RECEIVED: dict[Language, dict[Kind, str]] = {
    "dutch": {
        "urgent_breakdown": (
            "Bel bij een spoedstoring direct onze storingsdienst. Die is dag en nacht bereikbaar. "
            "Het nummer staat in uw onderhoudscontract en op onze website. Wacht niet op een "
            "antwoord per e-mail."
        ),
        "complaint": (
            "We hebben uw klacht ontvangen. Een collega bekijkt wat er is gebeurd en neemt "
            "contact met u op."
        ),
        "price_request": (
            "We hebben uw aanvraag ontvangen. Een collega van verkoop neemt contact met u op."
        ),
        "order_status": "Een collega van verkoop zoekt uit hoe het met uw bestelling staat.",
        "work_request": (
            "We hebben uw aanvraag ontvangen. Een collega neemt contact met u op over een afspraak."
        ),
    },
    "english": {
        "urgent_breakdown": (
            "For an urgent breakdown, please call our breakdown service right away. It is open "
            "day and night. The number is in your maintenance contract and on our website. "
            "Please do not wait for a reply by email."
        ),
        "complaint": (
            "We have received your complaint. A colleague will look into what happened and "
            "contact you."
        ),
        "price_request": (
            "We have received your request. A colleague from sales will contact you."
        ),
        "order_status": "A colleague from sales will find out how your order is doing.",
        "work_request": (
            "We have received your request. A colleague will contact you about an appointment."
        ),
    },
}
_ASK: dict[Language, str] = {
    "dutch": "Om u verder te helpen, hebben we het volgende nodig:",
    "english": "To help you further, we need the following:",
}
_ASK_URGENT: dict[Language, str] = {
    "dutch": "Houd bij het bellen deze gegevens bij de hand:",
    "english": "Please have these details ready when you call:",
}
_DETAIL: dict[Language, dict[Detail, str]] = {
    "dutch": {
        "location": "het adres waar de pomp staat",
        "order_number": "uw bestelnummer",
        "pump_type": "het type pomp, of wat de pomp moet kunnen (vloeistof, debiet en hoogte)",
        "quantity": "om hoeveel pompen het gaat",
        "serial_number": "het serienummer op het typeplaatje van de pomp",
        "symptoms": "wat er precies misgaat",
    },
    "english": {
        "location": "the address where the pump is",
        "order_number": "your order number",
        "pump_type": "the type of pump, or what it has to do (liquid, flow and height)",
        "quantity": "how many pumps it is about",
        "serial_number": "the serial number on the name plate of the pump",
        "symptoms": "what exactly goes wrong",
    },
}
_OPEN: dict[Language, str] = {
    "dutch": "Op de rest van uw bericht komt een collega bij u terug.",
    "english": "A colleague will get back to you about the rest of your message.",
}
_BYE: dict[Language, str] = {"dutch": "Met vriendelijke groet,", "english": "Kind regards,"}


def write_reply(verdict: Verdict, language: Language, company: str) -> str:
    """Write the text. The order is: what is most important, answers, what we need."""
    received = _RECEIVED[language]
    kinds = {item.kind for item in verdict.handled if item.status != "open"}
    parts = [_HELLO[language]]
    parts += [text for kind, text in received.items() if kind in kinds]
    parts += verdict.answers
    missing = sorted({detail for item in verdict.handled for detail in item.missing})
    if missing:
        ask = _ASK_URGENT if "urgent_breakdown" in kinds else _ASK
        lines = [f"- {_DETAIL[language][detail]}" for detail in missing]
        parts.append("\n".join([ask[language], *lines]))
    if any(item.status == "open" for item in verdict.handled):
        parts.append(_OPEN[language])
    parts.append(f"{_BYE[language]}\n{company}")
    return "\n\n".join(parts)


def as_email(draft: InboundDraft) -> bytes:
    """Make a file that opens as a draft in an email program. Nothing is sent."""
    if draft.reply is None:
        raise ValueError("there is no reply to write")
    message = EmailMessage(policy=policy.SMTP)
    message["To"] = draft.sender
    # A line break here could add a header, such as another recipient.
    subject = " ".join(draft.subject.split())
    message["Subject"] = subject if subject.casefold().startswith("re:") else f"Re: {subject}"
    if draft.message_id:
        message["In-Reply-To"] = draft.message_id
        message["References"] = draft.message_id
    message["X-Unsent"] = "1"
    message.set_content(draft.reply)
    return message.as_bytes()
