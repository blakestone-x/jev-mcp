"""Self-contained view of the saved field-depth counts."""

from typing import cast

_STORY = {
    1: "All three tours are right. Two bookings add audio guides the callers declined.",
    2: "The first booking loses a wrong audio-guide request and a correct lunch-room request. "
       "The single reading still gets audio guides wrong.",
    3: "A third reading reverses the lunch-room choice on the second booking. "
       "That once-perfect booking now lacks an answer. The tours still agree.",
}
_BARS = (
    ("wrong_avoided", "Wrong fills avoided"),
    ("unsupported_avoided", "Unsupported fills avoided"),
    ("correct_withheld", "Correct answers withheld"),
)
_STATS = (
    ("wrong_remaining", "Wrong remaining"),
    ("unsupported_remaining", "Unsupported remaining"),
    ("disputed", "Fields disputed"),
    ("utterances_disputed", "Clips disputed"),
    ("perfect_lost", "Perfect clips lost"),
)
_CSS = """
*{box-sizing:border-box}
body{background:#f6f4ed;color:#142f35;font:1rem/1.45 system-ui,sans-serif;margin:0}
main{max-width:54rem;margin:auto;padding:clamp(1rem,4vw,3rem)}
header{border-top:5px solid;padding-top:1rem}
small,legend{font:bold .8rem/1.5 system-ui;letter-spacing:.08em;text-transform:uppercase;color:#155e58}
h1,h2{font:normal clamp(2rem,5vw,3.1rem)/1.08 Georgia,serif;letter-spacing:-.03em;margin:.45rem 0}
h2{font-size:1.65rem}
p{margin:.6rem 0 1rem;max-width:70ch}
fieldset{border:0;margin:0;padding:0;min-width:0}
legend{padding:0;margin:.3rem 0 .6rem}
input{position:absolute;opacity:0;width:1px;height:1px}
label{display:inline-grid;place-items:center;min-width:2.8rem;height:2.8rem;border:1px solid #687b78;
margin:0 .4rem .4rem 0;cursor:pointer;border-radius:2rem;font-weight:bold;background:white}
label:hover{background:#def1e9}
input:checked+label{background:#143c41;color:white;border:3px double}
input:focus-visible+label{outline:3px solid #ac4115;outline-offset:2px}
section{display:none;background:#fffefa;border:1px solid #c1c8be;padding:clamp(.9rem,3vw,1.65rem);
margin-top:.6rem;border-radius:.7rem;break-inside:avoid}
aside{background:#e8f2ed;border-left:4px solid #11726a;padding:.75rem 1rem;margin:.9rem 0}
figure{margin:1rem 0}
figcaption,footer{color:#425a5f;font-size:.9rem}
.bar{display:grid;grid-template-columns:14rem 1fr auto;gap:.8rem;align-items:center;margin:.6rem 0}
.bar b{font-size:1.5rem;min-width:2ch;text-align:right;color:#10665a}
i{display:block;height:.8rem;background:#ebece5;border-radius:.2rem}
i:before{content:"";display:block;height:100%;width:var(--value);background:#187567;border-radius:inherit}
.bar:last-child i:before{background:repeating-linear-gradient(120deg,#9e411d 0 5px,#c75d30 5px 8px)}
.bar:last-child b{color:#993b17}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(7rem,1fr));gap:.9rem;margin:1rem 0 0;
border-top:1px solid #c1c8be;padding-top:1rem}
dt{font-size:.85rem;min-height:2.9em}dd{margin:0;font-size:1.45rem;font-weight:bold}
footer{margin-top:1rem}
@media(max-width:38rem){.bar{grid-template-columns:1fr auto;gap:.1rem .5rem}i{grid-row:2;grid-column:1/-1}}
@media print{label,input,legend{display:none}main{padding:0}body{background:white}i{print-color-adjust:exact}}
"""


def _panel(row: dict[str, int], clips: int, scale: int, demo: bool) -> str:
    k = row["k"]
    coverage = f'{row["at_k"]} of {clips} {"clip" if clips == 1 else "clips"}'
    note = f"<aside>{_STORY[k]}</aside>" if demo else ""
    bars = "".join(
        f'<div class="bar">{label}<i aria-hidden="true" style="--value:{100 * row[key] / scale:.3f}%"></i>'
        f'<b>{row[key]}</b></div>' for key, label in _BARS
    )
    stats = "".join(f"<div><dt>{label}</dt><dd>{row[key]}</dd></div>" for key, label in _STATS)
    return f"""<section id="result-{k}" aria-labelledby="heading-{k}">
<h2 id="heading-{k}">Depth {k} · <span style="white-space:nowrap">{coverage}</span></h2>
{note}<figure><figcaption>Fields changed vs. depth 1 · bars run from 0 to {scale}</figcaption>{bars}</figure>
<dl>{stats}</dl></section>"""


def render(report: dict[str, object], *, demo: bool = False) -> str:
    rows = cast(list[dict[str, int]], report["rows"])
    clips, fields, singles = (report[key] for key in ("utterances", "fields", "singletons"))
    if any(type(n) is not int for n in (clips, fields, singles, *(n for row in rows for n in row.values()))):
        raise ValueError("expected integer counts")
    scale = max(1, max(row[key] for row in rows for key, _ in _BARS))
    rules, controls, panels = "", "", ""
    for row in rows:
        k = row["k"]
        checked = " checked" if k == min(2, len(rows)) else ""
        rules += f"#depth-{k}:checked~div #result-{k}{{display:block}}\n"
        controls += (
            f'<input type="radio" id="depth-{k}" name="depth" aria-controls="result-{k}"{checked}>'
            f'<label for="depth-{k}">{k}</label>'
        )
        panels += _panel(row, cast(int, clips), scale, demo)
    label = "Fictional museum bookings" if demo else "Saved field review"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Field depth · {label}</title><style>{_CSS}{rules}</style></head>
<body><main><header><small>Jev / {label}</small>
<h1>What does agreement cost?</h1>
<p>Keep an answer only if the first <em>k</em> distinct transcripts agree on that field.
Disagreement leaves a blank, not a correction.</p>
<p><strong>Clips: {clips} · Fields: {fields} · Singletons: {singles}</strong><br>
Shorter lists keep their last result. Singletons have only one reading.</p></header>
<fieldset><legend>Choose transcript depth (k)</legend>{controls}
<div aria-live="polite" aria-atomic="true">{panels}</div></fieldset>
<footer>A perfect clip loses that status when a previously correct set of answers becomes incomplete.

Offline replay of saved choices, not a live quality estimate.</footer>
</main></body></html>
"""
