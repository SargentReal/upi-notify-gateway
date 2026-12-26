# Writing a notification forwarder

The forwarder runs on the merchant's phone, watches for incoming-payment
notifications from the merchant's UPI/bank apps, and POSTs them to the
gateway. A companion Android app using `NotificationListenerService` is
the usual implementation; automation tools that can sign requests work
too.

## Request format

```
POST /webhooks/notification
Content-Type: application/json
X-Timestamp: <unix seconds>
X-Signature: sha256=<hex HMAC-SHA256 of "timestamp.body">

{"title": "<notification title>", "text": "<notification text>", "source": "android"}
```

The signature covers the timestamp and the exact raw body bytes, joined
with a dot. The gateway rejects timestamps more than five minutes from
server time, so keep the phone clock accurate (automatic time is fine).

## Guidelines

- Forward only notifications from the payment apps you accept money on;
  the gateway parser is a second line of defence, not the first.
- Queue notifications while offline and retry with backoff. Re-sign on
  each attempt so the timestamp stays fresh; the gateway deduplicates by
  bank reference, so a retry after an ambiguous failure is safe.
- Store the webhook secret in the platform keystore, never in source or
  plain preferences, and never log it or the full notification text.
- Do not forward unrelated notification content. The gateway needs the
  amount and, when present, the bank reference — nothing about the payer
  beyond what the payment app already put in the notification.

A reference sender in Python is in
[../examples/send_notification.py](../examples/send_notification.py).
