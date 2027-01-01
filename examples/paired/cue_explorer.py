"""Offline viewer for the four scripted weather/ringing replays only."""

from typing import cast

_Row = dict[str, object]
_STATES = {
    (True, True): ("both", "Moonshine fixes wind but loses the bell. The two changes cancel out."),
    (True, False): ("weather-only", "Both get wind right. Moonshine keeps the right bell, too."),
    (False, True): ("ringing-only", "The same ringing clue helps NeMo and hurts Moonshine."),
    (False, False): ("neither", "Without either clue, both keep their first choices on every clip."),
}
_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f7f5ed;color:#142d39;font:1rem/1.45 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:46rem;margin:auto;padding:clamp(1rem,3vw,1.5rem)}
header{border-top:4px solid;padding-top:.8rem;display:flex;flex-wrap:wrap;gap:.4rem;justify-content:space-between}
header,h2{color:#085e59;letter-spacing:.08em;font-size:.8rem;font-weight:750;text-transform:uppercase}
h1{font:normal clamp(2.1rem,6vw,3.35rem)/1.08 Georgia,serif;letter-spacing:-.04em;margin:.35em 0}
p,footer{color:#415764;margin:.55rem 0}
.controls{margin:.85rem 0;display:grid;grid-template-columns:auto 1fr auto 1fr;gap:.65rem;align-items:center}
input{width:1.35rem;height:1.35rem;accent-color:#08635d;margin:0;cursor:pointer}
label{font-weight:700;cursor:pointer;border:1px solid #798e92;border-radius:.5rem;padding:.65rem}
input:checked+label{background:#d1ede1;color:#064f49;border-color:#08635d}
input:focus-visible+label{outline:3px solid #142d39;outline-offset:2px}
#results{grid-column:1/-1}
article{display:none;background:white;border:1px solid #c8d4ce;border-radius:.65rem;padding:clamp(.7rem,3vw,1.3rem)}
#weather:checked~#ringing:checked~#results .both,
#weather:checked~#ringing:not(:checked)~#results .weather-only,
#weather:not(:checked)~#ringing:checked~#results .ringing-only,
#weather:not(:checked)~#ringing:not(:checked)~#results .neither{display:block}
article h2{font-size:1.14rem;letter-spacing:normal;color:#142d39;text-transform:none;margin:0 0 .7rem}
table{border-collapse:collapse;width:100%}
td,th{padding:.32rem 0;border-bottom:1px solid #d8e0df;text-align:right}
th:first-child{text-align:left}
tbody th{font-weight:450}
td{font-weight:700}
.prior td{font-size:1.65rem;line-height:1.2}
.help{color:#006860}.hurt{color:#9a351b}
article p,footer{font-size:.9rem;margin-bottom:0}
footer{border-top:1px solid #96a7a6;padding-top:.7rem;margin-top:1rem}
@media(max-width:25rem){.controls{gap:.4rem}label{padding:.7rem .35rem}table{font-size:.86rem}}
@media print{body{background:white;font-size:10pt}main{padding:0}h1{font-size:26pt}article{break-inside:avoid}}
"""


def _count(value: object, *keys: str) -> int:
    for key in keys:
        value = cast(_Row, value)[key]
    if type(value) is not int or value < 0:
        raise ValueError("invalid demo count")
    return value


def _panel(report: _Row, state: str, insight: str) -> str:
    def row(label: str, style: str, *keys: str) -> str:
        cells = "".join(f"<td>{_count(report, name, *keys)}</td>" for name in ("nemo", "moonshine"))
        return f'<tr class="{style}"><th scope="row">{label}</th>{cells}</tr>'

    return f"""<article class="{state}">
<h2>{insight}</h2>
<table aria-label="Word edits and clip changes">
<thead><tr><th scope="col">Result</th><th scope="col">NeMo</th><th scope="col">Moonshine</th></tr></thead>
<tbody>
{row("Neutral edits", "neutral", "neutral", "with_top1_fallback", "edits")}
{row("Prior edits", "prior", "prior", "with_top1_fallback", "edits")}
{row("Helped", "help", "paired", "prior_better")}
{row("Hurt", "hurt", "paired", "neutral_better")}
{row("Tied", "tie", "paired", "tied")}
</tbody></table>
<p>Fewer edits mean a closer match. Helped, hurt and tied count clips with fewer, more or equal edits
compared with that decoder’s neutral result.</p></article>"""


def render(reports: dict[tuple[bool, bool], _Row]) -> str:
    """Switch between precomputed reports. Only integer counts come from the inputs."""
    if reports.keys() != _STATES.keys():
        raise ValueError("expected four cue combinations")
    panels = "".join(_panel(reports[key], *labels) for key, labels in _STATES.items())
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jev cue explorer · Synthetic demo</title><style>{_STYLE}</style></head>
<body><main>
<header><span>Jev / Cue explorer</span><span>Synthetic demo · 3 clips · 6 words</span></header>
<h1>Can a clue make a transcript worse?</h1>
<p id="guide">Try turning off <strong>Ringing</strong>. For each enabled clue, a script picks rank 2 on
that clip. Otherwise it keeps rank 1, just like the neutral run.</p>
<div class="controls" role="group" aria-label="Prior clues" aria-describedby="guide">
<input type="checkbox" id="weather" aria-controls="results" checked><label for="weather">Weather</label>
<input type="checkbox" id="ringing" aria-controls="results" checked><label for="ringing">Ringing</label>
<div id="results" aria-live="polite" aria-atomic="true">{panels}</div>
</div>
<h2>What’s in the candidate lists?</h2>
<p><strong>Weather.</strong> NeMo starts with “Still.” Moonshine starts with “Quiet.”
Both have the correct “Wind.” at rank 2.</p>
<p><strong>Ringing.</strong> NeMo can fix “Evening bell.” by picking “Morning bell.”
Moonshine already has “Morning bell.” first. Its second option is “Ringing bell.”</p>
<p><strong>Box.</strong> NeMo has only “Open blue box.” Moonshine offers “Open red box.” or
“Open box.” Neither contains “blue”, so no clue can recover it.</p>
<footer>Four precomputed, scripted replays. No live model or scoring on this page.
These fictional clips do not measure decoder accuracy.</footer>
</main></body></html>
"""
