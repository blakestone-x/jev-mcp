"""Rebuild the fictional Moonshine fixture from synthetic beam outputs. No audio or model."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from context_trial_demo import HERE, freeze, run

# Toy token pieces only. No mapping for decoder start (1) or EOS/pad (2).
PIECES = {3: "Quiet.", 4: "Wind.", 5: "Morning", 6: "Ringing", 7: " bell.",
          8: "Open", 9: " red", 10: " box.", 11: " Now"}


def decode(token_ids: list[int]) -> str:
    return "".join(PIECES[i] for i in token_ids)


def export(key: str, sequences: list[list[int]], indices: list[list[int]], cap: int = 8) -> dict[str, object]:
    from jev_mcp.moonshine_export import export_utterance

    return export_utterance(
        utterance_id=key, model_id="moonshine-ai/moonshine-base", transformers_version="4.57.6",
        length_penalty=1.0, num_beams=2, max_new_tokens=cap, sequences=sequences,
        sequences_scores=[-0.1, -0.2], beam_indices=indices, decode=decode,
    )


def main() -> None:
    sys.path.insert(0, str(HERE.parents[1]))
    rows = [
        export("wind-03", [[1, 3, 2], [1, 4, 2]], [[0, 0], [0, 1]]),
        export("bell-01", [[1, 5, 7, 2], [1, 6, 7, 2]], [[0, 0, 0], [0, 1, 1]]),
        # The shorter beam ends with an active EOS followed by inactive padding.
        export("box-02", [[1, 8, 9, 10, 2], [1, 8, 10, 2, 2]], [[0, 0, 0, 0], [0, 0, 1, -1]]),
    ]
    if rows != [json.loads(line) for line in (HERE / "moonshine.jsonl").read_bytes().splitlines()]:
        raise ValueError("synthetic export differs from fixture")

    with TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        freeze(root)  # Reuse the fictional plan with independent, handwritten guard scores.
        saved = root / "export.jsonl"
        baseline = ("moonshine_beams", saved, "--references", HERE / "references.jsonl")
        prepare = ("context_prepare", "--moonshine", saved, "--plan", root / "plan.jsonl")
        saved.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        receipt = json.loads(run(*prepare))
        if receipt["requests_sha256"] != json.loads((root / "receipt.json").read_bytes())["requests_sha256"]:
            raise ValueError("prepared requests differ from fixture")
        scores = json.loads(run(*baseline))

        # One beam hit the cap. The other's trailing 2s are padding, not evidence of EOS.
        rows[-1] = export("box-02", [[1, 8, 9, 10, 11], [1, 8, 10, 2, 2]], [[0, 0, 0, 0], [0, 0, -1, -1]], cap=4)
        if rows[-1]["completion"] != ["length_limit", "unknown"]:
            raise ValueError("unexpected completion classification")
        saved.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        for command in (baseline, prepare):
            try:
                run(*command)
            except subprocess.CalledProcessError as exc:
                if exc.returncode != 2 or exc.stdout:
                    raise
            else:
                raise ValueError("incomplete export unexpectedly accepted")

    top = scores["acoustic_top1"]
    print(json.dumps({"utterances": scores["utterances"], "reference_words": top["reference_words"],
                      "top1_edits": top["edits"], "oracle_edits": scores["closed_set_oracle"]["edits"],
                      "prepared_cases": receipt["cases"], "blocked_exports": 1}))


if __name__ == "__main__":
    main()
