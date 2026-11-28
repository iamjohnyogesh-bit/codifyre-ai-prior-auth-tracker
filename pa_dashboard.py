"""Self-contained HTML dashboard (dark default, light toggle) for the PA tracker."""

import html


def esc(s):
    return html.escape("" if s is None else str(s))


CSS = """
:root{--bg:#0d1117;--card:#161b22;--fg:#e6edf3;--mut:#8b949e;--acc:#58a6ff;--bad:#f85149;--warn:#d29922;--ok:#3fb950;--bd:#30363d}
body.light{--bg:#f6f8fa;--card:#fff;--fg:#1f2328;--mut:#59636e;--acc:#0969da;--bad:#cf222e;--warn:#9a6700;--ok:#1a7f37;--bd:#d0d7de}
*{box-sizing:border-box}body{margin:0;font:14px system-ui,sans-serif;background:var(--bg);color:var(--fg)}
header{display:flex;justify-content:space-between;align-items:center;padding:18px 28px;border-bottom:1px solid var(--bd)}
h1{font-size:18px;margin:0}h2{font-size:13px;margin:0 0 12px;color:var(--mut);text-transform:uppercase;letter-spacing:.05em}
button{background:var(--card);color:var(--fg);border:1px solid var(--bd);border-radius:6px;padding:6px 12px;cursor:pointer}
main{padding:24px 28px;display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(380px,1fr))}
.card{background:var(--card);border:1px solid var(--bd);border-radius:10px;padding:18px}.wide{grid-column:1/-1}
.kpis{grid-column:1/-1;display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}
.kpi b{display:block;font-size:24px;margin-top:4px}.muted{color:var(--mut)}
.bar{display:flex;align-items:center;gap:10px;margin:6px 0}.bar span{width:150px;color:var(--mut)}
.bar div{flex:1;background:var(--bd);border-radius:4px;height:14px;overflow:hidden}.bar i{display:block;height:100%;background:var(--acc)}
.bar b{width:34px;text-align:right}
table{width:100%;border-collapse:collapse}td,th{padding:6px 6px;border-bottom:1px solid var(--bd);text-align:left;white-space:nowrap}
td.n,th.n{text-align:right}.bad{color:var(--bad)}.warn{color:var(--warn)}.ok{color:var(--ok)}
.pill{padding:2px 8px;border-radius:10px;font-size:12px;border:1px solid var(--bd)}
.scroll{overflow-x:auto}footer{padding:18px 28px;color:var(--mut)}
"""

JS = """
const b=document.body,t=document.getElementById('theme-toggle');
function get(){try{return localStorage.getItem('codifyre-theme')}catch(e){return null}}
function put(v){try{localStorage.setItem('codifyre-theme',v)}catch(e){}}
function lbl(){t.textContent=b.classList.contains('light')?'\\u263E Dark':'\\u2600 Light'}
if(get()==='light')b.classList.add('light');
lbl();
t.addEventListener('click',function(){b.classList.toggle('light');put(b.classList.contains('light')?'light':'dark');lbl()});
"""

FLAG_CLASS = {"sla_breached": "bad", "expired": "bad", "units_exhausted": "bad", "appeal_closing": "bad",
              "sla_due_soon": "warn", "expiring": "warn", "low_units": "warn", "awaiting_info": "warn"}


def _pct(v):
    return "n/a" if v is None else f"{v}%"


def render(data):
    s = data["summary"]
    kpis = [("Total requests", s["total"]), ("Open", s["open"]), ("SLA breached", s["sla_breached"]),
            ("Due soon", s["sla_due_soon"]), ("Expiring / expired", s["expiring_or_expired"]),
            ("Approval rate", _pct(s["approval_rate"])), ("Avg decision days", s["avg_decision_days"] if s["avg_decision_days"] is not None else "n/a")]
    kpi_html = "".join(f"<div class='card kpi'><span class='muted'>{esc(k)}</span><b>{esc(v)}</b></div>" for k, v in kpis)
    fc = data["flag_counts"]
    top = max(fc.values(), default=1) or 1
    bars = "".join(
        f"<div class='bar'><span>{esc(k.replace('_', ' '))}</span><div><i style='width:{100 * v // top}%'></i></div><b>{v}</b></div>"
        for k, v in sorted(fc.items(), key=lambda kv: -kv[1]))
    prow = "".join(
        f"<tr><td>{esc(p['payer'])}</td><td class='n'>{p['total']}</td><td class='n'>{p['open']}</td>"
        f"<td class='n {'bad' if p['breached'] else ''}'>{p['breached']}</td><td class='n'>{_pct(p['approval_rate'])}</td>"
        f"<td class='n'>{p['avg_decision_days'] if p['avg_decision_days'] is not None else 'n/a'}</td></tr>"
        for p in data["payers"])
    wrow = "".join(
        f"<tr><td>{esc(w['pa_id'])}</td><td>{esc(w['payer'])}</td><td>{esc(w['patient'])}</td><td>{esc(w['service'])}</td>"
        f"<td><span class='pill {FLAG_CLASS.get(w['flag'], '')}'>{esc(w['flag'].replace('_', ' '))}</span></td>"
        f"<td>{esc(w['action'])}</td></tr>" for w in data["worklist"])
    c = data["config"]
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>Codifyre AI - Prior Auth Tracker</title><meta name="viewport" content="width=device-width,initial-scale=1">
<style>{CSS}</style></head><body>
<header><h1>Codifyre AI &middot; Prior Auth Tracker <span class="muted">as of {esc(data['as_of'])}</span></h1><button id="theme-toggle" type="button">Light</button></header>
<main><section class="kpis">{kpi_html}</section>
<section class="card"><h2>Requests by flag</h2>{bars}</section>
<section class="card"><h2>SLA settings</h2><p class="muted">Standard: {c['sla_standard_days']} days. Expedited: {c['sla_expedited_days']} days. Appeal window: {c['appeal_window_days']} days. Expiring within {c['expiring_days']} days. Low units at {c['low_units_pct']}% or less.</p></section>
<section class="card wide"><h2>By payer</h2><div class="scroll"><table><tr><th>Payer</th><th class="n">Total</th><th class="n">Open</th><th class="n">Breached</th><th class="n">Approval rate</th><th class="n">Avg decision days</th></tr>{prow}</table></div></section>
<section class="card wide"><h2>Action worklist ({len(data['worklist'])} of {data['action_total']}, highest priority first)</h2><div class="scroll"><table><tr><th>PA</th><th>Payer</th><th>Patient</th><th>Service</th><th>Flag</th><th>Next action</th></tr>{wrow}</table></div></section>
</main><footer>Generated by Codifyre AI Prior Auth Tracker. Synthetic sample data.</footer>
<script>{JS}</script></body></html>"""
