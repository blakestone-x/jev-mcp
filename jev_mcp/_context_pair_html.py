"""Self-contained comparison of two scored trials. Only counts reach the page."""

from typing import cast

_Row = dict[str, object]
_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f7f5ed;color:#142d39;font:1rem/1.45 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:56rem;margin:auto;padding:clamp(1rem,5vw,3rem)}
header{border-top:4px solid;padding-top:1rem;display:flex;justify-content:space-between;flex-wrap:wrap;gap:.5rem}
header,small{font-size:.8rem;font-weight:750;letter-spacing:.08em;text-transform:uppercase;color:#085e59}
h1{font:normal clamp(2.25rem,6vw,4.25rem)/1.05 Georgia,serif;letter-spacing:-.04em;margin:.3em 0}
h2{margin:.25rem 0 .6rem;font-size:1.3rem;letter-spacing:-.025em}
p,footer{color:#415764;font-size:.95rem;margin:.65rem 0}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:2rem}
section{margin:1.5rem 0 0;break-inside:avoid;border-top:2px solid #085e59;padding-top:.8rem}
table{width:100%;border-collapse:collapse}
th,td{text-align:right;padding:.45rem 0;border-bottom:1px solid #bdc9c7}
thead th{font-size:.88rem;border-color:#415764}
th:first-child{text-align:left}
tbody th{font-weight:500}
td{font-size:1.35rem;font-weight:700}
.warning{color:#942d18;border-left:4px solid;padding-left:.65rem;font-weight:700}
.coverage td{font-size:1.05rem}
footer{border-top:1px solid;margin-top:1rem;padding-top:.75rem}
@media(max-width:46rem){.grid{display:block}}
@media print{
body{background:white;font-size:10pt}main{padding:0}h1{font-size:25pt}
section,footer{margin-top:.6rem;padding-top:.35rem}th,td{padding:.15rem 0}
p,h2{margin:.25rem 0}h2{font-size:13pt}.coverage td{font-size:11pt}
.grid{display:grid;gap:1.4rem}table,p,footer,thead th{font-size:10pt}td{font-size:14pt}
}
"""


_MATCHED_STYLE = """
table[aria-labelledby="effects"] thead tr+tr th{text-align:right}
@media print{
body{line-height:1.25}
header{padding-top:.4rem}
section,footer{margin-top:.45rem;padding-top:.3rem}
th,td{padding:.1rem 0}
td{font-size:12pt}
}
"""


_GROUP_STYLE = """
.sensitivity article{background:#fffdf8;border:1px solid #b6c5c2;border-radius:.6rem;padding:.85rem}
.sensitivity h3{margin:0;font-size:1.05rem}
.sensitivity strong{display:block;color:#085e59;margin:.25rem 0}
.sensitivity .lost{color:#942d18}
.sensitivity dl{display:flex;flex-wrap:wrap;gap:.5rem 1rem;margin:.5rem 0}
.sensitivity dt{font-size:.88rem;color:#415764}
.sensitivity dd{font-size:1.25rem;font-weight:700;margin:0}
.sensitivity td{font-size:1rem;text-align:center}
.sensitivity th{text-align:center}
@media(max-width:46rem){.sensitivity article+article{margin-top:.65rem}}
@media print{
.sensitivity article{padding:.35rem .55rem}
.sensitivity dl,.sensitivity strong{margin:.1rem 0}
.sensitivity dt,.sensitivity dd,.sensitivity td,.sensitivity h3{font-size:10pt}
.sensitivity article+article{margin-top:0}
}
"""


def _count(value: object, *keys: str) -> int:
    for key in keys:
        value = cast(_Row, value)[key]
    if type(value) is not int or value < 0:
        raise ValueError("invalid paired trial count")
    return value


def _group_effect(data: object) -> str:
    def delta(n: int) -> str:
        return f"+{n}" if n > 0 else str(n)

    def card(name: str, label: str) -> str:
        arm = cast(_Row, data)[name]

        def signed(key: str) -> int:
            value = cast(_Row, arm)[key]
            if type(value) is not int:
                raise ValueError("invalid group effect")
            return value

        full = signed("edits_saved")
        low, high = signed("min_remaining"), signed("max_remaining")
        verdict = "No overall advantage for prior context."
        if full > 0:
            verdict = "The advantage survives every omission."
            if low <= 0:
                verdict = "The advantage disappears in at least one omission."
        style = ' class="lost"' if full > 0 and low <= 0 else ""
        cells = "".join(f"<td>{_count(arm, key)}</td>" for key in ("better", "same", "worse"))
        return f"""<article><h3>{label}</h3><strong{style}>{verdict}</strong>
<dl><div><dt>All groups</dt><dd>{delta(full)}</dd></div>
<div><dt>Range after omission</dt><dd>{delta(low)} to {delta(high)}</dd></div></dl>
<table aria-label="{label} omission counts, prior vs neutral">
<thead><tr><th scope="col">Better</th><th scope="col">Same</th><th scope="col">Worse</th></tr></thead>
<tbody><tr>{cells}</tr></tbody></table></article>"""

    return f"""<section class="sensitivity" aria-labelledby="sensitivity">
<small>Group sensitivity · {_count(data, "groups")} declared groups</small>
<h2 id="sensitivity">Does the advantage survive leaving one group out?</h2>
<p>Edits saved = neutral minus prior after fallback. Positive means fewer edits with prior context.
Better, same and worse count omissions, comparing prior with neutral across all remaining clips combined.</p>
<div class="grid">{card("nemo", "NeMo")}{card("moonshine", "Moonshine")}</div>
<p>This checks sensitivity to the declared groups, not statistical confidence. No retraining.</p></section>"""


def _matched(data: object) -> str:
    effects = ("better", "same", "worse")
    headers = "".join(f'<th scope="col">{key.title()}</th>' for key in effects)
    rows: list[str] = []
    for nemo in effects:
        cells = "".join(f'<td>{_count(data, "effects", nemo, moon)}</td>' for moon in effects)
        rows.append(f'<tr><th scope="row">{nemo.title()}</th>{cells}</tr>')
    return f"""<div class="grid">
<section><small>03 / Matched clips</small><h2 id="effects">Did the same clips improve?</h2>
<table aria-labelledby="effects" aria-describedby="axes">
<thead><tr><th rowspan="2" scope="col">NeMo</th><th colspan="3" scope="colgroup">Moonshine</th></tr>
<tr>{headers}</tr></thead><tbody>{''.join(rows)}</tbody></table>
<p id="axes">NeMo rows, Moonshine columns. Each clip counts once. Better means fewer edits with prior context
than with that decoder’s own neutral input. Same means equal edits; worse means more.</p></section>
<section><small>04 / Prior vs prior</small><h2 id="head-to-head">Who had fewer edits?</h2>
<table aria-labelledby="head-to-head"><thead><tr><th scope="col">Result</th><th scope="col">Clips</th></tr></thead>
<tbody>
<tr><th scope="row">NeMo better</th><td>{_count(data, "prior", "nemo_better")}</td></tr>
<tr><th scope="row">Tied</th><td>{_count(data, "prior", "tied")}</td></tr>
<tr><th scope="row">Moonshine better</th><td>{_count(data, "prior", "moonshine_better")}</td></tr>
</tbody></table>
<p>This compares the two prior results on each clip, not the size of their improvements.
Both tables use final edits after fallback, including application failures.</p></section>
</div>"""


def render(report: _Row, *, demo: bool = False) -> str:
    """Render fixed labels and verified numeric fields, never case data or hashes."""
    if report["schema"] != "jev-context-pair/v1":
        raise ValueError("invalid paired trial report")
    trials = [cast(_Row, report[name]) for name in ("nemo", "moonshine")]
    if any(trial.get("guard_mode") != "rank_only" for trial in trials):
        raise ValueError("expected rank-only trials")

    def line(label: str, *keys: str) -> str:
        cells = "".join(f"<td>{_count(trial, *keys)}</td>" for trial in trials)
        return f'<tr><th scope="row">{label}</th>{cells}</tr>'

    source = "Synthetic demo · Scripted replies · No real model" if demo else "Recorded replies"
    cases = _count(report, "cases")
    singletons = _count(trials[0], "singletons")
    columns = '<th scope="col">NeMo</th><th scope="col">Moonshine</th>'
    failed = "completed_application_failure"
    failures = sum(_count(trial, arm, "coverage", failed) for trial in trials for arm in ("neutral", "prior"))
    warning = ""
    if failures:
        warning = (
            f'<p class="warning">Application failures: {failures} of {2 * (2 * cases - singletons)} replies. '
            'Failed replies fall back to top 1. Ties can reflect failures, not agreement.</p>'
        )

    def coverage(arm: str) -> str:
        return f"""<section class="coverage"><h2 id="{arm}">{arm.title()} replies</h2>
<table aria-labelledby="{arm}"><thead><tr><th scope="col">Outcome</th>{columns}</tr></thead><tbody>
{line("Failures", arm, "coverage", failed)}
{line("Abstentions", arm, "coverage", "explicit_abstain")}
{line("Weak context", arm, "coverage", "context_weak")}
{line("Selected", arm, "coverage", "selected")}
</tbody></table></section>"""

    style = _STYLE + (_MATCHED_STYLE if "matched" in report else "")
    sensitivity = ""
    if "group_effect" in report:
        style += _GROUP_STYLE
        sensitivity = _group_effect(report["group_effect"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jev paired context trial — {source}</title><style>{style}</style></head>
<body><main>
<header><span>Jev / Paired context trial</span><span>{source}</span></header>
<h1>Where did prior context help?</h1>
<strong>{cases} clips · {_count(report, "reference_words")} reference words · Rank-only</strong>{warning}
<p>Read down each decoder’s column. Neutral uses no prior context. Both conditions fall back to the first
candidate (top 1) when there is no pick. Context checks apply; the acoustic gap veto is off.</p>
<div class="grid">
<section><small>01 / All clips</small><h2 id="edits">Word edits</h2>
<table aria-labelledby="edits"><thead><tr><th scope="col">Input</th>{columns}</tr></thead><tbody>
{line("Top 1", "top1", "edits")}
{line("Neutral", "neutral", "with_top1_fallback", "edits")}
{line("Prior", "prior", "with_top1_fallback", "edits")}
</tbody></table>
<p>Fewer edits mean a closer match to the references. Equal totals can hide gains and losses on different clips.</p>
</section>
<section><small>02 / Prior vs neutral</small><h2 id="clips">Change by clip</h2>
<table aria-labelledby="clips"><thead><tr><th scope="col">Clips</th>{columns}</tr></thead><tbody>
{line("Helped", "paired", "prior_better")}
{line("Tied", "paired", "tied")}
{line("Hurt", "paired", "neutral_better")}
</tbody></table>
<p>Within each decoder, count each clip once. Helped means fewer edits with prior context; hurt means more.</p>
</section></div>{sensitivity}{_matched(report["matched"]) if "matched" in report else ""}
<div class="grid">{coverage("neutral")}{coverage("prior")}</div>
<p>An abstention is an explicit choice not to pick. An application failure gives no usable answer.</p>
<section><h2>Candidate availability</h2>
<strong>Clips with a choice: NeMo {cases - singletons} of {cases} · Moonshine {cases} of {cases}</strong>
<p>NeMo singletons: {singletons}. A clip with only one candidate gets no request. It keeps rank 1 in the edit
totals and counts as a tie, not an abstention or failure.</p></section>
<footer>Checked the same declared WAV bytes, plan and references for both exports. These checks do not prove
which inputs were actually used, that a model ran, or what caused differences between decoders.</footer>
</main></body></html>
"""
