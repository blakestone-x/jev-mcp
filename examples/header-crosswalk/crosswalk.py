"""Review a fictional Table Schema header crosswalk without importing any rows."""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

SCHEMA = "jev-fictional-header-crosswalk/v1"
MAX_BYTES = 16 * 1024
TARGET_NAME = re.compile(r"[a-z][a-z0-9_]{0,31}")
TYPES = {"string", "integer", "number", "boolean", "date", "datetime", "time"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    data = {}
    for key, value in pairs:
        check(key not in data, "duplicate JSON field")
        data[key] = value
    return data


def reject_constant(_literal):
    raise ValueError("invalid JSON number")


def read(path):
    check(path.is_file(), "expected a local regular JSON file")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    check(len(data) <= MAX_BYTES, "JSON file exceeds 16 KiB")
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject_constant)


def text(value, limit):
    return (isinstance(value, str) and 0 < len(value) <= limit
            and value.isprintable() and value.strip() == value)


def fields(descriptor, *, canonical=False):
    check(isinstance(descriptor, dict) and set(descriptor) == {"fields"}, "expected a fields-only descriptor")
    rows = descriptor["fields"]
    check(isinstance(rows, list) and 1 <= len(rows) <= 16, "expected 1 to 16 fields")
    result = {}
    seen = set()
    for row in rows:
        check(isinstance(row, dict) and {"name", "type"} <= row.keys()
              and row.keys() <= {"name", "type", "description", "title"}, "unsupported field descriptor")
        name, kind = row["name"], row["type"]
        check(text(name, 64) and name.casefold() not in seen, "invalid or duplicate field name")
        check(isinstance(kind, str) and kind in TYPES, "unsupported field type")
        if canonical:
            check(TARGET_NAME.fullmatch(name) and name != "abstain", "invalid canonical field name")
        for key in ("title", "description"):
            check(key not in row or text(row[key], 160), "invalid field metadata")
        seen.add(name.casefold())
        result[name] = row
    return result


def plan(document):
    check(isinstance(document, dict) and set(document) == {"schema", "source", "target", "reviewed_candidates"}
          and document["schema"] == SCHEMA, "expected the fictional crosswalk format")
    source, target = fields(document["source"]), fields(document["target"], canonical=True)
    reviewed = document["reviewed_candidates"]
    check(isinstance(reviewed, dict) and reviewed.keys() <= source.keys() - target.keys(),
          "candidate lists belong only to non-exact source fields")
    exact_targets = source.keys() & target.keys()
    questions, rows = {}, []
    for index, (name, field) in enumerate(source.items(), 1):
        row = {"source": name, "status": "unmapped", "exact_target": None, "suggested_target": None}
        rows.append(row)
        if name in exact_targets:
            if field["type"] == target[name]["type"]:
                row.update(status="exact_metadata_match", exact_target=name)
            else:
                row.update(status="exact_name_type_mismatch")
        elif name in reviewed:
            candidates = reviewed[name]
            check(isinstance(candidates, list) and 1 <= len(candidates) <= 8
                  and all(isinstance(key, str) and key in target and key not in exact_targets
                          and target[key]["type"] == field["type"] for key in candidates)
                  and len(set(candidates)) == len(candidates), "invalid, reserved or type-mismatched candidate")
            key = f"column_{index}"
            row.update(status="pending_review", question=key)
            questions[key] = {
                "type": "choice",
                "instructions": {"task": "Suggest a canonical field for human review. Abstain if unclear.",
                                 "source_field": field},
                "criteria": {
                    **{item: target[item] for item in candidates},
                    "abstain": "The source field is too ambiguous to suggest a mapping.",
                },
            }
    return {"state": "Fictional tool-library field names and descriptions only.", "questions": questions}, rows


def report(request, rows, reply):
    questions = request["questions"]
    if reply is not None:
        check(isinstance(reply, dict) and reply.get("ok") is True, "expected a recorded successful application reply")
        answers = reply.get("answers")
        check(isinstance(answers, dict) and set(answers) == set(questions), "reply questions differ from request")
        for row in rows:
            key = row.get("question")
            if key is None:
                continue
            answer = answers[key]
            check(isinstance(answer, dict) and answer.get("type") == "choice", "expected a typed Choice answer")
            choice = answer.get("choice")
            check(isinstance(choice, str) and choice in questions[key]["criteria"], "choice not offered for its column")
            if choice == "abstain":
                row["status"] = "advisory_abstained"
            else:
                row.update(status="suggested_for_review", suggested_target=choice)
        counts = Counter(row["suggested_target"] for row in rows if row["suggested_target"] is not None)
        for row in rows:
            if counts[row["suggested_target"]] > 1:
                row["status"] = "suggestion_collision"
    return {"schema": "jev-fictional-header-crosswalk-review/v1", "advisory": "recorded" if reply else "not_supplied",
            "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("case", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--request", action="store_true", help="print Jev Choice arguments without calling the SDK")
    mode.add_argument("--reply", type=Path, help="use a saved application reply without calling the SDK")
    args = parser.parse_args()
    try:
        request, rows = plan(read(args.case))
        if args.request:
            check(request["questions"], "no unresolved fields with candidates")
            result = request
        else:
            reply = None
            if args.reply is not None:
                reply = read(args.reply)
                check(isinstance(reply, dict), "expected a recorded application reply object")
            result = report(request, rows, reply)
    except (OSError, UnicodeError, RecursionError, json.JSONDecodeError):
        print("INVALID: could not read bounded fictional JSON", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
