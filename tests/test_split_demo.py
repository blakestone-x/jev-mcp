"""Run the documented synthetic two-split workflow and compare its actual held-out report."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "pair-audio"
DEMO = EXAMPLE / "replay_split.py"


def cli(directory: Path, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-BS", DEMO, *args], cwd=directory,
                          capture_output=True, timeout=20)


def test_example_works_from_a_clean_directory_and_only_scores_the_test_split(tmp_path: Path) -> None:
    result = cli(tmp_path)
    assert (result.returncode, result.stderr) == (0, b"")
    report = json.loads(result.stdout)
    assert report["schema"] == "jev-decoder-compare/v1"
    assert report["utterances"] == 2
    assert report["top1_pairs"] == {"nemo_fewer": 1, "moonshine_fewer": 1, "tied": 0}
    assert [row["utterance_id"] for row in report["outcomes"]] == ["test-bell", "test-drum"]
    for arm in ("nemo", "moonshine"):
        assert report[arm]["acoustic_top1"] == {"edits": 1, "reference_words": 4, "wer": 0.25}
        assert report[arm]["closed_set_oracle"] == {"edits": 0, "reference_words": 4, "wer": 0.0}
        assert all(row[arm]["candidate_count"] == 2 for row in report["outcomes"])
    assert list(tmp_path.iterdir()) == []
    assert not any(value in result.stdout for value in (b"Tin bowl", b"Frame drum", b"Wood block", b"dev-block"))
    target = tmp_path / "report.json"
    file_mode = cli(tmp_path, "--output", target.name)
    assert (file_mode.returncode, file_mode.stdout, file_mode.stderr) == (0, b"", b"")
    assert json.loads(target.read_bytes()) == report
    assert list(tmp_path.iterdir()) == [target]
    original = target.read_bytes()
    assert cli(tmp_path, "--output", target.name).returncode == 2
    assert target.read_bytes() == original


def test_viewer_embeds_the_actual_file_mode_held_out_report(tmp_path: Path) -> None:
    target = tmp_path / "held-out-report.json"
    result = cli(tmp_path, "--output", target)
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    page = (ROOT / "examples" / "paired" / "evidence.html").read_text(encoding="utf-8")
    marker = '<script id="sample-held-out" type="application/json">\n'
    embedded = page.split(marker, 1)[1].split("</script>", 1)[0]
    assert embedded.encode("utf-8") == target.read_bytes()


def test_renamed_dev_clip_is_refused_before_report(tmp_path: Path) -> None:
    target = tmp_path / "should-not-be-created.json"
    for output in ((), ("--output", target)):
        result = cli(tmp_path, "--reuse-dev-clip", *output)
        assert (result.returncode, result.stdout, target.exists()) == (2, b"", False)
        assert b"0 case IDs, 1 distinct exact WAV byte fingerprints, 0 declared groups" in result.stderr
    assert list(tmp_path.iterdir()) == []


def test_demo_report_matches_a_separate_standalone_bound_score_byte_for_byte(tmp_path: Path) -> None:
    data = tmp_path / "inputs"
    data.mkdir()
    program = (
        "import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); "
        "from replay_split import make_inputs; make_inputs(Path(sys.argv[2]))"
    )
    subprocess.run([sys.executable, "-BS", "-c", program, str(EXAMPLE), str(data)],
                   capture_output=True, check=True, timeout=15)
    dev, test = data / "dev", data / "test"

    def module(name: str, *arguments: str | Path) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run([sys.executable, "-BS", "-m", f"jev_mcp.{name}", *arguments],
                              cwd=ROOT, capture_output=True, timeout=15)

    split = module("split_preflight", "--dev-dir", dev, "--test-dir", test)
    assert split.returncode == 0, split.stderr
    strata = json.loads(split.stdout)
    assert strata["dev"]["preflight"]["audio"]["verified_cases"] == 1
    assert strata["test"]["preflight"]["audio"]["verified_cases"] == 2
    receipt = data / "test-preflight.json"
    receipt.write_text(json.dumps(strata["test"]["preflight"]), encoding="utf-8")
    standalone, demo = tmp_path / "direct.json", tmp_path / "demo.json"
    scored = module("decoder_compare", "--nemo", test / "nemo-beams.jsonl",
                    "--moonshine", test / "moonshine-beams.jsonl", "--references", test / "references.jsonl",
                    "--preflight", receipt, "--nemo-dir", test / "nemo", "--moonshine-dir", test / "moonshine",
                    "--expected-saved-candidates", "2", "--output", standalone)
    assert (scored.returncode, scored.stdout, scored.stderr) == (0, b"", b"")
    replay = cli(tmp_path, "--output", demo)
    assert (replay.returncode, replay.stdout, replay.stderr) == (0, b"", b"")
    assert demo.read_bytes() == standalone.read_bytes()
