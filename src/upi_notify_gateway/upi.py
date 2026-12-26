"""UPI payment URI construction (NPCI deep-link format).

The URI pre-fills payee, amount, and note in the payer's UPI app. The payer
can still edit fields in some apps, which is why reconciliation never
trusts the note alone and always checks the credited amount.
"""

from __future__ import annotations

import re
from urllib.parse import quote

from .models import format_paise

_VPA_RE = re.compile(r"^[\w.\-]{2,}@[a-zA-Z][\w.\-]*$")


def validate_vpa(vpa: str) -> str:
    vpa = vpa.strip()
    if not _VPA_RE.match(vpa):
        raise ValueError(f"invalid UPI ID: {vpa!r}")
    return vpa


def payment_uri(
    *, vpa: str, payee_name: str, amount_paise: int, order_id: str
) -> str:
    params = [
        ("pa", validate_vpa(vpa)),
        ("pn", payee_name),
        ("am", format_paise(amount_paise)),
        ("cu", "INR"),
        ("tn", order_id),
        ("tr", order_id),
    ]
    query = "&".join(f"{key}={quote(str(value), safe='@.')}" for key, value in params)
    return f"upi://pay?{query}"


def qr_svg(uri: str) -> str:
    """Render the payment URI as an SVG QR code.

    Requires the optional ``segno`` dependency (``pip install
    upi-notify-gateway[qr]``). Kept optional so the core package has no
    third-party dependencies.
    """
    try:
        import segno
    except ImportError as exc:  # pragma: no cover - exercised by installers
        raise RuntimeError(
            "QR rendering requires segno: pip install 'upi-notify-gateway[qr]'"
        ) from exc
    import io

    buffer = io.BytesIO()
    segno.make(uri, error="m").save(buffer, kind="svg", scale=6, border=2)
    return buffer.getvalue().decode("utf-8")
