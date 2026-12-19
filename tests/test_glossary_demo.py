"""Keep the standalone glossary viewer's built-in report reproducible."""

import json
import re
import subprocess
import sys
from pathlib import Path


def test_embedded_glossary_example_matches_documented_cli() -> None:
    root = Path(__file__).resolve().parents[1]
    demo = root / "examples" / "glossary"
    rendered = (demo / "evidence.html").read_text(encoding="utf-8")
    samples = re.findall(r'<script id="sample" type="application/json">(.*?)</script>', rendered, re.S)
    assert len(samples) == 1
    result = subprocess.run(
        [
            sys.executable, "-S", "-m", "jev_mcp.glossary_eval",
            "--nemo", str(demo / "nemo.jsonl"),
            "--references", str(demo / "references.jsonl"),
            "--glossary", str(demo / "glossary.json"),
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stderr == ""
    actual = json.loads(result.stdout)
    assert json.loads(samples[0]) == actual
    assert actual["promotions"] == {"total": 3, "improved": 1, "worsened": 1, "tied": 1}


def test_embedded_counterfactual_example_matches_documented_cli() -> None:
    root = Path(__file__).resolve().parents[1]
    demo = root / "examples" / "glossary"
    rendered = (demo / "counterfactual.html").read_text(encoding="utf-8")
    samples = re.findall(r'<script id="sample" type="application/json">(.*?)</script>', rendered, re.S)
    assert len(samples) == 1
    result = subprocess.run(
        [
            sys.executable, "-S", "-m", "jev_mcp.glossary_compare",
            "--nemo", str(demo / "counterfactual-nemo.jsonl"),
            "--references", str(demo / "counterfactual-references.jsonl"),
            "--matched-glossary", str(demo / "counterfactual-matched.json"),
            "--mismatched-glossary", str(demo / "counterfactual-mismatched.json"),
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stderr == ""
    actual = json.loads(result.stdout)
    assert json.loads(samples[0]) == actual
    assert actual["between_arms"] == {"matched_fewer": 2, "mismatched_fewer": 3, "tied": 3}


def test_embedded_recorded_choice_example_matches_documented_cli() -> None:
    root = Path(__file__).resolve().parents[1]
    demo = root / "examples" / "glossary"
    rendered = (demo / "counterfactual.html").read_text(encoding="utf-8")
    samples = re.findall(r'<script id="choice-sample" type="application/json">(.*?)</script>', rendered, re.S)
    previous = re.findall(r'<script id="sample" type="application/json">(.*?)</script>', rendered, re.S)
    assert len(samples) == len(previous) == 1
    result = subprocess.run(
        [
            sys.executable, "-S", "-m", "jev_mcp.choice_compare",
            "--nemo", str(demo / "counterfactual-nemo.jsonl"),
            "--references", str(demo / "counterfactual-references.jsonl"),
            "--glossary", str(demo / "counterfactual-matched.json"),
            "--choice-replays", str(demo / "recorded-choice-replays.jsonl"),
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    assert result.stderr == ""
    actual = json.loads(result.stdout)
    assert json.loads(samples[0]) == actual
    glossary_comparison = json.loads(previous[0])
    assert actual["source"] == glossary_comparison["source"]
    assert actual["references_sha256"] == glossary_comparison["references_sha256"]
    assert actual["utterances"] == 8
    assert actual["choice"]["selected_utterances"] == actual["choice"]["abstained_utterances"] == 4


def test_embedded_choice_fallback_example_matches_documented_cli() -> None:
    root = Path(__file__).resolve().parents[1]
    demo = root / "examples" / "glossary"
    rendered = (demo / "counterfactual.html").read_text(encoding="utf-8")
    samples = re.findall(r'<script id="fallback-sample" type="application/json">(.*?)</script>', rendered, re.S)
    previous = re.findall(r'<script id="choice-sample" type="application/json">(.*?)</script>', rendered, re.S)
    assert len(samples) == len(previous) == 1
    result = subprocess.run(
        [
            sys.executable, "-S", "-m", "jev_mcp.choice_fallback",
            "--nemo", str(demo / "counterfactual-nemo.jsonl"),
            "--references", str(demo / "counterfactual-references.jsonl"),
            "--glossary", str(demo / "counterfactual-matched.json"),
            "--choice-replays", str(demo / "fallback-choice-replays.jsonl"),
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    assert result.stderr == ""
    actual = json.loads(result.stdout)
    assert json.loads(samples[0]) == actual
    comparison = actual["comparison"]
    recorded_choice = json.loads(previous[0])
    for key in ("source", "references_sha256", "glossary_sha256"):
        assert comparison[key] == recorded_choice[key]
    assert comparison["choice"]["selected_utterances"] == 3
    assert comparison["choice"]["abstained_utterances"] == 5
    assert actual["fallbacks"]["first_pick"]["wer"] == {"edits": 4, "reference_words": 24, "wer": 4 / 24}
    assert actual["fallbacks"]["glossary"]["wer"] == {"edits": 7, "reference_words": 24, "wer": 7 / 24}


def test_embedded_watch_audit_matches_actual_cli_and_original_comparison() -> None:
    root = Path(__file__).resolve().parents[1]
    demo = root / "examples" / "glossary"
    rendered = (demo / "counterfactual.html").read_text(encoding="utf-8")
    sample = re.findall(r'<script id="watch-sample" type="application/json">(.*?)</script>', rendered, re.S)
    prior = re.findall(r'<script id="sample" type="application/json">(.*?)</script>', rendered, re.S)
    assert len(sample) == len(prior) == 1
    result = subprocess.run(
        [
            sys.executable, "-S", "-m", "jev_mcp.glossary_compare",
            "--nemo", str(demo / "counterfactual-nemo.jsonl"),
            "--references", str(demo / "counterfactual-references.jsonl"),
            "--matched-glossary", str(demo / "counterfactual-matched.json"),
            "--mismatched-glossary", str(demo / "counterfactual-mismatched.json"),
            "--watched-phrases", str(demo / "counterfactual-watched.json"),
        ],
        cwd=root, capture_output=True, check=True, timeout=15,
    )
    assert not result.stderr
    actual = json.loads(result.stdout)
    assert json.loads(sample[0]) == actual
    assert actual["comparison"] == json.loads(prior[0])
