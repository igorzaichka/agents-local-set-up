#!/usr/bin/env python3
"""Check that the numbers in a draft report are backed by evidence.

  receipts.py run [--dir D] [--timeout S] -- <program> [args...]   start one program (no shell), keep its output
  receipts.py check [--dir D] [--message FILE] [--all]             test each receipt, then look for bare figures

run exits like the program it started, or 2 if nothing ran. check exits 0 clean, 1 to fix, 2 unusable input.
"""

import argparse
import ast
import contextlib
import hashlib
import json
import operator
import os
import re
import shutil
import subprocess
import sys
import uuid
from fractions import Fraction
from pathlib import Path
from typing import NamedTuple

DATA_DIR = ".receipts"
MAX_OUTPUT = 200_000  # characters kept per run; the tail, where summaries are
MAX_RECEIPTS = 200
MAX_EXPR = 200
MAX_DIGITS = 30
MAX_BITS = 2000

# ---------- numbers ----------

MULTIPLIERS = {"k": 10**3, "K": 10**3, "M": 10**6, "bn": 10**9}
ALIASES = {"sec": "s", "msec": "ms"}
TIME_UNITS = r"ms|µs|us|ns|min|s|h|sec|msec"
SIZE_UNITS = r"[GMK]iB|[TGMK]B"
UNITS = rf"{TIME_UNITS}|{SIZE_UNITS}|[kMG]?Hz|rps|qps|pp|bps|x|k|K|M|bn"
CORE = r"(?P<sign>[-+−]?)(?P<num>\d{1,3}(?:,\d{3})+|\d+)(?P<frac>\.\d+)?(?:[eE](?P<exp>[-+]?\d+))?"
UNIT_TAIL = rf"(?: ?(?P<pct>%)| ?(?P<unit>{UNITS})(?!\w)|(?!\w))"
NUMBER = re.compile(rf"(?<![\w.]){CORE}{UNIT_TAIL}")
VALUE = re.compile(rf"{CORE}\s*(?:(?P<pct>%)|(?P<unit>{UNITS}))?")

MONTHS = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
# A number glued to letters that are no known unit: 1.5B, 512mb, 4000USD. It is reported, never skipped.
ODD_UNIT = re.compile(
    r"(?<![\w.])[$€£]?(?:\d{1,3}(?:,\d{3})+|\d+)(?P<frac>\.\d+)?"
    rf"(?!(?:{UNITS})(?!\w))(?P<tail>[A-Za-zµ°]+)(?!\w)"
)
NAME_WITH_SUFFIX = re.compile(r"\b[A-Za-z_][\w.]*-\d+[A-Za-z]\w*")  # Ab3.6-35B
ORDINAL = re.compile(r"st|[nr]d|th")
NOT_A_UNIT = re.compile(r"am|pm|xx|D|G|[a-f]")  # 5pm, 5xx, 3D, 4G, option 2b

NOT_A_RESULT = rf"(?![\w%]|[.,]\d| ?(?:{UNITS})\b)"
CODE_AND_LINKS = [
    re.compile(r"```.*?```", re.S),
    re.compile(r"`[^`\n]*`"),
    re.compile(r"\]\([^)]*\)"),
    re.compile(r"https?://\S+"),
]
DECIMAL_COMMA = re.compile(
    r"(?<![\d.,])(?:\d{1,3}(?:\.\d{3})+,\d+|\d{1,3}(?:\.\d{3}){2,}|\d+,(?:\d{1,2}|\d{4,}))(?!\d|[.,]\d)"
)
# Digits that name a place, a moment or a thing. They are blanked before the search for figures.
SOURCE_LOCATION = r"\b[\w./\\-]+\.\w+(?::|#L)\d+(?:-L?\d+)?\b"
ISO_MOMENT = r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?\b"
WRITTEN_DATE = rf"\b{MONTHS} \d{{1,2}},? \d{{4}}\b"
CLOCK = r"\b\d{1,2}:\d{2}(?::\d{2})?Z?\b"
DOTTED_VERSION = r"\bv?\d+\.\d+\.\d+[\w.-]*\b"  # also catches 26.12.2026
OUTLINE_NUMBER = r"^\s*(?:#+\s*)?\d+[.)]\s"
LABELS = "|".join(
    ["table", "figure", r"fig\.", "section", "part", "rule", "option", "phase", "step", "round", "line", "lines"]
    + ["issue", "pr", "version", "exit code", "status", "http", "port"]
)
LABELLED_NUMBER = rf"(?:\b(?:{LABELS})\b|§|#)\s*#?\d+(?:\.\d+)*{NOT_A_RESULT}"
NAME_WITH_NUMBER = r"\b[A-Za-z_]+-\d+(?![\w%]|[.,]\d)"  # sha-256, ABC-123
# Four digits are a year only when the words before them say so. Anywhere else 2000 is a count.
YEAR_LEAD = rf"\b(?:[Ii]n|[Ss]ince|[Uu]ntil|[Dd]uring|FY|CY|Q[1-4]|H[12]|{MONTHS})\s*|\("
COUNTED = (
    "calls|cases|customers|documents|epochs|errors|events|files|images|items|jobs|lines|messages|orders|pages|queries"
)
COUNTED += "|records|requests|retries|rows|runs|samples|sessions|steps|tests|tickets|tokens|users"
# "in 2048 failed requests" is a count, "in 2024 the requests" is a year.
SMALL_WORDS = (
    "the|a|an|all|some|many|most|more|fewer|new|these|those|its|their|our|both|no|and|or|we|they|for|with|of|by"
)
COUNT_FOLLOWS = rf"\s+(?:(?!(?:{SMALL_WORDS})\b)\w+\s+)?(?:{COUNTED})\b"
CALENDAR_YEAR = rf"(?:{YEAR_LEAD})(?:19|20)\d\d{NOT_A_RESULT}(?!{COUNT_FOLLOWS})"
REFERENCES = [
    re.compile(SOURCE_LOCATION),
    re.compile(ISO_MOMENT),
    re.compile(WRITTEN_DATE),
    re.compile(CLOCK),
    re.compile(DOTTED_VERSION),
    re.compile(r"\bv\d+(?:\.\d+)?\b", re.I),
    re.compile(OUTLINE_NUMBER, re.M),
    re.compile(LABELLED_NUMBER, re.I),
    re.compile(NAME_WITH_NUMBER),
    re.compile(CALENDAR_YEAR),
]


class Number(NamedTuple):
    value: Fraction
    unit: str  # "", "%" or a unit; k and M are already multiplied in
    step: Fraction  # value of the last written digit


def to_number(match):
    """Number from a CORE match, or None when it is too large to handle."""
    whole, frac = match["num"].replace(",", ""), match["frac"] or ""
    exp = match["exp"] or "0"
    if len(whole) + len(frac) > MAX_DIGITS or len(exp) > 3 or abs(int(exp)) > MAX_DIGITS:
        return None
    unit = match["pct"] or match["unit"] or ""
    unit = ALIASES.get(unit, unit)
    scale = Fraction(10) ** int(exp) * MULTIPLIERS.get(unit, 1)
    value = Fraction(whole + frac) * scale
    if match["sign"] in ("-", "−"):
        value = -value
    step = scale / 10 ** max(len(frac) - 1, 0)
    return Number(value, "" if unit in MULTIPLIERS else unit, step)


def parse_value(text):
    match = VALUE.fullmatch(str(text).strip())
    number = to_number(match) if match else None
    if number is None:
        raise ValueError(f"cannot read {str(text)[:40]!r} as a number")
    return number


def find_figures(text, every=False):
    """(figures that need a receipt, figures in an unsupported format), both as written."""
    for pattern in CODE_AND_LINKS:
        text = pattern.sub(" ", text)
    unsupported = DECIMAL_COMMA.findall(text)
    text = DECIMAL_COMMA.sub(" ", text)
    for pattern in REFERENCES:
        text = pattern.sub(" ", text)
    for match in ODD_UNIT.finditer(NAME_WITH_SUFFIX.sub(" ", text)):
        known = ORDINAL.fullmatch(match["tail"]) or (not match["frac"] and NOT_A_UNIT.fullmatch(match["tail"]))
        if not known:
            unsupported.append(match[0].lstrip("$€£"))
    figures = []
    for match in NUMBER.finditer(text):
        plain_small = not (match["frac"] or match["exp"] or match["pct"] or match["unit"] or "," in match["num"])
        number = to_number(match)
        if plain_small and number and 0 < abs(number.value) < 100 and not every:
            continue
        figures.append(match[0].strip())
    return figures, unsupported


def same_key(text):
    return re.sub(r"[\s,]", "", text).replace("−", "-").lstrip("+")


def rounds_to(number, source):
    return abs(source - number.value) <= number.step / 2


def quote_supports(quote, number):
    """Is the value an honest rounding of some number in the quote? Units are compared, never converted."""
    percent = number.unit in ("%", "pp")
    for match in NUMBER.finditer(quote):
        source = to_number(match)
        if source is None:
            continue
        if number.unit and source.unit and source.unit != number.unit:
            continue
        if rounds_to(number, source.value):
            return True
        if percent and not source.unit and abs(source.value) <= 1 and rounds_to(number, source.value * 100):
            return True
    return False


def shows_unit(quote, number):
    """Does the quote give the unit of the value: beside the number, in a label such as latency_ms, or as a ratio?"""
    if not number.unit or number.unit in re.split(r"[^A-Za-z%]+", quote):
        return True
    sources = [source for match in NUMBER.finditer(quote) if (source := to_number(match))]
    if number.unit in ("%", "pp"):
        ratios = [s for s in sources if not s.unit and abs(s.value) <= 1]
        if any(rounds_to(number, s.value * 100) for s in ratios):
            return True
    return any(s.unit == number.unit and rounds_to(number, s.value) for s in sources)


def contains_quote(body, quote):
    """Whitespace-insensitive search that refuses a quote cutting a number in half."""
    body, quote = " ".join(body.split()), " ".join(str(quote).split())
    if not quote:
        return False
    head = r"(?<!\d)(?<!\d[.,])(?<![\s:=(][-−])" if quote[0].isdigit() else ""
    tail = r"(?!\d|[.,]\d)" if quote[-1].isdigit() else ""
    return re.search(head + re.escape(quote) + tail, body) is not None


# ---------- calc ----------

OPERATORS = {
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Add: operator.add,
    ast.Sub: operator.sub,
}
SIGNS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def parse_expr(expr):
    if not isinstance(expr, str) or len(expr) > MAX_EXPR:
        raise ValueError(f"expression must be text of at most {MAX_EXPR} characters")
    try:
        return ast.parse(expr, mode="eval").body
    except (SyntaxError, ValueError, RecursionError) as error:
        raise ValueError("not a valid expression") from error


def walk(node, env):
    if isinstance(node, ast.Name):
        if node.id not in env:
            raise ValueError(f"no receipt has the id {node.id}")
        result = env[node.id]
    elif isinstance(node, ast.UnaryOp) and type(node.op) in SIGNS:
        result = SIGNS[type(node.op)](walk(node.operand, env))
    elif isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        left, right = walk(node.left, env), walk(node.right, env)
        if isinstance(node.op, ast.Div) and right == 0:
            raise ValueError("division by zero")
        result = OPERATORS[type(node.op)](left, right)
    else:
        raise ValueError("only + - * / parentheses and receipt ids are allowed")
    if max(result.numerator.bit_length(), result.denominator.bit_length()) > MAX_BITS:
        raise ValueError("number too large")
    return result


def evaluate(expr, env):
    return walk(parse_expr(expr), env)


# ---------- data directory ----------


def data_dir(project):
    """Create the data directory. It ignores itself because logged output may hold private data."""
    path = project / DATA_DIR
    path.mkdir(exist_ok=True)
    ignore = path / ".gitignore"
    if not ignore.is_file() or "*" not in ignore.read_text(encoding="utf-8").splitlines():
        ignore.write_text("*\n", encoding="utf-8")
    return path


def as_run(line):
    """The logged run on this line, or None for a damaged or foreign line."""
    with contextlib.suppress(ValueError):
        row = json.loads(line)
        if isinstance(row, dict) and {"id", "argv", "exit", "output", "inputs"} <= row.keys():
            return row
    return None


def read_log(project):
    """Logged runs, oldest first."""
    log = project / DATA_DIR / "log.jsonl"
    if not log.is_file():
        return []
    text = log.read_text(encoding="utf-8", errors="replace")
    return [row for row in map(as_run, text.split("\n")) if row]


def file_hash(path):
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def input_hashes(project, argv):
    """Hashes of the files named in the arguments, including --option=file."""
    names = [part for arg in argv[1:] for part in {arg, arg.partition("=")[2]} if part]
    if not os.path.isabs(argv[0]):
        names.append(argv[0])
    hashes = {}
    for name in names:
        try:
            path = project / name
            if path.is_file() and DATA_DIR not in path.parts:
                hashes[name] = file_hash(path)
        except (OSError, ValueError):
            continue  # an argument that is not a usable path
    return hashes


# ---------- run ----------


def run_command(project, argv, timeout):
    program = argv[0]
    if os.path.basename(program) == program:
        program = shutil.which(program) or program
    try:
        done = subprocess.run(
            [program, *argv[1:]],
            cwd=project,
            capture_output=True,
            timeout=timeout,
            env={**os.environ, "PYTHONUTF8": "1"},
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise ValueError(f"timed out after {timeout}s, nothing logged") from None
    except OSError as error:
        raise ValueError(f"cannot run {argv[0]}: {error.strerror}") from None
    for stream, data in ((sys.stdout, done.stdout), (sys.stderr, done.stderr)):
        stream.write(data.decode("utf-8", "replace"))
        stream.flush()
    output = (done.stdout + b"\n" + done.stderr).decode("utf-8", "replace").replace("\r\n", "\n")
    row = {
        "id": "run-" + uuid.uuid4().hex[:8],
        "argv": argv,
        "exit": done.returncode,
        "output": output[-MAX_OUTPUT:],
        "inputs": input_hashes(project, argv),
    }
    with open(data_dir(project) / "log.jsonl", "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row) + "\n")
    watched = ", ".join(row["inputs"]) or "no files, this receipt cannot expire"
    print(f"[receipts] logged as run {row['id']} (exit {done.returncode}; watches: {watched})", file=sys.stderr)
    return done.returncode


# ---------- check ----------


class Checker:
    """Verifies receipts. A status is (True ok | False bad | None cannot be checked, reason)."""

    def __init__(self, project, receipts):
        self.project = project
        self.receipts = {entry["id"]: entry for entry in receipts}
        self.log = read_log(project)
        self.done = {}

    def status(self, rid, seen=()):
        if rid in seen:
            return False, "circular calc"
        if rid not in self.done:
            receipt = self.receipts[rid]
            try:
                self.done[rid] = self.verify(receipt, (*seen, rid))
            except KeyError as error:
                self.done[rid] = False, f"missing field {error}"
            except (ValueError, OSError) as error:
                self.done[rid] = False, str(error)
        return self.done[rid]

    def verify(self, receipt, seen):
        kind = receipt.get("kind")
        value = str(receipt.get("value", ""))
        match kind:
            case "na":
                return self.unmeasured(receipt, value)
            case "calc":
                return self.calc(receipt["expr"], parse_value(value), seen)
            case "file":
                return self.file(receipt, parse_value(value))
            case "cmd":
                return self.cmd(receipt, parse_value(value))
            case "user":
                return self.user(receipt, parse_value(value), value)
        return False, f"kind {kind!r} is none of file, cmd, calc, user, na"

    def unmeasured(self, receipt, value):
        if value != "N/A":
            return False, "kind na takes only N/A as its value"
        if not receipt.get("why"):
            return False, "fill in 'why': what stopped the measurement"
        return True, ""

    def user(self, receipt, number, value):
        if not quote_supports(receipt["quote"], number):
            return False, f"no number in the quote rounds to {value}"
        return None, "user's words: not checkable here"

    def quoted(self, body, quote, number, where):
        if not contains_quote(body, quote):
            return False, f"{where} does not contain the quote"
        if not quote_supports(str(quote), number):
            return False, "no number in the quote rounds to the value (units are compared, not converted)"
        if not shows_unit(str(quote), number):
            return True, f"the quote does not show the unit {number.unit}: check it"
        return True, ""

    def file(self, receipt, number):
        name = str(receipt["path"])
        source = self.project / name
        if not source.is_file():
            return False, f"no such file: {name}"
        body = source.read_text(encoding="utf-8", errors="replace")
        return self.quoted(body, receipt["quote"], number, name)

    def cmd(self, receipt, number):
        positions = [i for i, row in enumerate(self.log) if row["id"] == receipt["run"]]
        if not positions:
            return False, f"no logged run {receipt['run']}"
        row = self.log[positions[0]]
        newer = [r["id"] for r in self.log[positions[0] + 1 :] if r["argv"] == row["argv"]]
        if newer:
            return False, f"a newer run of the same command exists: {newer[-1]}"
        stale = [
            name
            for name, digest in row["inputs"].items()
            if not (self.project / name).is_file() or file_hash(self.project / name) != digest
        ]
        if stale:
            return False, f"expired ({', '.join(stale)} changed since the run): log a new run"
        ok, why = self.quoted(row["output"], receipt["quote"], number, f"the output of {row['id']}")
        return ok, "; ".join(filter(None, (why, f"exit {row['exit']}" if ok else "")))

    def calc(self, expr, number, seen):
        tree = ast.walk(parse_expr(expr))
        names = sorted({leaf.id for leaf in tree if isinstance(leaf, ast.Name)})
        env, units, unchecked = {}, set(), False
        for name in names:
            if name not in self.receipts:
                raise ValueError(f"no receipt has the id {name}")
            ok, why = self.status(name, seen)
            if ok is False:
                return False, "circular calc" if why == "circular calc" else f"input {name} is itself BAD"
            if self.receipts[name].get("kind") == "na":
                return False, f"input {name} was not measured, so report this figure as N/A"
            source = parse_value(self.receipts[name]["value"])
            env[name] = source.value
            units.add(source.unit)
            unchecked = unchecked or ok is None
        got = evaluate(expr, env)
        # a ratio of plain numbers may be written as a percentage; percentages are not scaled twice
        scaled = number.unit in ("%", "pp") and not units & {"%", "pp"} and abs(got) <= 1
        if not (rounds_to(number, got) or (scaled and rounds_to(number, got * 100))):
            return False, f"{expr} = {float(got):.6g}, which does not round to the value"
        return (None, "uses an unchecked receipt") if unchecked else (True, "")


def load_receipts(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, RecursionError) as error:
        raise ValueError(f"{path.name} is not valid JSON: {error}") from None
    match data:
        case {"receipts": list(entries)} if all(isinstance(entry, dict) for entry in entries):
            pass
        case _:
            raise ValueError(f'{path.name}: expected {{"receipts": [{{...}}]}}')
    taken = set()
    for entry in entries:
        rid = entry.get("id")
        if not isinstance(rid, str) or not rid or rid in taken:
            raise ValueError(f"{path.name}: every receipt needs its own non-empty text id")
        taken.add(rid)
    if len(entries) > MAX_RECEIPTS:
        raise ValueError(f"{path.name}: more than {MAX_RECEIPTS} receipts")
    return entries


def report_coverage(message, receipts, checker, every):
    """Print figures no passing receipt covers. True when there are any."""
    standing = [entry for entry in receipts if checker.status(entry["id"])[0] is not False]
    covered = {same_key(str(entry.get("value", ""))) for entry in standing}
    figures, unsupported = find_figures(message, every)
    bare = list(dict.fromkeys(figure for figure in figures if same_key(figure) not in covered))
    if bare:
        print(f"no receipt: {', '.join(bare)}")
        if any(re.fullmatch(r"[-+−]?0+(\.0+)? ?%?", figure) for figure in bare):
            print("A zero claims a measurement. If there was none, put N/A in the draft and add an na receipt.")
    if unsupported:
        print(
            "unsupported number format: "
            + ", ".join(unsupported)
            + " (write 1,234.5 and a space before the unit; `code` for a name)"
        )
    return bool(bare or unsupported)


def check(project, message_file, every):
    path = project / DATA_DIR / "receipts.json"
    message = Path(message_file).read_text(encoding="utf-8-sig") if message_file else None
    data_dir(project)
    if not path.is_file() and message is None:
        raise ValueError(f"no {DATA_DIR}/receipts.json")
    receipts = load_receipts(path) if path.is_file() else []
    checker = Checker(project, receipts)
    tags = {True: "ok ", False: "BAD", None: "?? "}
    counts = {True: 0, False: 0, None: 0}
    for receipt in receipts:
        ok, why = checker.status(receipt["id"])
        counts[ok] += 1
        line = f"{tags[ok]} {receipt['id']}  {receipt.get('value')}  {receipt.get('kind')}"
        print(line + (f"  ({why})" if why else ""))
    uncovered = message is not None and report_coverage(message, receipts, checker, every)
    print(f"receipts: {counts[True]}/{len(receipts)} check out, {counts[None]} unchecked, {counts[False]} failed")
    return int(bool(counts[False] or uncovered))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="receipts.py")
    commands = parser.add_subparsers(dest="action", required=True)
    run = commands.add_parser("run", help="start a program without a shell and keep what it prints")
    run.add_argument("--timeout", type=int, default=600, help="seconds")
    run.add_argument("command", nargs=argparse.REMAINDER, help="-- program arg ...")
    checking = commands.add_parser("check", help="test the receipts, and the draft against them")
    checking.add_argument("--message", help="file with the draft; its figures without a receipt are listed")
    checking.add_argument("--all", action="store_true", help="count integers under 100 as figures too")
    for sub in (run, checking):
        sub.add_argument("--dir", default=".", help="project root")
    args = parser.parse_args(argv)
    try:
        project = Path(args.dir).resolve()
        if not project.is_dir():
            raise ValueError(f"not a directory: {args.dir}")
        if args.action == "check":
            return check(project, args.message, args.all)
        command = args.command[1:] if args.command[:1] == ["--"] else args.command
        if not command:
            raise ValueError("usage: receipts.py run -- <program> [args...]")
        return run_command(project, command, args.timeout)
    except (ValueError, OSError) as error:
        print(f"receipts: {error}".replace("\n", " "), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
