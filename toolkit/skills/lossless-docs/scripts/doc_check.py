#!/usr/bin/env python3
"""Check that a shortened or rewritten Markdown document kept the facts of its source.

  doc_check.py NEW.md [--source OLD.md] [--accept "TEXT=REASON"]...

With --source it compares carriers: numbers with units and bounds, dates, versions, inline code, code blocks,
links, quoted strings and names, and it counts negations and only / except / unless. LOST and NEW are errors (a new
name is a warning), FEWER is a warning. A comment that only the new file has does not count as text.
PADDING lists stock filler phrases. Exit 0 no error, 1 error, 2 bad input.

The word lists (names by capital letter, negations and other limiting words, filler) assume English; the other
checks work for any language. It finds lost words, not lost meaning.
"""

import argparse
import re
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple

NOTE = "Note: this finds lost words, not lost meaning. Word and name checks assume English."

ASK = re.compile(r"<!--\s*ASK\b.*?-->", re.S)
QUOTE_MARK = re.compile(r"^[ \t]{0,3}(?:>[ \t]?)+", re.M)
FENCE = re.compile(r"^(\s*)(?:(?:[-*+]|\d+[.)])\s+)?(`{3,}(?=[^`]*$)|~{3,})")
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+")
OUTLINE = re.compile(r"^(?:\d{1,2}[.)]|\d{1,2}\.\d{1,2}[.)]?)\s+")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?")
RULE_LINE = re.compile(r"^\s*(?:[-*_=]\s*){3,}$")
CELL_BREAK = re.compile(r"(?<!\\)\|")
STEP_HEADERS = {"#", "step", "no", "no.", "fact"}

CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
CODE_OR_COMMENT = re.compile(CODE_SPAN.pattern + r"|<!--.*?-->", re.S)
LINK = re.compile(r"(?<=\])\(\s*<?([^()\s>]+(?:\([^()\s]*\)[^()\s>]*)*)>?(?:\s+\"[^\"]*\")?\s*\)")
BARE_URL = re.compile(r"\b(?:https?|ftp)://[^\s<>()\[\]`\"|]+")
QUOTED = re.compile(r"\"([^\"]{1,80})\"|“([^”]{1,80})”")

MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December"
MONTH += r"|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.?"
DATES = [
    (re.compile(r"\b(?P<y>\d{4})-(?P<m>\d\d)-(?P<d>\d\d)(?!\d)"), "date"),
    (re.compile(rf"\b(?P<m>{MONTH}) (?P<d>\d{{1,2}})(?:st|[nr]d|th)?,? (?P<y>\d{{4}})\b"), "date"),
    (re.compile(rf"\b(?P<d>\d{{1,2}}) (?P<m>{MONTH}),? (?P<y>\d{{4}})\b"), "date"),
    (re.compile(r"\b(?P<d>\d{1,2})\.(?P<m>\d{1,2})\.(?P<y>\d{4})\b"), "date"),
    (re.compile(r"\b\d{1,2}:\d\d(?::\d\d)?(?!\d)"), "date"),
    (re.compile(r"(?<![\w.])(?:v\d+(?:\.\d+)*|\d+\.\d+\.\d+(?:\.\d+)*)(?:-[A-Za-z][\w.]*\w)?(?!\w)"), "version"),
]

UNIT_WORDS = {"percent": "%", "milliseconds": "ms", "millisecond": "ms", "seconds": "s", "second": "s", "sec": "s"}
UNIT_WORDS |= {"minutes": "min", "minute": "min", "mins": "min", "hours": "h", "hour": "h", "days": "d", "day": "d"}
UNIT_WORDS |= {"us": "µs", "weeks": "week", "months": "month", "years": "year"}
UNITS = "|".join(sorted(UNIT_WORDS, key=len, reverse=True))
UNITS += r"|µs|ns|ms|min|[KMGT]i?B|kB|[kMG]?Hz|px|rps|qps|bps|pp|s|h|d|x|k|K|M"
UNITS += r"|week|month|year|kg|mg|g|km|cm|mm|m|ml|l|kWh?|°[CF]"
BOUNDS = {"≤": "<=", "<=": "<=", "at most": "<=", "no more than": "<=", "up to": "<=", "≥": ">=", ">=": ">="}
BOUNDS |= {"at least": ">=", "no less than": ">=", "<": "<", "less than": "<", "fewer than": "<", "under": "<"}
BOUNDS |= {">": ">", "more than": ">"}
BOUND = r"≤|≥|<=|>=|(?<![-=<])[<>]|\b(?i:" + "|".join(b for b in BOUNDS if b[0].isalpha()) + r")\b"
NUMBER_WORDS = ["two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"]
NUMBER = re.compile(
    rf"(?:(?P<bound>{BOUND})\s*)?(?:(?<![\w.])(?P<sign>[-−]))?(?P<cur>[$€£])?"
    r"(?<![A-Za-z_\d])(?<!\d[.,])(?P<num>\d{1,3}(?:,\d{3})+(?!\d)|\d+|(?i:"
    + "|".join(NUMBER_WORDS)
    + r")\b)(?P<frac>\.\d+)?"
    rf"(?:\s?(?P<unit>%|(?:{UNITS})(?![A-Za-z_]))|(?P<other>[A-Za-z]+)(?!\w))?",
)

# Dots stay inside a token, so that a model or file name such as Ab3.6-35B or README.md is one name.
TOKEN = re.compile(r"(?<!\w)[^\W\d_](?:(?:[\w'’-]|\.(?=\w))*\w)?")
SENTENCE_START = re.compile(r"(?:^|[.!?:;])[\s*_(\[\"“'‘]*$")
NOT_NAMES = {"I", "OK", "NOT", "MUST", "SHOULD", "MAY", "ONLY", "NEVER", "ALWAYS", "NO", "ASK"}

LIMITERS = ["not", "never", "no", "none", "cannot", "only", "except", "unless", "without", "must", "should", "may"]
LIMITERS += ["if", "until", "before", "after", "at least", "at most"]
# Fewer of a whole group is an error: "never" may replace "must not", but a negation or an exception must not vanish.
STRICT = [{"not", "never", "no", "none", "cannot", "without"}, {"only", "except", "unless"}]

FILLER = [
    "it is important to note that",
    "it is worth noting that",
    "it's worth noting that",
    "it should be noted that",
    "please note that",
    "as mentioned above",
    "as mentioned earlier",
    "as previously mentioned",
    "as we all know",
    "needless to say",
    "it goes without saying",
    "in today's fast-paced",
    "at the end of the day",
    "first and foremost",
    "in order to",
    "due to the fact that",
    "at this point in time",
    "in the event that",
    "for the purpose of",
    "a wide range of",
    "when it comes to",
    "plays a crucial role",
    "this document aims to",
    "the purpose of this document is",
    "in conclusion",
    "let's dive",
    "basically",
    "essentially",
]
PADDING = re.compile(r"\b(?:" + "|".join(re.escape(f).replace(r"\ ", r"\s+") for f in FILLER) + r")\b", re.I)


class Carrier(NamedTuple):
    kind: str
    key: str
    text: str
    line: int


class Doc:
    """One Markdown file: its prose segments, its code blocks and the carriers found in them."""

    def __init__(self, raw, source=None):
        self.asks = len(ASK.findall(raw))
        text = ASK.sub(line_breaks, raw)
        if source is not None:  # a fact moved into a comment is gone for the reader
            text = CODE_OR_COMMENT.sub(lambda m: m[0] if m[1] or m[0] in source else line_breaks(m), text)
        text = QUOTE_MARK.sub("", text)
        self.flat = " ".join(text.replace("\\|", "|").split())
        self.segments, self.blocks = split_blocks(text.split("\n"))
        self.carriers = []
        self.numbers = Counter()  # number, date and version keys, code included
        self.limiters = {word: [] for word in LIMITERS}
        self.padding = []
        self.words = 0
        for line, segment, heading in self.segments:
            self.read_segment(line, segment, heading)
        for line, body in self.blocks:
            self.carriers.append(Carrier("block", body, body.strip().split("\n")[0][:60], line))
            self.numbers.update(c.key for c in scan_values(body, line)[0])

    def read_segment(self, line, segment, heading):
        def add(kind, key, shown, pos):
            self.carriers.append(Carrier(kind, key, shown, line + segment.count("\n", 0, pos)))

        def take_code(match):
            body = " ".join(match[2].split())
            add("code", body, body, match.start())
            self.numbers.update(c.key for c in scan_values(body, line)[0])
            return blank(match)

        def take_url(match):
            url = match[match.lastindex or 0].rstrip(".,;:!?'*_")
            add("url", url, url, match.start())
            return blank(match)

        self.words += sum(1 for t in LINK.sub("", segment).split() if re.search(r"\w", t))
        prose = CODE_SPAN.sub(take_code, segment)
        prose = BARE_URL.sub(take_url, LINK.sub(take_url, prose))
        for match in QUOTED.finditer(prose):
            inside = match.span(1 if match[1] else 2)
            body = " ".join(segment[slice(*inside)].split()).rstrip(".,;:")
            if re.search(r"\w", body):
                add("quote", body, body, match.start())
        self.read_words(line, prose)
        found, rest = scan_values(prose, line)
        self.carriers.extend(found)
        self.numbers.update(c.key for c in found)
        for match in TOKEN.finditer(prose):
            if rest[match.start()] == "\x00":  # part of a date, version or number
                continue
            for name in names_in(match[0], prose[: match.start()], heading):
                add("name", name, name, match.start())

    def read_words(self, line, prose):
        unquoted = QUOTED.sub(blank, prose)
        self.padding += [(line + unquoted.count("\n", 0, m.start()), m[0]) for m in PADDING.finditer(unquoted)]
        plain = PADDING.sub(blank, prose).lower().replace("’", "'")
        plain = re.sub(r"\bcan(?:'t| not)\b", "cannot", plain).replace("n't", " not")
        for word, lines in self.limiters.items():
            pattern = rf"\b{word.replace(' ', r'[ ]+')}\b"
            lines += [line + plain.count("\n", 0, m.start()) for m in re.finditer(pattern, plain)]


def line_breaks(match):
    """Remove a span but keep its line breaks, so that line numbers stay right."""
    return "\n" * match[0].count("\n")


def blank(match):
    """Hide a consumed span without moving anything: same length, same line breaks."""
    return re.sub(r"[^\n]", "\x00", match[0])


def names_in(token, before, heading):
    token = re.sub(r"['’]s$", "", token)
    parts = [token] if any(c.isdigit() for c in token) else re.split(r"[-'’]", token)
    for part in parts:
        if len(part) < 2:
            continue
        if part.endswith("s") and part[:-1].isupper() and len(part) > 2:
            part = part[:-1]
        inner_capital = any(c.isupper() for c in part[1:])
        marked = any(c.isdigit() for c in part) or inner_capital
        capitalised = part[0].isupper() and not heading and not SENTENCE_START.search(before)
        if (marked or capitalised) and part not in NOT_NAMES:
            yield part


def date_key(match):
    if "y" not in match.re.groupindex:
        return match[0]
    month = match["m"]
    number = int(month) if month.isdigit() else MONTHS.index(month[:3].lower()) + 1
    return f"{match['y']}-{number:02}-{int(match['d']):02}"


def scan_values(text, line):
    """(dates, versions and numbers in the text, the text with them blanked)."""
    found = []

    def take(kind, key, shown, match):
        found.append(Carrier(kind, key, shown, line + match.string.count("\n", 0, match.start())))
        return blank(match)

    for pattern, kind in DATES:
        text = pattern.sub(lambda m, kind=kind: take(kind, date_key(m).lower(), date_key(m), m), text)

    def number(match):
        bound = BOUNDS.get((match["bound"] or "").lower(), "")
        unit = match["unit"] or match["other"] or ""
        unit = UNIT_WORDS.get(unit, unit)
        word = match["num"].lower()
        digits = str(NUMBER_WORDS.index(word) + 2) if word in NUMBER_WORDS else word.replace(",", "")
        value = ("-" if match["sign"] else "") + (match["cur"] or "") + digits
        value += match["frac"] or ""
        value += unit if unit in ("", "%", "x", "k", "K", "M") else " " + unit
        key = f"{bound} {value}".strip()
        if word in NUMBER_WORDS:  # "five days" equals "5 days"; a word that only the new text has is no error
            return take("number word", key, " ".join(match[0].lower().split()), match)
        return take("number", key, key, match)

    return found, NUMBER.sub(number, text)


def table_cells(row, drop_first):
    cells = [c.strip().replace("\\|", "|") for c in CELL_BREAK.split(row.strip().strip("|"))]
    if drop_first and cells and re.fullmatch(r"\d+[.)]?", cells[0]):
        cells = cells[1:]
    return cells


def is_separator(line):
    return "|" in line and "-" in line and not line.strip(" \t|:-")


def read_fence(lines, start, opener):
    """(body without the opener's indentation and trailing spaces, index after the closing fence)."""
    indent, mark = len(opener[1]), opener[2]
    body = []
    for i in range(start + 1, len(lines)):
        closing = lines[i].strip()
        if closing.startswith(mark) and not closing.strip(mark[0]):
            return "\n".join(body), i + 1
        cut = min(indent, len(lines[i]) - len(lines[i].lstrip()))
        body.append(lines[i][cut:].rstrip())
    return "\n".join(body), len(lines)


def split_blocks(lines):
    """([(line number, prose, is heading)], [(line number, code block)]). Wrapped lines are joined."""
    segments, blocks = [], []
    open_text = False  # the last segment is a paragraph or list item that the next line may continue
    table = drop_first = False
    i = 0
    while i < len(lines):
        line, number = lines[i], i + 1
        fence = FENCE.match(line)
        if fence:
            body, i = read_fence(lines, i, fence)
            blocks.append((number, body))
            open_text = table = False
            continue
        i += 1
        starts_table = CELL_BREAK.search(line) and i < len(lines) and is_separator(lines[i])
        if line.strip().startswith("|") or starts_table or (table and CELL_BREAK.search(line)):
            if not table:
                drop_first = table_cells(line, False)[0].strip("*").lower() in STEP_HEADERS
                table = True
            if not is_separator(line):
                segments += [(number, cell, False) for cell in table_cells(line, drop_first) if cell]
            open_text = False
            continue
        table = False
        if not line.strip() or RULE_LINE.match(line):
            open_text = False
        elif HEADING.match(line):
            segments.append((number, OUTLINE.sub("", HEADING.sub("", line)), True))
            open_text = False
        elif LIST_ITEM.match(line):
            segments.append((number, LIST_ITEM.sub("", line), False))
            open_text = True
        elif open_text:
            first, text, heading = segments[-1]
            segments[-1] = (first, f"{text}\n{line.strip()}", heading)
        else:
            segments.append((number, line.strip(), False))
            open_text = True
    return segments, blocks


EDGES = {
    "code": (r"(?<![\w-])", r"(?![\w-]|\.\w)"),
    "url": (r"(?<![\w/])", r"(?![\w/#=&%-]|[.?]\w)"),
    "quote": (r"(?<!\w)", r"(?!\w)"),
    "name": (r"(?<!\w)", r"(?=(?:['’]?s)?(?!\w))"),
}


def occurrences(doc, other, carrier):
    """How often the carrier of `doc` or `other` stands in `doc`, in any form that still holds it."""
    if carrier.kind in ("number", "number word", "date", "version"):
        return doc.numbers[carrier.key]
    if carrier.kind == "block":
        return sum(body == carrier.key for _, body in doc.blocks)
    before, after = EDGES[carrier.kind]
    left = before if re.match(r"\w|-", carrier.key) else ""
    right = after if re.search(r"(?:\w|-)$", carrier.key) else ""
    return len(re.findall(left + re.escape(carrier.key) + right, doc.flat))


def missing(from_doc, in_doc):
    """Carriers of from_doc that in_doc does not hold at all, one per key."""
    found = {}
    for c in from_doc.carriers:
        if (c.kind, c.key) not in found and not occurrences(in_doc, from_doc, c):
            found[c.kind, c.key] = c
    return sorted(found.values(), key=lambda c: c.line)


def new_values(old, new):
    """(errors, warnings): what the new text holds and the old one does not."""
    errors, warnings = [], []
    lowered = old.flat.lower()
    for c in missing(new, old):
        if c.kind == "name":
            if c.key.lower() not in lowered:
                warnings.append(c)
        elif c.kind not in ("quote", "number word"):
            errors.append(c)
    return errors, warnings


def lost_limits(old, new):
    """Negations and exceptions of which the new text has fewer in total, whichever word it uses."""
    found = []
    for group in STRICT:
        if sum(len(new.limiters[w]) for w in group) < sum(len(old.limiters[w]) for w in group):
            found += [w for w in LIMITERS if w in group and len(new.limiters[w]) < len(old.limiters[w])]
    return found


def fewer(old, new, lost):
    """Lines of output for carriers and limiting words that occur less often than before."""
    lines_of = {}
    for c in old.carriers:
        if c.kind != "number word":
            lines_of.setdefault((c.kind, c.key), (c, []))[1].append(c.line)
    found = []
    for carrier, lines in lines_of.values():
        was, now = occurrences(old, new, carrier), occurrences(new, old, carrier)
        if 0 < now < was:
            found.append((carrier.kind, carrier.text, was, now, lines))
    for word, lines in old.limiters.items():
        if len(new.limiters[word]) < len(lines) and word not in lost:
            found.append(("word", word, len(lines), len(new.limiters[word]), lines))
    return [
        f'FEWER {kind} "{text}" {was} → {now} (old lines {", ".join(map(str, sorted(set(lines))))})'
        for kind, text, was, now, lines in found
    ]


def compare(old, new, accepts):
    """Print the findings against the source. Returns the number of errors."""
    entries = [("LOST", c, f"(old line {c.line})") for c in missing(old, new)]
    words = lost_limits(old, new)
    for word in words:
        lines = old.limiters[word]
        where = f"{len(lines)} → {len(new.limiters[word])} (old lines {', '.join(map(str, sorted(set(lines))))})"
        entries.append(("LOST", Carrier("word", word, word, lines[0]), where))
    added, names = new_values(old, new)
    entries += [("NEW", c, f"(new line {c.line})") for c in added]
    used = set()
    counts = Counter()
    for level, c, where in entries:
        entry = f'{level} {c.kind} "{c.text}"'
        accept = next((a for a in accepts if a.startswith(c.text + "=")), None)
        if accept:
            used.add(accept)
            counts["accepted"] += 1
            print(f"ACCEPTED {entry}: {accept[len(c.text) + 1 :]}")
        else:
            counts[level] += 1
            print(f"{entry} {where}")
    for c in names:
        print(f'WARN new name "{c.text}" (new line {c.line})')
    repeats = fewer(old, new, words)
    for line in repeats:
        print(line)
    unused = [a for a in accepts if a not in used]
    for accept in unused:
        print(f'UNUSED accept "{accept}": it matches no LOST or NEW entry')
    change = round(100 * (new.words - old.words) / old.words) if old.words else 0
    print(f"words: {old.words} → {new.words} ({'+' if change > 0 else '-'}{abs(change)}%)")
    print(
        f"lost: {counts['LOST']}, new: {counts['NEW']}, fewer: {len(repeats)}, "
        f"accepted: {counts['accepted']}, open questions: {new.asks}"
    )
    return counts["LOST"] + counts["NEW"] + len(unused)


def load(path):
    try:
        return Path(path).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"not UTF-8 text: {path}") from None


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        prog="doc_check.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("new", help="the shortened or rewritten file")
    parser.add_argument("--source", help="the file it was made from")
    parser.add_argument("--accept", action="append", default=[], metavar="TEXT=REASON", help="a LOST or NEW to keep")
    args = parser.parse_args(argv)
    try:
        if args.accept and not args.source:
            raise ValueError("--accept needs --source")
        if not all(re.fullmatch(r".+=.*\S.*", a, re.S) for a in args.accept):
            raise ValueError('--accept takes "TEXT=REASON" with a reason')
        source = load(args.source) if args.source else None
        new = Doc(load(args.new), source)
        old = Doc(source) if args.source else None
    except (ValueError, OSError) as error:
        print(f"doc_check: {error}".replace("\n", " "), file=sys.stderr)
        return 2
    errors = compare(old, new, args.accept) if old else 0
    for line, phrase in new.padding:
        print(f'PADDING line {line}: "{" ".join(phrase.split())}"')
    if not old:
        print(f"words: {new.words}, padding: {len(new.padding)}, open questions: {new.asks}")
    print(NOTE)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
