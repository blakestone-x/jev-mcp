"""A GitHub walkthrough of the five fixed, fictional museum replays."""

from typing import Any

_TITLES = (
    "Link only reply 4",
    "Switch the link to reply 5",
    "Link both replies",
    "Link neither reply",
    "Link only reply 4 again, but check when it was spoken",
)


def _answer(row: dict[str, Any]) -> str:
    turn, reasons = row["turn"], row["reasons"]
    status = row["report"]["status"]
    replies = {item["offset"]: item for item in turn["replies"]}
    eligible = [n for n, reason in reasons.items() if reason == "eligible"]
    if status == "accepted":
        choice = replies[eligible[0]]["choice"]
        verdict = {"no": "matches", "yes": "contradicts"}[choice]
        return f"**Accepted: {choice}.** Reply {eligible[0]} {verdict} the reviewed booking."
    if status == "conflict":
        return "**Conflict.** The two answers disagree. The later one doesn’t automatically win."
    if status == "missing" and reasons[4] == "before_prompt":
        end = replies[4]["span_ms"][1]
        start = turn["prompt"]["span_ms"][0]
        return (f'**Missing.** The “{replies[4]["choice"]}” arrived late. It ended at **{end} ms**, '
                f'before the question began at **{start} ms**. The link alone was misleading.')
    if status == "missing":
        return "**Missing.** Both replies belong to another question. Leave this one unanswered."
    raise ValueError("unexpected museum replay")


def render(rows: list[dict[str, Any]]) -> str:
    events = rows[0]["turn"]["trace"]["events"]
    trace = "\n".join(
        f'| {event["offset"]} | {event["leg"]} | {event["text"]} |'
        for event in events if event["kind"] == "segment"
    )
    sections: list[str] = []
    for index, (title, row) in enumerate(zip(_TITLES, rows, strict=True)):
        tag = "<details open>" if index == 0 else "<details>"
        sections.append(f"{tag}\n<summary>{title}</summary>\n\n{_answer(row)}\n\n</details>")
    story = "\n\n".join(sections)
    return f"""# Which reply counts?

The front desk transfers a fictional museum call to the gallery.
After entry 3, the gallery asks: **“Would you like audio guides?”**

| Arrival | Desk | Reply |
| --- | --- | --- |
{trace}

Reply 3 arrived too early. Reply 6 came from the previous desk.
Try linking replies 4 and 5 to the question. The words never change.

{story}

These are scripted annotations, not proof of what anyone heard.
[Inspect the timed trace](consensus/timed-turn.json) or try the four link choices locally.
From the repository root, choose a new filename and open it in a browser:

```sh
python -B -S examples/field-support/turn_demo.py --output turn.html
```
"""
