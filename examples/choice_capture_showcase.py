"""Build one offline HTML report from Jev's checked-in fictional completed cases."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from jev_mcp._local_output import write_new_private
from jev_mcp.choice_capture import PrivateArguments
from jev_mcp.choice_compare import compare
from jev_mcp.choice_completed import read_completed_cases
from jev_mcp.choice_prepare import prepare_request

EXAMPLES = Path(__file__).resolve().parent
FIXTURES = EXAMPLES / "choice-capture"
VIEWER = EXAMPLES / "glossary" / "counterfactual.html"
MARKER = "<!-- jev-completed-showcase -->"


def build(output: Path) -> None:
    template = VIEWER.read_text(encoding="utf-8")
    if template.count(MARKER) != 1:
        raise ValueError("expected one report attachment marker in the offline viewer")
    with TemporaryDirectory(prefix="jev-fictional-showcase-") as name:
        work = Path(name)
        manifest = work / "completed-manifest.json"
        manifest.write_bytes((FIXTURES / manifest.name).read_bytes())
        for prefix in ("", "batch-"):
            obs, app, request = (work / (prefix + leaf) for leaf in (
                "observation.json", "application-response.json", "arguments.json",
            ))
            raw = (FIXTURES / obs.name).read_bytes()
            obs.write_bytes(raw)
            app.write_bytes((FIXTURES / app.name).read_bytes())
            args = prepare_request(raw, allow_raw_text=True)
            request.write_text(json.dumps(args, allow_nan=False) + "\n", encoding="utf-8")
        report = compare("nemo", FIXTURES / "batch-nemo.jsonl", FIXTURES / "batch-references.jsonl",
                         FIXTURES / "glossary.json", read_completed_cases(manifest))

    # Only the scorer's counts report enters HTML. Escape characters that let
    # data end a script element; there is no executable interpolation.
    value = json.dumps(report, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    block = '<script id="completed-showcase" type="application/json">' + value + "</script>"
    write_new_private(output, template.replace(MARKER, block).encode("utf-8"))


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=Path, help="new local HTML file")
    args = parser.parse_args()
    try:
        build(args.output)
    except OSError:
        print("jev-choice-showcase: could not read the local example files", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"jev-choice-showcase: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
