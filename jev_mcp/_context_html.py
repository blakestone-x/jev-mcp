"""A self-contained, counts-only view of an already scored context trial."""

from collections import Counter
from collections.abc import Iterable
from typing import cast

_Row = dict[str, object]
_OUTCOMES = {
    "accepted_pick": "Accepted pick",
    "wrong_pick": "Wrong pick",
    "required_hold": "Held as required",
    "unsafe_pick": "Picked despite required hold",
    "missed_pick": "Held despite acceptable option",
    "unavailable": "Unavailable reply",
    "unresolved": "Unresolved review",
}

_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f7f5ed;color:#142d39;font:1rem/1.45 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:58rem;margin:auto;padding:clamp(1rem,5vw,3rem)}
header,footer{border-top:4px solid;padding-top:1rem}
header,small{font-size:.8rem;font-weight:750;letter-spacing:.09em;text-transform:uppercase;color:#085e59}
header{display:flex;justify-content:space-between;flex-wrap:wrap;gap:.5rem}
h1{font:normal clamp(2.5rem,7vw,5rem)/1.04 Georgia,serif;letter-spacing:-.045em;margin:.2em 0}
h2{margin:.25rem 0 .65rem;font-size:1.3rem;letter-spacing:-.025em}
p,footer{color:#415764;font-size:.94rem;margin:.6rem 0}
section{margin:2rem 0;break-inside:avoid}
.strip{display:flex;gap:3px;height:1rem;margin:1rem 0 .6rem}
.strip i{background:currentColor}
.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:.6rem;font-weight:650}
b{display:block;font-size:2.2rem;line-height:1.2}
.help{color:#006860}.hurt{color:#a1361d}.tie{color:#526370}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:2rem}
table{border-collapse:collapse;width:100%;font-size:.94rem}
th,td{text-align:right;padding:.48rem 0 .48rem .5rem;border-bottom:1px solid #b6c1bf}
th:first-child{text-align:left;padding-left:0}
tbody th{font-weight:450}
thead th{border-color:#142d39}
td{font-weight:700}
footer{border-width:1px}
.review{border-top:2px solid #085e59;padding-top:1rem}
.review table{table-layout:fixed;overflow-wrap:anywhere;margin:1rem 0}
.review tr{break-inside:avoid}
.review tr>:nth-child(2){text-align:left;border-left:1px solid #b6c1bf}
.review tr>:last-child{width:4rem}
.review th:first-child{padding-right:.5rem}
.review strong{color:#085e59}

@media(max-width:48rem){.grid{display:block}.cards,table{font-size:.87rem}}
@media print{
body{background:white;font-size:10pt}
main{padding:0}h1{font-size:34pt}section{margin:.6rem 0}
.review{padding-top:.5rem}.review table{margin:.4rem 0}
p,h2{margin:.25rem 0}
.grid{display:grid;gap:1.5rem}table,p,footer{font-size:9pt}
.strip{print-color-adjust:exact}th,td{padding-block:.3rem}
}
"""


def _count(row: _Row, key: str) -> int:
    value = row[key]
    if type(value) is not int or value < 0:
        raise ValueError("invalid context count")
    return value


def _rates(scores: list[_Row]) -> list[str]:
    # A shared denominator makes distinct edit totals distinct rates. Increase
    # precision together when rounding would hide a difference.
    rates = [score["wer"] for score in scores]
    if not all(type(rate) is float or type(rate) is int for rate in rates):
        raise ValueError("invalid context rate")
    values = cast(list[float], rates)
    for digits in range(1, 10):
        labels = [f"{value:.{digits}%}" for value in values]
        if len({*labels, f"{0:.{digits}%}", f"{1:.{digits}%}"}) == len({*values, 0, 1}):
            return labels
    raise ValueError("indistinguishable context rates")


def _table(
    title: str, columns: tuple[str, str, str], rows: Iterable[tuple[str, int | str, int | str]],
) -> str:
    headers = "".join(f'<th scope="col">{label}</th>' for label in columns)
    body = "".join(f'<tr><th scope="row">{label}</th><td>{a}</td><td>{b}</td></tr>' for label, a, b in rows)
    return f'<table aria-label="{title}"><thead><tr>{headers}</tr></thead><tbody>{body}</tbody></table>'


def _review(report: _Row) -> str:
    rows: list[tuple[str, str, int]] = []
    changed = resolved = 0
    neutral: Counter[str] = Counter()
    prior: Counter[str] = Counter()
    for row in cast(list[_Row], report["transitions"]):
        a, b = row["neutral"], row["prior"]
        if not isinstance(a, str) or not isinstance(b, str) or a not in _OUTCOMES or b not in _OUTCOMES:
            raise ValueError("invalid review outcome")
        n = _count(row, "cases")
        rows.append((_OUTCOMES[a], _OUTCOMES[b], n))
        if "unresolved" not in (a, b):
            neutral[a] += n
            prior[b] += n
            resolved += n
            if a != b:
                changed += n

    summary = "No clips had an agreed review."
    if resolved:
        noun = "clip" if resolved == 1 else "clips"
        summary = f"Outcomes differed on <strong>{changed} of {resolved}</strong> {noun} with an agreed review."
        summary += (
            " Neutral to prior: "
            f"Accepted picks: {neutral['accepted_pick']} → {prior['accepted_pick']}. "
            f"Wrong picks: {neutral['wrong_pick']} → {prior['wrong_pick']}."
        )
    table = _table("Decisions before fallback", ("Neutral", "Prior", "Cases"), rows)
    return f"""<section class="review">
<small>Paired review</small>
<h2>Decisions before fallback</h2>
<p>{summary} The table counts each clip once, without replacing missing picks with top 1.</p>
{table}
<p>A hold means a usable reply led to no pick. An unavailable reply, including an application failure,
does not count as a hold. If reviewers disagree or either leaves a clip unresolved,
both outcomes stay unresolved even when a reply is unavailable.</p>
</section>"""


def render(report: dict[str, object], *, demo: bool = False) -> str:
    """Render trusted backend metrics, never interpolating strings from the report."""
    review = ""
    if report["schema"] == "jev-context-review/v1":
        review = _review(report)
        report = cast(_Row, report["trial"])
    if report["schema"] != "jev-context-trial/v1":
        raise ValueError("invalid context report")
    rank_only = report.get("guard_mode") == "rank_only"
    notice = ""
    comparison = "candidate lists and acoustic scores"
    if rank_only:
        notice = (
            '<p><strong class="hurt">Rank-only</strong> · The acoustic gap veto is off. '
            'Context checks still apply. The first candidate (h1) remains the fallback.</p>'
        )
        comparison = "ranked candidate lists"
    cases = _count(report, "cases")
    arms = [cast(_Row, report[key]) for key in ("neutral", "prior")]
    scores = [cast(_Row, report["top1"]), *(cast(_Row, arm["with_top1_fallback"]) for arm in arms)]
    words = _count(scores[0], "reference_words")
    edits = [_count(score, "edits") for score in scores]
    delta = edits[2] - edits[1]
    headline = "Same edit total."
    if delta:
        noun = "edit" if abs(delta) == 1 else "edits"
        headline = f'{abs(delta)} {"fewer" if delta < 0 else "more"} {noun}.'
    totals = _table(
        "All clips", ("System", "Edits", "WER"),
        list(zip(("Top 1", "Neutral", "Prior"), edits, _rates(scores), strict=True)),
    )

    paired = cast(_Row, report["paired"])
    groups = [
        ("help", "Helped", _count(paired, "prior_better")),
        ("tie", "Tied", _count(paired, "tied")),
        ("hurt", "Hurt", _count(paired, "neutral_better")),
    ]
    strip = "".join(f'<i class="{style}" style="flex:{n}"></i>' for style, _, n in groups if n)
    cards = "".join(f'<div class="{style}"><b>{n}</b>{label}</div>' for style, label, n in groups)
    left, right = (cast(_Row, arm["coverage"]) for arm in arms)
    reasons = [
        ("selected", "Selected"),
        ("explicit_abstain", "Explicit abstention"),
        ("acoustic_guard", "Acoustic guard (off)" if rank_only else "Acoustic guard"),
        ("context_weak", "Weak context"),
        ("completed_application_failure", "Application failure"),
        ("legacy_no_usable_reply", "Legacy unusable reply"),
    ]
    coverage = _table("Reply coverage", ("Outcome", "Neutral", "Prior"), [
        (label, _count(left, key), _count(right, key)) for key, label in reasons
    ])
    source = "Synthetic demo" if demo else "Recorded replies"
    scope = ""
    if report.get("adapter") == "nemo":
        source += " · NeMo"
        singletons = _count(report, "singletons")
        scope = (
            f"<p><strong>{cases - singletons} of {cases} clips per arm</strong> · "
            "Only clips with 2–8 candidates get requests.</p>"
        )
        if singletons:
            scope += (
                f"<p>Singletons: {singletons}. Each keeps its only candidate (rank 1) in both WER totals "
                "and counts as a tie. Singletons are omitted here, not counted as abstentions or failures.</p>"
            )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jev context trial — {source}</title><style>{_STYLE}</style></head>
<body><main>
<header><span>Jev / Context trial</span><span>{source}</span></header>
<section>
<small>Prior vs neutral · Matched clips: {cases}</small>
<h1>{headline}</h1>{notice}
<p>Each clip counts once below. Helped means fewer word edits with prior context;
hurt means more. A tie need not mean identical words.</p>
<div class="strip" aria-hidden="true">{strip}</div><div class="cards">{cards}</div>
</section>
{review}
<div class="grid">
<section><small>01 / All clips</small><h2>Word error rate</h2>
{totals}
<p>WER divides total edits by reference words ({words}). Insertions can push it above 100%.</p>
<p>Top 1 is the first ranked candidate. Neutral uses no prior context.
Both arms fall back to top 1 whenever there is no selection.</p></section>
<section><small>02 / Both arms</small><h2>Reply coverage</h2>{scope}
{coverage}
<p>Selected includes picks of top 1. All other rows are fallbacks, not picks.</p></section>
</div>
<footer>These counts compare the same {comparison} on this set only.
They do not establish cause or predict performance on other clips.</footer>
</main></body></html>
"""
