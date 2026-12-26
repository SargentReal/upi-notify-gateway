# Contributing

Thanks for considering a contribution.

## Setup

```bash
pip install -e ".[dev,qr]"
python -m unittest discover -s tests -v
ruff check src tests examples
```

## Guidelines

- Keep the core dependency-free. New runtime dependencies need a strong
  justification; optional extras are preferred.
- Money is integer paise. Do not introduce floats for amounts.
- Matching must stay conservative: when in doubt, leave an event
  unmatched for manual review rather than guessing.
- Parser changes need tests with realistic notification text, including
  the debit and non-payment messages that must be rejected. Redact real
  names, UPI IDs, and references from fixtures.
- Update the changelog under "Unreleased" with user-visible changes.
