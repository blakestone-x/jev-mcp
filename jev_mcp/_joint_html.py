"""Offline, aggregate-only view of a matched joint Choice replay."""

from typing import cast

_STYLE = """
*{box-sizing:border-box}
:root{color-scheme:light;--ink:#132f42;--green:#075f54;--red:#9e351f;--edge:#b6c4c4}
body{margin:0;background:#f8f5ec;color:var(--ink);font:1rem/1.46 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:60rem;margin:auto;padding:clamp(1rem,4vw,2.6rem)}
header,small{font-size:.8rem;font-weight:750;color:var(--green);text-transform:uppercase;letter-spacing:.08em}
header{border-top:4px solid;padding-top:.9rem;display:flex;justify-content:space-between;flex-wrap:wrap;gap:.4rem}
h1{font:normal clamp(2.25rem,6vw,4.2rem)/1.04 Georgia,serif;letter-spacing:-.045em;margin:.35em 0 .25em}
h2{font-size:1.27rem;letter-spacing:-.025em;margin:.25rem 0 .7rem}
p,footer{color:#395365;margin:.65rem 0;font-size:.96rem}
strong{color:var(--ink)}
.exact,.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}
.exact{margin:1.25rem 0 .65rem}
.exact div{padding:clamp(.7rem,2vw,1.2rem);border-radius:.6rem;border-top:4px solid;font-weight:740}
.loss{background:#f9e5dc;color:var(--red)}.gain{background:#dcefe6;color:var(--green)}
b{display:block;font-size:clamp(2.35rem,6vw,3.75rem);line-height:1.12;letter-spacing:-.05em}
.exact span{display:block;font-size:.9rem;font-weight:500;margin-top:.3rem}
.grid{gap:2rem}
section{margin-top:1rem;border-top:2px solid var(--ink);padding-top:.8rem;break-inside:avoid}
table{border-collapse:collapse;width:100%}
th,td{border-bottom:1px solid var(--edge);text-align:right;padding:.45rem 0}
th:first-child{text-align:left}
thead th{font-size:.9rem}
tbody th{font-weight:500}
td{font-weight:750;font-size:1.15rem}
.strip{display:flex;gap:3px;height:.9rem;margin:1.05rem 0 .45rem}
.strip i{background:currentColor}
.fewer{color:var(--green)}.equal{color:#4c6476}.more{color:var(--red)}
.counts{display:grid;grid-template-columns:repeat(3,1fr);gap:.3rem;font-weight:680}
.counts b{font-size:1.95rem}
footer{border-top:1px solid var(--edge);margin-top:1rem;padding-top:.9rem}
@media(max-width:46rem){.grid{display:block}.exact{gap:.6rem}}
@media print{
body{background:white;font-size:10pt}main{padding:0}h1{font-size:30pt}
.grid{display:grid;gap:1.3rem}p,footer,thead th{font-size:10pt}
.exact{margin:.6rem 0}.exact div{padding:.5rem}b{font-size:26pt}
section{margin-top:.5rem}.strip{print-color-adjust:exact}
}
"""


def _count(row: dict[str, object], key: str) -> int:
    n = row.get(key)
    if type(n) is not int or n < 0:
        raise ValueError("invalid joint count")
    return n


def render(report: dict[str, object]) -> str:
    """Only interpolate checked counts and fixed labels, never supplied text."""
    if report.get("schema") != "jev-joint-matched/v1" or not isinstance(report.get("matched"), dict):
        raise ValueError("expected a matched joint report")
    matched = cast(dict[str, object], report["matched"])
    always = _count(report, "always_edits")
    gated = _count(report, "gated_edits")
    headline = "Fewer edits with the gate." if gated < always else "More edits with the gate."
    if gated == always:
        headline = "Same total, different mistakes." if _count(matched, "more") else "Equal edits on every clip."
    groups = [(key, _count(matched, key)) for key in ("fewer", "equal", "more")]
    strip = "".join(f'<i class="{key}" style="flex:{n}"></i>' for key, n in groups if n)
    counts = "".join(f'<div class="{key}"><b>{n}</b>{key.title()}</div>' for key, n in groups)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jev joint Choice · Gated vs Always</title><style>{_STYLE}</style></head>
<body><main>
<header><span>Jev / Joint Choice</span>
<span>{_count(report, "clips")} clips · {_count(report, "reference_words")} reference words</span></header>
<h1>{headline}</h1>
<p><strong>Always</strong> uses a saved Choice reply for each clip. <strong>Gated</strong> skips that reply when
Moonshine and NeMo share exactly one candidate text and uses that text instead.</p>
<div class="exact">
<div class="loss">Lost exact<b>{_count(matched, "lost_exact")}</b><span>Clips exact with Always only</span></div>
<div class="gain">Gained exact<b>{_count(matched, "gained_exact")}</b><span>Clips exact with Gated only</span></div>
</div>
<p>Exact means zero scored word edits against the reference.
The two counts track different clips; a gain does not undo a loss.</p>
<div class="grid">
<section><small>01 / Same clips</small><h2 id="totals">Policy totals</h2>
<table aria-labelledby="totals"><thead>
<tr><th scope="col">Policy</th><th scope="col">Requests</th><th scope="col">Word edits</th></tr></thead><tbody>
<tr><th scope="row">Always</th><td>{_count(report, "always_requests")}</td><td>{always}</td></tr>
<tr><th scope="row">Gated</th><td>{_count(report, "gated_requests")}</td><td>{gated}</td></tr>
</tbody></table>
<p>Requests are hypothetical, not actual calls or money saved. Both policies fall back to Moonshine’s first
candidate when a reply is used but makes no pick.</p></section>
<section><small>02 / Gated vs Always</small><h2>Word edits by clip</h2>
<div class="strip" aria-hidden="true">{strip}</div><div class="counts">{counts}</div>
<p>Each clip counts once. Equal edit counts can still mean different words.</p>
<p><strong>Edits removed: {_count(matched, "edits_removed")}</strong> ·
<strong>Edits added: {_count(matched, "edits_added")}</strong></p></section>
</div>
<footer><strong>Clips with one shared candidate: {_count(report, "unique_shared")}.</strong>
Among them, clips with errors in the shared text: <strong>{_count(report, "shared_wrong")}</strong>.
Clips with the same edit count as Always: <strong>{_count(matched, "shared_equal")}</strong>.
These counts can overlap. This offline replay describes only the supplied clips.</footer>
</main></body></html>
"""
