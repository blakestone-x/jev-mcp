"""Verify the offline CLI renders reducer results without deciding again."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def invoke(data):
    return subprocess.run([sys.executable, "-S", HERE / "render.py"],
                          input=data, capture_output=True, encoding="utf-8", timeout=10)


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.result = json.loads((HERE / "fictional-result.json").read_text(encoding="utf-8"))

    def test_fixture_replay_render_end_to_end(self):
        replay = subprocess.run(
            [sys.executable, "-S", HERE / "replay.py", HERE / "fictional.json"],
            capture_output=True, encoding="utf-8", check=True, timeout=10,
        )
        output = invoke(replay.stdout)
        self.assertEqual(output.returncode, 0, output.stderr)
        html = output.stdout
        self.assertTrue(html.startswith("<!doctype html>"))
        self.assertIn('href="#slots">Skip to current slots', html)
        self.assertIn('aria-labelledby="slots-heading"', html)
        self.assertIn('aria-labelledby="events-heading"', html)
        self.assertIn('default-src \'none\'', html)
        self.assertIn("Not all required slots are ready", html)
        self.assertIn("<code>label-b</code>", html)
        self.assertIn("Reply timed out. The current attempt is still pending.", html)
        self.assertIn("Text is inaccessible.", html)
        self.assertIn("Stale — no change to current attempt", html)
        self.assertIn("Duplicate — no change to current attempt", html)
        self.assertLess(html.index('Event 4'), html.index('Event 6'))
        self.assertLess(html.index('Event 6'), html.index('Event 7'))
        self.assertNotIn("<script", html)
        self.assertNotIn("<img", html)
        self.assertNotIn("https://", html)
        self.assertNotIn("http://", html)

    def test_renderer_uses_backend_counts_and_status_without_replay(self):
        # Presentable values deliberately distinguish display from reduction.
        self.result["slots"][0]["status"] = "missing"
        self.result["slots"][0]["reason"] = "no_capture"
        self.result["counts"]["ready"] = 7
        self.result["ready"] = True
        self.result["trace"] = []
        output = invoke(json.dumps(self.result))
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertIn("All required slots marked ready", output.stdout)
        self.assertIn("<dt>Ready</dt><dd>7</dd>", output.stdout)
        self.assertIn('class="pill missing">Missing', output.stdout)
        self.assertIn("No events in this replay.", output.stdout)

    def test_labels_are_escaped_and_unknown_enums_rejected(self):
        self.result["rubric"] = 'A & B <draft>'
        self.result["slots"][0]["asset"] = '"example" <note>'
        output = invoke(json.dumps(self.result))
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertIn("A &amp; B &lt;draft&gt;", output.stdout)
        self.assertIn("&quot;example&quot; &lt;note&gt;", output.stdout)
        self.assertNotIn("<note>", output.stdout)
        self.result["slots"][0]["status"] = "other"
        output = invoke(json.dumps(self.result))
        self.assertEqual(output.returncode, 2)
        self.assertEqual(output.stdout, "")

    def test_utf8_output_is_independent_of_stdio_encoding(self):
        raw = json.dumps(self.result).encode("ascii")
        output = subprocess.run([sys.executable, "-S", HERE / "render.py"],
                                input=raw, capture_output=True, timeout=10,
                                env={**os.environ, "PYTHONIOENCODING": "ascii:strict"})
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertIn("Stale — no change".encode(), output.stdout)
        self.assertIn(b'<meta charset="utf-8">', output.stdout)
        self.result["rubric"] = "\ud800"
        invalid = invoke(json.dumps(self.result))
        self.assertEqual(invalid.returncode, 2)
        self.assertEqual(invalid.stdout, "")

    def test_failed_reducer_cannot_render_a_valid_page(self):
        replay = subprocess.run(
            [sys.executable, "-S", HERE / "replay.py", HERE / "not-a-fixture.json"],
            capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(replay.returncode, 2)
        self.assertEqual(replay.stdout, "")
        output = invoke(replay.stdout)
        self.assertEqual(output.returncode, 2)
        self.assertEqual(output.stdout, "")

    def test_rejects_wrong_data_or_excessive_input_without_partial_html(self):
        for fixture in ('{"source":"actual"}', '{"ready":true,"ready":false}', " " * (192 * 1024 + 1)):
            with self.subTest(length=len(fixture)):
                output = invoke(fixture)
                self.assertEqual(output.returncode, 2)
                self.assertEqual(output.stdout, "")
                self.assertIn("INVALID:", output.stderr)
