"""Order creation and payment reconciliation.

Matching strategy, in order:

1. If the notification carries the order note and the credited amount equals
   that order's payable amount, the order is paid.
2. Otherwise, if exactly one pending order has this payable amount, that
   order is paid. Unique-amount allocation is what makes this safe: no two
   pending orders share a payable amount, and recently released amounts are
   quarantined so a delayed duplicate cannot match a later order.
3. If several pending orders share the amount (only possible for orders
   created without a unique offset after every offset was taken), the event
   is left unmatched for manual reconciliation. The gateway never guesses
   between customers.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from dataclasses import dataclass

from .models import MatchResult, Order, OrderStatus, PaymentEvent, parse_amount
from .store import Store
from .upi import payment_uri, validate_vpa


@dataclass
class GatewayConfig:
    vpa: str
    payee_name: str
    order_ttl_seconds: float = 600.0
    quarantine_seconds: float = 900.0
    # Payable amount = base amount + offset, offset in [min, max] paise.
    # The customer is always shown the exact payable amount; the offset is
    # part of the price they agree to, never a hidden charge.
    offset_min_paise: int = 11
    offset_max_paise: int = 59


class Gateway:
    def __init__(self, config: GatewayConfig, store: Store | None = None) -> None:
        validate_vpa(config.vpa)
        if not 0 <= config.offset_min_paise <= config.offset_max_paise <= 99:
            raise ValueError("offsets must satisfy 0 <= min <= max <= 99")
        self.config = config
        self.store = store or Store()

    # -- orders ---------------------------------------------------------
    def create_order(
        self,
        amount: str | int,
        *,
        metadata: dict | None = None,
        now: float | None = None,
    ) -> Order:
        now = time.time() if now is None else now
        base_paise = parse_amount(amount)
        self.store.expire_orders(now)
        reserved = self.store.reserved_amounts(now, self.config.quarantine_seconds)

        payable = self._allocate_amount(base_paise, reserved)
        order = Order(
            id="ord_" + secrets.token_hex(6),
            base_amount_paise=base_paise,
            payable_amount_paise=payable,
            status=OrderStatus.PENDING,
            created_at=now,
            expires_at=now + self.config.order_ttl_seconds,
            metadata=json.dumps(metadata or {}, separators=(",", ":")),
        )
        self.store.insert_order(order)
        return order

    def _allocate_amount(self, base_paise: int, reserved: set[int]) -> int:
        for offset in range(
            self.config.offset_min_paise, self.config.offset_max_paise + 1
        ):
            candidate = base_paise + offset
            if candidate not in reserved:
                return candidate
        # Every offset is in use. Fall back to the exact base amount; such
        # orders reconcile by note or manual review, never by guessing.
        return base_paise

    def payment_uri(self, order: Order) -> str:
        return payment_uri(
            vpa=self.config.vpa,
            payee_name=self.config.payee_name,
            amount_paise=order.payable_amount_paise,
            order_id=order.id,
        )

    def get_order(self, order_id: str, *, now: float | None = None) -> Order | None:
        now = time.time() if now is None else now
        self.store.expire_orders(now)
        return self.store.get_order(order_id)

    def cancel_order(self, order_id: str, *, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        return self.store.cancel_order(order_id, now)

    # -- reconciliation ---------------------------------------------------
    def handle_event(
        self, event: PaymentEvent, *, now: float | None = None
    ) -> MatchResult:
        now = time.time() if now is None else now
        self.store.expire_orders(now)

        event_key = self._event_key(event)
        if self.store.seen_event(event_key):
            return MatchResult(False, None, "duplicate_event", duplicate=True)

        order, reason = self._find_match(event, now)
        if order is None:
            self.store.record_event(event_key, None, now)
            return MatchResult(False, None, reason)

        if not self.store.mark_paid(order.id, event.reference, now):
            self.store.record_event(event_key, None, now)
            return MatchResult(False, None, "order_no_longer_pending")

        self.store.record_event(event_key, order.id, now)
        return MatchResult(True, order.id, reason)

    def _find_match(
        self, event: PaymentEvent, now: float
    ) -> tuple[Order | None, str]:
        pending = self.store.pending_orders(now)

        if event.note:
            noted = [o for o in pending if o.id == event.note.lower()]
            if noted and noted[0].payable_amount_paise == event.amount_paise:
                return noted[0], "note_and_amount"
            if noted:
                return None, "note_amount_mismatch"

        by_amount = [
            o for o in pending if o.payable_amount_paise == event.amount_paise
        ]
        if len(by_amount) == 1:
            return by_amount[0], "unique_amount"
        if len(by_amount) > 1:
            return None, "ambiguous_amount"
        return None, "no_pending_order"

    @staticmethod
    def _event_key(event: PaymentEvent) -> str:
        if event.reference:
            return "ref:" + event.reference.strip().upper()
        digest = hashlib.sha256(
            f"{event.amount_paise}|{event.note or ''}|{event.source}".encode()
        ).hexdigest()
        return "hash:" + digest
