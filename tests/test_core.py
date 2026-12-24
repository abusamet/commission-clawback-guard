# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from datetime import date

from commission_clawback_guard import audit, has_blockers, parse_csv, render_csv, render_text
from commission_clawback_guard.cli import main

HEADER = ("booking_id,project,unit,payee,sale_value,commission_rate_pct,split_pct,booking_date,"
          "collected_amount,commission_paid,advance_paid,tds_pct,trigger_collection_pct,status,retained_amount\n")
TODAY = date(2026, 12, 24)


def run(rows, **kw):
    return audit(parse_csv(HEADER + rows), today=TODAY, **kw)


def one(rows, **kw):
    return run(rows, **kw)["bookings"][0]



class TestCore(unittest.TestCase):
    def test_accrued_from_rate(self):
        r = one("B1,P,U1,A,6000000,2,100,2026-11-01,3000000,0,0,0,20,active,0\n")
        assert r["accrued"] == 120000 and r["earned_by_collection"] == 60000


    def test_payable_net_of_tds(self):
        r = one("B1,P,U1,A,6000000,2,100,2026-11-01,3000000,20000,0,5,20,active,0\n")
        assert r["payable"] == 40000 and r["tds"] == 2000 and r["net_payable"] == 38000
        assert r["verdict"] == "READY_TO_PAY"


    def test_held_below_trigger(self):
        r = one("B1,P,U1,A,5000000,2,100,2026-12-10,250000,0,0,0,20,active,0\n")
        assert r["releasable"] == 0 and r["held_below_trigger"] == 5000
        assert r["verdict"] == "HELD_BELOW_TRIGGER"


    def test_early_release_recoverable(self):
        r = one("B1,P,U1,A,5000000,2,100,2026-12-10,250000,30000,0,0,20,active,0\n")
        assert r["verdict"] == "EARLY_RELEASE" and r["recoverable"] == 30000


    def test_advance_counts_as_paid(self):
        r = one("B1,P,U1,A,5000000,2,100,2026-12-10,2500000,0,60000,0,20,active,0\n")
        assert r["paid_total"] == 60000 and r["verdict"] == "OVERPAID" and r["recoverable"] == 10000


    def test_cancelled_full_clawback(self):
        r = one("B1,P,U1,A,9000000,2,100,2026-10-05,1800000,120000,0,0,10,cancelled,450000\n")
        assert r["verdict"] == "CANCELLED_CLAWBACK_DUE" and r["recoverable"] == 120000


    def test_cancelled_pro_rata_on_retained(self):
        r = one("B1,P,U1,A,9000000,2,100,2026-10-05,1800000,120000,0,0,10,cancelled,450000\n",
                clawback="pro-rata")
        assert r["releasable"] == 9000 and r["recoverable"] == 111000


    def test_cancelled_none_policy(self):
        r = one("B1,P,U1,A,9000000,2,100,2026-10-05,1800000,120000,0,0,10,cancelled,0\n",
                clawback="none")
        assert r["releasable"] == 36000 and r["recoverable"] == 84000


    def test_row_policy_overrides_default(self):
        text = HEADER.replace("retained_amount", "retained_amount,clawback_policy")
        rows = parse_csv(text + "B1,P,U1,A,9000000,2,100,2026-10-05,1800000,120000,0,0,10,cancelled,450000,pro-rata\n")
        assert audit(rows, today=TODAY)["bookings"][0]["releasable"] == 9000


    def test_cancelled_unpaid_settled(self):
        r = one("B1,P,U1,A,9000000,2,100,2026-10-05,1800000,0,0,0,10,cancelled,0\n")
        assert r["verdict"] == "CANCELLED_SETTLED" and r["recoverable"] == 0


    def test_split_shares(self):
        report = run("B1,P,U1,A,8000000,1.5,60,2026-11-20,8000000,72000,0,0,50,completed,0\n"
                     "B1,P,U1,B,8000000,1.5,40,2026-11-20,8000000,0,0,0,50,completed,0\n")
        assert [r["accrued"] for r in report["bookings"]] == [72000, 48000]
        assert report["bookings"][1]["payable"] == 48000


    def test_split_over_100_flagged(self):
        report = run("B1,P,U1,A,8000000,1.5,70,2026-11-20,8000000,0,0,0,50,active,0\n"
                     "B1,P,U1,B,8000000,1.5,50,2026-11-20,8000000,0,0,0,50,active,0\n")
        assert all("SPLIT_OVER_100" in r["flags"] for r in report["bookings"])
        assert has_blockers(report)


    def test_double_booked_unit(self):
        report = run("B1,P,U1,A,6000000,2,100,2026-11-01,600000,0,0,0,20,active,0\n"
                     "B2,P,U1,B,6000000,2,100,2026-12-01,600000,0,0,0,20,active,0\n")
        assert all("DOUBLE_BOOKED_UNIT" in r["flags"] for r in report["bookings"])


    def test_cancelled_unit_rebooked_not_double(self):
        report = run("B1,P,U1,A,6000000,2,100,2026-11-01,600000,0,0,0,20,cancelled,0\n"
                     "B2,P,U1,B,6000000,2,100,2026-12-01,600000,0,0,0,20,active,0\n")
        assert not any("DOUBLE_BOOKED_UNIT" in r["flags"] for r in report["bookings"])


    def test_release_overdue_flag(self):
        r = one("B1,P,U1,A,6000000,2,100,2026-11-01,3000000,0,0,0,20,active,0\n")
        assert "RELEASE_OVERDUE" in r["flags"]


    def test_missing_rate_flag(self):
        r = one("B1,P,U1,A,6000000,0,100,2026-11-01,3000000,0,0,0,20,active,0\n")
        assert "MISSING_RATE" in r["flags"] and r["accrued"] == 0


    def test_collected_over_sale_capped_and_flagged(self):
        r = one("B1,P,U1,A,1000000,2,100,2026-11-01,1500000,0,0,0,20,active,0\n")
        assert r["earned_by_collection"] == 20000 and "COLLECTED_OVER_SALE_VALUE" in r["flags"]


    def test_payee_net_settlement_offsets_clawback(self):
        report = run("B1,P,U1,A,6000000,2,100,2026-11-01,3000000,20000,0,0,20,active,0\n"
                     "B2,P,U2,A,9000000,2,100,2026-10-05,1800000,120000,0,0,10,cancelled,0\n")
        payee = report["payees"][0]
        assert payee["net_settlement"] == -80000 and payee["settlement_direction"] == "RECOVER"


    def test_commission_amount_column(self):
        text = ("booking_id,payee,sale_value,commission_amount,collected_amount,trigger_collection_pct,status\n"
                "B1,A,1000000,25000,1000000,0,active\n")
        assert audit(parse_csv(text), today=TODAY)["bookings"][0]["accrued"] == 25000


    def test_renderers_and_cli(self):
        path = Path(tempfile.mkdtemp()) / 'b.csv'
        path.write_text(HEADER + "B1,P,U1,A,6000000,2,100,2026-11-01,3000000,20000,0,5,20,active,0\n")
        buf=io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert main([str(path), "--today", "2026-12-24"]) == 0
        assert "READY_TO_PAY" in buf.getvalue()
        buf=io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert main([str(path), "--today", "2026-12-24", "--format", "json"]) == 0
        assert json.loads(buf.getvalue())["totals"]["net_payable"] == 38000
        report = run("B1,P,U1,A,6000000,2,100,2026-11-01,3000000,20000,0,5,20,active,0\n")
        assert "কমিশন" in render_text(report, "bn")
        assert "READY_TO_PAY" in render_csv(report)


    def test_strict_exit_on_clawback(self):
        path = Path(tempfile.mkdtemp()) / 'b.csv'
        path.write_text(HEADER + "B1,P,U1,A,9000000,2,100,2026-10-05,1800000,120000,0,0,10,cancelled,0\n")
        with contextlib.redirect_stdout(io.StringIO()):
            assert main([str(path), "--today", "2026-12-24", "--strict"]) == 2


if __name__ == '__main__':
    unittest.main()
