"""Project only the fictional museum fixtures and their audited outcomes for display."""

import json
from pathlib import Path
from typing import Any

from jev_mcp import _caller_contrast, _field_support
from jev_mcp._field_io import read_object


def _fixture(name: str) -> dict[str, Any]:
    return read_object(Path(__file__).with_name(f"{name}.json"), name)


def _outcomes(report: dict[str, Any], key: str) -> dict[str, str]:
    return {row[key]: row["outcome"] for row in report["rows"]}


def _result(capture: dict[str, Any], field: str, outcome: str) -> dict[str, str]:
    return {"choice": capture["reply"]["answers"][field]["choice"], "outcome": outcome}


def build() -> dict[str, object]:
    case = _fixture("fictional")
    eager, careful = _fixture("eager"), _fixture("careful")
    eager_scores = _outcomes(_field_support.evaluate(case, eager), "field")
    careful_scores = _outcomes(_field_support.evaluate(case, careful), "field")
    fields = [
        {
            "field": key,
            "question": field["question"],
            "support": field["support"],
            "eager": _result(eager, key, eager_scores[key]),
            "careful": _result(careful, key, careful_scores[key]),
        }
        for key, field in case["fields"].items()
    ]

    turns = _fixture("turns")
    sticky, corrected = _fixture("sticky"), _fixture("corrected")
    sticky_scores = _outcomes(_caller_contrast.evaluate(turns, sticky), "scenario")
    corrected_scores = _outcomes(_caller_contrast.evaluate(turns, corrected), "scenario")
    scenarios: list[dict[str, object]] = []
    for name, outcome in sticky_scores.items():
        transcript = json.loads(sticky[name]["arguments"]["state"]["transcript"])
        scenarios.append({
            "scenario": name,
            "turns": [{"speaker": turn["speaker"], "text": turn["text"]} for turn in transcript],
            "sticky": _result(sticky[name], "decision", outcome),
            "corrected": _result(corrected[name], "decision", corrected_scores[name]),
        })
    return {"transcript": case["transcript"], "fields": fields, "scenarios": scenarios}
