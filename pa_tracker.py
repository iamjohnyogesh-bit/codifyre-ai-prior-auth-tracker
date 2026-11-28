"""Codifyre AI - Prior Auth Tracker core logic.

Loads prior authorization (PA) requests and computes, as of a given date:

* decision SLA state for open requests (on track, due soon, breached)
* validity / unit state for approved authorizations (expiring, expired, low units)
* appeal-deadline state for denied requests
* a prioritized action worklist

All SLA windows are parameters (see ``Config``). Defaults follow the CMS
Interoperability and Prior Authorization final rule (CMS-0057-F) decision
timeframes for impacted payers from 2026: 7 calendar days for standard requests
and 72 hours (3 days) for expedited ones. Commercial and state rules differ, so
change them to match your contracts.
"""

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

REQUIRED = ["pa_id", "patient", "payer", "service", "cpt", "urgency", "submitted", "status"]
OPEN_STATUSES = {"submitted", "pending_info"}
STATUSES = OPEN_STATUSES | {"approved", "denied", "appealed", "cancelled"}
URGENCIES = {"standard", "expedited"}


class DataError(ValueError):
    """Raised with a readable list of row problems."""


@dataclass
class Config:
    sla_standard_days: int = 7
    sla_expedited_days: int = 3
    due_soon_days: int = 2          # open request is "due soon" when this close to its SLA date
    expiring_days: int = 30         # approved auth is "expiring" within this many days
    low_units_pct: float = 20.0     # approved auth is "low units" at or under this % remaining
    appeal_window_days: int = 60    # days after a denial in which an appeal can be filed
    appeal_soon_days: int = 14      # appeal deadline "closing" within this many days


def parse_date(value, field="date"):
    value = (value or "").strip()
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"invalid {field} '{value}' (use YYYY-MM-DD)")


def _int(value, field):
    value = (value or "").strip()
    if value == "":
        return None
    try:
        n = int(float(value))
    except ValueError:
        raise ValueError(f"invalid {field} '{value}'")
    if n < 0:
        raise ValueError(f"negative {field} '{value}'")
    return n


def load_requests(path):
    """Read a PA CSV into a list of dicts with parsed dates. Collects all row errors."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        headers = [h.strip() for h in (reader.fieldnames or [])]
        missing = [c for c in REQUIRED if c not in headers]
        if missing:
            raise DataError("missing required column(s): " + ", ".join(missing))
        rows, errors, seen = [], [], set()
        for n, raw in enumerate(reader, start=2):
            r = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
            try:
                r["submitted"] = parse_date(r["submitted"], "submitted")
                if r["submitted"] is None:
                    raise ValueError("submitted date is required")
                r["decision_date"] = parse_date(r.get("decision_date"), "decision_date")
                r["valid_from"] = parse_date(r.get("valid_from"), "valid_from")
                r["valid_to"] = parse_date(r.get("valid_to"), "valid_to")
                r["status"] = r["status"].lower()
                r["urgency"] = r["urgency"].lower()
                if r["status"] not in STATUSES:
                    raise ValueError(f"unknown status '{r['status']}'")
                if r["urgency"] not in URGENCIES:
                    raise ValueError(f"unknown urgency '{r['urgency']}'")
                r["units_approved"] = _int(r.get("units_approved"), "units_approved")
                r["units_used"] = _int(r.get("units_used"), "units_used") or 0
                if not r["pa_id"]:
                    raise ValueError("pa_id is required")
                if r["pa_id"] in seen:
                    raise ValueError(f"duplicate pa_id '{r['pa_id']}'")
                seen.add(r["pa_id"])
                if r["valid_from"] and r["valid_to"] and r["valid_to"] < r["valid_from"]:
                    raise ValueError("valid_to is before valid_from")
                if r["decision_date"] and r["decision_date"] < r["submitted"]:
                    raise ValueError("decision_date is before submitted")
            except ValueError as exc:
                errors.append(f"row {n}: {exc}")
                continue
            rows.append(r)
        if errors:
            raise DataError("; ".join(errors))
    return rows


def sla_days(req, cfg):
    return cfg.sla_expedited_days if req["urgency"] == "expedited" else cfg.sla_standard_days


def evaluate(req, as_of, cfg=None):
    """Return a copy of ``req`` with computed fields and a ``flag`` / ``priority``.

    flag is one of: sla_breached, sla_due_soon, awaiting_info, on_track (open);
    expired (units left), expiring, units_exhausted, low_units, active, completed (approved);
    appeal_expired, appeal_closing, appeal_open (denied); decided_late (any decided
    request that took longer than its SLA); closed.
    """
    cfg = cfg or Config()
    out = dict(req)
    due = req["submitted"] + timedelta(days=sla_days(req, cfg))
    out["sla_due"] = due
    out["age_days"] = (as_of - req["submitted"]).days
    out["flag"] = "closed"
    out["days_left"] = None
    out["action"] = ""
    out["priority"] = 0
    st = req["status"]

    if st in OPEN_STATUSES:
        left = (due - as_of).days
        out["days_left"] = left
        if left < 0:
            out["flag"], out["priority"] = "sla_breached", 1000 + (-left) * 10
            out["action"] = f"Escalate to payer: {-left} day(s) past SLA"
        elif left <= cfg.due_soon_days:
            out["flag"], out["priority"] = "sla_due_soon", 700 - left * 10
            out["action"] = f"Follow up with payer: SLA due {due.isoformat()}"
        elif st == "pending_info":
            out["flag"], out["priority"] = "awaiting_info", 600 - left
            out["action"] = "Payer needs more information: send clinicals"
        else:
            out["flag"], out["priority"] = "on_track", max(0, 100 - left)
            out["action"] = "Monitor"
        if req["urgency"] == "expedited" and out["flag"] != "on_track":
            out["priority"] += 200
    elif st == "approved":
        ua, used = req["units_approved"], req["units_used"]
        out["units_left"] = None if ua is None else max(0, ua - used)
        out["pct_units_left"] = None if not ua else round(100.0 * (ua - used) / ua, 1)
        vt = req["valid_to"]
        out["days_left"] = None if vt is None else (vt - as_of).days
        fully_used = ua is not None and used >= ua
        if fully_used and (ua == 1 or (vt is not None and vt < as_of)):
            out["flag"], out["action"] = "completed", "Service fully used: nothing to do"
        elif vt is not None and vt < as_of:
            out["flag"], out["priority"] = "expired", 800
            out["action"] = f"Authorization expired {vt.isoformat()}: request renewal before next visit"
        elif fully_used:
            out["flag"], out["priority"] = "units_exhausted", 750
            out["action"] = "All approved units used: request additional units"
        elif vt is not None and (vt - as_of).days <= cfg.expiring_days:
            out["flag"], out["priority"] = "expiring", 500 - (vt - as_of).days
            out["action"] = f"Expires {vt.isoformat()}: start renewal"
        elif out["pct_units_left"] is not None and out["pct_units_left"] <= cfg.low_units_pct:
            out["flag"], out["priority"] = "low_units", 400 + int(cfg.low_units_pct - out["pct_units_left"])
            out["action"] = f"{out['units_left']} unit(s) left: request more"
        else:
            out["flag"], out["action"] = "active", "No action"
    elif st == "denied":
        base = req["decision_date"] or req["submitted"]
        deadline = base + timedelta(days=cfg.appeal_window_days)
        out["appeal_deadline"] = deadline
        left = (deadline - as_of).days
        out["days_left"] = left
        if left < 0:
            out["flag"], out["priority"] = "appeal_expired", 50
            out["action"] = "Appeal window closed"
        elif left <= cfg.appeal_soon_days:
            out["flag"], out["priority"] = "appeal_closing", 900 - left
            out["action"] = f"File appeal by {deadline.isoformat()}"
        else:
            out["flag"], out["priority"] = "appeal_open", 300 - left
            out["action"] = f"Review denial, appeal by {deadline.isoformat()}"
    elif st == "appealed":
        out["flag"], out["priority"], out["action"] = "appealed", 200, "Awaiting appeal decision"

    if req["decision_date"] and st in {"approved", "denied"}:
        took = (req["decision_date"] - req["submitted"]).days
        out["decision_days"] = took
        out["decided_late"] = took > sla_days(req, cfg)
    else:
        out["decision_days"] = None
        out["decided_late"] = False
    return out


def analyze(requests, as_of, cfg=None, worklist_size=15):
    cfg = cfg or Config()
    items = [evaluate(r, as_of, cfg) for r in requests]
    flags = Counter(i["flag"] for i in items)
    status = Counter(i["status"] for i in items)
    decided = [i for i in items if i["decision_days"] is not None]
    decided_n = len(decided)
    approved_n = sum(1 for i in decided if i["status"] == "approved")
    late_n = sum(1 for i in decided if i["decided_late"])
    open_items = [i for i in items if i["status"] in OPEN_STATUSES]

    payers = defaultdict(lambda: Counter())
    turn = defaultdict(list)
    for i in items:
        p = payers[i["payer"]]
        p["total"] += 1
        p[i["status"]] += 1
        if i["flag"] == "sla_breached":
            p["breached"] += 1
        if i["decision_days"] is not None:
            turn[i["payer"]].append(i["decision_days"])
            p["decided"] += 1
            if i["status"] == "approved":
                p["approved_decided"] += 1
    payer_rows = []
    for name, p in payers.items():
        t = turn.get(name, [])
        payer_rows.append({
            "payer": name, "total": p["total"], "open": p["submitted"] + p["pending_info"],
            "approved": p["approved"], "denied": p["denied"], "breached": p["breached"],
            "approval_rate": round(100.0 * p["approved_decided"] / p["decided"], 1) if p["decided"] else None,
            "avg_decision_days": round(sum(t) / len(t), 1) if t else None,
        })
    payer_rows.sort(key=lambda r: (-r["breached"], -r["open"], r["payer"]))

    action = [i for i in items if i["priority"] >= 400]
    action.sort(key=lambda i: (-i["priority"], i["pa_id"]))
    summary = {
        "total": len(items),
        "open": len(open_items),
        "sla_breached": flags["sla_breached"],
        "sla_due_soon": flags["sla_due_soon"],
        "expiring_or_expired": flags["expiring"] + flags["expired"],
        "units_alerts": flags["low_units"] + flags["units_exhausted"],
        "appeals_closing": flags["appeal_closing"],
        "approval_rate": round(100.0 * approved_n / decided_n, 1) if decided_n else None,
        "avg_decision_days": round(sum(i["decision_days"] for i in decided) / decided_n, 1) if decided_n else None,
        "decided_late_pct": round(100.0 * late_n / decided_n, 1) if decided_n else None,
    }
    return {
        "as_of": as_of.isoformat(),
        "config": cfg.__dict__.copy(),
        "summary": summary,
        "status_counts": dict(status),
        "flag_counts": dict(flags),
        "payers": payer_rows,
        "worklist": action[:worklist_size],
        "action_total": len(action),
        "items": items,
    }
