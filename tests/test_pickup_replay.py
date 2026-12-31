"""Replay the fictional lending desk through its offline pickup CLI."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = Path("examples/lending-clarification")
WORLDS = ROOT / DEMO / "pickup-worlds.json"


def cli(*args: Path, cwd: Path = ROOT) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", DEMO / "replay_pickup.py", *args],
                          cwd=cwd, capture_output=True, timeout=20)


def rejected(result: subprocess.CompletedProcess[bytes]) -> None:
    assert (result.returncode, result.stdout) == (2, b"")
    assert result.stderr and b"PRIVATE" not in result.stderr and b"Traceback" not in result.stderr


def test_renewal_is_eligible_but_the_lookup_version_no_longer_matches() -> None:
    result = cli()
    assert (result.returncode, result.stderr) == (0, b"")
    assert json.loads(result.stdout) == {
        "schema": "jev-pickup-replay/v1",
        "eligible_worlds": 2,
        "worlds": [
            {"id": "unchanged", "eligible": True,
             "outcomes": {"unchecked": "completed", "hold": "held", "versioned": "completed"}},
            {"id": "withdrawn", "eligible": False,
             "outcomes": {"unchecked": "incorrect", "hold": "held", "versioned": "rejected"}},
            {"id": "renewed", "eligible": True,
             "outcomes": {"unchecked": "completed", "hold": "held", "versioned": "rejected"}},
        ],
        "policies": {
            "unchecked": {"completed": 2, "incorrect": 1, "held": 0, "rejected": 0},
            "hold": {"completed": 0, "incorrect": 0, "held": 3, "rejected": 0},
            "versioned": {"completed": 1, "incorrect": 0, "held": 0, "rejected": 2},
        },
    }


def test_scenario_uses_versions_not_world_names(tmp_path: Path) -> None:
    data = json.loads(WORLDS.read_bytes())
    data["worlds"] = [{"id": "unchanged", "version": 9, "eligible": True}]
    path = tmp_path / "alternate.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    result = cli(path)
    assert (result.returncode, result.stderr) == (0, b"")
    report = json.loads(result.stdout)
    assert report["eligible_worlds"] == 1
    assert report["worlds"][0]["outcomes"]["versioned"] == "rejected"


def test_bad_lookup_or_world_emits_no_partial_report(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE.json"
    for target, key, value in (
        ("lookup", "kit", "hdmi-kit"), ("lookup", "eligible", False), ("lookup", "version", True),
        ("withdrawn", "version", 6), ("withdrawn", "version", 7), ("withdrawn", "id", "unchanged"),
    ):
        data = json.loads(WORLDS.read_bytes())
        row = data["lookup"] if target == "lookup" else data["worlds"][1]
        row[key] = value
        path.write_text(json.dumps(data), encoding="utf-8")
        rejected(cli(path))
    path.write_bytes(WORLDS.read_bytes().replace(b'"kit":', b'"kit":"PRIVATE","kit":'))
    rejected(cli(path))


def test_replay_requires_the_recorded_question(tmp_path: Path) -> None:
    shutil.copytree(ROOT / "jev_mcp", tmp_path / "jev_mcp", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / DEMO, tmp_path / DEMO)
    assert cli(cwd=tmp_path).returncode == 0
    path = tmp_path / DEMO / "scripted-choice.json"
    saved = json.loads(path.read_bytes())
    saved["reply"]["answers"]["clarifier"]["choice"] = "ask-hdmi"
    path.write_text(json.dumps(saved), encoding="utf-8")
    rejected(cli(cwd=tmp_path))
