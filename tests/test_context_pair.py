"""Exercise paired replay against the fictional preflight and both frozen trials."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest

from examples.paired import context_pair_demo as demo
from jev_mcp._context_pair import compare
from jev_mcp.pair_audio import bind


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    root = tmp_path / "PRIVATE"
    demo.build(root)
    return root


def cli(root: Path | None, *args: str | Path, status: int = 0) -> bytes:
    entry = [demo.__file__] if root is None else [
        "-m", "jev_mcp.context_pair", "--root", root, "--preflight", root / "preflight.json",
    ]
    result = subprocess.run([sys.executable, "-B", "-S", *entry, *args], cwd=Path(__file__).resolve().parents[1],
                            capture_output=True, timeout=30)
    assert result.returncode == status, result.stderr
    assert bool(result.stderr) == (status == 2)
    if status:
        assert not result.stdout
    # Only the fictional explorer intentionally illustrates the candidate text.
    hidden = [b"PRIVATE", b"box-02", b"wind-03", b"weather station", b"Traceback"]
    if root is not None or args != ("--explore",):
        hidden.extend((b"Quiet.", b"blue box"))
    for marker in hidden:
        assert marker not in result.stdout + result.stderr
    return result.stdout


def test_demo_cli_and_api_replay_the_bound_inputs(bundle: Path) -> None:
    report = json.loads(cli(bundle))
    assert report == json.loads(cli(None)) == compare(bundle, bundle / "preflight.json")
    assert report["schema"] == "jev-context-pair/v1"
    assert (report["cases"], report["reference_words"]) == (3, 6)
    for name in ("references", "plan"):
        assert report[f"{name}_sha256"] == sha256((bundle / f"{name}.jsonl").read_bytes()).hexdigest()
    binding = bind(bundle / "nemo", bundle / "moonshine", bundle / "nemo-beams.jsonl", bundle / "moonshine-beams.jsonl")
    assert report["binding_sha256"] == binding["binding_sha256"]
    assert report["nemo"]["singletons"] == 1
    for arm, edits in (("nemo", 0), ("moonshine", 2)):
        trial = report[arm]
        assert trial["guard_mode"] == "rank_only" and trial["cases"] == 3
        assert trial["neutral"]["with_top1_fallback"]["edits"] == 2
        assert trial["prior"]["with_top1_fallback"]["edits"] == edits


def test_html_is_counts_only_and_never_overwrites(bundle: Path) -> None:
    dest = bundle / "report.html"
    html = cli(bundle, "--html")
    assert not cli(bundle, "--html", "--output", dest)
    cli(bundle, "--output", dest, status=2)
    assert dest.read_bytes() == html
    for raw, label in ((html, "Recorded replies"), (cli(None, "--html"), "Synthetic demo")):
        text = " ".join(re.sub(r"<[^>]*>", " ", raw.decode()).split())
        assert label in text and "Prior 0 2" in text and "Helped 2 1" in text
        assert not re.search(rb"<script|https?://|[0-9a-f]{64}", raw)


def test_drift_blocks_output_even_when_both_wav_manifests_agree(bundle: Path) -> None:
    dest = bundle / "result.json"
    replies = (bundle / "moonshine-replies.jsonl").read_bytes().splitlines(keepends=True)
    first = json.loads(replies[0])
    first["packet_sha256"] = json.loads(replies[1])["packet_sha256"]
    for name, replacement in (
        ("references.jsonl", None), ("plan.jsonl", None), ("nemo-beams.jsonl", None),
        ("nemo-receipt.json", (bundle / "moonshine-receipt.json").read_bytes()),
        ("moonshine-replies.jsonl", json.dumps(first).encode() + b"\n" + b"".join(replies[1:])),
    ):
        path = bundle / name
        original = path.read_bytes()
        path.write_bytes(b" " + original if replacement is None else replacement)
        cli(bundle, "--output", dest, status=2)
        assert not dest.exists()
        path.write_bytes(original)
    for arm in ("nemo", "moonshine"):
        wav = bundle / arm / "wind-03.wav"
        manifest = bundle / arm / "audio.jsonl"
        before = wav.read_bytes()
        after = before[:-1] + b"\x01"
        wav.write_bytes(after)
        manifest.write_bytes(manifest.read_bytes().replace(sha256(before).hexdigest().encode(),
                                                           sha256(after).hexdigest().encode()))
        cli(bundle, "--html", status=2)
    # The substituted pair is internally valid; the earlier preflight is what rules it out.
    bind(bundle / "nemo", bundle / "moonshine", bundle / "nemo-beams.jsonl", bundle / "moonshine-beams.jsonl")


def test_html_surfaces_failed_replies_even_when_fallback_ties(bundle: Path) -> None:
    for arm in ("nemo", "moonshine"):
        path = bundle / f"{arm}-replies.jsonl"
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        for row in rows:
            row["choice_response"] = {"ok": False, "error": "PRIVATE failure"}
        path.write_bytes(b"".join(json.dumps(row).encode() + b"\n" for row in rows))
    text = " ".join(re.sub(r"<[^>]*>", " ", cli(bundle, "--html").decode()).split())
    assert "Tied 3 3" in text
    matched = json.loads(cli(bundle, "--matched"))["matched"]
    assert matched["effects"]["same"]["same"] == 3
    assert matched["prior"] == {"nemo_better": 1, "moonshine_better": 1, "tied": 1}
    assert "Application failures: 10 of 10 replies" in text
    assert text.count("Failures 2 3") == text.count("Abstentions 0 0") == 2


def test_matched_clips_include_singletons_and_compare_final_prior_edits(bundle: Path) -> None:
    report = json.loads(cli(bundle, "--matched", "--require-complete"))
    assert report == json.loads(cli(None, "--matched"))
    assert report.pop("matched") == {
        "effects": {
            "better": {"better": 1, "same": 0, "worse": 1},
            "same": {"better": 0, "same": 1, "worse": 0},
            "worse": {"better": 0, "same": 0, "worse": 0},
        },
        "prior": {"nemo_better": 2, "moonshine_better": 0, "tied": 1},
    }
    assert report == json.loads(cli(bundle))
    for root in (None, bundle):
        html = cli(root, "--html", "--matched")
        text = " ".join(re.sub(r"<[^>]*>", " ", html.decode()).split())
        assert "Better 1 0 1" in text and "NeMo better 2 Tied 1 Moonshine better 0" in text
        cli(root, "--matched", "--matched", status=2)
    cli(bundle, "--require-complete", "--require-complete", status=2)
    cli(None, "--require-complete", status=2)

    # Reverse the wind decisions only for NeMo: now its neutral picks correctly
    # and its prior falls back to the wrong word. Also scramble recording order.
    path = bundle / "nemo-replies.jsonl"
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    a, b = [row for row in rows if row["utterance_id"] == "wind-03"]
    a["choice_response"], b["choice_response"] = b["choice_response"], a["choice_response"]
    path.write_bytes(b"".join(json.dumps(row).encode() + b"\n" for row in reversed(rows)))
    matched = json.loads(cli(bundle, "--matched"))["matched"]
    assert matched["effects"]["worse"]["better"] == 1
    assert matched["prior"] == {"nemo_better": 2, "moonshine_better": 1, "tied": 0}


def test_complete_gate_rejects_one_failed_reply_in_any_arm_before_writing(bundle: Path) -> None:
    dest = bundle / "report.html"
    for decoder in ("nemo", "moonshine"):
        path = bundle / f"{decoder}-replies.jsonl"
        original = path.read_bytes()
        for arm in ("neutral", "prior"):
            rows = [json.loads(line) for line in original.splitlines()]
            wind = next(row for row in rows if row["arm"] == arm and row["utterance_id"] == "wind-03")
            for response in ({"ok": False, "error": "PRIVATE failure"}, {"ok": False}):
                wind["choice_response"] = response
                path.write_bytes(b"".join(json.dumps(row).encode() + b"\n" for row in rows))
                if "error" in response:
                    report = json.loads(cli(bundle))
                    assert report[decoder][arm]["coverage"]["completed_application_failure"] == 1
                cli(bundle, "--require-complete", "--matched", "--html", "--output", dest, status=2)
                assert not dest.exists()
        path.write_bytes(original)


def test_explorer_embeds_all_four_offline_cue_combinations(tmp_path: Path) -> None:
    html = cli(None, "--explore").decode("utf-8")
    assert html.lower().startswith("<!doctype html>")
    assert not re.search(r"<script|https?://|[0-9a-f]{64}", html, re.I)
    assert set(re.findall(r'<input[^>]*id="([^"]+)"[^>]*checked', html)) == {"weather", "ringing"}
    panels = re.findall(r'<article class="([^"]+)">(.*?)</article>', html, re.S)
    assert len(panels) == 4
    # Cell order is NeMo then Moonshine. With both cues, Moonshine breaks even
    # because the wind improvement and the bell regression cancel out.
    expected = {
        "neither": (2, 2, 0, 0, 0, 0),
        "weather-only": (1, 1, 1, 1, 0, 0),
        "ringing-only": (1, 3, 1, 0, 0, 1),
        "both": (0, 2, 2, 1, 0, 1),
    }
    assert set(dict(panels)) == expected.keys()
    for state, body in panels:
        rows = dict(re.findall(r'<tr class="([^"]+)">(.*?)</tr>', body, re.S))
        keys = ("neutral", "prior", "help", "hurt")
        values = [int(n) for key in keys for n in re.findall(r"<td>(\d+)</td>", rows[key])]
        assert values == [2, 2, *expected[state]]
    dest = tmp_path / "PRIVATE.html"
    assert not cli(None, "--explore", "--output", dest)
    assert dest.read_bytes() == html.encode("utf-8")
    dest.write_bytes(b"keep")
    cli(None, "--explore", "--output", dest, status=2)
    assert dest.read_bytes() == b"keep"


def test_explorer_is_a_standalone_demo_mode() -> None:
    for conflict in ("--explore", "--html", "--matched", "--require-complete"):
        cli(None, "--explore", conflict, status=2)
