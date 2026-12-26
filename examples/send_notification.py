"""Reference notification sender.

Usage:
    WEBHOOK_SECRET=... python examples/send_notification.py \
        "Payment received" "You received ₹499.11. UTR: 123456789012"
"""

import json
import os
import sys
import time
import urllib.request

from upi_notify_gateway.security import sign


def main() -> None:
    title, text = sys.argv[1], sys.argv[2]
    secret = os.environ["WEBHOOK_SECRET"]
    base_url = os.environ.get("GATEWAY_URL", "http://127.0.0.1:8080")

    body = json.dumps({"title": title, "text": text, "source": "example"}).encode()
    timestamp = int(time.time())
    request = urllib.request.Request(
        f"{base_url}/webhooks/notification",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Timestamp": str(timestamp),
            "X-Signature": sign(secret, timestamp, body),
        },
    )
    with urllib.request.urlopen(request) as response:
        print(response.read().decode())


if __name__ == "__main__":
    main()
