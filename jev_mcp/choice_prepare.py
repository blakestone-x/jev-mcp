"""Save local jev_ask arguments for an observation that can be replayed later."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ._local_output import write_new_private
from .choice_capture import PrivateArguments, parse_document, read_capture_input, require_raw_approval
from .choice_compare import parse_replay_observation
from .nbest import ChoiceRequest


def prepare_request(observation_json: bytes, *, allow_raw_text: bool = False) -> ChoiceRequest:
    """Build the existing Choice arguments without accessing a provider or files."""
    require_raw_approval(allow_raw_text)
    observation = parse_replay_observation(parse_document(observation_json, "observation"))
    return observation.choice_request()


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--observation", required=True, type=Path, help="local jev-nbest/v1 observation JSON")
    parser.add_argument("--output", required=True, type=Path, help="new private local JSON for jev_ask arguments")
    parser.add_argument("--allow-raw-text", action="store_true", help="approve saving unredacted arguments locally")
    args = parser.parse_args()
    try:
        require_raw_approval(args.allow_raw_text)
        request = prepare_request(read_capture_input(args.observation, "observation"),
                                  allow_raw_text=args.allow_raw_text)
        payload = json.dumps(request, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        write_new_private(args.output, payload.encode("utf-8"))
    except ValueError as exc:
        print(f"jev-choice-prepare: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
