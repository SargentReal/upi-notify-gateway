"""Parse free-text payment notifications into structured events.

The parser is deliberately conservative: debit messages, messages without a
clear amount, and messages that do not look like a credit are rejected
rather than guessed at. A missed notification can be reconciled manually; a
wrongly matched one cannot be un-matched.
"""

from __future__ import annotations

import re

from .models import PaymentEvent, parse_amount

_AMOUNT_RE = re.compile(
    r"(?:₹|Rs\.?|INR)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE
)
_REFERENCE_RE = re.compile(
    r"\b(?:UTR|Ref(?:erence)?(?:\s*(?:No|ID|Number))?|Txn(?:\s*ID)?|"
    r"Transaction\s*ID)\s*[:#-]?\s*([A-Za-z0-9]{8,32})\b",
    re.IGNORECASE,
)
_ORDER_NOTE_RE = re.compile(r"\bord_[0-9a-f]{12}\b", re.IGNORECASE)

_CREDIT_WORDS = (
    "received",
    "credited",
    "credit",
    "deposited",
    "sent you",
    "paid you",
    "you got",
    "money received",
)
_DEBIT_WORDS = (
    "debited",
    "debit",
    "you paid",
    "payment sent",
    "sent to",
    "withdrawn",
    "spent",
)


def parse_notification(
    title: str, text: str, *, source: str = "webhook", received_at: float = 0.0
) -> PaymentEvent | None:
    """Return a :class:`PaymentEvent`, or ``None`` if the message is not a
    recognisable incoming-payment notification."""
    body = f"{title}\n{text}".strip()
    if not body:
        return None
    lowered = body.lower()

    if any(word in lowered for word in _DEBIT_WORDS) and not any(
        word in lowered for word in ("received", "credited")
    ):
        return None
    if not any(word in lowered for word in _CREDIT_WORDS):
        return None

    amount_match = _AMOUNT_RE.search(body)
    if not amount_match:
        return None
    try:
        amount_paise = parse_amount(amount_match.group(1))
    except ValueError:
        return None

    reference_match = _REFERENCE_RE.search(body)
    note_match = _ORDER_NOTE_RE.search(body)
    return PaymentEvent(
        amount_paise=amount_paise,
        reference=reference_match.group(1) if reference_match else None,
        note=note_match.group(0).lower() if note_match else None,
        source=source,
        received_at=received_at,
    )
