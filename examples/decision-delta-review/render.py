"""Print a standalone HTML comparison of fictional review-handoff receipts."""

import argparse
import json
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

SCHEMA = "jev-fictional-review-handoff/v1"
QUEUES = {"scan_quality": "Scan quality", "evaluation_data": "Evaluation data"}
STATUSES = {
    "agrees": "Agrees",
    "disagrees": "Disagrees",
    "unavailable": "Unavailable",
    "recorded_failure": "Recorded failure",
    "recorded_abstention": "Recorded abstention",
}
MAX_BYTES = 64 * 1024

STYLES = """
:root{color-scheme:dark;--bg:#11151d;--panel:#1a212d;--line:#384657;--text:#f1f5fa;
--muted:#b5c1d1;--hold:#ffd4a4;--ink:#91e5d4}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:1rem/1.5 system-ui,sans-serif}
main{max-width:67rem;margin:auto;padding:clamp(1rem,6vw,4rem)}
h1,h2,p{margin-block-start:0}
h1{font-size:clamp(2rem,8vw,4rem);letter-spacing:-.055em;line-height:1.02;margin-block-end:.65rem}
h2{font-size:1.17rem;margin-block-end:.45rem}
p{margin-block-end:1rem}
small,.muted{color:var(--muted)}
.eyebrow{margin-bottom:.7rem;color:var(--ink);font:700 .79rem/1.4 ui-monospace,monospace;letter-spacing:.12em}
.panel{border:1px solid var(--line);border-radius:1rem;padding:clamp(1rem,3vw,1.55rem);
background:var(--panel);min-width:0}
.gate{display:grid;grid-template-columns:1fr auto;gap:1rem;margin-block:2rem;align-items:start}
.badge{display:inline-block;color:var(--hold);border:1px solid #9f7c57;border-radius:999px;
padding:.3rem .65rem;white-space:nowrap}
.metrics{display:flex;flex-wrap:wrap;gap:.85rem 1.45rem;padding:0;margin:.7rem 0 0;list-style:none;color:var(--muted)}
.metrics strong{color:var(--text);font-variant-numeric:tabular-nums}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr));gap:.85rem}
.card dl{margin:.8rem 0 0}
.card dt{color:var(--muted);font-size:.86rem;margin-top:.4rem}
.card dd{margin:0}
details{margin-top:1rem;color:var(--muted)}
summary{cursor:pointer}
summary:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.8rem;color:var(--text)}
footer{margin-block-start:1.6rem;color:var(--muted);font-size:.92rem}
@media(max-width:29rem){.gate{grid-template-columns:1fr}.badge{justify-self:start;grid-row:1}}
"""


def unique_pairs(pairs):
    fields = {}
    for name, value in pairs:
        if name in fields:
            raise ValueError("duplicate field")
        fields[name] = value
    return fields


def load(path):
    """Accept the v1 display contract; do not infer or recompute a gate."""

    with path.open("rb") as stream:
        content = stream.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError("receipt oversized")
    record = json.loads(content.decode("utf-8"), object_pairs_hook=unique_pairs)
    if not isinstance(record, dict) or record.get("schema") != SCHEMA:
        raise ValueError("unsupported receipt schema")
    if record.get("gate") != "fail" or type(record.get("gate_exit")) is not int or record["gate_exit"] != 1:
        raise ValueError("expected a blocked Decision Delta receipt")
    for field in ("matched", "changed"):
        if type(record.get(field)) is not int or not 0 <= record[field] <= 2**63 - 1:
            raise ValueError("invalid count")
    if record.get("operator_queue") not in QUEUES or record.get("advisory_status") not in STATUSES:
        raise ValueError("invalid reviewer route")
    queue = record.get("advisory_queue")
    if "advisory_queue" not in record or (queue is not None and queue not in QUEUES):
        raise ValueError("invalid advisory route")
    rows = record.get("blocked_transitions")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 20:
        raise ValueError("invalid transition list")
    for row in rows:
        if not isinstance(row, dict) or row.get("blocked") is not True:
            raise ValueError("expected a blocked transition")
        if type(row.get("count")) is not int or not 1 <= row["count"] <= 2**63 - 1:
            raise ValueError("invalid transition count")
        for field in ("from", "to"):
            if not isinstance(row.get(field), str) or not 1 <= len(row[field]) <= 120 or not row[field].isprintable():
                raise ValueError("invalid transition label")
    return {
        "schema": SCHEMA,
        "gate": record["gate"],
        "gate_exit": record["gate_exit"],
        "matched": record["matched"],
        "changed": record["changed"],
        "blocked_transitions": [
            {k: row[k] for k in ("from", "to", "count", "blocked")} for row in rows
        ],
        "operator_queue": record["operator_queue"],
        "advisory_queue": record["advisory_queue"],
        "advisory_status": record["advisory_status"],
    }


def render(receipts):
    first = receipts[0]
    gate_fields = ("gate", "gate_exit", "matched", "changed", "blocked_transitions", "operator_queue")
    for record in receipts[1:]:
        if any(record[key] != first[key] for key in gate_fields):
            raise ValueError("receipts do not share the same gate and operator route")
    transitions = "".join(
        f"<li><span>{escape(row['from'])} → {escape(row['to'])}</span> "
        f"<strong>×{row['count']}</strong></li>"
        for row in first["blocked_transitions"]
    )
    cards = []
    for record in receipts:
        status = STATUSES[record["advisory_status"]]
        queue = QUEUES[record["advisory_queue"]] if record["advisory_queue"] else "No recommendation"
        source = escape(json.dumps(record, indent=2, ensure_ascii=False))
        cards.append(f"""<article class="panel card"><h2>{status}</h2>
<dl><dt>Jev recommendation</dt><dd>{queue}</dd>
<dt>Declared reviewer route</dt><dd>{QUEUES[record['operator_queue']]}</dd></dl>
<details><summary>View receipt JSON</summary><pre>{source}</pre></details></article>""")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Review handoff | Decision Delta + Jev</title><style>{STYLES}</style></head>
<body><main>
<p class="eyebrow">DECISION DELTA + JEV / OFFLINE REPLAY</p>
<h1>A blocked decision stays blocked.</h1>
<p class="muted">The gate decides whether the comparison passes. Jev can suggest who should look next.</p>
<section class="panel gate" aria-labelledby="gate">
<div><p class="eyebrow">01 / DETERMINISTIC GATE</p><h2 id="gate">Decision Delta</h2>
<ul class="metrics"><li><strong>{first['matched']}</strong> matched</li>
<li><strong>{first['changed']}</strong> changed</li></ul>
<ul class="metrics" aria-label="Blocked transitions">{transitions}</ul></div>
<span class="badge">Blocked · exit {first['gate_exit']}</span>
</section>
<p class="eyebrow">02 / OPTIONAL REVIEW ROUTING</p>
<div class="cards">{''.join(cards)}</div>
<footer>Fictional receipts, not new model runs. This file displays the receipts;
it never makes a gate decision or sends work to a queue.</footer>
</main></body></html>
"""


def replay_fictional():
    """Produce view receipts using the actual offline handoff CLI."""
    here = Path(__file__).resolve().parent
    receipts = []
    with tempfile.TemporaryDirectory() as workspace:
        for filename in ("agree.json", "disagree.json", None):
            args = [sys.executable, "-B", "-S", str(here / "review.py"), str(here / "fictional-delta.json")]
            if filename is not None:
                args += ["--reply", str(here / filename)]
            result = subprocess.run(args, capture_output=True, check=False, timeout=10)
            if result.returncode != 1 or result.stderr or not result.stdout:
                raise ValueError("fictional handoff did not produce a blocked receipt")
            receipt = Path(workspace) / "receipt.json"
            receipt.write_bytes(result.stdout)
            receipts.append(load(receipt))
    return receipts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", type=Path, nargs="*")
    parser.add_argument("--fictional", action="store_true", help="replay the included example")
    args = parser.parse_args()
    if args.fictional == bool(args.receipts):
        parser.error("give one or more receipts, or use --fictional")
    if len(args.receipts) > 5:
        parser.error("at most five receipts per comparison")
    try:
        page = render(replay_fictional() if args.fictional else [load(path) for path in args.receipts])
    except (ValueError, TypeError, OSError, RecursionError, subprocess.SubprocessError):
        print("review viewer: invalid, incompatible, or unreadable receipt", file=sys.stderr)
        return 2
    # The generated HTML is always UTF-8, independent of console locale.
    sys.stdout.buffer.write(page.encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
