"""Notification-based UPI payment verification for small merchants.

This package creates payment orders with a unique payable amount, builds
standard UPI payment URIs, and reconciles signed payment notifications
against pending orders. It is not a bank, PSP, or NPCI integration: a
notification is treated as a signal to reconcile, and operators remain
responsible for verifying settlement in their own account.
"""

from .gateway import Gateway
from .models import MatchResult, Order, OrderStatus, PaymentEvent
from .parser import parse_notification

__all__ = [
    "Gateway",
    "MatchResult",
    "Order",
    "OrderStatus",
    "PaymentEvent",
    "parse_notification",
]

__version__ = "0.1.0"
