"""Tests for the lossless-docs skill script."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "toolkit" / "skills" / "lossless-docs" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import doc_check as D  # noqa: E402

DESIGN = """# Design: order export service

## Context

It is important to note that the Billing team asked for a nightly export of orders.
The export runs in order to feed the Ledger system, which reads files from `exports/orders/`.
It is worth noting that the current job takes 42 minutes and must finish before 06:00 UTC.

## Decision

We will use a queue with PostgreSQL, because the team already operates it.
The worker must not delete a source row. Only the archiver may remove rows, after 30 days.

| Setting | Value | Note |
|---|---|---|
| batch size | 1,000 rows | at most 5,000 |
| timeout | 200ms | per call, not load-tested yet |
| filter | `status = 'paid' \\| 'shipped'` | |

## Steps

1. The scheduler starts the worker at 01:30.
2. The worker reads rows until the queue is empty.
   - On error it retries 3 times, then it raises "Export failed".

```sh
worker --batch 1000 --dry-run
```

See [the runbook](docs/runbook.md) and https://example.org/ledger/v2 for details.
Open question: should refunds be exported? Decided on 2026-12-03 to skip them for release 2.4.1.
"""


def run(new, old=None, *accept):
    with tempfile.TemporaryDirectory() as folder:
        argv = [str(Path(folder, "new.md"))]
        Path(argv[0]).write_bytes(new if isinstance(new, bytes) else new.encode("utf-8"))
        if old is not None:
            Path(folder, "old.md").write_bytes(old if isinstance(old, bytes) else old.encode("utf-8"))
            argv += ["--source", str(Path(folder, "old.md"))]
        for entry in accept:
            argv += ["--accept", entry]
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = D.main(argv)
    return code, out.getvalue()


def findings(output, level):
    return [line for line in output.splitlines() if line.startswith(level + " ")]


class Lost(unittest.TestCase):
    def assert_lost(self, old, new, kind, text):
        code, out = run(new, old)
        self.assertEqual(code, 1, out)
        self.assertTrue(any(f'{kind} "{text}"' in line for line in findings(out, "LOST")), out)

    def assert_clean(self, old, new):
        code, out = run(new, old)
        self.assertEqual((code, findings(out, "LOST"), findings(out, "NEW")), (0, [], []), out)

    def test_number_unit_and_trailing_zero(self):
        self.assert_lost("Wait 200 ms.", "Wait 200 s.", "number", "200 ms")
        self.assert_lost("The ratio is 1.50 here.", "The ratio is 1.5 here.", "number", "1.50")
        self.assert_clean("Read 1,000 rows in 200ms, 5 seconds.", "Read 1000 rows in 200 ms, 5 s.")

    def test_bound(self):
        self.assert_lost("Latency ≤ 200 ms.", "Latency < 200 ms.", "number", "<= 200 ms")
        self.assert_lost("Keep at least 3 copies.", "Keep 3 copies.", "number", ">= 3")
        self.assert_clean("Use at most 5 workers.", "Use <= 5 workers.")
        self.assert_clean("Note that at most 5 run.", "At most 5 run.")

    def test_date_and_version(self):
        self.assert_lost("Due 2026-12-03.", "Due soon.", "date", "2026-12-03")
        self.assert_lost("Needs release 2.4.1 now.", "Needs release 2.4 now.", "version", "2.4.1")
        self.assert_clean("Due December 3, 2026.", "Due 2026-12-03.")

    def test_code_url_link_quote(self):
        self.assert_lost("Run `make all --force` now.", "Run make all now.", "code", "make all --force")
        self.assert_lost("See [it](docs/a.md).", "See it.", "url", "docs/a.md")
        self.assert_lost("See https://example.org/x.", "See the site.", "url", "https://example.org/x")
        self.assert_lost('Press "Save all" then wait.', "Press save then wait.", "quote", "Save all")
        self.assert_clean('Press "Save all" in `cfg`.', "Press **Save all** in cfg.")

    def test_fenced_block(self):
        old = "```\nrun --a\n```\n"
        self.assert_lost(old, "```\nrun --b\n```\n", "block", "run --a")
        self.assert_clean(old, "- step:\n\n  ~~~sh\n  run --a   \n  ~~~\n")

    def test_names(self):
        for name in ("GDPR", "BillingService", "Ledger", "p95"):
            with self.subTest(name):
                self.assert_lost(f"The data goes to {name} daily.", "The data goes out daily.", "name", name)
        self.assert_clean("We send data to Ledger daily.", "Ledger gets data daily.")

    def test_capital_at_a_start_is_not_a_name(self):
        self.assert_clean("## Error Handling\n\nThen stop. Every run.\n\n- Always log.\n", "stop, run, log\n")

    def test_dotted_names_and_quotes_around_code_survive_a_copy(self):
        text = 'We run Ab3.6-35B-A3B here and say "work in `x`; stop" once.\n'
        self.assert_clean(text, text)


class ChangedValue(unittest.TestCase):
    def test_a_changed_unit_is_a_loss(self):
        for old, new in (("30 weeks", "30 months"), ("5 kg", "5 g"), ("3.5bn", "3.5m"), ("2 years", "2 weeks")):
            with self.subTest(old):
                code, out = run(f"Keep it for {new}.", f"Keep it for {old}.")
                self.assertEqual((code, len(findings(out, "LOST"))), (1, 1), out)
        self.assertEqual(run("Keep it 1 week.", "Keep it 1 weeks.")[0], 0)

    def test_a_dropped_number_word_is_a_loss(self):
        code, out = run("Retry, then stop.", "Retry five times, then stop.")
        self.assertEqual(code, 1, out)
        self.assertIn('LOST number word "five"', out)
        for old, new in (("five times", "5 times"), ("five days", "5 days"), ("five days", "5 d")):
            code, out = run(f"Retry {new}, then stop.", f"Retry {old}, then stop.")
            self.assertEqual(code, 0, out)
        for old, new in (
            ("It takes five days.", "It takes five weeks."),
            ("Wait five minutes. Retry 5 times.", "Wait. Retry 5 times."),
            ("Keep at most five files.", "Keep five files."),
        ):
            with self.subTest(old):
                self.assertEqual(run(new, old)[0], 1)
        self.assertEqual(run("Keep at most 5 files.", "Keep at most five files.")[0], 0)
        code, out = run("Two steps: open, close.", "Open, close.")
        self.assertEqual((code, findings(out, "NEW")), (0, []), out)

    def test_text_moved_into_a_comment_is_lost(self):
        code, out = run("Purge. <!-- after 90 days -->", "Purge after 90 days.")
        self.assertEqual(code, 1, out)
        self.assertIn('LOST number "90 d"', out)
        same = "Purge.\n<!-- keep 90 days -->\n"
        self.assertEqual(run(same, same)[0], 0)
        self.assertEqual(run("Purge.\n", same)[0], 1)
        code, out = run("Use `<!--` to open, `-->` to close.", "Add `<!--` to open and `-->` to close a comment.")
        self.assertEqual((code, findings(out, "LOST")), (0, []), out)


class New(unittest.TestCase):
    def test_invented_values_are_errors(self):
        for new in ("Wait 9 s.", "Run `rm`.", "See https://example.org/y.", "```\nboom\n```\n"):
            with self.subTest(new):
                code, out = run("Wait.\n" + new, "Wait.\n")
                self.assertEqual(code, 1, out)
                self.assertTrue(findings(out, "NEW"), out)

    def test_new_name_is_only_a_warning(self):
        code, out = run("We store it in Redis today.", "We store it today.")
        self.assertEqual(code, 0, out)
        self.assertIn('WARN new name "Redis"', out)

    def test_list_and_step_numbers_are_not_facts(self):
        old = "Open it, then close it.\n"
        new = "## 2. Flow\n\n1. Open it\n2. Close it\n\n| Step | Action |\n|---|---|\n| 1 | then |\n"
        code, out = run(new, old)
        self.assertEqual((code, findings(out, "NEW")), (0, []), out)


class Fewer(unittest.TestCase):
    def test_dropped_negation_is_shown_with_old_lines(self):
        code, out = run("Do not stop.\nDo stop.\n", "Do not stop.\nDon't stop.\n")
        self.assertEqual(code, 1, out)
        self.assertIn('LOST word "not" 2 → 1 (old lines 1, 2)', out)

    def test_a_lost_exception_or_negation_needs_a_reason(self):
        for old, new, word in (
            ("You must not delete backups.", "You must delete backups.", "not"),
            ("Stop unless it is paid.", "Stop when it is paid.", "unless"),
            ("Only admins purge.", "Admins purge.", "only"),
        ):
            with self.subTest(word):
                code, out = run(new, old)
                self.assertEqual((code, len(findings(out, "LOST"))), (1, 1), out)
                self.assertIn(f'LOST word "{word}" 1 → 0', out)
                self.assertEqual(run(new, old, f"{word}=checked by hand")[0], 0)

    def test_another_negation_and_filler_are_not_a_loss(self):
        code, out = run("Never delete it. Wait.", "Do not delete it. It goes without saying that you should wait.")
        self.assertEqual((code, findings(out, "LOST")), (0, []), out)
        self.assertIn('FEWER word "not" 1 → 0', out)
        code, out = run("The delay is 2 s.", "It should be noted that the delay is 2 s.")
        self.assertEqual((code, findings(out, "FEWER")), (0, []), out)

    def test_dropped_repeat_of_a_carrier(self):
        _, out = run("Keep 30 days.\n", "Keep 30 days.\n\nAgain: 30 days.\n")
        self.assertIn('FEWER number "30 d" 2 → 1 (old lines 1, 3)', out)


class AcceptAndPadding(unittest.TestCase):
    def test_accept_prints_the_reason(self):
        code, out = run("Wait.", "Wait 9 s with a=b.", "9 s=obsolete = gone")
        self.assertEqual(code, 0, out)
        self.assertIn('ACCEPTED LOST number "9 s": obsolete = gone', out)
        self.assertIn("accepted: 1", out)

    def test_unused_accept_is_an_error(self):
        code, out = run("Wait.", "Wait.", "7=because")
        self.assertEqual(code, 1, out)
        self.assertIn('UNUSED accept "7=because"', out)

    def test_padding_outside_code_and_quotes_only(self):
        code, out = run('In order to go.\n`in order to`\n"in order to"\n```\nin order to\n```\n')
        self.assertEqual(code, 0, out)
        self.assertEqual(findings(out, "PADDING"), ['PADDING line 1: "In order to"'])

    def test_ask_markers_are_counted_and_are_not_text(self):
        old = "The limit is 5.\n"
        code, out = run(old + "<!-- ASK: is it 6?\nor `7` -->\n", old)
        self.assertEqual(code, 0, out)
        self.assertEqual(findings(out, "NEW"), [])
        self.assertIn("words: 4 → 4 (-0%)", out)
        self.assertIn("open questions: 1", out)


class Input(unittest.TestCase):
    def test_bom_and_crlf(self):
        old = "# T\n\n```\nx\n```\n| a\\|b | 5 |\n"
        code, out = run(b"\xef\xbb\xbf" + old.replace("\n", "\r\n").encode("utf-8"), old)
        self.assertEqual((code, findings(out, "LOST"), findings(out, "FEWER")), (0, [], []), out)

    def test_bad_input_is_one_line(self):
        for new, old, accept in ((b"\xff\xfe\x00", None, ()), ("a", None, ("x=y",)), ("a", "a", ("noreason",))):
            with self.subTest(new=new, accept=accept):
                code, out = run(new, old, *accept)
                self.assertEqual((code, len(out.strip().splitlines())), (2, 1), out)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(D.main(["no-such-file.md"]), 2)


class DesignDocument(unittest.TestCase):
    def test_copy_has_no_findings(self):
        code, out = run(DESIGN, DESIGN)
        self.assertEqual(code, 0, out)
        for level in ("LOST", "NEW", "WARN", "FEWER", "ACCEPTED"):
            self.assertEqual(findings(out, level), [], out)

    def test_filler_removal_has_no_errors(self):
        short = DESIGN.replace("It is important to note that the", "The")
        short = short.replace("It is worth noting that the", "The").replace("in order to", "to")
        code, out = run(short, DESIGN)
        self.assertEqual((code, findings(out, "LOST"), findings(out, "NEW")), (0, [], []), out)
        self.assertIn("lost: 0, new: 0, fewer: 0, accepted: 0, open questions: 0", out)
        self.assertEqual(findings(out, "PADDING"), [])

    def test_each_damage_is_reported(self):
        for before, after, expected in (
            ("42 minutes", "24 minutes", 'LOST number "42 min"'),
            ("must not delete", "must delete", 'LOST word "not"'),
            ("| timeout | 200ms | per call, not load-tested yet |\n", "", 'LOST number "200 ms"'),
            ("Only the archiver may", "The archiver may", 'LOST word "only"'),
            ("with PostgreSQL", "with a database", 'LOST name "PostgreSQL"'),
        ):
            with self.subTest(expected):
                self.assertIn(before, DESIGN)
                _, out = run(DESIGN.replace(before, after), DESIGN)
                self.assertIn(expected, out)


if __name__ == "__main__":
    unittest.main()
