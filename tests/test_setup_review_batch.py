"""setup_review_batch.py: inputs exist and are clean, results are merged and checked. No network, no anthropic package.

Run: python -m unittest discover -s tests
"""

import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import setup_review_batch as srb  # noqa: E402

ROW = "| P1 | `claude/settings.json` | set `x` | because | docs | {} |"
OK = "<findings>\n" + ROW.format("https://code.claude.com/docs/en/hooks") + "\n</findings>\n<checked>\n- y\n</checked>"
USAGE = {
    "input_tokens": 1000,
    "output_tokens": 100,
    "cache_read_input_tokens": 0,
    "cache_creation": {"ephemeral_1h_input_tokens": 1_000_000, "ephemeral_5m_input_tokens": 1_000_000},
    "server_tool_use": {"web_search_requests": 2},
}


def fetched(url: str) -> dict:
    return {"type": "web_fetch_tool_result", "tool_use_id": "t", "content": {"type": "web_fetch_result", "url": url}}


def entry(area: str, text: str, stop: str = "end_turn", kind: str = "succeeded") -> dict:
    if kind != "succeeded":
        return {"custom_id": area, "result": {"type": kind}}
    content = [fetched("https://code.claude.com/docs/en/hooks.md"), {"type": "text", "text": text}]
    message = {"content": content, "stop_reason": stop, "usage": USAGE}
    return {"custom_id": area, "result": {"type": kind, "message": message}}


class FakeBatches:
    """One list of entries per round, returned in order."""

    def __init__(self, rounds):
        self.rounds, self.created = rounds, []

    def create(self, requests):
        self.created.append(json.loads(json.dumps(requests)))
        return SimpleNamespace(id=f"msgbatch_{len(self.created)}")

    def retrieve(self, _):
        counts = SimpleNamespace(succeeded=1, errored=0, processing=0)
        return SimpleNamespace(id=f"msgbatch_{len(self.created)}", processing_status="ended", request_counts=counts)

    def results(self, _):
        return [SimpleNamespace(model_dump=lambda e=e, **_: e) for e in self.rounds.pop(0)]


class Inputs(unittest.TestCase):
    def test_every_area_matches_files_that_pass_the_secret_scan(self):
        files = {str(p) for a in srb.AREAS for p in srb.area_files(a)}
        self.assertEqual([], srb.scan_secrets.scan_files(sorted(files), srb.scan_secrets.load_rules(), srb.ROOT))

    def test_areas_send_only_repo_config_and_docs(self):
        for area in srb.AREAS:
            for path in srb.area_files(area):
                self.assertRegex(srb.rel(path), r"^(claude|docs|templates)/|^README\.md$")


class Checks(unittest.TestCase):
    def test_source_spelling_does_not_matter(self):
        rows = srb.check_rows(
            ROW.format("https://code.claude.com/docs/en/hooks#x"), ["http://code.claude.com/docs/en/hooks.md"]
        )
        self.assertNotIn("source not opened", rows[0])

    def test_unopened_source_is_marked(self):
        self.assertIn("source not opened", srb.check_rows(ROW.format("https://example.com/a"), [])[0])

    def test_escaped_pipe_stays_in_its_cell(self):
        rows = srb.check_rows(r"| P2 | `f` | use `a \| b` | why | docs | https://e.com |", ["https://e.com"])
        self.assertIn(r"a \| b", rows[0])
        self.assertNotIn("malformed", rows[0])

    def test_malformed_row_is_kept_and_marked(self):
        self.assertIn("malformed", srb.check_rows("| P1 | only | three |", [])[0])

    def test_failed_fetch_is_not_an_opened_page(self):
        failed = {
            "type": "web_fetch_tool_result",
            "content": {"type": "web_fetch_tool_result_error", "error_code": "x"},
        }
        self.assertEqual([], srb.opened_pages([failed]))

    def test_five_minute_cache_writes_are_billed_at_their_own_rate(self):
        total = {"in": 0, "out": 0, "cache_1h": 0, "cache_5m": 0, "cache_read": 0, "searches": 0}
        srb.add_usage(total, {"cache_creation": USAGE["cache_creation"]})
        self.assertEqual("about $6.50", srb.cost("claude-opus-5-5", total))  # 4.00 + 2.50


class Runs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.logs = Path(tmp.name) / "logs"
        self.logs.mkdir()
        (self.logs / "REVIEW-2026-01-02.md").write_text("old review", encoding="utf-8")
        for name, value in {"LOGS": self.logs, "STATE": self.logs / "setup-review"}.items():
            patch = mock.patch.object(srb, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        for name, value in {"installed_version": lambda: "9.9.9", "rel": lambda p: Path(p).name}.items():
            patch = mock.patch.object(srb, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def call(self, api, fn, **kw):
        args = argparse.Namespace(
            area=["safety", "trends"], model=srb.MODEL, effort="low", searches=1, fetches=1, dry_run=False
        )
        vars(args).update(kw)
        out = io.StringIO()
        client = SimpleNamespace(messages=SimpleNamespace(batches=api))
        with mock.patch.object(srb, "client", lambda: client), contextlib.redirect_stdout(out):
            fn(args)
        return out.getvalue()

    def reports(self):
        return sorted(self.logs.glob("REVIEW-*-batch*.md"))

    def test_dry_run_sends_and_writes_nothing(self):
        api = FakeBatches([])
        self.call(api, srb.cmd_submit, dry_run=True)
        self.assertEqual([], api.created)
        self.assertFalse((self.logs / "setup-review").exists())

    def test_secret_in_the_previous_review_stops_the_run(self):
        fake = "sk-" + "ant-" + "a" * 30
        (self.logs / "REVIEW-2026-01-03.md").write_text(fake, encoding="utf-8")
        api = FakeBatches([])
        with self.assertRaises(SystemExit) as stop:
            self.call(api, srb.cmd_submit)
        self.assertIn("secret scan", str(stop.exception))
        self.assertNotIn(fake, str(stop.exception))
        self.assertEqual([], api.created)

    def test_paused_area_resumes_and_failed_area_is_reported(self):
        api = FakeBatches(
            [[entry("safety", "part one ", "pause_turn"), entry("trends", "", kind="errored")], [entry("safety", OK)]]
        )
        self.call(api, srb.cmd_submit)
        with self.assertRaises(SystemExit):
            self.call(api, srb.cmd_submit)  # one open run at a time
        self.assertIn("resumed 1", self.call(api, srb.cmd_collect))
        self.assertEqual([], self.reports())
        turns = api.created[1][0]["params"]["messages"]
        self.assertEqual(["user", "assistant"], [t["role"] for t in turns])
        self.assertEqual("part one ", turns[1]["content"][-1]["text"])
        out = self.call(api, srb.cmd_collect)
        self.assertIn("1 P1, 0 P2, 0 P3; no result for trends", out)
        self.assertIn("'searches': 4", out)
        text = self.reports()[0].read_text(encoding="utf-8")
        self.assertIn("submit --area trends", text)
        self.assertNotIn("source not opened", text)
        self.assertIn("no open run", self.call(api, srb.cmd_collect))

    def test_a_repeat_on_the_same_day_compares_with_the_review_before_today(self):
        (self.logs / f"REVIEW-{srb.dt.date.today()}-batch.md").write_text("today", encoding="utf-8")
        self.assertEqual("REVIEW-2026-01-02.md", srb.last_review().name)

    def test_an_earlier_report_is_never_overwritten(self):
        for _ in range(2):
            api = FakeBatches([[entry("safety", OK)]])
            self.call(api, srb.cmd_submit, area=["safety"])
            self.call(api, srb.cmd_collect)
        self.assertEqual(2, len(self.reports()))


if __name__ == "__main__":
    unittest.main()
