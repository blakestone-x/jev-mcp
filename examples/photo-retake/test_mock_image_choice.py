"""Exercise the real optional SDK wire path without a provider."""

import importlib.metadata
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from mock_image_choice import mock_choice
from replay import ReplayError

HERE = Path(__file__).resolve().parent


def sdk_available():
    try:
        return importlib.metadata.version("typesafe-sdk") == "0.7.6"
    except importlib.metadata.PackageNotFoundError:
        return False


@unittest.skipUnless(sdk_available(), "requires already-installed TypeSafe SDK 0.7.6")
class MockImageChoiceTest(unittest.TestCase):
    def test_actual_cli_matches_existing_receipt_and_does_not_include_image_or_reply(self):
        argv = [sys.executable, "-B", HERE / "mock_image_choice.py"]
        result = subprocess.run(argv, capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(result.stdout.replace(b"\r\n", b"\n"),
                         (HERE / "fictional-result.json").read_bytes().replace(b"\r\n", b"\n"))
        receipt = json.loads(result.stdout)
        self.assertFalse(receipt["ready"])
        self.assertIn("stale", [row["disposition"] for row in receipt["trace"]])
        label = next(row for row in receipt["slots"] if row["slot"] == "label")
        self.assertEqual((label["attempt"], label["status"]), ("label-b", "pending"))
        for unwanted in (b"iVBORw", b"probabilities", b"authorization", b"multipart", b"jev-offline.invalid"):
            self.assertNotIn(unwanted, result.stdout)

        unexpected = subprocess.run([*argv, "anything.png"], capture_output=True, timeout=10)
        self.assertEqual((unexpected.returncode, unexpected.stdout), (2, b""))
        self.assertNotIn(b"anything.png", unexpected.stderr)

    def test_cli_with_no_os_uname_still_withholds_hostname_and_blocks_dns(self):
        script = """
import os
import platform
import runpy
import socket
import sys

if hasattr(os, "uname"):
    del os.uname
platform._uname_cache = None
sys.path.insert(0, sys.argv[1])
blocked = []
def track(event, _):
    if event == "socket.gethostname":
        blocked.append(event)
sys.addaudithook(track)
try:
    sys.argv = [sys.argv[2]]
    runpy.run_path(sys.argv[0], run_name="__main__")
except SystemExit as outcome:
    if outcome.code != 0:
        raise
assert blocked, "platform fallback did not exercise hostname handling"
try:
    socket.gethostname()
except OSError:
    pass
else:
    raise AssertionError("hostname was disclosed")
try:
    socket.getaddrinfo("jev-offline.invalid", 443)
except RuntimeError:
    pass
else:
    raise AssertionError("DNS was not blocked")
try:
    socket.socket()
except RuntimeError:
    pass
else:
    raise AssertionError("socket creation was not blocked")
"""
        result = subprocess.run(
            [sys.executable, "-B", "-c", script, HERE, HERE / "mock_image_choice.py"],
            capture_output=True, timeout=10,
        )
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(json.loads(result.stdout), json.loads((HERE / "fictional-result.json").read_bytes()))

    def test_out_of_enum_and_wrong_question_id_are_not_verdicts(self):
        import httpx2

        binding = {"slot": "label", "attempt": "label-b", "rubric": "display-v1", "asset": "asset-label-b"}
        self.assertIsNone(mock_choice(binding, "abstain"))
        with self.assertRaisesRegex(ReplayError, "typed closed Choice"):
            mock_choice(binding, "unoffered")
        real_response = httpx2.Response

        def wrong_question(status, *, json):
            json["answers"] = {"elsewhere": json["answers"]["quality"]}
            return real_response(status, json=json)

        with patch.object(httpx2, "Response", side_effect=wrong_question):
            with self.assertRaisesRegex(ReplayError, "typed closed Choice"):
                mock_choice(binding, "usable")

        def wrong_model(status, *, json):
            json["model"] = "unexpected-model"
            return real_response(status, json=json)

        with patch.object(httpx2, "Response", side_effect=wrong_model):
            with self.assertRaisesRegex(ReplayError, "requested model"):
                mock_choice(binding, "usable")
