"""docs_check_batch.py: refusals, stamp stripping, row checks, merge and report. No network, no anthropic package.

Run: python -m unittest discover -s tests
"""

import argparse
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import git_env  # noqa: E402,F401  (must run before any git call)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import docs_check_batch as dcb  # noqa: E402

DOC = "# Tool\n\nThe default timeout is **30 seconds**.\nMax size \u2013 5 MB.\n"
USAGE = {"input_tokens": 1000, "output_tokens": 100, "server_tool_use": {"web_search_requests": 2}}
URL = "https://example.com/docs/limits"


def fetched(url: str, data: str = "The default timeout is 60 seconds.") -> dict:
    page = {"type": "document", "source": {"type": "text", "media_type": "text/plain", "data": data}}
    return {
        "type": "web_fetch_tool_result",
        "tool_use_id": "t",
        "content": {"type": "web_fetch_result", "url": url, "content": page},
    }


def searched(*urls: str) -> dict:
    hits = [{"type": "web_search_result", "url": u, "title": "t"} for u in urls]
    return {"type": "web_search_tool_result", "tool_use_id": "s", "content": hits}


def claim(**over) -> dict:
    row = {
        "quote": "The default timeout is **30 seconds**.",
        "claim": "timeout default",
        "verdict": "wrong",
        "source_url": URL,
        "source_quote": "default timeout is 60 seconds",
        "replacement": "The default timeout is **60 seconds**.",
        "why": "docs say 60",
    }
    return {**row, **over}


def block(*claims: dict) -> str:
    return "notes\n<claims>\n" + json.dumps(list(claims)) + "\n</claims>"


def entry(cid: str, text: str, stop: str = "end_turn", kind: str = "succeeded", extra=None) -> dict:
    if kind != "succeeded":
        return {"custom_id": cid, "result": {"type": kind}}
    content = [*(extra if extra is not None else [fetched(URL)]), {"type": "text", "text": text}]
    return {
        "custom_id": cid,
        "result": {"type": kind, "message": {"content": content, "stop_reason": stop, "usage": USAGE}},
    }


def blank(path: str, sha: str = "") -> dict:
    return {
        "path": path,
        "sha": sha,
        "chars": 1,
        "stamps": 0,
        "text": "",
        "opened": [],
        "returned": [],
        "pages": {},
        "problem": "no result",
    }


class FakeBatches:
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


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def make_repo(root: Path) -> None:
    git(root, "init", "-q")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    git(root, "config", "commit.gpgsign", "false")


class Text(unittest.TestCase):
    def test_review_stamps_are_removed_but_prose_stays(self):
        text = "---\nreviewed: 2026-01-02\n---\nReviewed 2026-12-01 by Ann\n> *Last reviewed: 2026-11-01*\n"
        text += "<!-- reviewed on 2026-05-05 -->\nReviewed studies from 2019 show x.\nbody\n"
        out, n = dcb.strip_stamps(text)
        self.assertEqual(4, n)
        self.assertEqual("---\n---\nReviewed studies from 2019 show x.\nbody\n", out)

    def test_norm_ignores_whitespace_and_typography(self):
        self.assertEqual(dcb.norm("a  \n\u201cb\u201d \u2013 c"), dcb.norm('a "b" - c'))


class Paths(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.rules = dcb.scan_secrets.load_rules()

    def write(self, name: str, text: str = DOC) -> Path:
        path = self.root / name
        path.write_text(text, encoding="utf-8", newline="\n")
        return path

    def test_literal_paths_and_unexpanded_globs(self):
        a, b = self.write("a.md"), self.write("b.md")
        self.write("c.txt")
        self.assertEqual([a, b], dcb.expand([str(self.root / "*.md")]))
        self.assertEqual([b, a], dcb.expand([str(b), str(self.root / "a.md"), str(b)]))
        with self.assertRaises(SystemExit):
            dcb.expand([str(self.root / "none*.md")])

    def test_not_markdown_empty_and_secret_are_refused(self):
        self.assertEqual("not a .md file", dcb.refusal(self.write("a.txt"), self.rules, True))
        self.assertEqual("empty", dcb.refusal(self.write("b.md", " \n"), self.rules, True))
        fake = "sk-" + "ant-" + "a" * 30
        why = dcb.refusal(self.write("c.md", f"key {fake}\n"), self.rules, True)
        self.assertIn("secret scan hit at c.md:1 [", why)
        self.assertNotIn(fake, why)
        self.assertNotIn(fake[:6], why)  # not even a masked prefix of the value
        self.assertEqual("", dcb.refusal(self.write("d.md"), self.rules, True))

    def test_hex_id_in_a_link_path_refuses_by_default_and_never_shows_the_value(self):
        gid = "ab12" * 8
        path = self.write("a.md", f"See\n[x](https://help.example.com/docs/guide-{gid}/page.html)\n")
        why = dcb.refusal(path, self.rules, True)
        self.assertIn("a.md:2 [long-hex]", why)
        self.assertIn("--allow-hex-links", why)
        self.assertNotIn(gid[:4], why)

    def test_allow_hex_links_covers_only_hex_in_a_link_path(self):
        gid = "ab12" * 8
        ok = f"See [x](https://help.example.com/docs/guide-{gid}/page.html) and https://e.com/{gid}?locale=en\n"
        self.assertEqual("", dcb.refusal(self.write("a.md", ok), self.rules, True, True))
        for bad in (f"https://e.com/p?token={gid}", f"token {gid}", f"https://e.com/p#{gid}"):
            why = dcb.refusal(self.write("b.md", bad + "\n"), self.rules, True, True)
            self.assertIn("b.md:1 [long-hex]", why)
        mixed = self.write("c.md", f"https://e.com/{gid}/x\nand a bare {gid}\n")
        self.assertIn("c.md:2 [long-hex]", dcb.refusal(mixed, self.rules, True, True))

    def test_git_state_decides_unless_allowed(self):
        make_repo(self.root)
        path = self.write("a.md")
        self.assertIn("not tracked", dcb.refusal(path, self.rules, False))
        git(self.root, "add", "a.md")
        git(self.root, "commit", "-qm", "x")
        self.assertEqual("", dcb.refusal(path, self.rules, False))
        path.write_text(DOC + "more\n", encoding="utf-8", newline="\n")
        self.assertIn("differs from the committed version", dcb.refusal(path, self.rules, False))
        self.assertEqual("", dcb.refusal(path, self.rules, True))

    def test_outside_a_repo_is_refused(self):
        with tempfile.TemporaryDirectory(dir=tempfile.gettempdir()) as other:
            path = Path(other) / "a.md"
            path.write_text(DOC, encoding="utf-8")
            # a temp dir can sit inside a repo on some machines; then it is untracked instead
            self.assertRegex(dcb.refusal(path, self.rules, False), "not in a git repository|not tracked")


class Request(unittest.TestCase):
    def args(self, **kw):
        base = {"model": dcb.MODEL, "effort": "medium", "searches": 3, "fetches": 4}
        return argparse.Namespace(**{**base, **kw})

    def test_request_uses_only_what_the_model_accepts(self):
        params = dcb.build("doc-001", "a.md", DOC, self.args())["params"]
        self.assertEqual("claude-sonnet-5-6", params["model"])
        self.assertTrue(set(params) <= {"model", "max_tokens", "output_config", "system", "tools", "messages"})
        fetch = next(t for t in params["tools"] if t["name"] == "web_fetch")
        self.assertIs(False, fetch["use_cache"])
        self.assertEqual(30000, fetch["max_content_tokens"])
        self.assertEqual(4, fetch["max_uses"])
        self.assertIn("The default timeout", params["messages"][0]["content"][0]["text"])

    def test_estimate_grows_with_web_use_and_needs_a_price(self):
        small = dcb.estimate(dcb.MODEL, 5000, self.args(searches=1, fetches=1))
        big = dcb.estimate(dcb.MODEL, 5000, self.args(searches=8, fetches=12))
        self.assertLess(small, big)
        self.assertLess(big, 1.0)
        self.assertIsNone(dcb.estimate("other-model", 5000, self.args()))


class Rows(unittest.TestCase):
    def test_good_row_passes_every_check(self):
        self.assertEqual([], dcb.check_claim(claim(), dcb.norm(DOC), self.doc())["flags"])

    def doc(self, **over):
        key = dcb.srb.page_key(URL)
        return {"opened": [URL], "returned": [], "pages": {key: dcb.norm("The default timeout is 60 seconds.")}, **over}

    def test_quote_must_be_in_the_doc(self):
        row = dcb.check_claim(claim(quote="The default timeout is 99 seconds."), dcb.norm(DOC), self.doc())
        self.assertEqual(["quote not found in the doc"], row["flags"])
        self.assertEqual("wrong", row["verdict"])  # kept, not dropped

    def test_quote_matches_across_whitespace_and_dashes(self):
        row = dcb.check_claim(claim(quote="Max  size -\n5 MB."), dcb.norm(DOC), self.doc())
        self.assertEqual([], row["flags"])

    def test_source_never_opened_or_returned_fails(self):
        row = dcb.check_claim(claim(source_url="https://other.example/x"), dcb.norm(DOC), self.doc())
        self.assertIn("neither opened nor returned", row["flags"][0])

    def test_source_spelling_does_not_matter(self):
        row = dcb.check_claim(claim(source_url="http://www.example.com/docs/limits/#x"), dcb.norm(DOC), self.doc())
        self.assertEqual([], row["flags"])

    def test_search_hit_only_is_noted_not_failed(self):
        doc = self.doc(opened=[], returned=[URL], pages={})
        row = dcb.check_claim(claim(), dcb.norm(DOC), doc)
        self.assertEqual([], row["flags"])
        self.assertIn("search hit", row["notes"][0])

    def test_source_quote_must_be_on_the_fetched_page(self):
        row = dcb.check_claim(claim(source_quote="timeout is 5 minutes"), dcb.norm(DOC), self.doc())
        self.assertEqual(["source quote not found on the fetched page"], row["flags"])

    def test_source_quote_may_have_gaps_and_markdown_marks(self):
        page = dcb.norm("Logging can be configured through log4j2.properties. Other text. offers a C/C++ interface")
        self.assertTrue(dcb.on_page("Logging can be configured through `log4j2.properties`.", page))
        self.assertTrue(dcb.on_page("Logging can be configured ... offers a C/C++ interface", page))
        self.assertTrue(dcb.on_page("Logging can be configured \u2026 interface", page))
        self.assertFalse(dcb.on_page("Logging can be configured ... never said", page))
        self.assertFalse(dcb.on_page("something else entirely", page))
        linked = dcb.norm("[Logging](#configuring-logging) can be configured through `log4j2.properties`.")
        self.assertTrue(dcb.on_page("Logging can be configured through log4j2.properties.", linked))

    def test_wrong_without_replacement_and_unknown_verdict(self):
        row = dcb.check_claim(claim(replacement=""), dcb.norm(DOC), self.doc())
        self.assertEqual(["no replacement text"], row["flags"])
        row = dcb.check_claim(claim(verdict="false"), dcb.norm(DOC), self.doc())
        self.assertEqual("unclear", row["verdict"])
        self.assertIn("unknown verdict", row["flags"][0])

    def test_unclear_needs_no_source(self):
        row = dcb.check_claim(
            claim(verdict="unclear", source_url="", source_quote="", replacement=""), dcb.norm(DOC), self.doc()
        )
        self.assertEqual([], row["flags"])


class Parsing(unittest.TestCase):
    def test_last_block_wins_and_fences_are_dropped(self):
        text = "<claims>[]</claims> then\n<claims>\n```json\n" + json.dumps([claim()]) + "\n```\n</claims>"
        self.assertEqual("wrong", dcb.parse_list(text)[0]["verdict"])

    def test_bad_output_gives_a_reason(self):
        self.assertEqual("no <claims> block", dcb.parse_list("nothing"))
        self.assertIn("not valid JSON", dcb.parse_list("<claims>[{</claims>"))
        self.assertIn("not a list", dcb.parse_list('<claims>{"a": 1}</claims>'))
        self.assertEqual([], dcb.parse_list("<claims>[]</claims>"))

    def test_fetch_and_search_results_are_told_apart(self):
        failed = {
            "type": "web_fetch_tool_result",
            "content": {"type": "web_fetch_tool_result_error", "error_code": "x"},
        }
        opened, returned, pages = dcb.web_results([fetched(URL), failed, searched("https://a.example/1")])
        self.assertEqual([URL], opened)
        self.assertEqual(["https://a.example/1"], returned)
        self.assertIn("60 seconds", pages[dcb.srb.page_key(URL)])


class Runs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.logs = self.root / "logs"
        self.logs.mkdir()
        self.doc = self.root / "a.md"
        self.doc.write_text(DOC, encoding="utf-8", newline="\n")
        self.sha = dcb.digest(DOC)
        for name, value in {"LOGS": self.logs, "STATE": self.logs / "docs-check", "ROOT": self.root}.items():
            patch = mock.patch.object(dcb, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def submit(self, api, **kw):
        args = argparse.Namespace(
            files=[str(self.doc)],
            model=dcb.MODEL,
            effort="low",
            searches=1,
            fetches=1,
            dry_run=False,
            allow_untracked=True,
            allow_hex_links=False,
        )
        vars(args).update(kw)
        return self.run_cmd(api, dcb.cmd_submit, args)

    def run_cmd(self, api, fn, args=None):
        out = io.StringIO()
        client = SimpleNamespace(messages=SimpleNamespace(batches=api))
        with mock.patch.object(dcb.srb, "client", lambda: client), contextlib.redirect_stdout(out):
            fn(args)
        return out.getvalue()

    def reports(self):
        return sorted(self.logs.glob("DOCS-CHECK-*.md"))

    def test_dry_run_prints_cost_and_sends_nothing(self):
        api = FakeBatches([])
        out = self.submit(api, dry_run=True)
        self.assertEqual([], api.created)
        self.assertFalse((self.logs / "docs-check").exists())
        self.assertIn("1 file(s), estimated cost up to $", out)
        self.assertIn("dry run: nothing sent", out)

    def test_refused_files_are_skipped_and_nothing_left_stops_the_run(self):
        bad = self.root / "b.txt"
        bad.write_text("x", encoding="utf-8")
        api = FakeBatches([])
        with self.assertRaises(SystemExit):
            self.submit(api, files=[str(bad)])
        out = self.submit(api, files=[str(bad), str(self.doc)], dry_run=True)
        self.assertIn("REFUSED", out)
        self.assertIn("1 file(s)", out)

    def test_stamps_are_not_sent(self):
        self.doc.write_text("Reviewed 2026-12-01\n" + DOC, encoding="utf-8", newline="\n")
        api = FakeBatches([])
        self.submit(api)
        sent = api.created[0][0]["params"]["messages"][0]["content"][0]["text"]
        self.assertNotIn("Reviewed", sent)

    def test_full_run_with_pause_and_report(self):
        good = block(claim(), claim(quote="Max size \u2013 5 MB.", verdict="ok", replacement="", source_quote="x"))
        api = FakeBatches([[entry("doc-001", "part one ", "pause_turn")], [entry("doc-001", good)]])
        self.submit(api)
        with self.assertRaises(SystemExit):
            self.submit(api)  # one open run at a time
        self.assertIn("resumed 1", self.run_cmd(api, dcb.cmd_collect))
        turns = api.created[1][0]["params"]["messages"]
        self.assertEqual(["user", "assistant"], [t["role"] for t in turns])
        out = self.run_cmd(api, dcb.cmd_collect)
        self.assertIn(
            "found 2, checked 2, unchecked 0: 1 ok, 1 wrong, 0 outdated, 0 unclear, 1 failed code checks", out
        )
        self.assertIn("'searches': 4", out)
        text = self.reports()[0].read_text(encoding="utf-8")
        self.assertLess(text.index("**WRONG**"), text.index("**FAILED**"))
        self.assertIn("source quote not found on the fetched page", text)  # the ok row cited text the page lacks
        self.assertIn("replace with:", text)
        self.assertIn("no open run", self.run_cmd(api, dcb.cmd_collect))

    def test_empty_claims_list_is_not_reported_as_no_problems(self):
        api = FakeBatches([[entry("doc-001", block())]])
        self.submit(api)
        self.run_cmd(api, dcb.cmd_collect)
        text = self.reports()[0].read_text(encoding="utf-8")
        self.assertIn("nothing in this file was checked", text)
        self.assertNotIn("No problems found", text)
        self.assertIn("(NOTHING CHECKED)", text)

    def test_ok_rows_keep_their_source_and_weak_evidence_is_marked(self):
        weak = claim(verdict="ok", replacement="", source_url="https://elsewhere.example/p")
        api = FakeBatches(
            [[entry("doc-001", block(weak), extra=[fetched(URL), searched("https://elsewhere.example/p")])]]
        )
        self.submit(api)
        self.run_cmd(api, dcb.cmd_collect)
        text = self.reports()[0].read_text(encoding="utf-8")
        self.assertIn("https://elsewhere.example/p (search hit only, page not opened)", text)

    def test_coverage_is_shown_and_listed_but_unreached_claims_become_unchecked(self):
        inventory = [
            {"quote": "The default timeout is **30 seconds**.", "claim": "a"},
            {"quote": "Max size \u2013 5 MB.", "claim": "b"},
            {"quote": "# Tool", "claim": "c"},
        ]
        done = claim(verdict="ok", replacement="", source_quote="timeout is 60 seconds")
        skipped = claim(
            quote="Max size \u2013 5 MB.", verdict="unchecked", source_url="", source_quote="", replacement=""
        )
        text = "<inventory>" + json.dumps(inventory) + "</inventory>\n" + block(done, skipped)
        api = FakeBatches([[entry("doc-001", text)]])
        self.submit(api)
        out = self.run_cmd(api, dcb.cmd_collect)
        self.assertIn("found 3, checked 1, unchecked 2", out)  # the third was listed but got no row
        report = self.reports()[0].read_text(encoding="utf-8")
        self.assertIn("| Found | Checked | Unchecked |", report)
        self.assertIn("Unchecked, 2 (found but not reached)", report)
        self.assertIn("- # Tool", report)

    def test_missing_inventory_is_noted(self):
        api = FakeBatches([[entry("doc-001", block(claim()))]])
        self.submit(api)
        self.run_cmd(api, dcb.cmd_collect)
        self.assertIn(
            "no <inventory> block: coverage cannot be cross-checked", self.reports()[0].read_text(encoding="utf-8")
        )

    def test_third_round_keeps_one_assistant_turn(self):
        api = FakeBatches(
            [
                [entry("doc-001", "a ", "pause_turn")],
                [entry("doc-001", "b ", "pause_turn")],
                [entry("doc-001", block())],
            ]
        )
        self.submit(api)
        self.run_cmd(api, dcb.cmd_collect)
        self.run_cmd(api, dcb.cmd_collect)
        turns = api.created[2][0]["params"]["messages"]
        self.assertEqual(["user", "assistant"], [t["role"] for t in turns])
        self.assertEqual(["a ", "b "], [b["text"] for b in turns[1]["content"] if b["type"] == "text"])

    def test_max_tokens_refusal_and_errors_are_held(self):
        for stop, kind in (("max_tokens", "succeeded"), ("refusal", "succeeded"), ("end_turn", "errored")):
            api = FakeBatches([[entry("doc-001", block(claim()), stop, kind)]])
            self.submit(api)
            out = self.run_cmd(api, dcb.cmd_collect)
            self.assertIn("HELD", out)
            text = self.reports()[-1].read_text(encoding="utf-8")
            self.assertIn("## Held", text)
            self.assertNotIn("**WRONG**", text)

    def test_missing_or_broken_claims_block_is_held(self):
        api = FakeBatches([[entry("doc-001", "no block here")]])
        self.submit(api)
        self.assertIn("HELD (no <claims> block)", self.run_cmd(api, dcb.cmd_collect))

    def test_changed_file_is_reported(self):
        api = FakeBatches([[entry("doc-001", block())]])
        self.submit(api)
        self.doc.write_text(DOC + "new\n", encoding="utf-8", newline="\n")
        self.run_cmd(api, dcb.cmd_collect)
        self.assertIn("The file changed after submit", self.reports()[0].read_text(encoding="utf-8"))

    def test_an_earlier_report_is_never_overwritten(self):
        for _ in range(2):
            api = FakeBatches([[entry("doc-001", block())]])
            self.submit(api)
            self.run_cmd(api, dcb.cmd_collect)
        self.assertEqual(2, len(self.reports()))


class Shared(unittest.TestCase):
    def test_cost_helper_matches_the_text_form(self):
        total = {"in": 1_000_000, "out": 0, "cache_1h": 0, "cache_5m": 0, "cache_read": 0, "searches": 100}
        self.assertEqual(2.0, dcb.srb.cost_usd("claude-sonnet-5-5", total))
        self.assertEqual("about $2.00", dcb.srb.cost("claude-sonnet-5-5", total))
        self.assertIsNone(dcb.srb.cost_usd("x", total))


if __name__ == "__main__":
    unittest.main()
