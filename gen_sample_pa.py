#!/usr/bin/env python3
"""Deterministic synthetic prior-auth data (no real patients). As-of 2026-11-27."""

import csv
import os
import random
from datetime import date, timedelta

AS_OF = date(2026, 11, 27)
PAYERS = ["Aetna", "Blue Cross", "Cigna", "UnitedHealthcare", "Humana", "Medicare Advantage"]
SERVICES = [("MRI lumbar spine", "72148", 1), ("MRI brain", "70551", 1), ("CT abdomen/pelvis", "74177", 1),
            ("Physical therapy", "97110", 24), ("Knee arthroplasty", "27447", 1), ("Sleep study", "95810", 1),
            ("Infusion therapy", "96413", 12), ("Echocardiogram", "93306", 1), ("Chiropractic", "98941", 18),
            ("Home health visits", "G0299", 30)]
FIRST = ["Alex", "Sam", "Jordan", "Taylor", "Casey", "Riley", "Morgan", "Jamie", "Drew", "Avery"]
LAST = ["Rivera", "Chen", "Patel", "Nguyen", "Brooks", "Hayes", "Singh", "Ortiz", "Reed", "Khan"]


def build(n=80, seed=2711):
    rnd = random.Random(seed)
    rows = []
    for k in range(1, n + 1):
        svc, cpt, units = rnd.choice(SERVICES)
        urgency = "expedited" if rnd.random() < 0.15 else "standard"
        age = rnd.randint(0, 120)
        sub = AS_OF - timedelta(days=age)
        sla = 3 if urgency == "expedited" else 7
        r = {"pa_id": f"PA-{26000 + k}", "patient": f"{rnd.choice(FIRST)} {rnd.choice(LAST)}",
             "payer": rnd.choice(PAYERS), "service": svc, "cpt": cpt, "urgency": urgency,
             "submitted": sub.isoformat(), "status": "", "decision_date": "", "auth_number": "",
             "valid_from": "", "valid_to": "", "units_approved": "", "units_used": ""}
        roll = rnd.random()
        if age <= 12 and roll < 0.55:
            r["status"] = rnd.choice(["submitted", "submitted", "pending_info"])
        else:
            dd = sub + timedelta(days=max(1, int(rnd.gauss(sla + 1, 3))))
            if dd > AS_OF:
                dd = AS_OF
            r["decision_date"] = dd.isoformat()
            if roll < 0.72:
                r["status"] = "approved"
                r["auth_number"] = f"AUTH{rnd.randint(100000, 999999)}"
                r["valid_from"] = dd.isoformat()
                r["valid_to"] = (dd + timedelta(days=rnd.choice([60, 90, 120, 180]))).isoformat()
                r["units_approved"] = units
                r["units_used"] = rnd.randint(0, units) if rnd.random() < 0.8 else units
            elif roll < 0.90:
                r["status"] = "denied"
            else:
                r["status"] = "appealed"
        rows.append(r)
    # fixed scenarios so every flag appears in the sample
    blank = dict(decision_date="", auth_number="", valid_from="", valid_to="", units_approved="", units_used="")
    rows[0].update(blank, status="submitted", urgency="standard", submitted=(AS_OF - timedelta(days=11)).isoformat())
    rows[1].update(blank, status="submitted", urgency="expedited", submitted=(AS_OF - timedelta(days=2)).isoformat())
    rows[2].update(blank, status="pending_info", urgency="standard", submitted=(AS_OF - timedelta(days=3)).isoformat())
    return rows


def main():
    rows = build()
    os.makedirs("data", exist_ok=True)
    with open("data/sample_pa.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote data/sample_pa.csv ({len(rows)} rows, as-of {AS_OF})")


if __name__ == "__main__":
    main()
