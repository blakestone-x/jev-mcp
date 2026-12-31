"""Standalone presentation of a completed audit. No draft or recording required."""

from html import escape

_STYLE = """
* { box-sizing: border-box }
body { margin: 0; background: #faf9f5; color: #192c39; font: 1rem/1.5 system-ui, sans-serif; overflow-wrap: anywhere }
main { max-width: 62rem; margin: auto; padding: 2rem min(5%, 3rem) 4rem }
h1, h2 { font: bold clamp(2rem, 5vw, 3.4rem)/1.1 Georgia, serif; letter-spacing: -.035em; margin: .3em 0 }
h2 { font-size: 2rem; margin-top: 1.3em }
h3, p { margin: 0 }
small, .label { color: #495d69; font-size: .875rem }
.label { font-weight: bold; text-transform: uppercase; letter-spacing: .09em }
a { color: #164f82; text-underline-offset: .2em }
a:focus-visible { outline: 3px solid #164f82; outline-offset: 2px }
.claims { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(14rem, 100%), 1fr)); gap: 1rem }
article { background: white; padding: 1rem; border: 1px solid #d3dadb; border-top: 4px solid currentColor }
article h2 { font: bold 1.17rem/1.5 system-ui, sans-serif; letter-spacing: normal; margin: 0 }
article h2, article small { color: #192c39 }
article strong { display: block; font-size: 1.5rem; margin-bottom: .4rem; text-transform: capitalize }
article a { display: inline-block; min-width: 2rem; line-height: 2rem; text-align: center }
.confirmed { color: #006650 }
.disputed { color: #a03623 }
.approved { color: #245985 }
.superseded, .unsupported { color: #52616a }
aside { padding: .8rem 1rem; background: #f8edce; margin-top: 1rem }
ol { list-style: decimal-leading-zero; padding-left: 2.3rem; margin-bottom: 2rem }
li { border-top: 1px solid #bdc9cd; padding: 1.1rem 0; scroll-margin-top: 1rem }
li::marker { font: bold 1rem monospace }
li:target { background: #f8edce; outline: .4rem solid #f8edce }
.step { display: grid; grid-template-columns: 32% 1fr; gap: .5rem 1rem }
code { font-size: .94rem }
.refs { display: flex; flex-wrap: wrap; gap: .2rem 1rem; margin-top: .45rem; color: #435865; font-size: .9rem }
@media (max-width: 42rem) { .step { display: block } .label { display: block; margin-top: .4rem } }
@media print {
  body { background: white; font-size: 10pt }
  main { padding: 0 }
  article, li, aside { break-inside: avoid }
  h1, h2 { break-after: avoid }
  li:target { outline: none }
}
"""


def _claim(item: dict) -> str:
    return f"{escape(item['scope'].capitalize())} {escape(str(item['percent']))}%"


def _result(row: dict, numbers: dict[str, int]) -> str:
    status = escape(row["status"])
    links = " ".join(
        f'<a href="#step-{numbers[key]}" aria-label="Event {numbers[key]}: {escape(key)}">{numbers[key]}</a>'
        for key in row["evidence"]
    )
    return f"""<article class="{status}">
<h2>{_claim(row)}</h2>
<strong>{status}</strong>
<small>Events {links}</small>
</article>"""


def _step(number: int, step: dict) -> str:
    event = step["event"]
    refs = []
    for key, label in (("approval", "Named approval"), ("replaces", "Replaces")):
        if key in event:
            refs.append(f"<span>{label}: <code>{escape(event[key])}</code></span>")
    refs.append(
        f"<span>Current release approval: <code>{escape(step['current'] or 'No active approval')}</code></span>"
    )
    return f"""<li id="step-{number}" tabindex="-1"><div class="step">
<div><h3>{_claim(event)}</h3>
<code>{escape(event["id"])}</code></div>
<div><span class="label">{escape(event["kind"])}</span>
<p>{escape(step["before"] or "No prior claim")} → <b class="{escape(step["after"])}">{escape(step["after"])}</b></p>
<p>{escape(step["reason"])}</p>
<div class="refs">{" ".join(refs)}</div></div>
</div></li>"""


def render(rows: list[dict], trace: list[dict], advisory: str) -> str:
    """Link final claims to numbered events in audit order."""
    numbers = {step["event"]["id"]: i for i, step in enumerate(trace, 1)}
    results = "\n".join(_result(row, numbers) for row in rows)
    timeline = "\n".join(_step(i, step) for i, step in enumerate(trace, 1))
    if advisory == "not_supplied":
        match = "No reply supplied."
    elif advisory == "abstain":
        match = "The saved reply abstained."
    else:
        match = f"Draft match: {escape(advisory.replace('_', ' ').capitalize())}%."
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Rollout claims | Handoff review</title>
<style>{_STYLE}</style>
</head>
<body>
<main id="results">
<header class="label">Handoff review · Offline replay</header>
<h1>Rollout claims</h1>
<div class="claims">
{results}
</div>
<aside><b>Advisory only · {match}</b> The reply labels the draft. It cannot change a verdict.</aside>
<h2>Evidence timeline</h2>
<p>Each step shows the claim before and after the event. Only a receipt for the current
approval, scope and percentage can confirm it.</p>
<ol>
{timeline}
</ol>
<footer><a href="#results">Back to claims</a> · Supplied events only. No live system checked.</footer>
</main>
</body>
</html>
"""
