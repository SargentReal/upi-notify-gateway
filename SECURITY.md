# Security policy

## Reporting a vulnerability

Please report suspected vulnerabilities privately to the maintainers
rather than opening a public issue, and allow time for a fix before
disclosing details. Include reproduction steps and the affected version.

## Scope and trust boundaries

- The webhook secret and API key are the only credentials. Treat both as
  production secrets: generate them randomly, store them outside source
  control, and rotate them if a device or server is compromised.
- Whoever controls the merchant's phone can forge a payment notification.
  This is inherent to notification-based reconciliation; the gateway
  cannot distinguish a genuine notification from one produced by a
  compromised device.
- A matched order means "a signed notification for this amount arrived",
  not "funds have settled". Verify settlement in your account before
  releasing high-value goods.
- Run the HTTP server behind TLS in production. The bundled server speaks
  plain HTTP and binds to localhost by default.
