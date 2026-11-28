#!/usr/bin/env python3
"""Codifyre AI - Prior Auth Tracker CLI.

    python3 pa_cli.py data/sample_pa.csv --as-of 2026-11-27 --out out --json out/pa.json --html out/dashboard.html
"""

import argparse
import csv
import json
import os
import sys
from datetime import date

from pa_tracker import Config, DataError, analyze, load_requests, parse_date


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in fields})


def console(d):
    s = d["summary"]
    print("=" * 66)
    print(f"PRIOR AUTH TRACKER - as of {d['as_of']}")
    print("=" * 66)
    print(f"Requests         : {s['total']} ({s['open']} open)")
    print(f"SLA breached     : {s['sla_breached']}   due soon: {s['sla_due_soon']}")
    print(f"Expiring/expired : {s['expiring_or_expired']}   unit alerts: {s['units_alerts']}   appeals closing: {s['appeals_closing']}")
    ar, ad, dl = s["approval_rate"], s["avg_decision_days"], s["decided_late_pct"]
    print(f"Approval rate    : {'n/a' if ar is None else str(ar) + '%'}   avg decision days: {'n/a' if ad is None else ad}   decided late: {'n/a' if dl is None else str(dl) + '%'}")
    print("\n-- Flags " + "-" * 57)
    for k, v in sorted(d["flag_counts"].items(), key=lambda kv: -kv[1]):
        print(f"  {k:<16} {v:>4}")
    print(f"\n-- Action worklist (top {len(d['worklist'])} of {d['action_total']}) " + "-" * 30)
    for w in d["worklist"]:
        print(f"  {w['pa_id']:<9} {w['payer']:<19} {w['flag']:<15} {w['action']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Track prior authorizations: SLA timers, expiries, units and appeals.")
    ap.add_argument("csv")
    ap.add_argument("--as-of", help="YYYY-MM-DD (default: today)")
    ap.add_argument("--out", help="directory for worklist.csv and payers.csv")
    ap.add_argument("--json")
    ap.add_argument("--html")
    ap.add_argument("--sla-standard", type=int, default=7, help="standard decision days (default 7)")
    ap.add_argument("--sla-expedited", type=int, default=3, help="expedited decision days (default 3)")
    ap.add_argument("--appeal-window", type=int, default=60)
    ap.add_argument("--expiring-days", type=int, default=30)
    ap.add_argument("--worklist-size", type=int, default=15)
    a = ap.parse_args(argv)
    try:
        as_of = parse_date(a.as_of) if a.as_of else date.today()
        cfg = Config(sla_standard_days=a.sla_standard, sla_expedited_days=a.sla_expedited,
                     appeal_window_days=a.appeal_window, expiring_days=a.expiring_days)
        data = analyze(load_requests(a.csv), as_of, cfg, a.worklist_size)
    except (DataError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    console(data)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        write_csv(os.path.join(a.out, "worklist.csv"),
                  sorted([w for w in data["items"] if w["priority"] >= 400], key=lambda i: -i["priority"]),
                  ["pa_id", "payer", "patient", "service", "cpt", "urgency", "status", "flag", "days_left", "priority", "action"])
        write_csv(os.path.join(a.out, "payers.csv"), data["payers"],
                  ["payer", "total", "open", "approved", "denied", "breached", "approval_rate", "avg_decision_days"])
        print(f"\nwrote {a.out}/worklist.csv, {a.out}/payers.csv")
    if a.json:
        os.makedirs(os.path.dirname(a.json) or ".", exist_ok=True)
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, default=str)
        print(f"wrote {a.json}")
    if a.html:
        from pa_dashboard import render
        os.makedirs(os.path.dirname(a.html) or ".", exist_ok=True)
        with open(a.html, "w", encoding="utf-8") as fh:
            fh.write(render(data))
        print(f"wrote {a.html}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
