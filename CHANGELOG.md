# Changelog

## Unreleased

## 0.1.0

- Order creation with unique payable amounts and UPI payment URIs.
- Signed notification webhook (HMAC-SHA256 with timestamp) and
  conservative notification parsing.
- Reconciliation by order note or unique amount, with amount quarantine
  and event deduplication.
- SQLite persistence and a standard-library HTTP API.
- Optional SVG QR rendering via the `[qr]` extra.
