# Architecture

## Components

| Module | Responsibility |
|---|---|
| `gateway.py` | Order creation, unique-amount allocation, reconciliation |
| `store.py` | SQLite persistence, transactional status transitions, amount quarantine |
| `parser.py` | Conservative free-text notification parsing |
| `upi.py` | UPI URI construction and optional QR rendering |
| `security.py` | HMAC webhook signing/verification, API-key comparison |
| `server.py` | Standard-library HTTP API |

## Why unique amounts

Receiver-side UPI notifications typically contain the credited amount and
sometimes a bank reference, but not the payment note. Amount is therefore
the only field reliably available for matching, so the gateway makes it
unique per pending order by adding a small paise offset (default
₹0.11–₹0.59, configurable). The customer sees and agrees to the exact
payable amount before paying.

With the default range, 49 orders of the same base amount can be pending
concurrently. If every offset is taken, new orders fall back to the exact
base amount and reconcile by note or manual review only.

## Amount lifecycle

```
allocate ──▶ pending ──paid──────▶ quarantine ──▶ reusable
                │  └────expired───▶ quarantine ──▶ reusable
                └───────cancelled─▶ quarantine ──▶ reusable
```

The quarantine window (default 15 minutes) exists because notifications
can arrive twice through different channels, or late. Without it, a
delayed duplicate for order A could match order B if B reused A's amount.

## Matching rules

1. Note present and amount equals that order's payable amount → paid.
2. Note present but amount differs → unmatched (`note_amount_mismatch`).
   The customer edited the amount; a human decides.
3. Exactly one pending order with this payable amount → paid.
4. Several pending orders with this amount → unmatched
   (`ambiguous_amount`) for manual reconciliation.
5. No pending order → unmatched (`no_pending_order`).

Events are deduplicated by bank reference when present. Order status
transitions are single-statement conditional updates, so concurrent
notifications cannot both pay the same order.

## Storage

SQLite in WAL-friendly single-file form is deliberate: the intended
deployment is one small process for one merchant. The `Store` class is
the only place that touches SQL, so swapping in another database is a
contained change if a deployment outgrows it.
