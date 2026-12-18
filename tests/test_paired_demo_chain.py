"""Run both offline receipts against the same generated fictional exports."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "examples" / "pair-audio" / "make_demo.py"


def _run(*args: str | Path) -> bytes:
    result = subprocess.run([sys.executable, "-S", *map(str, args)],
                            cwd=ROOT, capture_output=True, check=True, timeout=10)
    assert result.stderr == b""
    return result.stdout


def _artifacts(path: Path) -> dict[str, bytes]:
    return {leaf.relative_to(path).as_posix(): leaf.read_bytes()
            for leaf in path.rglob("*") if leaf.is_file()}


def test_opt_in_comparison_adds_only_separate_gold_to_existing_fixture(tmp_path: Path) -> None:
    prior, chain, default = (tmp_path / name for name in ("prior", "chain", "default"))
    _run(GENERATOR, prior, "--with-exports")
    _run(GENERATOR, chain, "--with-comparison")
    _run(GENERATOR, default)
    legacy, new, bare = _artifacts(prior), _artifacts(chain), _artifacts(default)
    reference = new.pop("references.jsonl")
    assert new == legacy
    assert set(new) - set(bare) == {"nemo-beams.jsonl", "moonshine-beams.jsonl"}
    assert {name: new[name] for name in bare} == bare
    assert [json.loads(row) for row in reference.splitlines()] == [
        {"utterance_id": "example-02", "reference": "Imaginary bell."},
        {"utterance_id": "example-01", "reference": "Fictional bell."},
    ]


def test_exact_export_digests_compose_but_not_across_changed_bytes(tmp_path: Path) -> None:
    chain = tmp_path / "chain"
    _run(GENERATOR, chain, "--with-comparison")
    nemo, moonshine, refs = (chain / name for name in ("nemo-beams.jsonl", "moonshine-beams.jsonl", "references.jsonl"))
    compare = ["-m", "jev_mcp.decoder_compare", "--nemo", nemo, "--moonshine", moonshine, "--references", refs]
    bind = ["-m", "jev_mcp.pair_audio", "--nemo-dir", chain / "nemo", "--moonshine-dir", chain / "moonshine",
            "--nemo-export", nemo, "--moonshine-export", moonshine]
    pair_bytes, bind_bytes = _run(*compare), _run(*bind)
    report, binding = json.loads(pair_bytes), json.loads(bind_bytes)
    assert report["schema"] == "jev-decoder-compare/v1" and binding["schema"] == "jev-pair-audio-bind/v1"
    assert report["utterances"] == binding["audio"]["verified_cases"] == 2
    assert binding["audio"]["verified_bytes_per_arm"] == 488
    assert report["source"]["nemo"]["beams_sha256"] == binding["exports"]["nemo"]["sha256"]
    assert report["source"]["moonshine"]["export_sha256"] == binding["exports"]["moonshine"]["sha256"]
    assert binding["exports"]["nemo"]["sha256"] == hashlib.sha256(nemo.read_bytes()).hexdigest()
    assert binding["exports"]["moonshine"]["sha256"] == hashlib.sha256(moonshine.read_bytes()).hexdigest()
    assert report["references_sha256"] == hashlib.sha256(refs.read_bytes()).hexdigest()
    assert report["top1_pairs"] == {"nemo_fewer": 1, "moonshine_fewer": 1, "tied": 0}
    assert report["nemo"]["acoustic_top1"] == report["moonshine"]["acoustic_top1"] == {
        "edits": 1, "reference_words": 4, "wer": 0.25,
    }
    assert all(word not in pair_bytes + bind_bytes for word in (
        b"Fictional bell.", b"Imaginary bell.", b"audio_filepath", b"chain/references.jsonl",
    ))

    # A well-formed byte-only change alters the export digest despite identical WER.
    moonshine.write_bytes(moonshine.read_bytes().rstrip(b"\n"))
    newer = json.loads(_run(*compare))
    assert newer["source"]["moonshine"]["export_sha256"] != binding["exports"]["moonshine"]["sha256"]
    assert newer["source"]["nemo"] == report["source"]["nemo"]
    assert newer["outcomes"] == report["outcomes"]
    fresh = json.loads(_run(*bind))
    assert fresh["audio"] == binding["audio"] and fresh["binding_sha256"] != binding["binding_sha256"]
    assert fresh["exports"]["moonshine"]["sha256"] == newer["source"]["moonshine"]["export_sha256"]
