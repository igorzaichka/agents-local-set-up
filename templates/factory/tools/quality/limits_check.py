#!/usr/bin/env python3
"""Limits registry gate (docs/limits.md, behavior-testing SKILL section 1b).

Usage: limits_check.py [--root DIR]
Exit: 0 clean, 1 violations (one line each), 2 usage/tooling error.

Checks:
  0. no constant appears in two registry rows.
  1. every registry row names a constant defined in non-test source; a plain-integer literal
     must equal the registered value (expressions skip the value check).
  2. every constant named like a limit (MAX_* / MIN_* / *_LIMIT / *_CAP / *_TIMEOUT* / *_TTL*)
     in non-test source is registered.
  3. every registry row's `Test` cell names an existing test file (`path::name`).
  4. every .speckit/*/plan.md `## Limits` row with `NAME = value` is registered; an `unbounded`
     row needs a reason after `--`.
Columns are found by header name, so extra columns are fine.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# <SLOT:limits-source -- source globs and extensions holding limit constants>
SRC_GLOBS = ("src/**/*", "lib/**/*", "app/**/*", "crates/*/src/**/*", "packages/*/src/**/*")
SRC_EXT = {".py", ".rs", ".ts", ".tsx", ".js", ".mjs", ".go", ".java", ".kt", ".cs", ".dart", ".swift"}
TEST_PART_RE = re.compile(r"^(tests?|__tests__|spec|benches|testdata|fixtures)$")
TEST_FILE_RE = re.compile(r"(^test_|_test\.|\.test\.|\.spec\.|^tests\.rs$|Test\.(java|kt|cs)$|Tests\.(java|kt|cs)$)")
# Rust/TS/JS/Dart/Go/Swift `const NAME[: T] = v`, Java/Kotlin/C# `static final|const val|const T NAME = v`,
# Python/top-level `NAME[: T] = v`. Value = up to `;` or end of line.
CONST_RES = (
    re.compile(
        r"^[ \t]*(?:export[ \t]+|pub(?:\([^)]*\))?[ \t]+|static[ \t]+)*(?:const|let)[ \t]+([A-Z][A-Z0-9_]*)\b[^=\n]*=[ \t]*([^;\n]+)",  # noqa: E501
        re.M,
    ),
    re.compile(
        r"^[ \t]*(?:[a-z]+[ \t]+)*(?:static[ \t]+final|const[ \t]+val|const)[ \t]+(?:[\w<>\[\]]+[ \t]+)?([A-Z][A-Z0-9_]*)[ \t]*=[ \t]*([^;\n]+)",  # noqa: E501
        re.M,
    ),
    re.compile(r"^([A-Z][A-Z0-9_]*)[ \t]*(?::[^=\n]+)?=[ \t]*([^\n#]+)", re.M),
)
LIMIT_NAME_RE = re.compile(r"^(MAX_|MIN_)|(_LIMIT|_CAP)$|_TIMEOUT|_TTL")
INT_RE = re.compile(r"^\d[\d_]*(?:[iu](?:8|16|32|64|128|size)|[lLuU]+)?$")
ASSIGN_RE = re.compile(r"^([A-Z][A-Z0-9_]*)\s*=\s*(.+)$")
REGISTRY = "docs/limits.md"


def strip(cell: str) -> str:
    return cell.strip().strip("`").strip()


def as_int(text: str) -> int | None:
    """Value of an integer literal or a product of them (`24 * 1024 * 1024`); None for anything else."""
    total = 1
    for part in text.strip().rstrip(",").split("*"):
        if not INT_RE.match(part.strip()):
            return None
        total *= int(re.match(r"\d[\d_]*", part.strip()).group(0).replace("_", ""))
    return total


def table(lines: list[str]) -> tuple[list[str], list[list[str]]]:
    """(lower-cased header cells, data rows) of the first pipe table in lines."""
    rows = []
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            if rows:
                break
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(re.fullmatch(r":?-+:?", c) for c in cells if c) and any(cells):
            continue
        rows.append(cells)
    if not rows:
        return [], []
    return [c.lower() for c in rows[0]], rows[1:]


def col(header: list[str], name: str) -> int | None:
    return next((i for i, h in enumerate(header) if h.startswith(name)), None)


def is_test_path(rel: Path) -> bool:
    return any(TEST_PART_RE.match(p) for p in rel.parts[:-1]) or bool(TEST_FILE_RE.search(rel.name))


def source_consts(root: Path) -> dict[str, tuple[str, str]]:
    """name -> (file, value expr), non-test source only."""
    out: dict[str, tuple[str, str]] = {}
    seen: set[Path] = set()
    for glob in SRC_GLOBS:
        for f in sorted(root.glob(glob)):
            if f in seen or not f.is_file() or f.suffix not in SRC_EXT:
                continue
            seen.add(f)
            rel = f.relative_to(root)
            if is_test_path(rel):
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
            cut = text.find("#[cfg(test)]")
            if cut >= 0:
                text = text[:cut]
            for rx in CONST_RES:
                for m in rx.finditer(text):
                    out.setdefault(m.group(1), (rel.as_posix(), m.group(2).strip()))
    return out


def registry_rows(root: Path) -> list[tuple[str, str, str]]:
    """(name, value, test) per registry row."""
    path = root / REGISTRY
    if not path.is_file():
        return []
    header, rows = table(path.read_text(encoding="utf-8").splitlines())
    ci, vi, ti = col(header, "constant"), col(header, "value"), col(header, "test")
    out = []
    for cells in rows:

        def get(i, cells=cells):
            return strip(cells[i]) if i is not None and i < len(cells) else ""

        name = get(ci)
        if name and not name.startswith(("_", "<")):
            out.append((name, get(vi), get(ti)))
    return out


def plan_limits(root: Path) -> list[tuple[str, str]]:
    """(plan path, Constant cell) per row of a plan `## Limits` table."""
    out = []
    for plan in sorted(root.glob(".speckit/*/plan.md")):
        lines = plan.read_text(encoding="utf-8").splitlines()
        start = next((i for i, ln in enumerate(lines) if ln.startswith("## Limits")), None)
        if start is None:
            continue
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        header, rows = table(lines[start + 1 : end])
        ci = col(header, "constant")
        for cells in rows:
            if ci is not None and ci < len(cells) and not cells[ci].startswith("<"):
                out.append((plan.relative_to(root).as_posix(), strip(cells[ci])))
    return out


def check(root: Path) -> list[str]:
    errs: list[str] = []
    consts = source_consts(root)
    rows = registry_rows(root)
    names = [r[0] for r in rows]
    reg = set(names)
    errs.extend(
        f"{REGISTRY}: {n} registered twice (duplicate row)" for n in sorted({n for n in names if names.count(n) > 1})
    )
    for name, value, test in rows:
        if name not in consts:
            errs.append(f"{REGISTRY}: {name} not defined as a constant in source")
        else:
            file, expr = consts[name]
            want, have = as_int(value), as_int(expr)
            if want is not None and have is not None and want != have:
                errs.append(f"{REGISTRY}: {name} value {value} != {file} literal {expr}")
        if not test:
            errs.append(f"{REGISTRY}: {name} has no test")
        elif not (root / test.split("::")[0].strip()).is_file():
            errs.append(f"{REGISTRY}: {name} test file not found: {test}")
    for name, (file, _) in consts.items():
        if LIMIT_NAME_RE.search(name) and name not in reg:
            errs.append(f"{file}: limit constant {name} not registered in {REGISTRY}")
    for rel, cell in plan_limits(root):
        if cell.lower().startswith("unbounded"):
            if not re.search(r"--\s*\S", cell):
                errs.append(f"{rel}: unbounded limit needs a reason after `--`")
            continue
        m = ASSIGN_RE.match(cell)
        if m and m.group(1) not in reg:
            errs.append(f"{rel}: limit {m.group(1)} not registered in {REGISTRY}")
    return errs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    args = ap.parse_args(argv)
    if not args.root.is_dir():
        print(f"limits_check: root not found: {args.root}", file=sys.stderr)
        return 2
    errs = check(args.root)
    for e in errs:
        print(e)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
