import csv
import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pa_tracker import Config, DataError, analyze, evaluate, load_requests, parse_date  # noqa: E402
import pa_cli  # noqa: E402
import pa_dashboard  # noqa: E402
import gen_sample_pa  # noqa: E402

AS_OF = date(2026, 11, 27)
FIELDS = ["pa_id", "patient", "payer", "service", "cpt", "urgency", "submitted", "status",
          "decision_date", "auth_number", "valid_from", "valid_to", "units_approved", "units_used"]


def req(**kw):
    base = {"pa_id": "PA-1", "patient": "A B", "payer": "Aetna", "service": "MRI", "cpt": "72148",
            "urgency": "standard", "submitted": date(2026, 11, 20), "status": "submitted",
            "decision_date": None, "valid_from": None, "valid_to": None, "units_approved": None, "units_used": 0}
    base.update(kw)
    return base


def write_csv(rows, fields=FIELDS):
    fh = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="", encoding="utf-8")
    w = csv.DictWriter(fh, fieldnames=fields)
    w.writeheader()
    for r in rows:
        w.writerow(r)
    fh.close()
    return fh.name


class SlaTests(unittest.TestCase):
    def test_standard_breached(self):
        e = evaluate(req(submitted=date(2026, 11, 15)), AS_OF)  # due 11-22, 5 days late
        self.assertEqual(e["flag"], "sla_breached")
        self.assertEqual(e["days_left"], -5)

    def test_standard_due_soon_and_on_track(self):
        self.assertEqual(evaluate(req(submitted=date(2026, 11, 22)), AS_OF)["flag"], "sla_due_soon")  # due 11-29
        self.assertEqual(evaluate(req(submitted=date(2026, 11, 26)), AS_OF)["flag"], "on_track")      # due 12-03

    def test_due_today_is_not_breached(self):
        e = evaluate(req(submitted=date(2026, 11, 20)), AS_OF)  # due exactly 11-27
        self.assertEqual(e["days_left"], 0)
        self.assertEqual(e["flag"], "sla_due_soon")

    def test_expedited_uses_72_hours(self):
        e = evaluate(req(urgency="expedited", submitted=date(2026, 11, 23)), AS_OF)  # due 11-26
        self.assertEqual(e["flag"], "sla_breached")

    def test_expedited_outranks_standard(self):
        a = evaluate(req(urgency="expedited", submitted=date(2026, 11, 23)), AS_OF)
        b = evaluate(req(urgency="standard", submitted=date(2026, 11, 19)), AS_OF)
        self.assertGreater(a["priority"], b["priority"] - 1)
        self.assertEqual(b["flag"], "sla_breached")

    def test_pending_info_flag(self):
        e = evaluate(req(status="pending_info", submitted=date(2026, 11, 26)), AS_OF)
        self.assertEqual(e["flag"], "awaiting_info")

    def test_custom_sla(self):
        e = evaluate(req(submitted=date(2026, 11, 15)), AS_OF, Config(sla_standard_days=14))
        self.assertEqual(e["flag"], "sla_due_soon")


class ApprovedTests(unittest.TestCase):
    def appr(self, **kw):
        d = dict(status="approved", decision_date=date(2026, 11, 22), valid_from=date(2026, 11, 22),
                 valid_to=date(2027, 3, 1), units_approved=24, units_used=2)
        d.update(kw)
        return req(**d)

    def test_active(self):
        self.assertEqual(evaluate(self.appr(), AS_OF)["flag"], "active")

    def test_expiring_expired(self):
        self.assertEqual(evaluate(self.appr(valid_to=date(2026, 12, 10)), AS_OF)["flag"], "expiring")
        self.assertEqual(evaluate(self.appr(valid_to=date(2026, 11, 1)), AS_OF)["flag"], "expired")

    def test_units(self):
        e = evaluate(self.appr(units_used=21), AS_OF)
        self.assertEqual((e["flag"], e["units_left"]), ("low_units", 3))
        self.assertEqual(evaluate(self.appr(units_used=24), AS_OF)["flag"], "units_exhausted")

    def test_single_use_service_is_completed_not_alert(self):
        e = evaluate(self.appr(units_approved=1, units_used=1, valid_to=date(2026, 11, 1)), AS_OF)
        self.assertEqual(e["flag"], "completed")
        self.assertEqual(e["priority"], 0)


class DeniedTests(unittest.TestCase):
    def den(self, decided):
        return req(status="denied", decision_date=decided)

    def test_appeal_windows(self):
        self.assertEqual(evaluate(self.den(date(2026, 10, 5)), AS_OF)["flag"], "appeal_closing")  # deadline 12-04
        self.assertEqual(evaluate(self.den(date(2026, 11, 20)), AS_OF)["flag"], "appeal_open")
        self.assertEqual(evaluate(self.den(date(2026, 8, 1)), AS_OF)["flag"], "appeal_expired")


class AnalyzeTests(unittest.TestCase):
    def test_summary_and_rates(self):
        rows = [req(pa_id="1", status="approved", decision_date=date(2026, 11, 22), units_approved=1, units_used=0,
                    valid_to=date(2027, 1, 1)),
                req(pa_id="2", status="denied", decision_date=date(2026, 11, 29 - 3)),
                req(pa_id="3", submitted=date(2026, 11, 15))]
        d = analyze(rows, AS_OF)
        self.assertEqual(d["summary"]["total"], 3)
        self.assertEqual(d["summary"]["open"], 1)
        self.assertEqual(d["summary"]["sla_breached"], 1)
        self.assertEqual(d["summary"]["approval_rate"], 50.0)
        self.assertEqual(d["summary"]["avg_decision_days"], 4.0)
        self.assertEqual(d["worklist"][0]["pa_id"], "3")

    def test_empty_decided_has_none_rates(self):
        d = analyze([req()], AS_OF)
        self.assertIsNone(d["summary"]["approval_rate"])


class LoadTests(unittest.TestCase):
    def row(self, **kw):
        r = {f: "" for f in FIELDS}
        r.update(pa_id="PA-1", patient="A B", payer="Aetna", service="MRI", cpt="72148", urgency="standard",
                 submitted="2026-11-20", status="submitted")
        r.update(kw)
        return r

    def test_loads_valid(self):
        rows = load_requests(write_csv([self.row(), self.row(pa_id="PA-2", submitted="11/21/2026")]))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["submitted"], date(2026, 11, 21))

    def test_errors_list_row_numbers(self):
        path = write_csv([self.row(), self.row(pa_id="PA-2", submitted="nope"), self.row(pa_id="PA-3", status="weird"),
                          self.row(pa_id="PA-1")])
        with self.assertRaises(DataError) as cm:
            load_requests(path)
        msg = str(cm.exception)
        for part in ("row 3", "row 4", "row 5", "duplicate"):
            self.assertIn(part, msg)

    def test_missing_column(self):
        path = write_csv([{"pa_id": "1"}], fields=["pa_id"])
        with self.assertRaises(DataError):
            load_requests(path)

    def test_decision_before_submission_rejected(self):
        with self.assertRaises(DataError):
            load_requests(write_csv([self.row(status="approved", decision_date="2026-11-01")]))

    def test_parse_date(self):
        self.assertIsNone(parse_date(""))
        with self.assertRaises(ValueError):
            parse_date("2026-13-40")


class EndToEndTests(unittest.TestCase):
    def test_sample_generation_is_deterministic(self):
        self.assertEqual(gen_sample_pa.build(), gen_sample_pa.build())

    def test_cli_and_dashboard(self):
        out = tempfile.mkdtemp()
        path = write_csv(gen_sample_pa.build())
        code = pa_cli.main([path, "--as-of", "2026-11-27", "--out", out, "--json", os.path.join(out, "p.json"),
                            "--html", os.path.join(out, "d.html")])
        self.assertEqual(code, 0)
        html_text = open(os.path.join(out, "d.html"), encoding="utf-8").read()
        for needle in ("theme-toggle", "Codifyre AI", "Action worklist", "localStorage"):
            self.assertIn(needle, html_text)
        self.assertTrue(os.path.getsize(os.path.join(out, "worklist.csv")) > 100)

    def test_cli_bad_file_exit_code(self):
        self.assertEqual(pa_cli.main(["/nonexistent.csv"]), 2)

    def test_dashboard_escapes_html(self):
        d = analyze([req(patient="<script>x</script>", submitted=date(2026, 11, 10))], AS_OF)
        self.assertNotIn("<script>x</script>", pa_dashboard.render(d))


if __name__ == "__main__":
    unittest.main()
