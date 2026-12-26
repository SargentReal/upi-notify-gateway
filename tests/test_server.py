import json
import threading
import time
import unittest
import urllib.request

from upi_notify_gateway import Gateway
from upi_notify_gateway.gateway import GatewayConfig
from upi_notify_gateway.security import sign
from upi_notify_gateway.server import build_server

API_KEY = "test-api-key"
SECRET = "test-webhook-secret"


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        gateway = Gateway(
            GatewayConfig(vpa="merchant@okbank", payee_name="Example Store")
        )
        cls.server = build_server("127.0.0.1", 0, gateway, API_KEY, SECRET)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def request(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=data,
            method=method,
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        try:
            with urllib.request.urlopen(req) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_health(self):
        status, payload = self.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")

    def test_create_order_requires_api_key(self):
        status, _ = self.request("POST", "/api/orders", {"amount": "499"})
        self.assertEqual(status, 401)

    def test_full_flow(self):
        status, order = self.request(
            "POST", "/api/orders", {"amount": "499"}, {"X-API-Key": API_KEY}
        )
        self.assertEqual(status, 201)
        self.assertIn("upi_uri", order)

        body = json.dumps(
            {
                "title": "Payment received",
                "text": f"You received ₹{order['payable_amount']}. UTR: 123456789012",
            }
        ).encode()
        timestamp = int(time.time())
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/webhooks/notification",
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-Timestamp": str(timestamp),
                "X-Signature": sign(SECRET, timestamp, body),
            },
        )
        with urllib.request.urlopen(req) as response:
            result = json.loads(response.read())
        self.assertTrue(result["matched"])
        self.assertEqual(result["order_id"], order["id"])

        status, fetched = self.request(
            "GET", f"/api/orders/{order['id']}", headers={"X-API-Key": API_KEY}
        )
        self.assertEqual(fetched["status"], "paid")

    def test_unsigned_webhook_rejected(self):
        status, _ = self.request(
            "POST",
            "/webhooks/notification",
            {"title": "Payment received", "text": "You received ₹499.11"},
        )
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
