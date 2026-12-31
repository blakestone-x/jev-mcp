"""Run the shipped offline editor contract against the fictional Choice CLI cohort."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import SkipTest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "glossary"
PAGE = DATA / "choice-review.html"


def script(name: str) -> str:
    match = re.search(rf'<script\b[^>]*\bid="{name}"[^>]*>(.*?)</script>', PAGE.read_text(encoding="utf-8"), re.S)
    assert match, name
    return match[1]


def cli(*args: str | Path) -> bytes:
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.choice_review",
         "--nemo", DATA / "counterfactual-nemo.jsonl", "--references", DATA / "counterfactual-references.jsonl", *args],
        cwd=ROOT, capture_output=True, timeout=10,
    )
    assert (result.returncode, result.stderr) == (0, b""), result.stderr
    return result.stdout


def test_standalone_example_is_the_blank_cli_export() -> None:
    html = PAGE.read_text(encoding="utf-8")
    assert not re.search(r'<(?:script|img|iframe|link)\b[^>]*\s(?:src|href)\s*=|@import\b', html, re.I)
    assert "default-src 'none'" in html
    assert json.loads(script("example")) == json.loads(cli("--allow-raw-text"))


def test_editor_exports_both_reviews_for_real_scoring(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        raise SkipTest("Node is needed to execute the embedded review contract")
    source = script("review-contract") + "\nconst raw = " + json.dumps(script("example")) + ";\n" + """
const assert = require('assert').strict;
const packet = parseBlank(raw);
assert.throws(() => parseBlank(JSON.stringify(packet).replace('"id":', '"id":"shadow","id":')));
const empty = JSON.parse(raw);
empty.cases[0].options[0] = " ";
assert.throws(() => parseBlank(JSON.stringify(empty)));
const filled = JSON.parse(raw);
filled.cases[0].verdict = 'must_hold';
assert.throws(() => parseBlank(JSON.stringify(filled)));
for (const filename of ['review-left.json', 'review-right.json']) {
    const review = JSON.parse(require('fs').readFileSync(filename, 'utf8'));
    const votes = review.cases.map(({verdict, acceptable}) => ({verdict, acceptable}));
    assert.throws(() => exportReview(packet, review.reviewer, votes.slice(1)));
    assert.throws(() => exportReview(packet, review.reviewer, [null, ...votes.slice(1)]));
    const text = exportReview(packet, review.reviewer, votes);
    assert.deepEqual(JSON.parse(text), review);
    console.log(JSON.stringify(text));
}
"""
    run = subprocess.run([node, "-"], cwd=DATA, input=source.encode(), capture_output=True, timeout=10)
    assert run.returncode == 0, run.stderr
    left, right = tmp_path / "left.json", tmp_path / "right.json"
    for path, line in zip((left, right), run.stdout.splitlines(), strict=True):
        path.write_bytes(json.loads(line).encode("utf-8"))
    report = json.loads(cli("--left", left, "--right", right, "--replays", DATA / "recorded-choice-replays.jsonl"))
    assert report["utterances"] == 8 and report["choice"]["required_hold"] == 1
    assert report["choice"]["unresolved"] == 1 and report["rank1"]["unsafe_pick"] == 1
