"""Render a fictional retake reducer receipt to a standalone HTML document."""

import argparse
import json
import sys
from html import escape
from pathlib import Path

MAX_BYTES = 192 * 1024
SCHEMA = "jev-photo-retake-result/v1"
STATES = {
    "missing": "Missing",
    "pending": "Pending",
    "retake": "Retake needed",
    "review": "Human review",
    "ready": "Ready",
}
REASONS = {
    "no_capture": "No attempt has been captured.",
    "awaiting_reply": "Current attempt is queued for a reply.",
    "timeout": "Reply timed out. The current attempt is still pending.",
    "usable": "The current attempt received a fictional usable verdict.",
    "retake_requested": "The current attempt received a fictional retake verdict.",
    "inaccessible_text": "Text is inaccessible. The current draft stays available for human review.",
}
VERDICTS = {"usable": "Usable", "retake": "Retake needed", "inaccessible_text": "Inaccessible text"}
DISPOSITIONS = {
    "queued": "Queued locally",
    "superseded_previous": "Replaced the previous attempt",
    "applied": "Applied to the current attempt",
    "stale": "Stale — no change to current attempt",
    "duplicate": "Duplicate — no change to current attempt",
    "redundant": "Same verdict — no change",
    "pending_timeout": "Timed out — still pending",
    "ignored_after_reply": "Timeout ignored after a verdict",
}
EVENTS = {"capture": "Capture", "reply": "Reply", "timeout": "Timeout"}
STYLE = """
:root{color-scheme:light;--paper:#f6f3ed;--panel:#fffdf8;--ink:#192620;--muted:#4a5c50;
--line:#cbd4ca;--forest:#1c3930;--accent:#e5bd80;--focus:#7b3f15}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);line-height:1.5;
font:1rem/1.5 system-ui,sans-serif}main{width:min(100% - clamp(1.5rem,9vw,7rem),72rem);
margin:0 auto;padding:clamp(1.25rem,5vw,4rem) 0 2.5rem}p,dl{margin:0}
a{color:inherit;text-underline-offset:.22em}a:focus-visible{outline:3px solid var(--focus);outline-offset:4px}
.skip{position:absolute;top:.5rem;left:.75rem;background:var(--panel);padding:.6rem;z-index:1;
transform:translateY(-150%)}.skip:focus{transform:none}
.hero{border-radius:24px;background:var(--forest);color:#fffdf8;
padding:clamp(1rem,4.2vw,3rem);display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,.7fr);
gap:clamp(1rem,4vw,2.5rem);align-items:end}
.eyebrow{color:var(--accent);font-weight:750;font-size:.76rem;letter-spacing:.14em;text-transform:uppercase}
h1{font-size:clamp(2rem,6vw,4.25rem);line-height:1.03;letter-spacing:-.045em;margin:.5rem 0 .75rem}
.intro{max-width:45ch;color:#ecf1ec}.reader-card{background:#f6e3c7;color:var(--ink);padding:1rem;border-radius:14px}
.reader-card strong{font-size:1.25rem;line-height:1.25;display:block;margin:.2rem 0 .4rem}
.reader-card .eyebrow{color:#573629}.reader-card code{overflow-wrap:anywhere}
nav{display:flex;flex-wrap:wrap;gap:.5rem 1.3rem;margin-top:1rem}nav a{display:inline-block;min-height:2.75rem;
line-height:2.75rem;color:#213c30;font-weight:650}
section{margin-top:clamp(1.4rem,4vw,2.5rem)}h2{font-size:clamp(1.45rem,3.4vw,2.1rem);
letter-spacing:-.025em;margin:0 0 .25rem;line-height:1.2}.sub{color:var(--muted);margin-bottom:.85rem}
.totals{display:grid;grid-template-columns:repeat(auto-fit,minmax(6.5rem,1fr));gap:.45rem;margin:.9rem 0}
.totals div{border:1px solid var(--line);border-radius:10px;padding:.5rem .7rem;background:var(--panel)}
.totals dt{font-size:.82rem;color:var(--muted)}.totals dd{font-size:1.2rem;font-weight:760;margin:0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,16rem),1fr));gap:.8rem;padding:0;list-style:none}
.card{min-width:0;border:1px solid var(--line);border-radius:14px;background:var(--panel);padding:1rem}
.card h3{font-size:1.22rem;margin:.3rem 0;overflow-wrap:anywhere}.card p{margin:.6rem 0;min-height:3em}
.pill{display:inline-block;font-size:.8rem;font-weight:720;padding:.23rem .52rem;border-radius:100px;
color:#23372c;background:#e2e9e2;border:1px solid #b9cbbd}
.pill.ready{color:#16452c;background:#d9eddc}.pill.pending{color:#603600;background:#f8e7c5}
.pill.review,.pill.retake{color:#6a222c;background:#f4dee1}
.identity dt{font-size:.78rem;color:var(--muted)}.identity dd{margin:0 0 .2rem;overflow-wrap:anywhere}
code{font-family:ui-monospace,monospace;font-size:.87em}.events{padding:0;margin:1rem 0;list-style:none}
.event{display:grid;grid-template-columns:3rem minmax(0,1fr) minmax(12rem,.85fr);gap:.65rem;
align-items:start;padding:.78rem .9rem;border:1px solid var(--line);border-top:none;background:var(--panel)}
.event:first-child{border-top:1px solid var(--line);border-radius:12px 12px 0 0}
.event:last-child{border-radius:0 0 12px 12px}.sequence{font-weight:770;color:#315849;font-variant-numeric:tabular-nums}
.event strong{display:block}.route,.effect{overflow-wrap:anywhere}.route{color:var(--muted)}
.detail{color:var(--muted);font-size:.87rem;margin-top:.25rem}.effect.stale,.effect.duplicate{color:#603600}
footer{color:var(--muted);border-top:1px solid var(--line);margin-top:2rem;padding-top:1rem;font-size:.88rem}
@media(max-width:44rem){.hero{grid-template-columns:1fr}.event{grid-template-columns:2rem minmax(0,1fr)}
.effect{grid-column:2}.hero{border-radius:16px}.card p{min-height:0}}
"""


def require(ok):
    if not ok:
        raise ValueError("invalid fictional reducer result")


def unique(pairs):
    obj = {}
    for field, value in pairs:
        require(field not in obj)
        obj[field] = value
    return obj


def string(value):
    return isinstance(value, str) and 0 < len(value) <= 96


def count(value):
    return type(value) is int and 0 <= value <= 256


def label(value, labels):
    require(isinstance(value, str) and value in labels)
    return labels[value]


def field(value):
    require(value is None or string(value))
    return "—" if value is None else escape(value)


def slot_html(row):
    require(isinstance(row, dict) and set(row) == {"slot", "attempt", "asset", "status", "reason"})
    require(string(row["slot"]))
    state = label(row["status"], STATES)
    info = label(row["reason"], REASONS)
    return f"""<li class="card">
      <span class="pill {escape(row['status'])}">{state}</span>
      <h3>{escape(row['slot'])}</h3>
      <p>{info}</p>
      <dl class="identity">
        <dt>Current attempt</dt><dd><code>{field(row['attempt'])}</code></dd>
        <dt>Opaque asset</dt><dd><code>{field(row['asset'])}</code></dd>
      </dl>
    </li>"""


def trace_html(row):
    require(isinstance(row, dict) and set(row) ==
            {"index", "event", "slot", "attempt", "disposition", "recorded_verdict"})
    require(count(row["index"]) and row["index"] > 0 and string(row["slot"]) and string(row["attempt"]))
    event = label(row["event"], EVENTS)
    disposition = label(row["disposition"], DISPOSITIONS)
    verdict = row["recorded_verdict"]
    choice = "" if verdict is None else f'<p class="detail">Fictional verdict: {label(verdict, VERDICTS)}</p>'
    return f"""<li class="event">
      <span class="sequence"><span aria-label="Event {row['index']}">#{row['index']:02d}</span></span>
      <div><strong>{event}</strong><p class="route">
      <code>{escape(row['slot'])}</code> / <code>{escape(row['attempt'])}</code></p></div>
      <div class="effect {escape(row['disposition'])}"><strong>{disposition}</strong>{choice}</div>
    </li>"""


def render(receipt):
    require(isinstance(receipt, dict) and set(receipt) ==
            {"schema", "source", "rubric", "ready", "slots", "counts", "trace"})
    require(receipt["schema"] == SCHEMA and receipt["source"] == "fictional")
    require(type(receipt["ready"]) is bool and string(receipt["rubric"]))
    slots, counts, trace = receipt["slots"], receipt["counts"], receipt["trace"]
    require(isinstance(slots, list) and 0 < len(slots) <= 8)
    require(isinstance(trace, list) and len(trace) <= 256)
    require(isinstance(counts, dict) and set(counts) == set(STATES)
            and all(count(n) for n in counts.values()))
    readiness = "All required slots marked ready" if receipt["ready"] else "Not all required slots are ready"
    counts_html = "\n".join(
        f"<div><dt>{name}</dt><dd>{counts[key]}</dd></div>" for key, name in STATES.items()
    )
    cards = "\n".join(slot_html(row) for row in slots)
    history = ("<ol class=\"events\" role=\"list\">" +
               "\n".join(trace_html(row) for row in trace) + "</ol>") if trace else "<p>No events in this replay.</p>"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy"
 content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Photo retake evidence · Fictional Jev example</title>
<style>{STYLE}</style>
</head>
<body>
<a class="skip" href="#slots">Skip to current slots</a>
<main>
<header class="hero">
  <div>
    <p class="eyebrow">Jev examples / Fictional offline replay</p>
    <h1>Photo retake evidence</h1>
    <p class="intro">An evidence handoff, not an image inspection.
      No photos, live model, uploads, or external services.</p>
  </div>
  <div class="reader-card">
    <p class="eyebrow">Reducer receipt</p>
    <strong>{readiness}</strong>
    <p>Rubric <code>{escape(receipt['rubric'])}</code></p>
  </div>
</header>
<nav aria-label="Report sections"><a href="#slots">Current slots</a><a href="#events">Event history</a></nav>
<section id="slots" tabindex="-1" aria-labelledby="slots-heading">
  <h2 id="slots-heading">Current slots</h2>
  <p class="sub">Current attempts and statuses as recorded by the backend.</p>
  <dl class="totals">{counts_html}</dl>
  <ul class="cards" role="list">{cards}</ul>
</section>
<section id="events" tabindex="-1" aria-labelledby="events-heading">
  <h2 id="events-heading">Event history</h2>
  <p class="sub">In saved arrival order. A fictional verdict and its effect are listed separately.</p>
  {history}
</section>
<footer>Static display of a fictional reducer result.
  This page neither classifies images nor grants real approval.</footer>
</main>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, nargs="?", help="local reducer JSON; default reads stdin")
    args = parser.parse_args()
    try:
        if args.result is None:
            data = sys.stdin.buffer.read(MAX_BYTES + 1)
        else:
            require(args.result.is_file())
            with args.result.open("rb") as stream:
                data = stream.read(MAX_BYTES + 1)
        require(len(data) <= MAX_BYTES)
        html = render(json.loads(data.decode("utf-8"), object_pairs_hook=unique))
        encoded = html.encode("utf-8")
    except (OSError, ValueError, RecursionError):
        print("INVALID: expected a valid bounded fictional reducer result", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
