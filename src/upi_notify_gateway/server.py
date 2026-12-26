"""HTTP API built on the standard library only.

Endpoints
---------
GET  /health                     liveness check (no auth)
POST /api/orders                 create an order           (API key)
GET  /api/orders/{id}            fetch an order            (API key)
POST /api/orders/{id}/cancel     cancel a pending order    (API key)
POST /webhooks/notification      signed payment notification (HMAC)

Run behind a TLS-terminating reverse proxy in production; this server
speaks plain HTTP on localhost by default.
"""

from __future__ import annotations

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .gateway import Gateway, GatewayConfig
from .parser import parse_notification
from .security import api_key_matches, verify
from .store import Store

MAX_BODY_BYTES = 64 * 1024


class _Handler(BaseHTTPRequestHandler):
    gateway: Gateway
    api_key: str
    webhook_secret: str
    server_version = "upi-notify-gateway/0.1"

    # -- helpers --------------------------------------------------------
    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> bytes | None:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY_BYTES:
            return None
        return self.rfile.read(length)

    def _authorised(self) -> bool:
        return api_key_matches(self.api_key, self.headers.get("X-API-Key"))

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        # Keep request logs free of headers and bodies: they may contain
        # payment references. Method, path, and status are enough.
        pass

    # -- routes ---------------------------------------------------------
    def do_GET(self) -> None:
        if self.path == "/health":
            self._send(200, {"status": "ok"})
            return
        if self.path.startswith("/api/orders/"):
            if not self._authorised():
                self._send(401, {"error": "unauthorised"})
                return
            order = self.gateway.get_order(self.path.rsplit("/", 1)[-1])
            if order is None:
                self._send(404, {"error": "order_not_found"})
                return
            self._send(200, order.to_dict())
            return
        self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if self.path == "/api/orders":
            self._create_order()
        elif self.path.startswith("/api/orders/") and self.path.endswith("/cancel"):
            self._cancel_order()
        elif self.path == "/webhooks/notification":
            self._notification()
        else:
            self._send(404, {"error": "not_found"})

    def _create_order(self) -> None:
        if not self._authorised():
            self._send(401, {"error": "unauthorised"})
            return
        raw = self._read_body()
        try:
            data = json.loads(raw or b"{}")
            order = self.gateway.create_order(
                data["amount"], metadata=data.get("metadata")
            )
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            self._send(400, {"error": "invalid_request", "detail": str(exc)})
            return
        payload = order.to_dict()
        payload["upi_uri"] = self.gateway.payment_uri(order)
        self._send(201, payload)

    def _cancel_order(self) -> None:
        if not self._authorised():
            self._send(401, {"error": "unauthorised"})
            return
        order_id = self.path.split("/")[3]
        if self.gateway.cancel_order(order_id):
            self._send(200, {"id": order_id, "status": "cancelled"})
        else:
            self._send(409, {"error": "order_not_pending"})

    def _notification(self) -> None:
        raw = self._read_body()
        if raw is None:
            self._send(400, {"error": "invalid_body"})
            return
        if not verify(
            self.webhook_secret,
            self.headers.get("X-Timestamp"),
            self.headers.get("X-Signature"),
            raw,
        ):
            self._send(401, {"error": "invalid_signature"})
            return
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            self._send(400, {"error": "invalid_json"})
            return
        event = parse_notification(
            str(data.get("title", "")),
            str(data.get("text", "")),
            source=str(data.get("source", "webhook"))[:64],
            received_at=time.time(),
        )
        if event is None:
            # Acknowledge non-payment notifications so senders do not retry
            # them forever; they simply do not reconcile anything.
            self._send(200, {"matched": False, "reason": "not_a_payment"})
            return
        result = self.gateway.handle_event(event)
        self._send(
            200,
            {
                "matched": result.matched,
                "order_id": result.order_id,
                "reason": result.reason,
                "duplicate": result.duplicate,
            },
        )


def build_server(host: str, port: int, gateway: Gateway, api_key: str,
                 webhook_secret: str) -> ThreadingHTTPServer:
    handler = type(
        "BoundHandler",
        (_Handler,),
        {"gateway": gateway, "api_key": api_key, "webhook_secret": webhook_secret},
    )
    return ThreadingHTTPServer((host, port), handler)


def main() -> None:
    vpa = os.environ["UPI_ID"]
    payee_name = os.environ.get("PAYEE_NAME", "Merchant")
    api_key = os.environ["API_KEY"]
    webhook_secret = os.environ["WEBHOOK_SECRET"]
    database = os.environ.get("DATABASE_PATH", "gateway.db")
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8080"))

    gateway = Gateway(
        GatewayConfig(vpa=vpa, payee_name=payee_name), Store(database)
    )
    server = build_server(host, port, gateway, api_key, webhook_secret)
    print(f"upi-notify-gateway listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
