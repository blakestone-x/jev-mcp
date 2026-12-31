"""Exercise the real Jev demo with scripted replies only at the external CLI boundary."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1] / "examples" / "glossary" / "coverage_demo.py"

# Capture what the demo hands off. No sibling checkout or verification algorithm here.
TOOL = """
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

_, action, receipt, report, *flags = sys.argv
inventory = Path(flags[flags.index("--expected") + 1])
assert flags[flags.index("--runner-exit") + 1] == "1"
if action == "create":
    Path(receipt).touch(exist_ok=False)
    print("BLOCK fixture")
    sys.exit(1)

assert action == "verify" and "--json" in flags and Path(receipt).is_file()
log = Path(__file__).with_suffix(".log")
calls = log.read_text().splitlines() if log.exists() else []
missing = [0, 1, 0][len(calls)]
xml = Path(report).read_bytes()
suite = ET.fromstring(xml)
assert len(json.loads(inventory.read_bytes())) == 8
assert len(suite.findall("testcase")) == 8 - missing
assert len(suite.findall("testcase/failure")) == 2 - missing
if not calls:
    log.with_suffix(".xml").write_bytes(xml)
    log.with_suffix(".json").write_bytes(inventory.read_bytes())
else:
    assert log.with_suffix(".json").read_bytes() == inventory.read_bytes()
    if len(calls) == 2:
        assert log.with_suffix(".xml").read_bytes() == xml
with log.open("a") as out:
    print(Path(receipt).name, file=out)
if broken and len(calls) == 2:
    sys.exit(1)
print(json.dumps({"schema": "test-receipt-verification/v1", "outcome": "verified_block",
                  "runner_exit": 1, "missing": missing, "unexpected": 0,
                  "counts": {"passed": 4, "failures": 2 - missing, "errors": 1, "skipped": 1}}))
sys.exit(1)
"""


def run(tmp_path: Path, broken: bool = False) -> subprocess.CompletedProcess[str]:
    tool = tmp_path / "scripted receipt.py"
    tool.write_text(f"broken = {broken}\n" + TOOL, encoding="utf-8")
    return subprocess.run([sys.executable, "-B", "-S", DEMO, "--test-receipt", tool.name],
                          cwd=tmp_path, capture_output=True, text=True, timeout=30)


def test_same_inventory_exposes_omission_but_not_changed_context(tmp_path: Path) -> None:
    result = run(tmp_path)
    assert (result.returncode, result.stderr) == (0, "")
    control, omitted, changed = (tmp_path / "scripted receipt.log").read_text().splitlines()
    assert control == changed != omitted
    assert "Control: 8/8 present" in result.stdout
    assert "Omitted failure: 7/8 present" in result.stdout
    assert "Changed context: 8/8 present" in result.stdout
    assert result.stdout.count("verified_block") == 3
    assert "control comparable | changed context rejected" in result.stdout


def test_exit_one_without_verification_is_not_a_verified_block(tmp_path: Path) -> None:
    result = run(tmp_path, broken=True)
    assert len((tmp_path / "scripted receipt.log").read_text().splitlines()) == 3
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr and "Traceback" not in result.stderr
