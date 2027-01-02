"""Offline exhibit for four scripted links between a museum question and its replies."""

from html import escape
from typing import Any

_LINKS = ("#4 only", "#5 only", "Both", "Neither")
_REASON = {
    "eligible": "Eligible",
    "cutoff": "Before question",
    "other_prompt": "Other question",
    "previous_leg": "Previous desk",
}
_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f6f2e8;color:#202442;font:1rem/1.45 system-ui,sans-serif}
main{max-width:56rem;margin:auto;padding:clamp(.85rem,4vw,2.3rem);overflow-wrap:anywhere}
header{border-top:5px solid;padding-top:.8rem}
small,legend{display:block;font:bold .78rem/1.5 system-ui;letter-spacing:.1em;text-transform:uppercase;color:#5d437e}
h1,h2{font-family:Georgia,serif;font-weight:400;line-height:1.1;letter-spacing:-.04em;margin:.2em 0}
h1{font-size:clamp(2.25rem,6vw,3.6rem);text-wrap:balance}
h2{font-size:clamp(1.85rem,4vw,2.35rem)}
p{margin:.5rem 0}
fieldset{margin:1.2rem 0 0;border:0;padding:0;min-width:0;display:grid;
grid-template-columns:repeat(4,1fr);gap:.55rem}
legend{padding:0 0 .55rem}
input{position:absolute;clip-path:inset(50%);width:1px;height:1px}
label{cursor:pointer;display:grid;place-items:center;min-height:46px;font-weight:650;background:#fffdf7;
border:1px solid #67657b;border-radius:.4rem}
label:hover{background:#ffedba}
input:checked+label{background:#ffce5e;color:#202442;border:3px double}
input:focus-visible+label{outline:3px solid #5837a1;outline-offset:2px}
.results{grid-column:1/-1;min-width:0;margin-top:.4rem}
article{display:none;grid-template-columns:1fr 1fr;border-radius:.8rem;overflow:hidden;background:#fffdf8;
border:1px solid #c9c4b7;break-inside:avoid}
section{padding:clamp(1rem,3vw,1.65rem)}
.outcome{background:#202442;color:#fffdf8}
.outcome small{color:#ffda85}
.outcome p{color:#ebe9fa}
.score{margin-top:1.15rem;padding-top:1rem;border-top:1px dashed #aba9bb}
.score strong{display:block;font:2.2rem/1.25 Georgia,serif}
.track{border-left:2px solid #bbb1ce;padding-left:1rem;margin:.9rem 0 0 .3rem}
.reply{position:relative;display:flex;align-items:center;gap:.55rem;padding:.62rem .5rem;
border-radius:.4rem;color:#514e61}
.reply:before{content:"";position:absolute;left:-1.38rem;width:.65rem;height:.65rem;border-radius:50%;
background:currentColor}
.reply b{font:1.45rem Georgia,serif}
.reply span{font-size:.85rem;font-weight:600;margin-left:auto;text-align:right}
.linked{background:#d5f2e4;color:#09503f}
.question{margin:.35rem 0;background:#efe7fa;color:#4e307a;padding:.65rem;border-radius:.4rem;font-weight:650}
.note,footer{color:#514e61;font-size:.92rem}
footer{margin-top:1.1rem}
@media(max-width:44rem){article{grid-template-columns:1fr}.outcome{grid-row:1}}
@media(max-width:29rem){fieldset{grid-template-columns:repeat(2,1fr)}}
@media print{body{background:white}main{padding:0}article{print-color-adjust:exact}}
"""


def _panel(index: int, scene: dict[str, Any]) -> str:
    report, turn, reasons = scene["report"], scene["turn"], scene["reasons"]
    bounds = report["bounds"]
    disputed = bounds["disputed_only"]
    status = report["status"]
    if status == "accepted":
        choice = next(r["choice"] for r in turn["replies"] if reasons[r["offset"]] == "eligible")
        title = f"Accepted: {escape(choice.capitalize())}"
        explanation = {"no": "Matches the review.", "yes": "Contradicts the review."}[choice]
    else:
        title = {"missing": "Missing reply", "conflict": "Conflicting replies"}[status]
        explanation = "The audio guide answer is unknown, not an abstention."

    replies: list[str] = []
    for event in turn["trace"]["events"]:
        if event["kind"] != "segment":
            continue
        offset = int(event["offset"])
        reason = reasons[offset]
        style = "reply linked" if reason == "eligible" else "reply"
        replies.append(
            f'<div class="{style}">#{offset} <b>{escape(event["text"].capitalize())}</b>'
            f'<span>{_REASON[reason]}</span></div>'
        )
        if offset == turn["prompt"]["after_offset"]:
            replies.append('<p class="question">Audio guides requested?</p>')
    return f"""<article id="scene-{index}" aria-label="{_LINKS[index]}">
<section aria-label="Call timeline"><small>Front desk → Gallery</small>
<div class="track">{''.join(replies)}</div>
<p class="note">#6 arrived late from the front desk, not the gallery.</p></section>
<section class="outcome"><small>{int(report["eligible"])} eligible · {int(report["ignored"])} ignored</small>
<h2>{title}</h2><p>{explanation} The reviewed booking says “Audio guides, no.”</p>
<div class="score"><small>Booking fields correct</small>
<strong>{int(disputed["correct_min"])}–{int(disputed["correct_max"])} of {int(bounds["fields"])}</strong>
<p>Top transcript alone: {int(bounds["top1"]["correct_min"])} of {int(bounds["fields"])}.</p>
<p>We kept the tour and asked again about audio guides and lunch. The lunch reply is missing,
so the score is a range.</p></div></section></article>"""


def render(scenarios: list[dict[str, Any]]) -> str:
    controls: list[str] = []
    panels: list[str] = []
    rules: list[str] = []
    for index, label in enumerate(_LINKS):
        checked = " checked" if index == 0 else ""
        controls.append(
            f'<input type="radio" id="link-{index}" name="link" aria-controls="scene-{index}"{checked}>'
            f'<label for="link-{index}">{label}</label>'
        )
        rules.append(f"#link-{index}:checked~.results #scene-{index}{{display:grid}}")
        panels.append(_panel(index, scenarios[index]))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Which reply counts? · Jev</title><style>{_STYLE}{''.join(rules)}</style></head>
<body><main><header><small>Jev / Museum bookings · Offline replay</small>
<h1>Which reply counts?</h1>
<p>One transferred call. Four words: <strong>yes, no, yes, yes.</strong>
Change only which replies link to the audio guide question.</p></header>
<fieldset><legend>Which replies answer “Audio guides?”</legend>{''.join(controls)}
<div class="results" aria-live="polite" aria-atomic="true">{''.join(panels)}</div></fieldset>
<footer>Fictional call with scripted annotations. Only final replies from the current desk after the question
can count. The links are supplied, not inferred. No live audio or model run.</footer>
</main></body></html>"""
