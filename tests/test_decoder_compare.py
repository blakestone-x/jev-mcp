"""Verify the paired cohort using the real dependency-free command."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import cast

import pytest

from jev_mcp import decoder_compare

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples" / "paired"
NEMO, MOONSHINE, REFS = (FIXTURES / f"{name}.jsonl" for name in ("nemo", "moonshine", "references"))


def run(
    nemo: Path = NEMO, moonshine: Path = MOONSHINE, refs: Path = REFS, *, expected: str | None = None,
    slice_manifest: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    extra = () if expected is None else ("--expected-saved-candidates", expected)
    if slice_manifest is not None:
        extra += ("--slice-manifest", str(slice_manifest))
    return subprocess.run([sys.executable, "-S", "-m", "jev_mcp.decoder_compare",
                           "--nemo", str(nemo), "--moonshine", str(moonshine), "--references", str(refs), *extra],
                          cwd=ROOT, capture_output=True, text=True, timeout=10)


def test_paired_demo_keeps_switches_visible_even_when_total_edits_tie() -> None:
    result = run()
    assert result.returncode == 0 and result.stderr == ""
    assert run().stdout == result.stdout
    report = json.loads(result.stdout)
    assert report["schema"] == "jev-decoder-compare/v1" and report["utterances"] == 3
    assert report["nemo"]["acoustic_top1"] == report["moonshine"]["acoustic_top1"] == {
        "edits": 2, "reference_words": 6, "wer": 1/3,
    }
    assert report["nemo"]["closed_set_oracle"] == {"edits": 0, "reference_words": 6, "wer": 0}
    assert report["moonshine"]["closed_set_oracle"] == {"edits": 1, "reference_words": 6, "wer": 1/6}
    assert report["top1_pairs"] == {"nemo_fewer": 1, "moonshine_fewer": 1, "tied": 1}
    assert report["oracle_pairs"] == {"nemo_fewer": 1, "moonshine_fewer": 0, "tied": 2}
    outcomes = report["outcomes"]
    assert [row["utterance_id"] for row in outcomes] == ["bell-01", "box-02", "wind-03"]
    assert [row["reference_words"] for row in outcomes] == [2, 3, 1]
    assert outcomes[1]["nemo"] == {"candidate_count": 1, "acoustic_top1_edits": 0, "closed_set_oracle_edits": 0}
    assert outcomes[1]["moonshine"] == {"candidate_count": 2, "acoustic_top1_edits": 1, "closed_set_oracle_edits": 1}
    assert report["source"]["nemo"]["beams_sha256"] == hashlib.sha256(NEMO.read_bytes()).hexdigest()
    assert report["source"]["moonshine"]["export_sha256"] == hashlib.sha256(MOONSHINE.read_bytes()).hexdigest()
    assert report["references_sha256"] == hashlib.sha256(REFS.read_bytes()).hexdigest()
    assert all(s not in result.stdout for s in ("Morning", "blue box", "MANIFEST_COPY_NOT_REFERENCE",
                                               "audio_filepath", "raw_score", "sequence_score", "acoustic_score"))


def test_viewer_fictional_report_matches_the_paired_cli() -> None:
    html = (FIXTURES / "evidence.html").read_text(encoding="utf-8")
    embedded = html.split('<script id="sample" type="application/json">', 1)[1].split("</script>", 1)[0]
    result = run()
    assert result.returncode == 0, result.stderr
    assert json.loads(embedded) == json.loads(result.stdout)


def test_viewer_fictional_slices_match_the_real_cli() -> None:
    html = (FIXTURES / "evidence.html").read_text(encoding="utf-8")
    embedded = html.split('<script id="sample-slices" type="application/json">\n', 1)[1].split("</script>", 1)[0]
    result = run(slice_manifest=FIXTURES / "slices.jsonl")
    assert result.returncode == 0, result.stderr
    assert embedded == result.stdout


def test_viewer_fictional_rerun_matches_real_cli_and_preserves_the_comparison() -> None:
    html = (FIXTURES / "evidence.html").read_text(encoding="utf-8")
    rendered = html.split('<script id="sample-rerun" type="application/json">\n', 1)[1].split("</script>", 1)[0]
    original = run()
    rerun = run(moonshine=FIXTURES / "moonshine-rerun.jsonl")
    assert original.returncode == rerun.returncode == 0
    assert rendered == rerun.stdout
    first, second = json.loads(original.stdout), json.loads(rerun.stdout)
    assert first["references_sha256"] == second["references_sha256"] == hashlib.sha256(REFS.read_bytes()).hexdigest()
    assert first["source"]["nemo"] == second["source"]["nemo"]
    assert first["source"]["moonshine"]["export_sha256"] != second["source"]["moonshine"]["export_sha256"]
    for report in (first, second):
        assert report["moonshine"]["acoustic_top1"] == {"edits": 2, "reference_words": 6, "wer": 1 / 3}

    def row_values(report: decoder_compare.Comparison) -> list[tuple[str, int, int]]:
        return [(row["utterance_id"], row["moonshine"]["acoustic_top1_edits"], row["moonshine"]["candidate_count"])
                for row in report["outcomes"]]

    assert row_values(first) == [("bell-01", 0, 2), ("box-02", 1, 2), ("wind-03", 1, 2)]
    assert row_values(second) == [("bell-01", 1, 2), ("box-02", 1, 2), ("wind-03", 0, 3)]
    assert [row["nemo"] for row in first["outcomes"]] == [row["nemo"] for row in second["outcomes"]]


def test_row_permutations_change_only_source_hashes(tmp_path: Path) -> None:
    paths = [tmp_path / f"{index}.jsonl" for index in range(3)]
    for path, original in zip(paths, (NEMO, MOONSHINE, REFS), strict=True):
        path.write_bytes(b"\n".join(reversed(original.read_bytes().splitlines())) + b"\n")
    original = run()
    permuted = run(*paths)
    assert original.returncode == permuted.returncode == 0
    before, after = json.loads(original.stdout), json.loads(permuted.stdout)
    assert before.pop("source") != after.pop("source")
    assert before.pop("references_sha256") != after.pop("references_sha256")
    assert before == after


def test_both_arms_match_the_independent_existing_cli_reports() -> None:
    result = run()
    assert result.returncode == 0, result.stderr
    paired = json.loads(result.stdout)
    for arm, cli, source in (("nemo", "nemo_beams", NEMO), ("moonshine", "moonshine_beams", MOONSHINE)):
        single = subprocess.run([sys.executable, "-S", "-m", f"jev_mcp.{cli}", str(source),
                                 "--references", str(REFS)], cwd=ROOT, capture_output=True, text=True, check=True)
        report = json.loads(single.stdout)
        for metric in ("acoustic_top1", "closed_set_oracle"):
            assert report[metric] == paired[arm][metric]
        outcomes = {row["utterance_id"]: row for row in report["outcomes"]}
        for row in paired["outcomes"]:
            existing = outcomes[row["utterance_id"]]
            assert existing["reference_words"] == row["reference_words"]
            for key in ("acoustic_top1_edits", "closed_set_oracle_edits"):
                assert existing[key] == row[arm][key]


def test_join_never_scores_intersection_or_accepts_same_length_wrong_ids(tmp_path: Path) -> None:
    n = NEMO.read_bytes()
    m = MOONSHINE.read_bytes()
    r = REFS.read_bytes()
    path = tmp_path / "PRIVATE_PATH.jsonl"
    for mode, body, expected in (
        ("nemo", n.splitlines()[0], "NeMo: 2 missing IDs, 0 extra IDs"),
        ("moonshine", m.replace(b"wind-03", b"private-case"), "Moonshine: 1 missing IDs, 1 extra IDs"),
        ("references", r.replace(b"wind-03", b"private-case"), "NeMo: 1 missing IDs, 1 extra IDs; Moonshine"),
        ("references", b"", "References: JSONL has no records"),
    ):
        path.write_bytes(body)
        args = {"nemo": NEMO, "moonshine": MOONSHINE, "refs": REFS}
        args["refs" if mode == "references" else mode] = path
        result = run(args["nemo"], args["moonshine"], args["refs"])
        assert result.returncode == 2 and result.stdout == "" and expected in result.stderr
        assert "PRIVATE_PATH" not in result.stderr and "private-case" not in result.stderr


def test_invalid_reference_or_incomplete_adapter_blocks_whole_report(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE_PATH.jsonl"
    original = cast(dict[str, object], json.loads(REFS.read_bytes().splitlines()[0]))
    malformed = [
        json.dumps({**original, "reference": " "}).encode(),
        json.dumps({**original, "neither": "PRIVATE_REFERENCE"}).encode(),
        REFS.read_bytes() + REFS.read_bytes().splitlines()[0],
    ]
    for bad in malformed:
        path.write_bytes(bad)
        result = run(refs=path)
        assert result.returncode == 2 and result.stdout == "" and "References:" in result.stderr
        assert "PRIVATE" not in result.stderr
    path.write_bytes(MOONSHINE.read_bytes().replace(b'["eos","eos"]', b'["eos","unknown"]', 1))
    result = run(moonshine=path)
    assert result.returncode == 2 and result.stdout == "" and "no complete-beam v1 baseline" in result.stderr
    path.write_bytes(NEMO.read_bytes().replace(b'"beams":[', b'"not-a-beam-list":[', 1))
    result = run(nemo=path)
    assert result.returncode == 2 and result.stdout == "" and "NeMo: manifest line 1: missing beams" in result.stderr


def test_fixed_saved_depth_rejects_the_existing_unequal_depth_fixture() -> None:
    assert run().returncode == 0
    result = run(expected="2")
    assert result.returncode == 2 and not result.stdout
    assert "NeMo: 1 below, 0 above" in result.stderr
    assert not any(s in result.stderr for s in ("Moonshine:", "box-02", "blue box"))
    over = run(expected="1")
    assert over.returncode == 2 and not over.stdout
    assert "NeMo: 0 below, 2 above; Moonshine: 0 below, 3 above" in over.stderr


def test_fixed_depth_pass_keeps_the_report_identical(tmp_path: Path) -> None:
    path = tmp_path / "existing-demo"
    subprocess.run([sys.executable, "-B", "-S", ROOT / "examples/pair-audio/make_demo.py", path, "--with-comparison"],
                   cwd=ROOT, capture_output=True, check=True, timeout=15)
    sources = (path / "nemo-beams.jsonl", path / "moonshine-beams.jsonl", path / "references.jsonl")
    old = run(*sources)
    new = run(*sources, expected="1")
    assert old.returncode == 0 and (new.returncode, new.stdout, new.stderr) == (0, old.stdout, "")


@pytest.mark.parametrize("k", ["SECRET", "0", "33", "2.0", "９"])
def test_invalid_expected_depth_does_not_echo_argument(k: str) -> None:
    result = run(expected=k)
    assert result.returncode == 2 and not result.stdout
    assert "expected an integer from 1 to 32" in result.stderr and k not in result.stderr.splitlines()[-1]


def test_fixed_depth_refuses_before_the_edit_scorer(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_scoring(*_args: object) -> None:
        pytest.fail("wrong saved depth must stop before scoring")

    monkeypatch.setattr(decoder_compare, "score", no_scoring)
    with pytest.raises(ValueError, match="NeMo: 1 below"):
        decoder_compare.compare(NEMO, MOONSHINE, REFS, expected_saved_candidates=2)


def test_declared_slices_expose_opposite_outcomes_under_a_tie(tmp_path: Path) -> None:
    manifest = FIXTURES / "slices.jsonl"
    result = run(slice_manifest=manifest)
    assert (result.returncode, result.stderr) == (0, "")
    report = json.loads(result.stdout)
    assert report["schema"] == "jev-decoder-slices/v1"
    assert report["slice_manifest_sha256"] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert "outcomes" not in report
    assert not any(key in result.stdout for key in ("utterance_id", "bell-01", "box-02", "wind-03", "blue box"))
    old = json.loads(run().stdout)
    assert report["overall"] == {key: old[key] for key in ("utterances", "nemo", "moonshine", "top1_pairs",
                                                          "oracle_pairs")}
    assert [row["slice"] for row in report["slices"]] == ["objects", "signals"]
    objects, signals = report["slices"]
    for row, n, m, count in ((objects, 0, 1, 1), (signals, 2, 1, 2)):
        assert row["utterances"] == count
        assert row["nemo"]["acoustic_top1"] == {"edits": n, "reference_words": 3, "wer": n / 3}
        assert row["moonshine"]["acoustic_top1"] == {"edits": m, "reference_words": 3, "wer": m / 3}
    assert objects["top1_pairs"] == {"nemo_fewer": 1, "moonshine_fewer": 0, "tied": 0}
    assert signals["top1_pairs"] == {"nemo_fewer": 0, "moonshine_fewer": 1, "tied": 1}
    for arm in ("nemo", "moonshine"):
        for metric in ("acoustic_top1", "closed_set_oracle"):
            for key in ("edits", "reference_words"):
                assert sum(row[arm][metric][key] for row in report["slices"]) == old[arm][metric][key]
    for metric in ("top1_pairs", "oracle_pairs"):
        for key in ("nemo_fewer", "moonshine_fewer", "tied"):
            assert sum(row[metric][key] for row in report["slices"]) == old[metric][key]
    reordered = tmp_path / "permuted.jsonl"
    reordered.write_bytes(b"\n".join(reversed(manifest.read_bytes().splitlines())) + b"\n")
    other = run(slice_manifest=reordered)
    assert other.returncode == 0
    permuted = json.loads(other.stdout)
    assert report.pop("slice_manifest_sha256") != permuted.pop("slice_manifest_sha256")
    assert report == permuted


def test_slices_refuse_bad_or_incomplete_partition_without_echo(tmp_path: Path) -> None:
    rows = (FIXTURES / "slices.jsonl").read_bytes().splitlines()
    path = tmp_path / "PRIVATE_PATH.jsonl"
    for content in (
        [],
        rows[:-1],
        rows + rows[:1],
        rows + [b'{"utterance_id":"private-case","slice":"signals"}'],
        rows[:2] + [rows[2].replace(b"wind-03", b"private-case")],
        rows[:2] + [rows[2].replace(b"signals", b"")],
        rows[:2] + [rows[2].replace(b"signals", b"PRIVATE\\nNOTE")],
        rows[:2] + [rows[2].replace(b"signals", b"pri\\u00e9")],
        rows[:2] + [b'{"utterance_id":"wind-03","slice":"signals","note":"PRIVATE"}'],
    ):
        path.write_bytes(b"\n".join(content))
        result = run(slice_manifest=path)
        assert result.returncode == 2 and not result.stdout
        assert "PRIVATE" not in result.stderr and "private-case" not in result.stderr
    path.write_bytes(b"\n".join(rows))
    # A partition does not supersede the fixed-depth guard.
    result = run(expected="2", slice_manifest=path)
    assert result.returncode == 2 and not result.stdout and "expected exactly 2" in result.stderr
