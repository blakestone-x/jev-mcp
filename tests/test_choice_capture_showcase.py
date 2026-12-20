"""Check the portable example against the real completed-case command."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from examples import choice_capture_showcase

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples" / "choice-capture"


def cli(module: str, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", "-m", module, *args],
                          cwd=ROOT, capture_output=True, timeout=10)


def test_generated_showcase_embeds_the_authoritative_cli_report(tmp_path: Path) -> None:
    output = tmp_path / "showcase.html"
    result = cli("examples.choice_capture_showcase", "--output", output)
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    html = output.read_text(encoding="utf-8")
    tag = '<script id="completed-showcase" type="application/json">'
    assert html.count(tag) == 1
    embedded = json.loads(html.split(tag, 1)[1].split("</script>", 1)[0])

    single = tmp_path / "direct"
    shutil.copytree(FIXTURES, single)
    for prefix in ("", "batch-"):
        result = cli("jev_mcp.choice_prepare", "--observation", single / (prefix + "observation.json"),
                     "--output", single / (prefix + "arguments.json"), "--allow-raw-text")
        assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    result = cli("jev_mcp.choice_compare", "--nemo", FIXTURES / "batch-nemo.jsonl",
                 "--references", FIXTURES / "batch-references.jsonl", "--glossary", FIXTURES / "glossary.json",
                 "--completed-cases", single / "completed-manifest.json")
    assert result.returncode == 0 and not result.stderr and embedded == json.loads(result.stdout)
    assert embedded["choice"]["selected_utterances"] == embedded["choice"]["abstained_utterances"] == 1
    assert all(raw not in html for raw in ("Point to Ursa", "Planetarium rehearsal", "acoustic_score"))
    denied = cli("examples.choice_capture_showcase", "--output", output)
    assert denied.returncode == 2 and not denied.stdout and b"already exists" in denied.stderr
    assert output.read_text(encoding="utf-8") == html


def test_bad_fixture_fails_without_creating_a_partial_showcase(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    synthetic = tmp_path / "fixtures"
    shutil.copytree(FIXTURES, synthetic)
    monkeypatch.setattr(choice_capture_showcase, "FIXTURES", synthetic)
    (synthetic / "batch-application-response.json").write_text('{"ok":false,"private":"SECRET"}', encoding="utf-8")
    output = tmp_path / "showcase.html"
    with pytest.raises(ValueError, match="completed failure needs") as error:
        choice_capture_showcase.build(output)
    assert "SECRET" not in str(error.value) and not output.exists()
