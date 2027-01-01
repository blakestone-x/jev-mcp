"""Offline view of saved candidate depth. Only counts enter the page."""

from collections.abc import Mapping
from typing import cast

_Row = Mapping[str, object]
_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#faf8f1;color:#142d39;font:1rem/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:56rem;margin:auto;padding:clamp(1rem,5vw,3rem)}
header{border-top:4px solid;padding-top:1rem;text-transform:uppercase;letter-spacing:.1em;font-size:.8rem;
font-weight:750;color:#085e59}
h1{font:normal clamp(2rem,5vw,3.6rem)/1.08 Georgia,serif;letter-spacing:-.035em;margin:.35em 0}
p,footer{color:#415764;margin:.6rem 0;font-size:.95rem}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:2rem}
table{width:100%;border-collapse:collapse;margin:1.4rem 0 .6rem;break-inside:avoid}
caption{text-align:left;font-size:1.2rem;font-weight:700}
th,td{text-align:right;padding:.5rem 0;border-bottom:1px solid #c5cecb}
th:first-child{text-align:left}
thead th{font-size:.9rem;border-color:#415764}
tbody th{font-weight:500}
.gain{color:#006860;font-weight:750}
footer{margin-top:1.5rem;border-top:1px solid;padding-top:1rem}
@media(max-width:44rem){.grid{display:block}}
@media print{
body{background:white}main{padding:0}h1{font-size:25pt}
.grid{display:grid}table,p,footer,thead th{font-size:10pt}
th,td{padding:.22rem 0}table,footer{margin-top:.7rem}
}
"""


def _count(row: _Row, key: str) -> int:
    n = row[key]
    if type(n) is not int or n < 0:
        raise ValueError("invalid depth count")
    return n


def _table(rows: list[_Row], metric: str, title: str) -> str:
    availability = metric == "at_k"
    columns = ("k", "NeMo", "Moonshine") + (("Both",) if availability else ())
    headers = "".join(f'<th scope="col">{name}</th>' for name in columns)
    body: list[str] = []
    for row in rows:
        cells = f'<th scope="row">{_count(row, "k")}</th>'
        for arm in ("nemo", "moonshine"):
            value = _count(cast(_Row, row[arm]), metric)
            style = ' class="gain"' if metric == "gained_edits" and value else ""
            cells += f"<td{style}>{value}</td>"
        if availability:
            cells += f'<td>{_count(row, "both_at_k")}</td>'
        body.append(f"<tr>{cells}</tr>")
    return (f"<table><caption>{title}</caption><thead><tr>{headers}</tr></thead>"
            f"<tbody>{''.join(body)}</tbody></table>")


def render(report: _Row) -> str:
    """Show the scored prefixes without embedding any export metadata."""
    if report["schema"] != "jev-decoder-depth/v1":
        raise ValueError("invalid depth report")
    rows = cast(list[_Row], report["rows"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jev decoder depth — NeMo vs Moonshine</title><style>{_STYLE}</style></head>
<body><main>
<header>Jev / Decoder depth</header>
<h1>What does each extra rank recover?</h1>
<strong>Same set · {_count(report, "utterances")} clips · {_count(report, "reference_words")} reference words</strong>
<p>For each clip, the oracle picks the best match to the reference (fewest word edits) from the first k candidates.
Shorter lists keep all available candidates. No padding, no clips dropped.</p>
<div class="grid">
{_table(rows, "gained_edits", "Edits recovered at rank k")}
{_table(rows, "oracle_edits", "Oracle edits remaining")}
</div>
<p>Rank 1 is the baseline. Recovered edits are the drop from the preceding row, not a cumulative total.</p>
{_table(rows, "at_k", "Clips with a candidate at rank k")}
<p><strong>Both</strong> counts clips where each list reaches k. Zero gain can mean there were no new candidates.</p>
<footer>This is an oracle comparison, not measured decoder accuracy. It uses saved lists only;
neither decoder was rerun at a different beam width.</footer>
</main></body></html>
"""
