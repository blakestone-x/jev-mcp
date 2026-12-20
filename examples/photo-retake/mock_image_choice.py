"""Exercise the installed TypeSafe image and Choice wire contract, offline only."""

from __future__ import annotations

import argparse
import json
import struct
import sys
import zlib
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from replay import VERDICTS, ReplayError, read_fixture, replay, require

HERE = Path(__file__).resolve().parent
MODEL = "jev-1.16.0"
BINDING = ("slot", "attempt", "rubric", "asset")
KEY = "quality"
CRITERIA = {
    "usable": "The required fictional visual evidence is present.",
    "retake": "Another view is needed.",
    "inaccessible_text": "The required text cannot be read; ask a human.",
    "abstain": "The visible evidence is uncertain.",
}


def card_png(asset: str) -> bytes:
    """Generate a distinct, metadata-free 280px square swatch, not a photo."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack("!I", len(data)) + kind + data + struct.pack("!I", zlib.crc32(kind + data))

    pixels = (b"\0" + sha256(asset.encode("ascii")).digest()[:3] * 280) * 280
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack("!IIBBBBB", 280, 280, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )


def image_state(binding):
    # Retain asset in the local binding, but expand the image only once in state.
    return {field: binding[field] for field in ("slot", "attempt", "rubric")} | {"image": binding["asset"]}


def verify_wire(request, binding, png):
    """Inspect the actual SDK-produced multipart body before making a mock reply."""
    content_type = request.headers.get("content-type", "")
    require(request.method == "POST" and request.url.host == "jev-offline.invalid"
            and request.url.path == "/v1/systemone"
            and content_type.startswith("multipart/form-data;")
            and request.headers.get("TypeSafe-Danger-Zone-Images") == "true", "unexpected image request envelope")
    parsed = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + request.read())
    parts = list(parsed.iter_parts())
    require(len(parts) == 2, "expected one JSON part and one image part")
    document, image = parts
    require(document.get_param("name", header="content-disposition") == "request"
            and document.get_content_type() == "application/json", "unexpected request part")
    sent = json.loads(document.get_payload(decode=True))
    image_name = image.get_param("name", header="content-disposition")
    asset = binding["asset"]
    require(sent["model"] == MODEL and sent["state"] == image_state(binding)
            and list(sent["state"].values()).count(asset) == 1
            and sent["assets"] == {asset: {"type": "image", "part": image_name}}, "image binding did not round-trip")
    require(sent["questions"][KEY]["type"] == "choice" and sent["questions"][KEY]["criteria"] == CRITERIA,
            "the closed Choice did not round-trip")
    require(image.get_content_type() == "image/png" and image.get_payload(decode=True) == png,
            "the expected synthetic PNG did not round-trip")


def mock_choice(binding, scripted):
    from httpx2 import Client, MockTransport, Response
    from typesafe_sdk import Choice, ChoiceAnswer, Image, RetryPolicy, TypeSafeClient

    png = card_png(binding["asset"])
    hits = 0

    def respond(request):
        nonlocal hits
        hits += 1
        verify_wire(request, binding, png)
        return Response(200, json={
            "model": MODEL,
            "usage": {"input_tokens": 0, "output_tokens": 0},
            "answers": {KEY: {"type": "choice", "choice": scripted, "confidence": 1.0,
                              "probabilities": {option: float(option == scripted) for option in CRITERIA}}},
        })

    with Client(transport=MockTransport(respond), trust_env=False) as http:
        with TypeSafeClient(api_key="fictional-only", base_url="https://jev-offline.invalid", http_client=http,
                            retry=RetryPolicy(max_retries=0), timeout=5) as client:
            response = client.system_one(state=image_state(binding),
                                         assets={binding["asset"]: Image(png)}, model=MODEL,
                                         questions={KEY: Choice(instructions="Classify fictional image evidence.",
                                                                criteria=CRITERIA)},
                                         extra_headers={"TypeSafe-Danger-Zone-Images": "true"})
    answer = response.answers.get(KEY)
    require(hits == 1 and response.model == MODEL and set(response.answers) == {KEY}
            and isinstance(answer, ChoiceAnswer) and answer.choice in CRITERIA,
            "expected one typed closed Choice reply for the requested model")
    require(set(answer.probabilities) == set(CRITERIA), "reply probabilities do not match the offered set")
    return None if answer.choice == "abstain" else answer.choice


def exercise():
    # The fixture scripts the mocked replies and their arrival order. Bind
    # each request to its own capture, then let the reducer apply arrivals.
    source = read_fixture(HERE / "fictional.json")
    replay(source)  # Check the complete fixture before invoking the mock SDK.
    saved = {}
    events = []
    for event in source["events"]:
        attempt = event["attempt"]
        if event["type"] == "capture":
            binding = {field: event[field] for field in BINDING}
            replies = [row for row in source["events"] if row["type"] == "reply" and row["attempt"] == attempt]
            for row in replies:
                if row["reply"] not in saved:
                    saved[row["reply"]] = (binding, mock_choice(binding, row["verdict"]))
            if attempt == "label-b":
                require(mock_choice(binding, "abstain") is None, "uncertain reply must not become a verdict")
            events.append(event)
        elif event["type"] == "reply":
            binding, verdict = saved[event["reply"]]
            if verdict is not None:
                require(verdict in VERDICTS, "unsupported verdict")
                events.append({"type": "reply", **binding, "reply": event["reply"], "verdict": verdict})
        else:
            events.append(event)
    return replay({**source, "events": events})


def deny_network(event, _):
    if event == "socket.gethostname":
        # Without os.uname (Windows), platform uses gethostname at SDK
        # import and falls back on OSError. Do not disclose the hostname.
        raise OSError("hostname withheld for the mock demo")
    if event.startswith("socket."):
        raise RuntimeError("network disabled for the mock demo")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    _, unknown = parser.parse_known_args()
    if unknown:
        parser.error("this fixture-only demo accepts no input files or options")

    sys.addaudithook(deny_network)
    try:
        require(version("typesafe-sdk") == "0.7.6", "demo requires the already-installed TypeSafe SDK 0.7.6")
        result = exercise()
    except (PackageNotFoundError, ImportError):
        print("INVALID: demo requires the already-installed TypeSafe SDK 0.7.6 and httpx2", file=sys.stderr)
        return 2
    except ReplayError as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 2
    except Exception:
        print("INVALID: offline image/Choice transport contract failed", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
