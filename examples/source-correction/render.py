"""Render a validated saved handoff-revision report as one static HTML file."""

from __future__ import annotations

import argparse
import json
import re
import sys
from html import escape
from pathlib import Path
from typing import NamedTuple, NoReturn, cast

MAX_BYTES = 16_384
SCHEMA = "jev-handoff-revision-review/v1"
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
CHOICES = {"stage_proof": "Stage proof", "inspect_source": "Inspect source", "abstain": "Abstain"}
GROUPS = {
    "source_changed": ("Source changed", "A declared source changed. Recheck even if the advice is the same."),
    "advice_changed": ("Advice changed",
                       "Recorded advice changed on unchanged declared inputs. The report does not say why."),
    "no_recorded_change": ("No recorded change",
                           "Neither the declared input nor saved advice changed. This is not approval."),
}


class Row(NamedTuple):
    ident: str
    before: str
    after: str
    sources: list[str]
    reason: str


def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    output = dict(pairs)
    if len(output) != len(pairs):
        raise ValueError("duplicate JSON field")
    return output


def exact(value: object, fields: set[str]) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected JSON object")
    result = cast(dict[str, object], value)
    if result.keys() != fields:
        raise ValueError("unexpected report fields")
    return result


def ident(value: object) -> str:
    if not isinstance(value, str) or ID.fullmatch(value) is None:
        raise ValueError("invalid identifier")
    return value


def choice(value: object) -> str:
    if not isinstance(value, str) or value not in CHOICES:
        raise ValueError("invalid saved choice")
    return value


def validate(value: object) -> tuple[dict[str, int], list[Row]]:
    report = exact(value, {"schema", "mode", "counts", "handoffs"})
    if report["schema"] != SCHEMA or report["mode"] != "shadow_only":
        raise ValueError("unsupported report")
    totals = exact(report["counts"], set(GROUPS))
    actual = dict.fromkeys(GROUPS, 0)
    raw = report["handoffs"]
    if not isinstance(raw, list) or not 1 <= len(cast(list[object], raw)) <= 6:
        raise ValueError("invalid handoff count")
    rows: list[Row] = []
    previous = ""
    for value in cast(list[object], raw):
        fields = exact(value, {"id", "before_choice", "after_choice", "changed_sources",
                               "review_reason", "human_recheck_required"})
        key = ident(fields["id"])
        if key <= previous:
            raise ValueError("invalid row order or duplicate identifier")
        previous = key
        before, after = choice(fields["before_choice"]), choice(fields["after_choice"])
        sources = fields["changed_sources"]
        if not isinstance(sources, list) or len(cast(list[object], sources)) > 4:
            raise ValueError("invalid source list")
        changed = [ident(source) for source in cast(list[object], sources)]
        if changed != sorted(set(changed)):
            raise ValueError("invalid source order or duplicate source")
        reason = fields["review_reason"]
        if not isinstance(reason, str) or reason not in GROUPS:
            raise ValueError("invalid review reason")
        # Internal consistency only. No original source, request or policy is read.
        if ((reason == "source_changed") != bool(changed)
                or (not changed and ((reason == "advice_changed") != (before != after)))
                or fields["human_recheck_required"] is not (reason != "no_recorded_change")):
            raise ValueError("reason and recorded fields disagree")
        actual[reason] += 1
        rows.append(Row(key, before, after, changed, reason))
    if any(type(totals[key]) is not int or totals[key] != actual[key] for key in GROUPS):
        raise ValueError("summary disagrees with report rows")
    return actual, rows


TEMPLATE = Path(__file__).with_name("_evidence-template.html")


def render_row(row: Row) -> str:
    changed = row.reason != "no_recorded_change"
    badge = "Human recheck required" if changed else "No new recheck recorded"
    style = " recheck" if changed else ""
    sources = ", ".join(f'<code class="code">{escape(value)}</code>' for value in row.sources)
    advice = "Advice stayed the same." if row.before == row.after else "Advice also changed." if sources else ""
    details = (f'<p class="sources"><strong>Changed source IDs:</strong> {sources}</p>' if sources else "")
    if advice:
        details += f'<p class="caption">{advice}</p>'
    notes = f"  {details}\n" if details else ""
    return f"""<article class="row">
  <div class="row-head"><h3 class="code">{escape(row.ident)}</h3><span class="flag{style}">{badge}</span></div>
  <dl class="choices">
    <div><dt>Before suggestion</dt><dd>{CHOICES[row.before]}</dd></div>
    <div><dt>After suggestion</dt><dd>{CHOICES[row.after]}</dd></div>
  </dl>
{notes}</article>"""


def render(value: object) -> str:
    totals, rows = validate(value)
    index, sections = [], []
    for reason, (label, explanation) in GROUPS.items():
        anchor = reason.replace("_", "-")
        index.append(f'<a href="#{anchor}"><strong>{totals[reason]}</strong> {label}</a>')
        cards = "\n".join(render_row(row) for row in rows if row.reason == reason)
        sections.append(f"""<section class="panel" aria-labelledby="{anchor}">
  <h2 id="{anchor}" tabindex="-1">{label}</h2>
  <p class="caption">{explanation}</p>
  <div class="rows">{cards or '<p class="caption">No handoffs in this group.</p>'}</div>
</section>""")
    template = TEMPLATE.read_text(encoding="utf-8")
    if any(template.count(marker) != 1 for marker in ("<!--INDEX-->", "<!--GROUPS-->")):
        raise ValueError("invalid evidence template")
    return template.replace("<!--INDEX-->", "\n".join(index)).replace("<!--GROUPS-->", "\n".join(sections))


class LocalArguments(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        super().error("invalid arguments; use --help")


def main() -> int:
    parser = LocalArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("report", type=Path, nargs="?", help="bounded local report JSON; defaults to stdin")
    args = parser.parse_args()
    try:
        if args.report is None:
            data = sys.stdin.buffer.read(MAX_BYTES + 1)
        else:
            if not args.report.is_file():
                raise ValueError("expected local file")
            with args.report.open("rb") as stream:
                data = stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("report exceeds limit")
        saved: object = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
        html = render(saved).encode("utf-8")
    except (OSError, ValueError, RecursionError):
        print("INVALID: expected a bounded, consistent v1 handoff revision report", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(html)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
