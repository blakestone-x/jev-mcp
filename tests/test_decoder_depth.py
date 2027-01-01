"""Saved-rank oracle curves keep one cohort even when beam depths disagree."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from jev_mcp._depth_curve import depth_curve

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "paired"
NEMO, MOON, REFS = (DATA / name for name in ("nemo.jsonl", "moonshine.jsonl", "references.jsonl"))


def cli(
    *extra: str | Path, nemo: Path = NEMO, moon: Path = MOON, module: str = "decoder_depth", status: int = 0,
) -> bytes:
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", f"jev_mcp.{module}", "--nemo", nemo, "--moonshine", moon,
         "--references", REFS, *extra], cwd=ROOT, capture_output=True, timeout=10,
    )
    assert result.returncode == status, result.stderr
    assert bool(result.stderr) == (status == 2)
    if status:
        assert not result.stdout
    if module == "decoder_depth":
        for marker in (b"PRIVATE", b"wind-03", b"Quiet.", b"blue box", b"MANIFEST_COPY", b".wav", b"Traceback"):
            assert marker not in result.stdout + result.stderr
    return result.stdout


def test_paired_fixture_matches_default_compare_and_python_api() -> None:
    baseline = json.loads(cli(module="decoder_compare"))
    report = json.loads(cli())
    assert report == depth_curve(NEMO, MOON, REFS)
    assert report["schema"] == "jev-decoder-depth/v1"
    for key in ("source", "references_sha256", "utterances"):
        assert report[key] == baseline[key]
    first, last = report["rows"]
    assert (first["both_at_k"], last["both_at_k"]) == (3, 2)
    for arm in ("nemo", "moonshine"):
        top = baseline[arm]["acoustic_top1"]
        assert report["reference_words"] == top["reference_words"] == 6
        assert first[arm] == {"at_k": 3, "oracle_edits": top["edits"], "gained_edits": 0}
        assert last[arm]["oracle_edits"] == baseline[arm]["closed_set_oracle"]["edits"]


def test_disjoint_deep_lists_keep_duplicates_and_singleton_errors(tmp_path: Path) -> None:
    nemo, moon = tmp_path / "nemo.jsonl", tmp_path / "moon.jsonl"
    # NeMo's singleton is wrong; the wind answer is now behind a repeated rank.
    bell, box, wind = map(json.loads, NEMO.read_bytes().splitlines())
    box.update(pred_text="Open PRIVATE box.", beams=[["Open PRIVATE box.", -2]])
    wind["beams"].insert(1, ["Still.", -2])
    nemo.write_bytes(b"".join(json.dumps(row).encode() + b"\n" for row in (wind, box, bell)))
    # Moonshine reaches rank three on a different clip and first fixes it at four.
    rows = [json.loads(line) for line in MOON.read_bytes().splitlines()]
    rows[-1].update(num_return_sequences=4, decoded_sequences=["Open red box.", "Open box.", "Open box.",
                                                              "Open blue box."],
                    sequences_scores=[-1, -2, -2, -3], completion=["eos"] * 4)
    moon.write_bytes(b"".join(json.dumps(row).encode() + b"\n" for row in rows))
    report = json.loads(cli(nemo=nemo, moon=moon))
    assert (report["utterances"], report["reference_words"]) == (3, 6)
    curve = report["rows"]
    assert [(r["k"], r["both_at_k"]) for r in curve] == [(1, 3), (2, 2), (3, 0), (4, 0)]
    for arm, expected in (
        ("nemo", [(3, 3, 0), (2, 2, 1), (1, 1, 1), (0, 1, 0)]),
        ("moonshine", [(3, 2, 0), (3, 1, 1), (1, 1, 0), (1, 0, 1)]),
    ):
        assert [(r[arm]["at_k"], r[arm]["oracle_edits"], r[arm]["gained_edits"]) for r in curve] == expected


def test_html_and_new_file_only_after_complete_validation(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE.html"
    bad = tmp_path / "PRIVATE.jsonl"
    raw = MOON.read_bytes()
    for data in (raw.replace(b"wind-03", b"PRIVATE"), raw.replace(b'"eos"', b'"unknown"', 1)):
        bad.write_bytes(data)
        cli("--output", path, "--html", moon=bad, status=2)
        assert not path.exists()
    cli("--nemo", NEMO, status=2)
    html = cli("--html")
    assert b"6 reference words" in html and b"<script" not in html and b"sha256" not in html
    assert not cli("--html", "--output", path)
    cli("--output", path, status=2)
    assert path.read_bytes() == html
