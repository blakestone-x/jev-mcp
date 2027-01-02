"""Offline museum exhibit: display the two reviews without scoring them again."""

from html import escape
from typing import Any

_LABELS = {"prompt_only": "Silence", "yes": "Yes", "no": "No", "yes_to_no": "Yes → No", "no_to_yes": "No → Yes"}
_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f8f3e6;color:#132e3c;font:1rem/1.45 system-ui,sans-serif}
main{max-width:58rem;margin:auto;padding:clamp(.85rem,4vw,2.6rem);overflow-wrap:anywhere}
header{background:#102e40;color:#fff9e8;padding:clamp(1rem,3vw,1.6rem);border-radius:1rem;
border-bottom:5px solid #e5ab4b;position:relative}
small,legend,.tag{font:bold .76rem/1.45 system-ui,sans-serif;letter-spacing:.09em;
text-transform:uppercase;color:#146456}
header small,header a{color:#ffdb8f}
header a{font-weight:650;display:inline-block;padding:.4rem 0;text-underline-offset:.2rem}
header svg{position:absolute;width:7rem;right:1.75rem;top:1rem}
@media(max-width:49rem){header svg{display:none}}
h1,h2,blockquote{font-family:Georgia,serif;font-weight:400;margin:.25em 0;line-height:1.1}
h1{font-size:clamp(2.35rem,6.6vw,4.1rem);letter-spacing:-.045em}
h2{font-size:clamp(1.55rem,4vw,2.15rem);letter-spacing:-.025em}
p{margin:.5rem 0}
header p{margin-bottom:0}
section{margin-top:1.4rem}
blockquote{font-size:1.15rem;line-height:1.4;background:#fffdf6;padding:.8rem 1rem;
border-left:4px solid #b97619;margin:.75rem 0}
table{width:100%;border-collapse:collapse;table-layout:fixed}
td,th{text-align:left;padding:.55rem .3rem;border-bottom:1px solid #c9c5b8}
thead th{color:#425866;font-size:.91rem;border-color:#647783}
th:first-child{width:48%;padding-left:0}
tbody th{font-weight:550}
th span,.status{display:block;font-size:.84rem;font-weight:550;color:#4d616b}
.status{color:#126356}.alert{color:#9c341c}
.note,footer{color:#405866;font-size:.92rem}
section+section{border-top:2px dashed #8b9997;padding-top:1.3rem}
fieldset{border:0;min-width:0;margin:1rem 0 0;padding:0;display:flex;flex-wrap:wrap;gap:.5rem}
legend{padding:0;margin-bottom:.45rem}
input{position:absolute;clip-path:inset(50%);width:1px;height:1px}
label{display:grid;place-items:center;min-height:44px;flex:1 0 auto;padding:.4rem .7rem;cursor:pointer;
border:1px solid #627784;border-radius:2rem;font-weight:650}
input:checked+label{background:#143f50;color:white;border-color:#143f50}
input:focus-visible+label{outline:3px solid #a54912;outline-offset:2px}
.panels{width:100%;min-width:0}
article{display:none;grid-template-columns:3fr 2fr;align-items:center;gap:1rem;
background:#fffdf6;border:1px solid #bdc6be;border-radius:.85rem;padding:clamp(.75rem,2vw,1.25rem)}
ol{list-style:none;padding:0;margin:0}
li{margin:.35rem 0;padding:.32rem .7rem;border-left:3px solid #357665}
li:first-child{border-color:#af791f}
.tag{display:block}
.answers{display:grid;grid-template-columns:1fr 1fr;gap:.5rem}
.answers div{background:#eef2ed;padding:.75rem;border-radius:.5rem}
.answers b{display:block;font:1.4rem Georgia,serif;margin:.4rem 0}
footer{margin-top:1.2rem;border-top:1px solid #879794;padding-top:.75rem}
@media(max-width:46rem){article{grid-template-columns:1fr;gap:.4rem}}
@media(max-width:32rem){th:first-child{width:39%}table{font-size:.88rem}td,th{padding:.45rem .15rem}
.status,th span{font-size:.76rem}.answers div{padding:.5rem}label{font-size:.88rem}}
@media print{main{padding:0}header{background:white;color:#132e3c}header small{color:#146456}
section,article{break-inside:avoid}input:not(:checked)+label{display:none}input:checked+label{color:black}}
"""


def _answer(result: dict[str, str]) -> str:
    outcome = result["outcome"]
    style = "status alert" if outcome in ("unsupported", "stale", "wrong", "missed", "agent_only_fill") else "status"
    return (f'<b>{escape(result["choice"].capitalize())}</b>'
            f'<span class="{style}">{escape(outcome.replace("_", " ").capitalize())}</span>')


def _field(row: dict[str, Any]) -> str:
    return (f'<tr><th scope="row">{escape(row["question"])}<span>{escape(row["support"].capitalize())}</span></th>'
            f'<td>{_answer(row["eager"])}</td><td>{_answer(row["careful"])}</td></tr>')


def _panel(key: str, row: dict[str, Any]) -> str:
    turns = "".join(
        f'<li><span class="tag">{escape(turn["speaker"].capitalize())}</span>{escape(turn["text"])}</li>'
        for turn in row["turns"]
    )
    return f"""<article id="view-{key}" aria-labelledby="label-{key}">
<ol aria-label="Conversation">{turns}</ol>
<div class="answers"><div>Sticky{_answer(row["sticky"])}</div>
<div>Corrected{_answer(row["corrected"])}</div></div></article>"""


def render(data: dict[str, Any]) -> str:
    scenarios = {row["scenario"]: row for row in data["scenarios"]}
    controls: list[str] = []
    panels: list[str] = []
    selectors: list[str] = []
    for key, title in _LABELS.items():
        checked = " checked" if key == "yes_to_no" else ""
        controls.append(f'<input type="radio" name="scenario" id="{key}" aria-controls="view-{key}"{checked}>'
                        f'<label id="label-{key}" for="{key}">{title}</label>')
        selectors.append(f"#{key}:checked~.panels #view-{key}")
        panels.append(_panel(key, scenarios[key]))
    fields = "".join(_field(row) for row in data["fields"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>The Clockwork Whale</title><style>{_STYLE}{','.join(selectors)}{{display:grid}}</style></head>
<body><main>
<header><small>Jev · Museum booking desk</small>
<svg viewBox="0 0 124 90" aria-hidden="true" fill="#ffdb8f">
<path d="M7 45Q10 19 47 29C75 36 85 67 104 36Q89 34 87 15Q104 16 106 29Q110 15 123 16Q119 34 109 36
C95 88 3 82 7 45Z"/>
<circle cx="27" cy="44" r="3" fill="#102e40"/>
<path d="M41 21Q33 8 21 13M45 20Q43 8 49 4M51 22Q58 13 66 17M17 80Q39 76 60 80T101 80"
fill="none" stroke="#ffdb8f" stroke-width="3" stroke-linecap="round"/>
</svg>
<h1>The Clockwork Whale</h1>
<p>A fictional call in two reviews. Scripted replies, offline. No live models or bookings.</p>
<a href="#follow-up">Try the lunch room follow-up ↓</a></header>
<section><small>01 / Intake</small><h2 id="fields">What did the caller actually say?</h2>
<blockquote>“{escape(data["transcript"])}”</blockquote>
<table aria-labelledby="fields"><thead><tr><th scope="col">Field &amp; evidence</th>
<th scope="col">Eager</th><th scope="col">Careful</th></tr></thead><tbody>{fields}</tbody></table>
<p class="note">Teachers suggest a school group, but the caller never confirms it. Lunch never comes up.
<strong>Withheld</strong> means the field stayed blank. It does not mean “No.”</p></section>
<section id="follow-up"><small>02 / Lunch room</small><h2>What if the caller changes their mind?</h2>
<p>Try each follow-up. The agent’s question alone is not an answer.</p>
<fieldset><legend>Caller’s reply</legend>
{''.join(controls)}
<div class="panels" aria-live="polite" aria-atomic="true">{''.join(panels)}</div>
</fieldset>
<p class="note"><strong>Stale</strong> means the earlier answer stuck after the caller corrected it.
Compare Sticky and Corrected against the caller’s final words.</p></section>
<footer>Switching replies displays another saved review. No conversation leaves this page.</footer>
</main></body></html>
"""
