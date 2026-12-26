# upi-notify-gateway

[![CI](https://github.com/SargentReal/upi-notify-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/SargentReal/upi-notify-gateway/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](pyproject.toml)

Notification-based UPI payment verification for small merchants and indie
developers who accept payments on a personal UPI ID and need orders to
reconcile themselves — without a payment aggregator contract, without
sharing mailbox credentials, and without handing a third party access to
their account.

The gateway creates an order with a **unique payable amount**, hands the
customer a standard UPI payment URI/QR (amount and order note pre-filled),
and reconciles a **signed payment notification** — forwarded from the
merchant's own phone by a companion app or automation tool — against
pending orders.

> **What this is not.** This is not a bank, PSP, or NPCI integration, and a
> notification is not proof of settlement. It is a reconciliation signal.
> Operators remain responsible for verifying credits in their own account,
> and for complying with their bank's and UPI app's terms. If your volume
> or risk profile needs guaranteed settlement confirmation, use a licensed
> payment aggregator.

## How it works

```
┌────────────┐  create order   ┌──────────────────┐
│  your app  │ ───────────────▶│  gateway         │
│            │ ◀───────────────│  unique amount   │
└────────────┘  UPI URI / QR   │  + order note    │
       │                       └────────▲─────────┘
       │ customer pays                  │ signed webhook
       ▼                                │
┌────────────┐  notification   ┌────────┴─────────┐
│ customer's │ ───────────────▶│ merchant's phone │
│  UPI app   │  to merchant    │ (forwarder app)  │
└────────────┘                 └──────────────────┘
```

1. **Unique amount per order.** A ₹499 order might be payable as ₹499.11,
   the next concurrent one as ₹499.12, and so on. The customer is always
   shown the exact payable amount before paying — the offset is part of
   the agreed price, never a hidden charge. Because no two pending orders
   share an amount, a credited amount identifies exactly one order even
   when the receiver notification carries no payment note (most don't).
2. **Signed notifications.** The forwarder signs each webhook with
   HMAC-SHA256 and a timestamp. Unsigned, stale, or replayed requests are
   rejected.
3. **Conservative matching.** Note + amount match first, then unique
   amount. Ambiguous events are left unmatched for manual review — the
   gateway never guesses between two customers.
4. **Quarantined amounts.** When an order is paid, expires, or is
   cancelled, its amount stays reserved for a quarantine window so a
   delayed duplicate notification cannot match a later order that reused
   the amount.

## Quick start

Requires Python 3.10+. The core package has **no third-party
dependencies**; QR rendering is an optional extra.

```bash
git clone https://github.com/SargentReal/upi-notify-gateway.git
cd upi-notify-gateway
pip install .            # add [qr] for SVG QR rendering

export UPI_ID=yourname@okbank
export PAYEE_NAME="Example Store"
export API_KEY="$(openssl rand -hex 32)"
export WEBHOOK_SECRET="$(openssl rand -hex 32)"
upi-notify-gateway       # listens on 127.0.0.1:8080
```

Create an order:

```bash
curl -s -X POST localhost:8080/api/orders \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"amount": "499"}'
```

```json
{
  "id": "ord_9f2c41ab07e3",
  "base_amount": "499.00",
  "payable_amount": "499.11",
  "currency": "INR",
  "status": "pending",
  "upi_uri": "upi://pay?pa=yourname@okbank&pn=Example%20Store&am=499.11&cu=INR&tn=ord_9f2c41ab07e3&tr=ord_9f2c41ab07e3"
}
```

Show the customer the exact `payable_amount` and render `upi_uri` as a QR
code (any QR library works; `upi_notify_gateway.upi.qr_svg` is included
with the `[qr]` extra). Poll `GET /api/orders/{id}` or check from your
backend until `status` becomes `paid`.

## Forwarding notifications

Anything that can read the merchant phone's payment notifications and POST
JSON can act as the forwarder: a small companion Android app using
`NotificationListenerService`, or an automation tool. The payload is the
notification title and text; the gateway parses amount, bank reference,
and order note from it.

```
POST /webhooks/notification
X-Timestamp: 1766640000
X-Signature: sha256=<hmac of "timestamp.body" with WEBHOOK_SECRET>

{"title": "Payment received", "text": "You received ₹499.11. UTR: 123456789012"}
```

See [docs/forwarder.md](docs/forwarder.md) for the signing recipe and
[examples/send_notification.py](examples/send_notification.py) for a
reference sender.

## API

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health` | — | Liveness check |
| POST | `/api/orders` | API key | Create order: `{"amount": "499", "metadata": {...}}` |
| GET | `/api/orders/{id}` | API key | Fetch order status |
| POST | `/api/orders/{id}/cancel` | API key | Cancel a pending order |
| POST | `/webhooks/notification` | HMAC | Submit a payment notification |

Configuration is via environment variables; see
[.env.example](.env.example). Run behind a TLS-terminating reverse proxy
in production and keep the API key and webhook secret out of source
control.

## Library use

The HTTP server is a thin wrapper; the core can be embedded directly:

```python
from upi_notify_gateway import Gateway, parse_notification
from upi_notify_gateway.gateway import GatewayConfig

gateway = Gateway(GatewayConfig(vpa="yourname@okbank", payee_name="Example Store"))
order = gateway.create_order("499")
print(order.payable_amount, gateway.payment_uri(order))

event = parse_notification("Payment received", "You received ₹499.11. UTR: 123456789012")
result = gateway.handle_event(event)
print(result.matched, result.order_id)
```

## Security model

- Webhooks are authenticated with HMAC-SHA256 over `timestamp.body`,
  timestamps outside a five-minute window are rejected, and event
  references are deduplicated, so captured requests cannot be replayed.
- API keys are compared in constant time.
- Money is integer paise everywhere; floats never touch amounts.
- The parser rejects debits and non-payment messages instead of guessing.
- Request logs omit headers and bodies, which may contain payment
  references.

The remaining trust boundary is the merchant's phone: whoever controls it
can forge a notification. Keep the forwarder minimal, keep the webhook
secret only on the phone and the server, and reconcile against your bank
statement for anything material. See [SECURITY.md](SECURITY.md).

## Development

```bash
pip install -e ".[dev]"
python -m unittest discover -s tests -v
ruff check src tests examples
```

## License

MIT. See [LICENSE](LICENSE).
