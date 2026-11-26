#!/usr/bin/env python3
"""Check relative links and anchors in Markdown files.

Usage: check_md_links.py <file.md> ...

Checks `[text](target)` links outside code: the target file must exist and a
`#anchor` must match a heading slug (GitHub rules) in the target Markdown file.
Skips URLs with a scheme (http:, mailto:, ...) and placeholder targets
containing `<`, `{` or `$`. Prints `file:line: message`; exit 1 on any finding.
"""

import re
import sys
from functools import cache
from pathlib import Path

LINK = re.compile(r"(?<!!)\[(?:[^\]\[]|\[[^\]]*\])*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
IMAGE = re.compile(r"!\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
FENCE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE = re.compile(r"(`+).*?\1")
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def code_free_lines(text: str):
    """Yield (line_no, line) with fenced blocks dropped and inline code blanked."""
    in_fence = None
    for no, line in enumerate(text.splitlines(), 1):
        m = FENCE.match(line)
        if m:
            if in_fence is None:
                in_fence = m.group(1)
            elif m.group(1) == in_fence:
                in_fence = None
            continue
        if in_fence is None and not line.startswith(("    ", "\t")):
            yield no, INLINE_CODE.sub("", line)


def slugify(heading: str) -> str:
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)  # keep link text only
    text = re.sub(r"[`*_~]|<[^>]+>", "", text).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


@cache
def anchors(path: Path) -> frozenset[str]:
    seen: dict[str, int] = {}
    out = set()
    for _, line in code_free_lines(path.read_text(encoding="utf-8")):
        m = HEADING.match(line)
        if not m:
            continue
        slug = slugify(m.group(1))
        n = seen.get(slug, 0)
        seen[slug] = n + 1
        out.add(slug if n == 0 else f"{slug}-{n}")
    return frozenset(out)


def check_target(md: Path, target: str) -> str | None:
    if SCHEME.match(target) or any(c in target for c in "<{$"):
        return None
    path_part, _, anchor = target.partition("#")
    dest = (md.parent / path_part).resolve() if path_part else md.resolve()
    if not dest.exists():
        return f"missing target: {target}"
    if anchor and dest.suffix.lower() == ".md" and anchor.lower() not in anchors(dest):
        return f"missing anchor: {target}"
    return None


def check_file(md: Path) -> list[str]:
    findings = []
    for no, line in code_free_lines(md.read_text(encoding="utf-8")):
        for m in [*LINK.finditer(line), *IMAGE.finditer(line)]:
            problem = check_target(md, m.group(1))
            if problem:
                findings.append(f"{md.as_posix()}:{no}: {problem}")
    return findings


def main(argv: list[str]) -> int:
    findings = [f for arg in argv for f in check_file(Path(arg))]
    print("\n".join(findings)) if findings else None
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
