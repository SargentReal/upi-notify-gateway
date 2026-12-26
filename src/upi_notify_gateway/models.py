"""Domain models.

Money is represented in paise (integer minor units) throughout the package.
Floats are never used for amounts, so values such as 499.11 cannot drift.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass


class OrderStatus(enum.Enum):
    PENDING = "pending"
    PAID = "paid"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class Order:
    id: str
    base_amount_paise: int
    payable_amount_paise: int
    status: OrderStatus
    created_at: float
    expires_at: float
    paid_at: float | None = None
    reference: str | None = None
    metadata: str = "{}"

    @property
    def payable_amount(self) -> str:
        return format_paise(self.payable_amount_paise)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "base_amount": format_paise(self.base_amount_paise),
            "payable_amount": self.payable_amount,
            "currency": "INR",
            "status": self.status.value,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "paid_at": self.paid_at,
            "reference": self.reference,
        }


@dataclass(frozen=True)
class PaymentEvent:
    """A payment signal extracted from a notification.

    ``amount_paise`` is the credited amount. ``reference`` is the bank
    reference / UTR when the notification carries one. ``note`` is the
    payment note when present; many UPI apps do not surface the note in
    receiver notifications, so matching must not depend on it alone.
    """

    amount_paise: int
    reference: str | None = None
    note: str | None = None
    source: str = "webhook"
    received_at: float = 0.0


@dataclass(frozen=True)
class MatchResult:
    matched: bool
    order_id: str | None
    reason: str
    duplicate: bool = False


def format_paise(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    paise = abs(paise)
    return f"{sign}{paise // 100}.{paise % 100:02d}"


def parse_amount(value: str | int) -> int:
    """Parse a rupee amount (``"499"``, ``"499.00"``) into paise."""
    if isinstance(value, int):
        if value <= 0:
            raise ValueError("amount must be positive")
        return value * 100
    text = value.strip().replace(",", "")
    if not text or text.count(".") > 1:
        raise ValueError(f"invalid amount: {value!r}")
    whole, dot, fraction = text.partition(".")
    if not whole.isdigit() or (dot and not fraction.isdigit()):
        raise ValueError(f"invalid amount: {value!r}")
    if len(fraction) > 2:
        raise ValueError("amount supports at most two decimal places")
    paise = int(whole) * 100 + int((fraction + "00")[:2] or "0")
    if paise <= 0:
        raise ValueError("amount must be positive")
    return paise
