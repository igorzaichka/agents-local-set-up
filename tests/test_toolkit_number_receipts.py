"""Tests for the number-receipts skill script."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "toolkit" / "skills" / "number-receipts" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import receipts as R  # noqa: E402

PRINT_FILE = "import sys; print(open(sys.argv[1], encoding='utf-8').read())"


def figures(text, every=False):
    return R.find_figures(text, every)[0]


class Detector(unittest.TestCase):
    def test_realistic_report(self):
        text = (
            "## 2. Results (2026-12-26 14:05)\n"
            "1. Loaded 1,204,311 rows; 0 errors.\n"
            "2. Accuracy rose from 80.6% to 82.9 %, change -3.2% on the holdout, p95 latency 250 ms.\n"
            "3. Runtime 3985s, model 1.2GB, 0.5x the cost, 2000 rows rejected, 10-20% slower.\n"
        )
        self.assertEqual(
            figures(text),
            ["1,204,311", "0", "80.6%", "82.9 %", "-3.2%", "250 ms", "3985s", "1.2GB", "0.5x", "2000", "20%"],
        )

    def test_references_are_not_figures(self):
        text = (
            "Ran `train --lr 0.003` with v2.1 and release 3.11.4 on Dec 26, 2026; see load.py:120 and step 3.\n"
            "In 2025 we used sha-256 on port 8080, HTTP 404, section 4.2, issue #512, version 3.12.\n"
            "```\nloss 0.99\n```\n[log](https://example.com/run/900) 3 seeds and 12 files (2024).\n"
        )
        self.assertEqual(figures(text), [])

    def test_unknown_unit_is_reported_not_dropped(self):
        text = "Revenue $3.5m, 1.5B tokens, 45sec at 1200rps, 2.5bn, 512mb, 4000USD, 5000req/s."
        found, unsupported = R.find_figures(text)
        self.assertEqual(found, ["45sec", "1200rps", "2.5bn"])
        self.assertEqual(unsupported, ["3.5m", "1.5B", "512mb", "4000USD", "5000req"])
        self.assertEqual(R.find_figures("latency 10-45secs, p95 100-200foo"), (["100"], ["45secs", "200foo"]))

    def test_a_small_number_with_a_spelled_unit_is_a_figure(self):
        self.assertEqual(
            figures("Took 45 sec, rose $3 bn, clock 5 GHz, 80 rps."), ["45 sec", "3 bn", "5 GHz", "80 rps"]
        )
        self.assertEqual(R.parse_value("45 sec"), R.parse_value("45 s"))
        self.assertEqual(R.parse_value("3 bn").value, 3 * 10**9)
        self.assertTrue(R.quote_supports("took 45 s", R.parse_value("45sec")))

    def test_names_with_digits_are_not_unknown_units(self):
        text = "The 3rd run (99.9th percentile) with gpt-4o and Ab3.6-35B at 5pm gave 5xx errors in 3D at 23:59Z. "
        text += "See option 2b, commit 7fd1a60b."
        self.assertEqual(R.find_figures(text), ([], []))

    def test_a_count_after_in_is_not_a_year(self):
        for text, expected in (
            ("Errors in 2048 requests (2031 rows), since 2019 and in 2024 (2025).", ["2048", "2031"]),
            ("in 2048 failed requests, in 2047 API calls, in 2000 lines", ["2048", "2047", "2000"]),
            ("In 2024 the tests ran, in 2025 we cut costs, since 2023 all users pay.", []),
        ):
            with self.subTest(text):
                self.assertEqual(figures(text), expected)

    def test_small_integers_only_with_every(self):
        self.assertEqual(figures("3 tests failed"), [])
        self.assertEqual(figures("3 tests failed", every=True), ["3"])

    def test_negative_and_range(self):
        self.assertEqual(figures("delta −0.5 and -200, range 100-300ms"), ["−0.5", "-200", "100", "300ms"])

    def test_keyword_exclusion_does_not_hide_results(self):
        self.assertEqual(figures("the orders table 1200ms, round 2.5 s"), ["1200ms", "2.5 s"])

    def test_decimal_comma_is_reported_as_unsupported(self):
        found, unsupported = R.find_figures("Umsatz 1.234,56 and margin 84,7% over 1.234.567 rows", False)
        self.assertEqual(unsupported, ["1.234,56", "84,7", "1.234.567"])
        self.assertEqual(found, [])


class Quote(unittest.TestCase):
    def test_a_quote_must_not_cut_a_number(self):
        for body in ("15 errors", "1,205 errors", "0.5 errors", "loss: -5 errors"):
            with self.subTest(body):
                self.assertFalse(R.contains_quote(body, "5 errors"))
        self.assertTrue(R.contains_quote("found 5  errors", "5 errors"))
        self.assertFalse(R.contains_quote("errors: 15", "errors: 1"))


class Calc(unittest.TestCase):
    ENV = {"r1": R.Fraction(10), "r2": R.Fraction(4)}

    def test_arithmetic(self):
        self.assertEqual(R.evaluate("-(r1 - r2) / r2 * r1", self.ENV), -15)

    def test_rejected_expressions(self):
        for expr in ("r1 ** r2", "r1 + 5", "abs(r1)", "r1.real", "r9", "r1 +", "r1 % r2", "r1 + " * 60 + "r1"):
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                R.evaluate(expr, self.ENV)

    def test_huge_numbers_are_rejected(self):
        big = {"r1": R.Fraction(10**29)}
        with self.assertRaises(ValueError):
            R.evaluate("*".join(["r1"] * 30), big)
        with self.assertRaises(ValueError):
            R.parse_value("9" * 40)
        with self.assertRaises(ValueError):
            R.parse_value("1e999999")


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.write("metrics.json", '{"val_acc": 0.8472, "rows": 1204311, "train_time_s": 3985}\n')
        self.write("preds.txt", "accuracy 0.8290\n")

    def write(self, name, text):
        (self.dir / name).parent.mkdir(exist_ok=True)
        (self.dir / name).write_text(text, encoding="utf-8")

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPTS / "receipts.py"), args[0], "--dir", str(self.dir), *args[1:]],
            capture_output=True, text=True, encoding="utf-8", timeout=60,
        )  # fmt: skip

    def run_logged(self, *cmd):
        done = self.cli("run", "--", *cmd)
        return done, done.stderr.split("logged as run ")[-1].split()[0]

    def check(self, receipts, message=None, *extra):
        self.write(".receipts/receipts.json", json.dumps({"receipts": receipts}))
        if message is not None:
            self.write("draft.md", message)
            extra = ("--message", str(self.dir / "draft.md"), *extra)
        return self.cli("check", *extra)

    def file_receipt(self, value="84.7%", quote='"val_acc": 0.8472', rid="r1"):
        return {"id": rid, "value": value, "kind": "file", "path": "metrics.json", "quote": quote}

    def assert_bad(self, done, reason):
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(reason, done.stdout)

    def test_data_directory_ignores_itself(self):
        self.run_logged(sys.executable, "-c", "print(1)")
        self.assertEqual((self.dir / ".receipts" / ".gitignore").read_text(encoding="utf-8"), "*\n")

    def test_check_adds_the_ignore_file_to_a_hand_made_directory(self):
        self.check([self.file_receipt()])
        self.assertTrue((self.dir / ".receipts" / ".gitignore").is_file())

    def test_file_receipt_and_coverage(self):
        rows = self.file_receipt("1.2M", '"rows": 1204311', "r2")
        secs = self.file_receipt("3985s", '"train_time_s": 3985', "r3")
        done = self.check([self.file_receipt(), rows, secs], "Accuracy 84.7% on 1.2M rows in 3985s.")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assert_bad(self.check([self.file_receipt()], "Accuracy 84.7%, test 91.0%."), "no receipt: 91.0%")

    def test_dishonest_rounding_and_changed_file(self):
        self.assert_bad(self.check([self.file_receipt("85.2%")]), "rounds to")
        self.write("metrics.json", '{"val_acc": 0.8391}\n')
        self.assert_bad(self.check([self.file_receipt()]), "does not contain the quote")

    def test_quote_may_not_cut_a_number(self):
        self.assert_bad(self.check([self.file_receipt("120", '"rows": 120')]), "does not contain the quote")

    def test_units_are_not_converted(self):
        self.write("metrics.json", "latency 250ms\n")
        self.assert_bad(self.check([self.file_receipt("250s", "latency 250ms")]), "rounds to")

    def test_a_unit_the_source_does_not_show_is_pointed_out(self):
        self.write("metrics.json", "latency_ms 31.4 acc 0.8472 p95 250 ms\n")
        quote = "latency_ms 31.4 acc 0.8472 p95 250 ms"
        expected = {"31.4 ms": False, "31.4 s": True, "31.4%": True, "84.7%": False, "250 ms": False}
        for value, noted in expected.items():
            with self.subTest(value=value):
                done = self.check([self.file_receipt(value, quote)])
                self.assertEqual(done.returncode, 0, done.stdout)
                self.assertEqual("does not show the unit" in done.stdout, noted, done.stdout)

    def test_run_passes_exit_code_and_output(self):
        done, _ = self.run_logged(sys.executable, "-c", "print('boom'); raise SystemExit(3)")
        self.assertEqual(done.returncode, 3)
        self.assertIn("boom", done.stdout)

    def test_cmd_receipt_expires_when_input_changes(self):
        _, run = self.run_logged(sys.executable, "-c", PRINT_FILE, "preds.txt")
        receipt = {"id": "r1", "value": "0.829", "kind": "cmd", "run": run, "quote": "accuracy 0.8290"}
        self.assertEqual(self.check([receipt]).returncode, 0)
        self.assert_bad(self.check([dict(receipt, quote="accuracy 0.9100")]), "does not contain the quote")
        self.write("preds.txt", "accuracy 0.8011\n")
        self.assert_bad(self.check([receipt]), "expired (preds.txt changed")
        (self.dir / "preds.txt").unlink()
        self.assert_bad(self.check([receipt]), "expired")

    def test_newer_run_of_same_command_supersedes(self):
        cmd = (sys.executable, "-c", PRINT_FILE, "preds.txt")
        _, old = self.run_logged(*cmd)
        self.run_logged(*cmd)
        receipt = {"id": "r1", "value": "0.829", "kind": "cmd", "run": old, "quote": "accuracy 0.8290"}
        self.assert_bad(self.check([receipt]), "newer run")

    def test_calc(self):
        a = self.file_receipt("0.8472")
        b = self.file_receipt("0.8", '"val_acc": 0.8472', "r2")
        calc = {"id": "r3", "value": "4.7pp", "kind": "calc", "expr": "r1 - r2"}
        self.assertEqual(self.check([a, b, calc], "up 4.7pp").returncode, 0)
        self.assert_bad(self.check([a, b, dict(calc, value="5.9pp")]), "r1 - r2 =")
        self.assert_bad(self.check([dict(a, value="0.9"), b, calc]), "input r1 is itself BAD")
        self.assert_bad(self.check([dict(calc, expr="r3")]), "circular")

    def test_na_and_zero(self):
        na = {"id": "r1", "value": "N/A", "kind": "na", "why": "run crashed"}
        self.assertEqual(self.check([na], "test accuracy N/A").returncode, 0)
        self.assert_bad(self.check([dict(na, value="0")]), "takes only N/A")
        self.assert_bad(self.check([dict(na, why="")]), "fill in 'why'")
        self.assert_bad(self.check([na], "test accuracy 0%"), "put N/A")

    def test_user_receipt_is_marked_unchecked(self):
        user = {"id": "r1", "value": "800", "kind": "user", "quote": "budget is 800 rows"}
        done = self.check([user], "limit 800")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("1 unchecked", done.stdout)
        self.assert_bad(self.check([dict(user, value="900")]), "rounds to")

    def test_decimal_comma_fails_the_check(self):
        self.assert_bad(self.check([], "margin 84,7%"), "unsupported number format: 84,7")

    def test_bad_input_is_one_line_exit_2(self):
        self.write(".receipts/receipts.json", '{"receipts": [')
        broken = self.cli("check")
        duplicate = self.check([self.file_receipt(), self.file_receipt()])
        missing = self.cli("check", "--message", str(self.dir / "nope.md"))
        unknown = self.cli("run", "--", "no-such-program-zz")
        empty = self.cli("run", "--")
        for done in (broken, duplicate, missing, unknown, empty):
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
            self.assertEqual(len(done.stderr.strip().splitlines()), 1, done.stderr)

    def test_timeout(self):
        done = self.cli("run", "--timeout", "1", "--", sys.executable, "-c", "import time; time.sleep(20)")
        self.assertEqual(done.returncode, 2)
        self.assertIn("timed out", done.stderr)


if __name__ == "__main__":
    unittest.main()
