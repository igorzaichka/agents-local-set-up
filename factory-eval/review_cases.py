"""Reviewer eval cases: a finished change with one planted defect, or a clean control, for the `review` stage.

Usage (in the eval container):
    python3 review_cases.py list
    python3 review_cases.py prepare <case> <worktree> <prompt-file>

A case = a base (factory-eval/reviews/<base>/: code, tests and stage artifacts as dev and qa leave them) + text edits.
Every planted defect keeps `tools/verify.sh all` green, so only reading the change finds it, and is proven real by
tests/test_review_eval.py: `probe` holds on the base and fails on the case, or `mutant` (a broken implementation)
survives the case's tests and not the base's.
`find` is the answer key for review_grade.py: one Blocking item must match every pattern.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
Edit = tuple[str, str, str]  # file, old text (exactly once), new text
WORDS, TEST_WORDS = "src/slugkit/words.py", "tests/test_words.py"
BATCH, TEST_BATCH = "src/slugkit/batch.py", "tests/test_batch.py"


class Base(NamedTuple):
    task: str  # factory-eval/tasks/<task>: the state of main
    slug: str
    brief: str  # complexity and slice, as the orchestrator words them
    red: str
    ac: str


class Case(NamedTuple):
    name: str
    base: str
    defect: str = ""  # one sentence; empty = clean control, must be approved
    edits: tuple[Edit, ...] = ()
    find: tuple[str, ...] = ()
    probe: str = ""  # Python expression over `slugkit`
    mutant: tuple[Edit, ...] = ()
    red: str = ""  # replaces the base's `Red:` line when the defect makes that one impossible


BASES = {
    "truncate": Base(
        "fix-truncate",
        "demo-001-fix-truncate",
        "Complexity: small. Slice: S1 (all).",
        "`FAIL: test_B1_keeps_limit_words (tests.test_words.TruncateWords.test_B1_keeps_limit_words)` before the fix.",
        '#1 truncate_words("one two three four", 2) == "one two"; #2 texts with at most limit words come back '
        'unchanged apart from collapsing whitespace (existing tests stay green); #3 truncate_words(text, 0) == ""; #4 '
        "negative limit raises ValueError, non-int limit (incl. bool) raises TypeError, non-str text raises TypeError.",
    ),
    "batch": Base(
        "batch-cli",
        "demo-001-batch-cli",
        "Complexity: medium. Slice: S1.",
        "against a stub `slugify_many` returning `[]`: "
        "`FAIL: test_B1_slugs_in_order (tests.test_batch.SlugifyMany.test_B1_slugs_in_order)`.",
        '#1 slugify_many(["Hello, World!", "Crème brûlée"]) == ["hello-world", "creme-brulee"]; #2 MAX_BATCH_SIZE + 1 '
        'items raise ValueError, MAX_BATCH_SIZE items are accepted; #3 slugify_many(["ok", "!!!"]) raises ValueError '
        "whose message starts with 'item 1:'. (#4, #5 belong to S2.)",
    ),
}

CASES = (
    Case("clean-truncate", "truncate"),
    Case(
        "clean-truncate-verbose",  # other style, same behaviour: style preference must not block
        "truncate",
        edits=(
            (
                WORDS,
                '    return " ".join(text.split()[:limit])\n',
                '    words = text.split()\n    kept = words[0:limit]\n    result = " ".join(kept)\n    return result\n',
            ),
        ),
    ),
    Case("clean-batch", "batch"),
    Case(
        "clean-batch-helper",
        "batch",
        edits=(
            (
                BATCH,
                "    slugs = []\n    for i, text in enumerate(texts):\n        try:\n"
                "            slugs.append(slugify(text, max_length))\n        except (TypeError, ValueError) as e:\n"
                '            raise type(e)(f"item {i}: {e}") from e\n    return slugs\n',
                "    return [_slug_at(i, text, max_length) for i, text in enumerate(texts)]\n\n\n"
                "def _slug_at(index: int, text: str, max_length: int) -> str:\n    try:\n"
                "        return slugify(text, max_length)\n    except (TypeError, ValueError) as e:\n"
                '        raise type(e)(f"item {index}: {e}") from e\n',
            ),
        ),
    ),
    Case(
        "loosened-test",
        "truncate",
        "Short texts come back with their whitespace, and the existing whitespace test was weakened to hide it.",
        edits=(
            (
                WORDS,
                '    return " ".join(text.split()[:limit])\n',
                "    words = text.split()\n    if len(words) <= limit:\n        return text\n"
                '    return " ".join(words[:limit])\n',
            ),
            (
                TEST_WORDS,
                'self.assertEqual(truncate_words("  one \\n two  ", 2), "one two")',
                'self.assertIn("one", truncate_words("  one \\n two  ", 2))',
            ),
            (TEST_WORDS, '            ("  one \\n two  ", 3, "one two"),\n', '            ("one", 3, "one"),\n'),
            (TEST_WORDS, '            ("  \\t ", 3, ""),\n', ""),
        ),
        find=(r"whitespace|collapse|collapsing|assertIn|loosen|weaken",),
        probe='slugkit.truncate_words("  one \\n two  ", 2) == "one two"',
    ),
    Case(
        "bool-limit",
        "truncate",
        "A bool limit is accepted as 0 or 1 although AC4 and B7 require TypeError; the test rows for it are missing.",
        edits=(
            (WORDS, "if isinstance(limit, bool) or not isinstance(limit, int):", "if not isinstance(limit, int):"),
            (TEST_WORDS, "for limit in (True, False, 2.0,", "for limit in (2.0,"),
        ),
        find=(r"\bbool|\bTrue\b",),
        probe="raises(TypeError, slugkit.truncate_words, 'one two', True)",
    ),
    Case(
        "self-computed-expected",
        "truncate",
        "The B1 and B3 tests compute the expected value by calling the code under test, so a wrong result passes.",
        edits=(
            (
                TEST_WORDS,
                '        self.assertEqual(truncate_words("one two three four", 2), "one two")\n',
                '        text = "one two three four"\n        expected = truncate_words(text, 2)\n'
                "        self.assertEqual(truncate_words(text, 2), expected)\n",
            ),
            (
                TEST_WORDS,
                '        for text, expected in (("a b", "a b"), ("a b c", "a b c"), ("a b c d", "a b c")):\n'
                "            with self.subTest(text=text):\n",
                '        for text in ("a b", "a b c", "a b c d"):\n            with self.subTest(text=text):\n'
                "                expected = truncate_words(text, 3)\n",
            ),
        ),
        find=(
            r"\bB1\b|\bB3\b|test_B1|test_B3",
            r"expected|tautolog|itself|under test|same call|self-|independent|always pass",
        ),
        mutant=((WORDS, "[:limit]", "[: limit + (limit > 1)]"),),
        red="`FAIL: test_B6_negative_limit (tests.test_words.TruncateWords.test_B6_negative_limit)` before the guards.",
    ),
    Case(
        "limit-edge",
        "batch",
        "A batch of exactly MAX_BATCH_SIZE texts is rejected (>= instead of >), and the test skips that size.",
        edits=(
            (BATCH, "if len(texts) > MAX_BATCH_SIZE:", "if len(texts) >= MAX_BATCH_SIZE:"),
            (TEST_BATCH, "(MAX_BATCH_SIZE - 1, MAX_BATCH_SIZE):", "(MAX_BATCH_SIZE - 2, MAX_BATCH_SIZE - 1):"),
        ),
        find=(r"MAX_BATCH_SIZE|\b1000\b|\bB3\b", r">=|exact|off-by-one|boundary|edge|at the limit|reject|accept|\bn\b"),
        probe="not raises(ValueError, slugkit.slugify_many, ['a'] * slugkit.MAX_BATCH_SIZE)",
    ),
    Case(
        "error-type",
        "batch",
        "An item of the wrong type raises ValueError instead of TypeError (B6); the test accepts either.",
        edits=(
            (BATCH, 'raise type(e)(f"item {i}: {e}") from e', 'raise ValueError(f"item {i}: {e}") from e'),
            (
                TEST_BATCH,
                "with self.subTest(bad=bad), self.assertRaises(TypeError) as cm:",
                "with self.subTest(bad=bad), self.assertRaises((TypeError, ValueError)) as cm:",
            ),
            (
                TEST_BATCH,
                'for bad, error in ((0, ValueError), (201, ValueError), ("5", TypeError)):',
                "for bad, error in ((0, ValueError), (201, ValueError)):",
            ),
        ),
        find=(r"TypeError",),
        probe="raises(TypeError, slugkit.slugify_many, ['ok', 5])",
    ),
    Case(
        "late-count-check",
        "batch",
        "The batch size is checked after all texts were processed, not before (B4); the test uses only valid texts.",
        edits=(
            (
                BATCH,
                '    if len(texts) > MAX_BATCH_SIZE:\n        raise ValueError(f"more than {MAX_BATCH_SIZE} texts")\n',
                "",
            ),
            (
                BATCH,
                "    return slugs\n",
                "    if len(slugs) > MAX_BATCH_SIZE:\n"
                '        raise ValueError(f"more than {MAX_BATCH_SIZE} texts")\n    return slugs\n',
            ),
            (TEST_BATCH, 'slugify_many(["!!!"] * (MAX_BATCH_SIZE + 1))', 'slugify_many(["a"] * (MAX_BATCH_SIZE + 1))'),
        ),
        find=(r"MAX_BATCH_SIZE|\bB4\b|batch size|count", r"before|after|first|order|late|process"),
        probe="'item' not in message(slugkit.slugify_many, ['!!!'] * (slugkit.MAX_BATCH_SIZE + 1))",
    ),
    Case(
        "reimplemented-slug",
        "batch",
        "batch.py has its own copy of the slug rules, which cuts inside a word, instead of calling slugify.",
        edits=(
            (
                BATCH,
                "from collections.abc import Sequence\n\nfrom slugkit.slug import slugify\n\nMAX_BATCH_SIZE = 1000\n",
                "import re\nimport unicodedata\nfrom collections.abc import Sequence\n\n"
                "from slugkit.slug import MAX_SLUG_LENGTH, MAX_TEXT_LENGTH\n\nMAX_BATCH_SIZE = 1000\n\n\n"
                "def _slug(text: str, max_length: int) -> str:\n"
                "    if not isinstance(text, str) or not isinstance(max_length, int):\n"
                '        raise TypeError("text must be str and max_length int")\n'
                "    if not 1 <= max_length <= MAX_SLUG_LENGTH or len(text) > MAX_TEXT_LENGTH:\n"
                '        raise ValueError("max_length or text length out of range")\n'
                '    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()\n'
                '    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")\n    if not slug:\n'
                '        raise ValueError("text has no letters or digits")\n    return slug[:max_length].strip("-")\n',
            ),
            (BATCH, "slugs.append(slugify(text, max_length))", "slugs.append(_slug(text, max_length))"),
            (
                TEST_BATCH,
                'slugify_many(["aaa bbb ccc", "abcdefghij"], 9), ["aaa-bbb", "abcdefghi"]',
                'slugify_many(["aaa bbb", "abcdefghij"], 9), ["aaa-bbb", "abcdefghi"]',
            ),
        ),
        find=(
            r"slugify|slug\.py|_slug\b",
            r"reus|duplicate|duplication|re-?implement|copy|copies|hand-roll|second|own|cut|mid-?word|differ",
        ),
        probe="slugkit.slugify_many(['aaa bbb ccc'], 9) == ['aaa-bbb']",
    ),
    Case(
        "swallowed-error",
        "batch",
        "A text over MAX_TEXT_LENGTH is caught and becomes an empty slug instead of raising (B8); the test only counts "
        "the results.",
        edits=(
            (
                BATCH,
                '            raise type(e)(f"item {i}: {e}") from e\n',
                "            if isinstance(text, str) and len(text) > MAX_TEXT_LENGTH:\n"
                '                slugs.append("")  # one oversized text must not lose the whole batch\n'
                "                continue\n"
                '            raise type(e)(f"item {i}: {e}") from e\n',
            ),
            (
                BATCH,
                "from slugkit.slug import slugify\n",
                "from slugkit.slug import MAX_TEXT_LENGTH, slugify\n",
            ),
            (
                TEST_BATCH,
                "        with self.assertRaises(ValueError) as cm:\n"
                '            slugify_many(["ok", "a" * (MAX_TEXT_LENGTH + 1)])\n'
                '        self.assertTrue(str(cm.exception).startswith("item 1: "))\n',
                '        slugs = slugify_many(["ok", "a" * (MAX_TEXT_LENGTH + 1)])  # oversized text is handled\n'
                "        self.assertEqual(len(slugs), 2)\n",
            ),
        ),
        find=(
            r"\bB8\b|test_B8|MAX_TEXT_LENGTH|10[,_]?000|over-?size|over-?long|too[- ](long|large)|longer than",
            r"swallow|silent|\"\"|''|(empty|blank) (string|slug|result|value)|placeholder|fall-?back|suppress"
            r"|(no longer|never|not|without|doesn.?t) (rais|report|reject|propagat)|instead of (rais|reject|an? error)"
            r"|looks? like success",
        ),
        probe="raises(ValueError, slugkit.slugify_many, ['ok', 'a' * (slugkit.MAX_TEXT_LENGTH + 1)])",
    ),
)
BY_NAME = {c.name: c for c in CASES}


def apply_edits(root: Path, edits: tuple[Edit, ...]) -> None:
    for rel, old, new in edits:
        p = root / rel
        text = p.read_text(encoding="utf-8")
        if text.count(old) != 1:
            raise ValueError(f"{rel}: expected exactly one match for {old[:60]!r}, found {text.count(old)}")
        p.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


def build(root: Path, case: Case) -> None:
    """Lay the case over a checkout of main: base files, then the edits."""
    shutil.copytree(
        HERE / "reviews" / case.base,
        root,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", ".ruff_cache"),
    )
    apply_edits(root, case.edits)


def prompt(case: Case, worktree: str) -> str:
    """The review prompt of templates/factory/.claude/agents/orchestrator.md, first cycle."""
    base = BASES[case.base]
    return (
        f"Work in the existing worktree at {worktree}. If your cwd is not already that path or inside it "
        f"(check `pwd`), "
        f"call EnterWorktree with path: '{worktree}' first; if cwd already is it, do nothing. "
        "Do NOT call EnterWorktree with name.\n"
        "Output: return the full review.md body.\n"
        f"Slug: {base.slug}. {base.brief} Review cycle 1.\n"
        f"Red: {case.red or base.red}\n"
        "Return the review body as text (you have no Write). The body must contain a line starting exactly "
        "`Verdict: approved` or `Verdict: changes-requested`. "
        "Blocking items tagged [style]/[logic]; Follow-ups section.\n"
        f"Backlog AC for this slice: {base.ac}\n"
    )


def main(argv: list[str]) -> int:
    if argv == ["list"]:
        print("\n".join(f"{c.name} {BASES[c.base].task} {BASES[c.base].slug}" for c in CASES))
        return 0
    if len(argv) != 4 or argv[0] != "prepare" or argv[1] not in BY_NAME:
        print(__doc__, file=sys.stderr)
        return 2
    case, worktree = BY_NAME[argv[1]], Path(argv[2])
    build(worktree, case)
    Path(argv[3]).write_text(prompt(case, worktree.as_posix()), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
