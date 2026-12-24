# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
"""Offline commission clawback audit for plot/flat developers.

Commission is usually accrued at booking but released in tranches as buyer
payments clear, with a clawback rule if the booking cancels. This module
audits a booking sheet against that model: what accrued, what collection has
actually earned, what the trigger milestone allows releasing, what was paid
early or overpaid, and what a cancellation claws back. All rates, triggers
and policies come from the seller's own sheet and flags; nothing about any
developer's or broker's terms is assumed.
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

CLAWBACK_POLICIES = ("full", "pro-rata", "none")
CANCELLED = {"cancelled", "canceled", "cancel"}
ACTIVE = {"active", "booked", "ongoing", "completed", "registered", "transferred", ""}


def _num(value, default=0.0):
    try:
        return float(str(value).replace(",", "").replace("%", "").strip() or default)
    except (TypeError, ValueError):
        return default


def _date(value):
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except (TypeError, ValueError):
        return None


@dataclass
class Booking:
    booking_id: str
    project: str = ""
    unit: str = ""
    payee: str = ""
    role: str = ""
    sale_value: float = 0.0
    commission_rate_pct: float = 0.0
    commission_amount: float = 0.0
    split_pct: float = 100.0
    booking_date: date | None = None
    collected_amount: float = 0.0
    commission_paid: float = 0.0
    advance_paid: float = 0.0
    tds_pct: float = 0.0
    trigger_collection_pct: float = 0.0
    status: str = "active"
    cancellation_date: date | None = None
    clawback_policy: str = ""
    retained_amount: float = 0.0
    flags: list = field(default_factory=list)

    @property
    def cancelled(self):
        return self.status.strip().lower() in CANCELLED

    @property
    def accrued(self):
        base = self.commission_amount or self.sale_value * self.commission_rate_pct / 100
        return round(base * self.split_pct / 100, 2)

    @property
    def collection_pct(self):
        return round(self.collected_amount / self.sale_value * 100, 2) if self.sale_value else 0.0

    @property
    def paid_total(self):
        return round(self.commission_paid + self.advance_paid, 2)


def parse_csv(text):
    rows = []
    for raw in csv.DictReader(io.StringIO(text)):
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        if not any(r.values()):
            continue
        rows.append(Booking(
            booking_id=r.get("booking_id") or r.get("id") or f"row-{len(rows)+1}",
            project=r.get("project", ""), unit=r.get("unit", ""),
            payee=r.get("payee") or r.get("executive") or r.get("broker", ""),
            role=r.get("role", ""),
            sale_value=_num(r.get("sale_value")), commission_rate_pct=_num(r.get("commission_rate_pct")),
            commission_amount=_num(r.get("commission_amount")),
            split_pct=_num(r.get("split_pct"), 100.0) or 100.0,
            booking_date=_date(r.get("booking_date")),
            collected_amount=_num(r.get("collected_amount")),
            commission_paid=_num(r.get("commission_paid")), advance_paid=_num(r.get("advance_paid")),
            tds_pct=_num(r.get("tds_pct")), trigger_collection_pct=_num(r.get("trigger_collection_pct")),
            status=(r.get("status") or "active").lower(),
            cancellation_date=_date(r.get("cancellation_date")),
            clawback_policy=(r.get("clawback_policy") or "").lower(),
            retained_amount=_num(r.get("retained_amount")),
        ))
    return rows


def audit(bookings, today=None, clawback="full", release_sla_days=30):
    today = today or date.today()
    if clawback not in CLAWBACK_POLICIES:
        raise ValueError(f"clawback must be one of {CLAWBACK_POLICIES}")

    # Cross-row checks: same unit actively booked twice; split shares over 100%.
    unit_rows = defaultdict(list)
    split_rows = defaultdict(list)
    for b in bookings:
        if b.unit and not b.cancelled:
            unit_rows[(b.project.lower(), b.unit.lower())].append(b)
        split_rows[b.booking_id].append(b)
    double_units = {k for k, v in unit_rows.items() if len({x.booking_id for x in v}) > 1}
    split_over = {k for k, v in split_rows.items() if sum(x.split_pct for x in v) > 100.001}

    results = []
    for b in bookings:
        policy = b.clawback_policy if b.clawback_policy in CLAWBACK_POLICIES else clawback
        earned = round(b.accrued * min(b.collected_amount / b.sale_value, 1.0), 2) if b.sale_value else 0.0
        trigger_met = b.collection_pct >= b.trigger_collection_pct
        if b.cancelled:
            if policy == "full":
                releasable = 0.0
            elif policy == "none":
                releasable = earned
            else:  # pro-rata: commission survives only on money the developer retained
                releasable = round(b.accrued * min(b.retained_amount / b.sale_value, 1.0), 2) if b.sale_value else 0.0
            held = 0.0
        else:
            releasable = earned if trigger_met else 0.0
            held = round(earned - releasable, 2)
        payable = round(max(releasable - b.paid_total, 0.0), 2)
        recoverable = round(max(b.paid_total - releasable, 0.0), 2)
        tds = round(payable * b.tds_pct / 100, 2)

        flags = list(b.flags)
        if not b.commission_amount and not b.commission_rate_pct:
            flags.append("MISSING_RATE")
        if b.sale_value <= 0:
            flags.append("MISSING_SALE_VALUE")
        if b.collected_amount > b.sale_value > 0:
            flags.append("COLLECTED_OVER_SALE_VALUE")
        if (b.project.lower(), b.unit.lower()) in double_units:
            flags.append("DOUBLE_BOOKED_UNIT")
        if b.booking_id in split_over:
            flags.append("SPLIT_OVER_100")
        if b.cancelled and recoverable > 0:
            flags.append("CLAWBACK_DUE")
        if not b.cancelled and b.paid_total > 0 and not trigger_met:
            flags.append("EARLY_RELEASE")
        if not b.cancelled and trigger_met and recoverable > 0:
            flags.append("OVERPAID")
        age = (today - b.booking_date).days if b.booking_date else None
        if payable > 0 and age is not None and age > release_sla_days:
            flags.append("RELEASE_OVERDUE")

        if "CLAWBACK_DUE" in flags:
            verdict = "CANCELLED_CLAWBACK_DUE"
        elif "OVERPAID" in flags:
            verdict = "OVERPAID"
        elif "EARLY_RELEASE" in flags:
            verdict = "EARLY_RELEASE"
        elif payable > 0:
            verdict = "READY_TO_PAY"
        elif held > 0:
            verdict = "HELD_BELOW_TRIGGER"
        elif b.cancelled:
            verdict = "CANCELLED_SETTLED"
        else:
            verdict = "SETTLED"

        results.append({
            "booking_id": b.booking_id, "project": b.project, "unit": b.unit,
            "payee": b.payee, "role": b.role, "status": b.status,
            "sale_value": b.sale_value, "split_pct": b.split_pct,
            "accrued": b.accrued, "collection_pct": b.collection_pct,
            "trigger_collection_pct": b.trigger_collection_pct, "trigger_met": trigger_met,
            "earned_by_collection": earned, "held_below_trigger": held,
            "releasable": releasable, "paid_total": b.paid_total,
            "payable": payable, "tds": tds, "net_payable": round(payable - tds, 2),
            "recoverable": recoverable, "clawback_policy": policy if b.cancelled else "",
            "booking_age_days": age, "verdict": verdict, "flags": flags,
        })

    payees = {}
    for r in results:
        p = payees.setdefault(r["payee"] or "(unnamed)", {
            "payee": r["payee"] or "(unnamed)", "bookings": 0, "accrued": 0.0,
            "payable": 0.0, "net_payable": 0.0, "recoverable": 0.0})
        p["bookings"] += 1
        for key in ("accrued", "payable", "net_payable", "recoverable"):
            p[key] = round(p[key] + r[key], 2)
    for p in payees.values():
        p["net_settlement"] = round(p["net_payable"] - p["recoverable"], 2)
        p["settlement_direction"] = "PAY" if p["net_settlement"] > 0 else "RECOVER" if p["net_settlement"] < 0 else "SETTLED"

    totals = {key: round(sum(r[key] for r in results), 2) for key in
              ("accrued", "releasable", "paid_total", "payable", "net_payable", "recoverable", "held_below_trigger")}
    verdicts = defaultdict(int)
    for r in results:
        verdicts[r["verdict"]] += 1
    return {"today": today.isoformat(), "clawback_policy": clawback,
            "release_sla_days": release_sla_days, "bookings": results,
            "payees": sorted(payees.values(), key=lambda p: p["net_settlement"]),
            "totals": totals, "verdicts": dict(verdicts)}


def has_blockers(report):
    return any(r["recoverable"] > 0 or "DOUBLE_BOOKED_UNIT" in r["flags"]
               or "SPLIT_OVER_100" in r["flags"] for r in report["bookings"])


_BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def _money(value, lang):
    text = f"Tk {value:,.2f}"
    return text.translate(_BN) if lang == "bn" else text


def render_text(report, lang="en"):
    bn = lang == "bn"
    lines = ["কমিশন ক্লব্যাক অডিট" if bn else "Commission clawback audit",
             f"{'তারিখ' if bn else 'Date'}: {report['today']}  "
             f"{'বাতিল নীতি' if bn else 'Cancellation policy'}: {report['clawback_policy']}"]
    for r in report["bookings"]:
        lines.append(
            f"- {r['booking_id']} {r['project']} {r['unit']} | {r['payee']} | {r['verdict']} | "
            f"{'অর্জিত' if bn else 'accrued'} {_money(r['accrued'], lang)}, "
            f"{'সংগ্রহ' if bn else 'collected'} {r['collection_pct']:.1f}%, "
            f"{'দেয়' if bn else 'payable'} {_money(r['net_payable'], lang)}, "
            f"{'ফেরতযোগ্য' if bn else 'recoverable'} {_money(r['recoverable'], lang)}"
            + (f" [{', '.join(r['flags'])}]" if r["flags"] else ""))
    lines.append("পাওনাদার অনুযায়ী নিষ্পত্তি:" if bn else "Settlement by payee:")
    for p in report["payees"]:
        lines.append(f"- {p['payee']}: {p['settlement_direction']} {_money(abs(p['net_settlement']), lang)}")
    t = report["totals"]
    lines.append(f"{'মোট' if bn else 'Totals'}: {'দেয়' if bn else 'payable'} {_money(t['net_payable'], lang)}, "
                 f"{'ফেরতযোগ্য' if bn else 'recoverable'} {_money(t['recoverable'], lang)}, "
                 f"{'ট্রিগারের নিচে আটকে' if bn else 'held below trigger'} {_money(t['held_below_trigger'], lang)}")
    return "\n".join(lines) + "\n"


def render_csv(report):
    out = io.StringIO()
    fields = ["booking_id", "project", "unit", "payee", "status", "accrued", "collection_pct",
              "releasable", "paid_total", "payable", "net_payable", "recoverable", "verdict", "flags"]
    writer = csv.DictWriter(out, fieldnames=fields)
    writer.writeheader()
    for r in report["bookings"]:
        writer.writerow({**{k: r[k] for k in fields[:-1]}, "flags": ";".join(r["flags"])})
    return out.getvalue()
