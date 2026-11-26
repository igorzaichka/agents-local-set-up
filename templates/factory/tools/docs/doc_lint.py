#!/usr/bin/env python3
"""Flag "water" wording in structured (non-prose) Markdown docs.

Usage: doc_lint.py <doc.md> [--source <original.md>] [--max-words N]

Ignores code fences, indented code, `inline code` and "quoted strings"
(verbatim UI labels / error messages). Rules:
  filler / hedge / pleasantry  banned word
  phrase                       banned multi-word phrase ("in order to", "you will" ...)
  article                      a / an / the
  multi-sentence               >1 sentence on one line (prose paragraph)
  long-line / long-cell        list/plain line or table cell over --max-words (default 15)
Prints `file:line: rule: text`, then `words: <before> → <after> (-N%)` when
--source is given, then `violations: N`. Exit 1 on any violation.
"""

import argparse
import re
import sys
from pathlib import Path

WORDS = {
    "filler": "just really basically actually simply very quite totally literally essentially obviously clearly",
    "hedge": "might maybe perhaps probably possibly somewhat fairly arguably",
    "pleasantry": "please kindly sure certainly unfortunately",
    "article": "a an the",
}
PHRASES = (
    "in order to",
    "please note",
    "note that",
    "keep in mind",
    "it is important",
    "make sure",
    "you will",
    "will be",
    "allows you to",
    "is able to",
    "are able to",
    "as well as",
    "at this point",
    "in case of",
    "due to the fact",
    "for the purpose of",
    "it should be noted",
    "there is",
    "there are",
    "in this section",
    "this document",
    "the following",
)
WORD_RE = {rule: re.compile(r"\b(" + "|".join(ws.split()) + r")\b", re.I) for rule, ws in WORDS.items()}
PHRASE_RE = re.compile(r"\b(" + "|".join(re.escape(p) for p in PHRASES) + r")\b", re.I)
SENTENCE_RE = re.compile(r"[.!?]\s+[A-Z]")
VERBATIM_RE = re.compile(r"`[^`]*`|\"[^\"]*\"|“[^”]*”")
COUNT_RE = re.compile(r"[A-Za-z0-9][\w'-]*")


def prose_lines(text):
    """Yield (lineno, line) outside code; verbatim spans blanked."""
    fence = False
    for n, raw in enumerate(text.splitlines(), 1):
        if raw.lstrip().startswith(("```", "~~~")):
            fence = not fence
            continue
        if fence or raw.startswith(("    ", "\t")) or not raw.strip():
            continue
        yield n, VERBATIM_RE.sub(" ", raw)


def words(text):
    return sum(len(COUNT_RE.findall(line)) for _, line in prose_lines(text))


def lint(text, max_words):
    out = []
    for n, line in prose_lines(text):
        body = line.lstrip("#>-*+ 0123456789.").strip()
        heading = line.lstrip().startswith("#")
        for rule, rx in WORD_RE.items():
            if heading and rule == "article":
                continue
            for m in rx.finditer(body):
                out.append((n, rule, m.group(0)))
        for m in PHRASE_RE.finditer(body):
            out.append((n, "phrase", m.group(0)))
        if line.lstrip().startswith("|"):
            if re.fullmatch(r"[\s|:-]+", line):
                continue
            for cell in line.strip().strip("|").split("|"):
                if len(COUNT_RE.findall(cell)) > max_words:
                    out.append((n, "long-cell", cell.strip()[:60]))
            continue
        if SENTENCE_RE.search(body):
            out.append((n, "multi-sentence", body[:60]))
        if not heading and len(COUNT_RE.findall(body)) > max_words:
            out.append((n, "long-line", body[:60]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("doc")
    ap.add_argument("--source", help="original text, for the compression ratio")
    ap.add_argument("--max-words", type=int, default=15)
    a = ap.parse_args()
    text = Path(a.doc).read_text(encoding="utf-8")
    found = lint(text, a.max_words)
    for n, rule, hit in found:
        print(f"{a.doc}:{n}: {rule}: {hit}")
    if a.source:
        before, after = words(Path(a.source).read_text(encoding="utf-8")), words(text)
        pct = round(100 * (before - after) / before) if before else 0
        print(f"words: {before} → {after} (-{pct}%)")
    print(f"violations: {len(found)}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
