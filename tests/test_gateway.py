import unittest

from upi_notify_gateway import Gateway, parse_notification
from upi_notify_gateway.gateway import GatewayConfig
from upi_notify_gateway.models import OrderStatus, PaymentEvent, parse_amount


def make_gateway() -> Gateway:
    return Gateway(GatewayConfig(vpa="merchant@okbank", payee_name="Example Store"))


class AmountParsingTests(unittest.TestCase):
    def test_parse_amount(self):
        self.assertEqual(parse_amount("499"), 49900)
        self.assertEqual(parse_amount("499.5"), 49950)
        self.assertEqual(parse_amount("1,299.00"), 129900)
        self.assertEqual(parse_amount(10), 1000)

    def test_parse_amount_rejects_garbage(self):
        for bad in ("", "abc", "1.234", "-5", "0", "1.2.3"):
            with self.assertRaises(ValueError):
                parse_amount(bad)


class OrderTests(unittest.TestCase):
    def test_unique_payable_amounts(self):
        gateway = make_gateway()
        orders = [gateway.create_order("499", now=1000.0) for _ in range(5)]
        amounts = [o.payable_amount_paise for o in orders]
        self.assertEqual(len(set(amounts)), 5)
        for amount in amounts:
            self.assertTrue(49911 <= amount <= 49959)

    def test_payment_uri_carries_exact_amount_and_note(self):
        gateway = make_gateway()
        order = gateway.create_order("499", now=1000.0)
        uri = gateway.payment_uri(order)
        self.assertIn("pa=merchant@okbank", uri)
        self.assertIn(f"am={order.payable_amount}", uri)
        self.assertIn(f"tn={order.id}", uri)

    def test_expired_order_releases_amount_after_quarantine(self):
        gateway = make_gateway()
        first = gateway.create_order("100", now=0.0)
        # Still quarantined shortly after expiry: a new order must not reuse
        # the amount a delayed duplicate notification could still match.
        second = gateway.create_order("100", now=700.0)
        self.assertNotEqual(first.payable_amount_paise, second.payable_amount_paise)
        self.assertEqual(
            gateway.get_order(first.id, now=700.0).status, OrderStatus.EXPIRED
        )


class MatchingTests(unittest.TestCase):
    def test_unique_amount_match(self):
        gateway = make_gateway()
        a = gateway.create_order("499", now=1000.0)
        b = gateway.create_order("499", now=1000.0)
        result = gateway.handle_event(
            PaymentEvent(amount_paise=b.payable_amount_paise, reference="UTR12345678"),
            now=1100.0,
        )
        self.assertTrue(result.matched)
        self.assertEqual(result.order_id, b.id)
        self.assertEqual(gateway.get_order(a.id, now=1100.0).status, OrderStatus.PENDING)

    def test_note_with_wrong_amount_never_matches(self):
        gateway = make_gateway()
        order = gateway.create_order("499", now=1000.0)
        result = gateway.handle_event(
            PaymentEvent(amount_paise=49900, note=order.id, reference="UTR99999999"),
            now=1100.0,
        )
        self.assertFalse(result.matched)
        self.assertEqual(result.reason, "note_amount_mismatch")

    def test_duplicate_reference_is_idempotent(self):
        gateway = make_gateway()
        order = gateway.create_order("499", now=1000.0)
        event = PaymentEvent(
            amount_paise=order.payable_amount_paise, reference="UTR12345678"
        )
        self.assertTrue(gateway.handle_event(event, now=1100.0).matched)
        again = gateway.handle_event(event, now=1200.0)
        self.assertFalse(again.matched)
        self.assertTrue(again.duplicate)

    def test_cancelled_order_cannot_be_paid(self):
        gateway = make_gateway()
        order = gateway.create_order("499", now=1000.0)
        self.assertTrue(gateway.cancel_order(order.id, now=1050.0))
        result = gateway.handle_event(
            PaymentEvent(amount_paise=order.payable_amount_paise, reference="UTR11111111"),
            now=1100.0,
        )
        self.assertFalse(result.matched)


class ParserTests(unittest.TestCase):
    def test_credit_notification(self):
        event = parse_notification(
            "Payment received",
            "You received ₹499.11 from a customer. UTR: 123456789012",
        )
        self.assertIsNotNone(event)
        self.assertEqual(event.amount_paise, 49911)
        self.assertEqual(event.reference, "123456789012")

    def test_debit_notification_rejected(self):
        self.assertIsNone(
            parse_notification("Payment sent", "₹499.11 debited from your account")
        )

    def test_unrelated_notification_rejected(self):
        self.assertIsNone(parse_notification("Sale", "Flat 50% off, save ₹499 today"))

    def test_order_note_extracted(self):
        event = parse_notification(
            "Credited", "₹100.11 credited. Note ord_0123456789ab"
        )
        self.assertIsNotNone(event)
        self.assertEqual(event.note, "ord_0123456789ab")


if __name__ == "__main__":
    unittest.main()
