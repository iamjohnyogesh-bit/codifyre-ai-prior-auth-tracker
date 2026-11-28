# Codifyre AI - Prior Auth Tracker

> Track prior authorizations with SLA timers, expiry and unit alerts, appeal deadlines and a prioritized action worklist. Zero dependencies.

**Codifyre AI** builds practical open-source tooling. Day 5 of the daily build series, after the [AR aging report](https://github.com/iamjohnyogesh-bit/codifyre-ai-ar-aging-report), [ERA 835 parser](https://github.com/iamjohnyogesh-bit/codifyre-ai-era-835-parser), [claim scrubber](https://github.com/iamjohnyogesh-bit/codifyre-ai-clean-claim-scrubber) and [denial analytics](https://github.com/iamjohnyogesh-bit/codifyre-ai-denial-management-analytics). Day 5 answers: which authorizations will bite us this week?

## What it does

`pa_cli.py` reads a CSV of prior auth requests and, as of a date you choose, flags:

| Stage | Flags |
|---|---|
| Open (submitted, pending_info) | `sla_breached`, `sla_due_soon`, `awaiting_info`, `on_track` |
| Approved | `expired` (units still unused), `expiring`, `units_exhausted`, `low_units`, `active`, `completed` |
| Denied | `appeal_closing`, `appeal_open`, `appeal_expired` |
| Appealed | `appealed` |

It also reports approval rate, average decision time, share of decisions made after the SLA, a per-payer table, and a ranked worklist with the next action for each item. Outputs: console report, `worklist.csv`, `payers.csv`, JSON, and an HTML dashboard (dark default, light toggle remembered per visitor).

Bad rows (invalid dates, unknown status or urgency, duplicate `pa_id`, decision before submission) raise one clear error listing every row number.

## Quickstart

```bash
python3 gen_sample_pa.py       # writes data/sample_pa.csv (80 rows, as-of 2026-11-27)
python3 pa_cli.py data/sample_pa.csv --as-of 2026-11-27 --out out --json out/pa.json --html out/dashboard.html
python3 -m unittest discover -s tests -v   # 23 tests
```

Run it on your own data with `python3 pa_cli.py my_prior_auths.csv` (as-of defaults to today).

## Input format

Required: `pa_id, patient, payer, service, cpt, urgency, submitted, status`.
Optional: `decision_date, auth_number, valid_from, valid_to, units_approved, units_used`.

- `urgency`: `standard` or `expedited`
- `status`: `submitted`, `pending_info`, `approved`, `denied`, `appealed`, `cancelled`
- dates: `YYYY-MM-DD` (or `MM/DD/YYYY`)

## SLA defaults (all configurable)

| Setting | Default | Flag |
|---|---|---|
| Standard decision time | 7 days | `--sla-standard` |
| Expedited decision time | 3 days (72 hours) | `--sla-expedited` |
| Appeal window after denial | 60 days | `--appeal-window` |
| "Expiring" window | 30 days | `--expiring-days` |

The decision-time defaults follow the CMS Interoperability and Prior Authorization final rule (CMS-0057-F) timeframes for impacted payers starting in 2026. Commercial contracts and state laws differ, so set the values that match your payers. Appeal windows also vary by plan type. This tool is a tracking aid, not legal or compliance advice.

## Sample output

```
Requests         : 80 (13 open)
SLA breached     : 3   due soon: 6
Expiring/expired : 18   unit alerts: 2   appeals closing: 2
Approval rate    : 83.3%   avg decision days: 6.7   decided late: 48.1%

  PA-26066  Aetna     sla_breached    Escalate to payer: 5 day(s) past SLA
  PA-26002  Cigna     sla_due_soon    Follow up with payer: SLA due 2026-11-28
  PA-26021  Cigna     appeal_closing  File appeal by 2026-12-10
```

A pre-rendered `dashboard-sample.html` is included.

## Layout

```
pa_tracker.py     loading, validation, SLA / expiry / unit / appeal logic, analysis
pa_cli.py         CLI, CSV/JSON exports
pa_dashboard.py   HTML dashboard with dark/light toggle
gen_sample_pa.py  deterministic synthetic data generator (no real patients)
tests/            23 unit tests
data/sample_pa.csv
```

## Data and privacy

Everything runs locally. The sample data is synthetic. If you use real data, it contains PHI: keep it out of version control (`out/` is git-ignored).

## License

MIT. Copyright (c) 2026 Yogesh Ramasubbu.

Built by Codifyre AI.
