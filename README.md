<p align="center"><img src="assets/banner.svg" alt="commission-clawback-guard banner" width="100%"></p>

<h1 align="center">commission-clawback-guard</h1>

<p align="center"><strong>Pay plot/flat sales commission on collection, claw it back on cancellation — audited from one CSV.</strong></p>

<p align="center">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green">
  <img alt="CI" src="https://github.com/abusamet/commission-clawback-guard/actions/workflows/ci.yml/badge.svg">
  <img alt="Version" src="https://img.shields.io/badge/version-v0.1.0-blue">
  <img alt="Python" src="https://img.shields.io/badge/python-3.9%2B-blue">
  <img alt="PRs Welcome" src="https://img.shields.io/badge/PRs-welcome-brightgreen">
</p>

## Why this exists

Bangladeshi developers usually accrue commission at booking but release it in
tranches as buyer payments clear, with a clawback rule if the booking cancels.
In a spreadsheet that model breaks quietly: commission gets released before
the collection trigger, an advance is forgotten, two executives split more
than 100%, the same unit is booked twice, or a cancelled booking's commission
is never recovered. This tool audits your own booking sheet against your own
rates, triggers, and policy — offline, with no invented terms.

## Key features

- **Collection-triggered release** — earned commission is proportional to
  money collected, and stays `HELD_BELOW_TRIGGER` until your milestone
  (for example 20% collected) is met.
- **Early-release and overpayment flags** — paid before the trigger, or paid
  more than collection earned (advances included), becomes recoverable.
- **Cancellation clawback** — `full`, `pro-rata` (commission survives only on
  money the developer retained), or `none`, set globally or per row.
- **Split attribution checks** — shares over 100% on one booking are flagged.
- **Double-booked unit detection** — the same project unit actively booked
  under two booking IDs.
- **TDS netting and per-payee settlement** — payable net of your TDS
  percentage, then offset against clawback into one PAY / RECOVER / SETTLED
  line per executive or broker.
- **EN/BN reports** in text, JSON, or CSV, plus a `--strict` exit code for
  month-end automation.

## Architecture

<p align="center"><img src="assets/architecture.svg" alt="Architecture flow" width="100%"></p>

Bookings CSV → trigger + clawback policy → per-booking verdicts → per-payee
settlement. Pure standard-library Python; no network, no database, no keys.

## Quick start

```bash
git clone https://github.com/abusamet/commission-clawback-guard.git
cd commission-clawback-guard
python -m commission_clawback_guard examples/bookings.csv --today 2026-12-24
```

Output (fictional sample data):

```text
Commission clawback audit
Date: 2026-12-24  Cancellation policy: full
- BK-101 River View P-12 | Executive A | READY_TO_PAY | accrued Tk 120,000.00, collected 50.0%, payable Tk 38,000.00, recoverable Tk 0.00 [DOUBLE_BOOKED_UNIT, RELEASE_OVERDUE]
- BK-102 River View P-14 | Executive A | EARLY_RELEASE | accrued Tk 100,000.00, collected 5.0%, payable Tk 0.00, recoverable Tk 30,000.00 [EARLY_RELEASE]
- BK-103 Lake Town F-7B | Broker B | CANCELLED_CLAWBACK_DUE | accrued Tk 180,000.00, collected 20.0%, payable Tk 0.00, recoverable Tk 120,000.00 [CLAWBACK_DUE]
- BK-104 Lake Town F-9A | Executive C | SETTLED | accrued Tk 72,000.00, collected 100.0%, payable Tk 0.00, recoverable Tk 0.00
- BK-104 Lake Town F-9A | Broker D | READY_TO_PAY | accrued Tk 48,000.00, collected 100.0%, payable Tk 48,000.00, recoverable Tk 0.00 [RELEASE_OVERDUE]
- BK-105 River View P-12 | Executive E | HELD_BELOW_TRIGGER | accrued Tk 120,000.00, collected 10.0%, payable Tk 0.00, recoverable Tk 0.00 [DOUBLE_BOOKED_UNIT]
Settlement by payee:
- Broker B: RECOVER Tk 120,000.00
- Executive C: SETTLED Tk 0.00
- Executive E: SETTLED Tk 0.00
- Executive A: PAY Tk 8,000.00
- Broker D: PAY Tk 48,000.00
Totals: payable Tk 86,000.00, recoverable Tk 150,000.00, held below trigger Tk 17,000.00
```

More options:

```bash
python -m commission_clawback_guard bookings.csv --clawback pro-rata --lang bn
python -m commission_clawback_guard bookings.csv --format json --strict
python -m unittest discover -s tests -v
```

## Input format

One row per booking per payee (repeat the `booking_id` for split shares).
See `examples/bookings.csv`. Key columns: `booking_id`, `project`, `unit`,
`payee`, `sale_value`, `commission_rate_pct` (or `commission_amount`),
`split_pct`, `booking_date`, `collected_amount`, `commission_paid`,
`advance_paid`, `tds_pct`, `trigger_collection_pct`, `status`
(`active` / `completed` / `cancelled`), `retained_amount`, and optional
per-row `clawback_policy`.

## Agentic prompts & automation

Ready-to-use prompts live in [`prompts/`](prompts/):
`system_agent.md` (an accounts agent that audits before it summarises and
never invents a rate or policy) and `automation_workflow.md` (the monthly
commission run with strict-mode gating).

## Honest limitations

- This audits arithmetic against the policy you state; it does not decide
  what your agreement means. Whether clawback is enforceable, and at what
  TDS rate, is for your written agreement and tax adviser.
- Collection is a single cumulative figure per booking, not a payment ledger;
  it cannot tell you which installment unlocked a tranche.
- No buyer personal data is needed or handled — keep real sheets out of
  public repositories.

## Roadmap

- Payment-ledger input so tranche unlock dates are exact.
- Commission slab tables (rate by unit category or collection band).
- Voucher-ready settlement export.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Tests must pass and sample data must
stay fictional.

## License

MIT — Copyright (c) 2026 Abu Samet Ibna Haque. See [LICENSE](LICENSE).
