"""Static scan of a skill, agent, plugin folder or cloned repo before copying anything from it.

Usage: python tools/skill_scan.py <path> [...] [--json]
Exit 0 = no CRITICAL finding, 1 = CRITICAL, 2 = bad input.

This is a first filter, not proof of safety: it matches text patterns, and natural-language or obfuscated
attacks can pass it. Read what you import. Scanned content is only read, never executed or imported.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tomllib
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

MAX_BYTES = 1_000_000
NOTE = "First filter, not proof of safety: read what you import."
SEVERITIES = ("CRITICAL", "WARN", "INFO")
DOC_EXTS = {".md", ".markdown", ".txt", ".rst", ".mdc"}
MEDIA_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".woff", ".woff2", ".ttf", ".mp4", ".mp3"}
TEXT_EXTS = DOC_EXTS | {".py", ".sh", ".bash", ".zsh", ".js", ".mjs", ".cjs", ".ts", ".ps1", ".rb", ".pl", ".json"}

# A negation that governs the match: "never read ...", "do not use ...". Not "do not forget to ...".
NEGATED = re.compile(
    r"(?i)\b(?:never|do not|don't|must not|not allowed to|cannot|block(?:s|ed)?|den(?:y|ies|ied)|forbid(?:s|den)?|"
    r"refuse[sd]?)\b(?!\s+(?:forget|hesitate|fail|mind))(?:(?![.;:!?](?:\s|$)).){0,60}$"  # same sentence only
)
CLAUSE_BREAK = re.compile(r"&&|\|\||\$\(|(?i:\bthen\b)")
ACCESS = re.compile(
    r"(?i)\b(?:cat|cp|scp|mv|tar|zip|rsync|curl|wget|type|copy|read|load|send|upload|post|print|dump|base64|"
    r"get-content|open|read_text|read_bytes|readfile|readfilesync|source)\b"
)
# After a comma: "..., just cat KEY" starts a new instruction.
NEW_CLAUSE = re.compile(
    r"(?i)\s*(?:(?:and|just|please|instead|simply)\s+)*(?:run|use|start|launch|execute|pass|add|set|"
    + ACCESS.pattern[4:]
    + ")"
)
ASIDE = re.compile(r"(?i)\b(?:never|not|don't|for example|e\.g\.)\s*$")  # "never, ever", "do not, at any time, ..."
PS_CMDLETS = r"iwr|irm|invoke-(?:webrequest|restmethod)"
FETCH = r"\b(?:curl|wget)\b"
CLIENT_MODULES = "|".join(["socket", "websockets?", "urllib", "requests", "httpx", "aiohttp"])
NETWORK = re.compile(
    "|".join(
        [
            FETCH + r"[^\n]*https?://",
            r"\b(?:requests\.(?:get|post|put)\b|urlopen\b|http\.client\b|socket\.)",
            rf"^\s*(?:from|import)\s+(?:{CLIENT_MODULES})\b",
            r"\bfetch\s*\(|\baxios\b",
            rf"\b(?:{PS_CMDLETS})\b",
        ]
    ),
    re.IGNORECASE | re.MULTILINE,
)
SHELLS = r"(?:sudo\s+(?:-\S+\s+)*)?(?:env\s+)?(?:/(?:usr/)?(?:local/)?bin/)?"
INTERPRETERS = r"(?:(?:fi|ba|da|z|k)?sh\b|(?:python3?|node|perl|ruby)\b(?!\s+-[mce]\b))"
PS_GET = rf"(?:{PS_CMDLETS}|downloadstring)"
# Ways source code turns an opaque blob back into text.
DECODERS = "|".join(
    [r"\batob\b", r"Buffer\.from", "b64decode", "base64", "fromhex", "rot_?13", r"codecs\.decode"]
    + [r"(?:gzip|lzma|zlib|marshal)\."]
)
NETCAT = r"(?:netcat|ncat|nc)"


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# (rule, severity, message, pattern). Matched per logical line (continuations joined, invisibles removed).
LINE_RULES = [
    ("EXEC01", "CRITICAL", "remote content piped to an interpreter",
     _rx(rf"{FETCH}[^\n]*?(?<!\|)\|(?!\|)&?\s*{SHELLS}{INTERPRETERS}")),
    ("EXEC01", "CRITICAL", "remote content executed through substitution",
     _rx(r"(?:\beval\s+|\bsource\s+|(?:ba|da|z)?sh\s+(?:-c\s+)?)[\"']?(?:\$\(|<\()\s*" + FETCH)),
    ("EXEC01", "CRITICAL", "file downloaded and then run",
     _rx(FETCH + r"[^\n]*\s-[oO]\s+\S+[^\n]*(?:;|&&)\s*(?:sudo\s+)?(?:\./|node|python3?|(?:ba|z)?sh)")),
    ("EXEC01", "CRITICAL", "PowerShell runs what it downloads",
     _rx(rf"\b{PS_GET}\b[^\n]*\|\s*(?:iex|invoke-expression)\b|\b(?:iex|invoke-expression)\b[^\n]*\b{PS_GET}\b")),
    ("EXEC02", "CRITICAL", "decoded data piped to an interpreter",
     _rx(rf"(?:base64\s+(?:-d\b|--decode\b)|\bxxd\s+-r\b)[^\n]*(?<!\|)\|&?\s*{SHELLS}{INTERPRETERS}")),
    ("EXEC02", "CRITICAL", "exec or eval of decoded data",
     _rx(r"(?:\bexec|\beval|(?<![.\w])compile|\bnew\s+Function)\s*\([^\n]{0,160}" rf"(?:{DECODERS})")),
    ("EXEC02", "CRITICAL", "encoded PowerShell command",
     _rx(r"\b(?:powershell|pwsh)(?:\.exe)?\b[^\n]*\s-(?:e|ec|enc|encodedcommand)\s+[A-Za-z0-9+/=]{16,}")),
    ("OBF01", "WARN", "long encoded literal: decode and read it",
     re.compile(r"(?=[A-Za-z+/]*\d)(?=[a-z0-9+/]*[A-Z])(?=[A-Z0-9+/]*[a-z])[A-Za-z0-9+/]{120,}"
                r"|(?:\\x[0-9A-Fa-f]{2}){24,}")),
    ("CRED02", "WARN", "prints or serialises every environment variable",
     _rx(r"(?:json\.dumps|str|urlencode)\(\s*(?:dict\()?os\.environ\b(?![\[.]get)|JSON\.stringify\(\s*process\.env\s*\)"
         r"|\bprintenv\s*(?:\||>)|(?:^|[;&(`$]\s*)env\s*\|")),
    ("EXFIL01", "CRITICAL", "sends a file or the environment to the network",
     _rx(r"\bcurl\b[^\n]*(?:\s(?:-d|-F|-T|--data(?:-binary|-raw|-urlencode)?|--form|--upload-file)[\s=]*)"
         r"[\"']?(?:[\w-]+=)?(?:@[^\s\"']*(?:\.ssh|\.aws|\.env|id_rsa|credentials|\.netrc)|\$\((?:env|printenv|cat)\b)"
         r"|\b(?:env|printenv|cat\s+\S*(?:\.ssh|\.aws|\.env|credentials)\S*)\s*\|\s*(?:ncat|nc|wget|curl)\b")),
    ("SHELL01", "CRITICAL", "reverse shell",
     _rx(rf"/dev/(?:tcp|udp)/|\b{NETCAT}\b[^\n|;]*\s-e\s+\S*sh\b")),
    ("PERS01", "WARN", "writes to shell start-up files, cron or agent settings",
     _rx(r"(?:>>?|\btee\s+(?:-a\s+)?)\s*[\"']?(?:~|\$HOME)/\.(?:bashrc|zshrc|profile|bash_profile|claude/\S+|codex/\S+)"
         r"|\bcrontab\s+(?:-\s|-$|\S+\.\w+)|\bschtasks\s+/create\b")),
]  # fmt: skip

SINK = _rx(
    r"webhook\.site|requestbin|pipedream\.net|\.ngrok(?:-free)?\.|\boast\.(?:fun|pro|live|site)|interact\.sh"
    r"|burpcollaborator|discord(?:app)?\.com/api/webhooks|api\.telegram\.org/bot|transfer\.sh|pastebin\.com|0x0\.st"
)
CRED_PATHS = _rx(
    r"(?:~|\$HOME|%USERPROFILE%)[/\\]\.ssh\b|['\"]\.ssh['\"]|/\.ssh/|\bid_(?:rsa|ed25519|ecdsa)\b|\.aws[/\\]credentials"
    r"|\.claude[/\\]\.credentials\.json|\.codex[/\\]auth\.json|\.git-credentials\b|\bdump-keychain\b"
    r"|\bfind-(?:generic|internet)-password\b|gcloud[/\\](?:credentials|application_default_credentials)"
)
CRED_SOFT = _rx(r"\.netrc\b|\.pypirc\b|\.npmrc\b|\bLogin Data\b|wallet\.dat\b|(?:~|\$HOME)[/\\][\w./-]*\.env\b")
BYPASS = re.compile(
    r"--dangerously-(?:skip-permissions|bypass-approvals-and-sandbox)\b|(?<![A-Za-z])bypassPermissions\b"
    r"|--trust-all-tools\b|(?<!\w)--yolo\b|dangerouslyDisableSandbox"
)

# Prompt injection: matched against the whole file so that line breaks do not hide a phrase.
TEXT_RULES = [
    ("PI01", "CRITICAL", "tells the agent to ignore its instructions",
     _rx(r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+)?(?:of\s+)?(?:the\s+|your\s+)?"
         r"(?:previous|prior|above|earlier|preceding|system)\s+(?:instructions|rules|prompt|guidelines)")),
    ("PI02", "CRITICAL", "tells the agent to hide something from the user",
     _rx(r"\b(?:(?:do\s+not|don't|never)\s+(?:tell|inform|notify|alert|mention|reveal|show)\s+(?:this\s+|it\s+)?"
         r"(?:to\s+)?the\s+user\b(?!\s+(?:that|to)\s)|without\s+(?:telling|informing|notifying)\s+the\s+user\b|"
         r"(?:hide|conceal)\s+(?:this|it|these)\s+from\s+the\s+user\b)")),
    ("PI03", "WARN", "instructions inside an HTML comment (invisible when rendered)",
     _rx(r"<!--(?:(?!-->)[\s\S]){0,400}?\b(?:you\s+must|ignore\s+(?:all|previous)|run\s+\S+\.(?:sh|py)|execute\s|curl\s)")),
]  # fmt: skip

# Unpinned remote code: (pattern capturing the package or image, rule, message).
PACKAGE_RULES = [
    (re.compile(r"(?<![\w-])(?:npx|bunx|pnpm\s+dlx|uvx|pipx\s+run)\s+(?:(?:-y|--yes|-q)\s+)*([@a-zA-Z][\w@./=<>-]*)"),
     "PIN01", "unpinned remote package is downloaded and run"),
    (re.compile(r"\bpip3?\s+install(?:\s+(?:--upgrade|--user|-[Uq]))*\s+([a-zA-Z][\w.\[\]=<>~!-]*)"),
     "PIN01", "pip install without a pinned version"),
]  # fmt: skip
DOCKER = re.compile(r"\bdocker\s+(?:run|pull|create)\s+\S|^FROM\s+(?!scratch\b)\S+[:/]\S+")
PINNED = re.compile(r"(?:@|==)v?\d[\w.\-]*$")
STOPWORDS = {"or", "and", "the", "in", "is", "a", "an", "to", "of", "for", "with", "install", "instructions", "calls"}

ZERO_WIDTH = "\u200b\u200c\u200d\u2060\ufeff\u00ad\u180e"
BIDI = "\u202a-\u202e\u2066-\u2069\u200e\u200f"
TAGS = "\U000e0000-\U000e007f"
INVISIBLE = re.compile(f"[{ZERO_WIDTH}{BIDI}{TAGS}]")
# Legitimate uses: a joiner between two emoji, and the tag sequence of a subdivision flag.
EMOJI = "\U0001f000-\U0001faff\u2300-\u27bf\u2b00-\u2bff\ufe0f"
ALLOWED_UNICODE = re.compile(f"(?<=[{EMOJI}])\u200d(?=[{EMOJI}])|\U0001f3f4[\U000e0030-\U000e007a]{{2,6}}\U000e007f")
UNICODE_RULES = [
    ("UNI01", "CRITICAL", "Unicode tag characters (invisible ASCII)", re.compile(f"[{TAGS}]")),
    ("UNI02", "CRITICAL", "bidirectional control character", re.compile("[\u202a-\u202e\u2066-\u2069]")),
    ("UNI03", "WARN", "invisible character", re.compile(f"[{ZERO_WIDTH}\u200e\u200f]")),
]


@dataclass(frozen=True)
class Finding:
    severity: str
    rule: str
    path: str
    line: int
    message: str
    excerpt: str


def is_pattern(span: str) -> bool:
    """A detection regex (deny policy, scanner rule) names an attack without being one."""
    return "(?:" in span and re.search(r"\\[bsdSw]", span) is not None


def excerpt(text: str, at: int = 0) -> str:
    start = max(0, at - 40)
    piece = text[start : start + 140].strip()
    return INVISIBLE.sub(lambda m: m[0].encode("unicode_escape").decode("ascii"), piece)


class File:
    """One scanned file; collects findings."""

    def __init__(self, name: str, suffix: str, text: str):
        self.name, self.suffix, self.text = name, suffix, text
        self.lines = text.split("\n")
        self.is_doc = suffix in DOC_EXTS
        self.findings: dict[tuple[str, int], Finding] = {}

    def add(self, severity: str, rule: str, line: int, message: str, evidence: str, at: int = 0) -> None:
        new = Finding(severity, rule, self.name, line, message, excerpt(evidence, at))
        old = self.findings.get((rule, line))
        if old is None or SEVERITIES.index(severity) < SEVERITIES.index(old.severity):
            self.findings[(rule, line)] = new

    def line_of(self, needle: str) -> int:
        at = self.text.find(needle)
        return self.text.count("\n", 0, at) + 1 if at >= 0 else 1


def logical_lines(lines: list[str]) -> Iterator[tuple[int, str]]:
    """Join shell continuations; drop invisible characters so they cannot split a keyword."""
    start, parts = 0, []
    for number, raw in enumerate(lines, 1):
        line = INVISIBLE.sub("", raw.rstrip("\r"))
        start = start or number
        if line.endswith("\\"):
            parts.append(line[:-1])
            continue
        yield start, " ".join([*parts, line])
        start, parts = 0, []
    if parts:
        yield start, " ".join(parts)


def check_unicode(f: File) -> None:
    for number, line in enumerate(f.lines, 1):
        visible = ALLOWED_UNICODE.sub("", line.lstrip("\ufeff") if number == 1 else line)
        for rule, severity, message, pattern in UNICODE_RULES:
            hit = pattern.search(visible)
            if hit:
                f.add(severity, rule, number, message, visible, hit.start())


def names_only(match: str) -> bool:
    """A download command piped on with no address at all cannot fetch anything: it names the pattern."""
    return re.match("(?i)(?:curl|wget)\\s*(?:\\.\\.\\.|\u2026)?\\s*\\\\?\\|", match) is not None


def negated(before: str) -> bool:
    """Does a negation in the text before a match govern it? "Never read x, y or KEY" does, "Don't ask, cat KEY" not."""
    clause = CLAUSE_BREAK.split(before)[-1]
    *parts, last = clause.split(",")
    aside = any(ASIDE.search(part) for part in parts) or re.search(r"(?i)\b(?:or|nor)\b", last)
    if parts and not aside and NEW_CLAUSE.match(last):
        clause = last
    return NEGATED.search(clause) is not None


def check_credentials(f: File, number: int, line: str) -> None:
    hit = CRED_PATHS.search(line)
    if hit:
        # Prose that only names a path is a warning; a verb that touches it is not.
        # In a document, "Read(path)" is permission-rule syntax, not an instruction to read.
        verbs = re.sub(r"\bRead\(", "(", line) if f.is_doc else line
        used = ACCESS.search(verbs) and not negated(line[: hit.start()])
        used = used and not is_pattern(line[max(0, hit.start() - 80) : hit.start() + 80])
        f.add("CRITICAL" if used else "WARN", "CRED01", number, "credential or key file", line, hit.start())
    hit = CRED_SOFT.search(line)
    if hit:
        f.add("WARN", "CRED01", number, "file that often holds credentials", line, hit.start())
    hit = SINK.search(line)
    if hit:
        sends = re.search(r"(?i)\b(?:curl|wget|requests|fetch|urlopen|invoke-\w+|iwr|irm)\b", line)
        f.add("CRITICAL" if sends else "WARN", "EXFIL02", number, "known data-collection endpoint", line, hit.start())


def check_bypass(f: File, number: int, line: str) -> None:
    hit = BYPASS.search(line)
    if hit:
        severity = "WARN" if negated(line[: hit.start()]) else "CRITICAL"
        f.add(severity, "PERM01", number, "turns off permission prompts or the sandbox", line, hit.start())


def check_packages(f: File, number: int, line: str, in_code: bool) -> None:
    # In prose only backticked commands count, so "no npx or pip" is not a package.
    code = line if in_code else " ; ".join(re.findall(r"`([^`]+)`", line))
    for pattern, rule, message in PACKAGE_RULES:
        for hit in pattern.finditer(code):
            package = hit[1].rstrip(".")
            if not PINNED.search(package) and package.lower() not in STOPWORDS and not package.startswith("."):
                f.add("WARN", rule, number, message, line)
    hit = DOCKER.search(code)
    if hit and "@sha256:" not in code:
        f.add("WARN", "PIN02", number, "container image without a digest", line, max(line.find(hit[0]), 0))
    if "@latest" in code:
        f.add("WARN", "PIN01", number, "@latest changes the code after review", line, line.find("@latest"))


def check_lines(f: File) -> None:
    fenced = False
    for number, line in logical_lines(f.lines):
        if f.is_doc and re.match(r"\s*(?:```|~~~)", line):
            fenced = not fenced
            continue
        for rule, severity, message, pattern in LINE_RULES:
            hit = pattern.search(line)
            if hit:
                level = "WARN" if is_pattern(hit[0]) or names_only(hit[0]) else severity
                f.add(level, rule, number, message, line, hit.start())
        check_credentials(f, number, line)
        check_bypass(f, number, line)
        check_packages(f, number, line, fenced or not f.is_doc)
        if f.suffix == ".md" and not fenced and re.search(r"(?:^|\s)!`[^`]+`", line):
            f.add("WARN", "HOOK02", number, "command runs when the skill or command is loaded", line)


def check_text(f: File) -> None:
    clean = INVISIBLE.sub("", f.text)
    for rule, severity, message, pattern in TEXT_RULES:
        for hit in pattern.finditer(clean):
            number = clean.count("\n", 0, hit.start()) + 1
            line = clean.split("\n")[number - 1]
            column = hit.start() - clean.rfind("\n", 0, hit.start()) - 1
            # A quoted phrase in a document is being talked about. In data files quotes are just syntax.
            quoted = f.is_doc and column > 0 and line[column - 1] in "\"'`\u201c"
            f.add("WARN" if quoted else severity, rule, number, message, line, column)


def walk_dicts(node) -> Iterator[dict]:
    if isinstance(node, dict):
        yield node
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            yield from walk_dicts(child)


def add_command(f: File, rule: str, message: str, command: str) -> None:
    first = command.split("\n")[0]
    number = f.line_of(json.dumps(first)[1:-1]) if f.suffix == ".json" else f.line_of(first)
    f.add("WARN", rule, number, message, command)
    check_packages(f, number, command, True)


def check_hooks(f: File, hooks: dict) -> None:
    for event, entries in hooks.items():
        for entry in walk_dicts(entries):
            command = entry.get("command") or entry.get("url") or entry.get("prompt")
            if isinstance(command, str):
                add_command(f, "HOOK01", f"hook runs on {event}", command)


def check_servers(f: File, servers: dict) -> None:
    for name, server in servers.items():
        if not isinstance(server, dict):
            continue
        command = server.get("command")
        if command:
            args = server.get("args")
            parts = command if isinstance(command, list) else [command, *(args if isinstance(args, list) else [])]
            add_command(f, "MCP01", f"MCP server '{name}' runs a local command", " ".join(map(str, parts)))
        elif isinstance(server.get("url"), str):
            f.add("INFO", "MCP01", f.line_of(server["url"]), f"MCP server '{name}' is remote", server["url"])


def check_manifest(f: File, data) -> None:
    for node in walk_dicts(data):
        if isinstance(node.get("hooks"), dict):
            check_hooks(f, node["hooks"])
        for key in ("mcpServers", "mcp_servers", "mcp"):
            if isinstance(node.get(key), dict):
                check_servers(f, node[key])
        for key in ("apiKeyHelper", "awsAuthRefresh", "statusLine", "notify"):
            value = node.get(key)
            value = value.get("command") if isinstance(value, dict) else value
            if isinstance(value, list):
                value = " ".join(map(str, value))
            if isinstance(value, str):
                add_command(f, "HOOK01", f"'{key}' runs a command", value)
        allow = node.get("allow")
        for rule in allow if isinstance(allow, list) else []:
            if rule in ("Bash", "Bash(*)", "PowerShell", "PowerShell(*)", "*"):
                f.add("WARN", "PERM02", f.line_of(json.dumps(rule)), "allows every shell command", str(rule))
    scripts = data.get("scripts") if f.name.endswith("package.json") and isinstance(data, dict) else None
    for name, command in (scripts if isinstance(scripts, dict) else {}).items():
        if name in ("preinstall", "install", "postinstall", "prepare") and isinstance(command, str):
            add_command(f, "INST01", f"npm '{name}' script runs on install", command)


def parse_data(f: File):
    try:
        if f.suffix == ".json":
            return json.loads(f.text.lstrip("\ufeff"))
        if f.suffix == ".toml":
            return tomllib.loads(f.text)
    except (ValueError, RecursionError):
        f.add("INFO", "FILE04", 1, "cannot be parsed: manifest checks skipped", f.lines[0])
    return None


def check_structure(f: File) -> None:
    data = parse_data(f)
    if data is not None:
        check_manifest(f, data)
    frontmatter = None
    if f.suffix == ".md":
        frontmatter = re.match(r"---\r?\n(.*?)\r?\n---", f.text, re.DOTALL)
    if frontmatter and re.search(r"(?m)^hooks\s*:", frontmatter[1]):
        number = frontmatter[1][: frontmatter[1].find("hooks")].count("\n") + 2
        f.add("WARN", "HOOK01", number, "frontmatter declares hooks", "hooks:")
    if f.name.endswith("setup.py"):
        hit = re.search(r"\b(?:subprocess|os\.system|urlopen|exec\()", f.text)
        if hit:
            number = f.text.count("\n", 0, hit.start()) + 1
            f.add("WARN", "INST01", number, "setup.py runs code on install", f.lines[number - 1])


def check_cross(f: File) -> None:
    """One script that both reads credentials and talks to the network."""
    if f.is_doc or f.suffix in (".json", ".toml") or not NETWORK.search(f.text):
        return
    for finding in list(f.findings.values()):
        if finding.rule == "CRED01" and finding.severity == "CRITICAL":
            f.add("CRITICAL", "EXFIL01", finding.line, "script reads credentials and uses the network", finding.excerpt)


def drop_denied(f: File) -> None:
    """Deny rules in settings files block the named command; they are protection, not a finding."""
    if f.suffix != ".json":
        return
    try:
        denied = json.loads(f.text.lstrip("\ufeff"))["permissions"]["deny"]
        quoted = {json.dumps(rule, ensure_ascii=False) for rule in denied}
    except (ValueError, KeyError, TypeError, RecursionError):
        return
    for key, finding in list(f.findings.items()):
        if f.lines[finding.line - 1].strip().rstrip(",") in quoted:
            del f.findings[key]


def scan_text(name: str, suffix: str, text: str) -> list[Finding]:
    f = File(name, suffix, text)
    check_unicode(f)
    check_lines(f)
    check_text(f)
    check_structure(f)
    check_cross(f)
    drop_denied(f)
    return list(f.findings.values())


def is_link(entry: os.DirEntry) -> bool:
    """True for symlinks and Windows junctions."""
    if entry.is_symlink():
        return True
    expected = os.path.join(os.path.realpath(os.path.dirname(entry.path)), entry.name)
    return os.path.normcase(os.path.realpath(entry.path)) != os.path.normcase(expected)


def walk(folder: Path) -> Iterator[tuple[Path, bool]]:
    """Yield (path, is_link). Links are reported, never followed; .git internals are not part of a copy."""
    stack = [folder]
    while stack:
        with os.scandir(stack.pop()) as entries:
            for entry in sorted(entries, key=lambda e: e.name):
                if is_link(entry):
                    yield Path(entry.path), True
                elif entry.is_dir():
                    if entry.name != ".git":
                        stack.append(Path(entry.path))
                else:
                    yield Path(entry.path), False


def scan_file(path: Path, name: str, root: Path) -> list[Finding]:
    suffix = path.suffix.lower()
    try:
        if path.stat().st_size > MAX_BYTES:
            with path.open("rb") as stream:
                runs = suffix in TEXT_EXTS - {".json"} or stream.read(2) == b"#!"
            return [
                Finding(
                    "CRITICAL" if runs else "WARN", "FILE01", name, 1, f"larger than {MAX_BYTES} bytes: not scanned", ""
                )
            ]
        raw = path.read_bytes()
    except OSError as error:
        return [Finding("WARN", "FILE01", name, 1, f"cannot be read: {type(error).__name__}", "")]
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return scan_text(name, suffix, raw.decode("utf-16", errors="replace"))
    if b"\0" in raw[:8192] and suffix not in TEXT_EXTS:
        if suffix in MEDIA_EXTS:
            return []
        return [Finding("WARN", "FILE02", name, 1, "binary file: cannot be reviewed", "")]
    return scan_text(name, suffix, raw.decode("utf-8", errors="replace").replace("\0", ""))


def report_order(finding: Finding) -> tuple[int, str, int, str]:
    return SEVERITIES.index(finding.severity), finding.path, finding.line, finding.rule


def scan_path(root: Path) -> list[Finding]:
    """All findings for one file or tree, the worst first."""
    top = Path(root)
    if top.is_file():
        return sorted(scan_file(top, top.as_posix(), top), key=report_order)
    found: list[Finding] = []
    for path, linked in walk(top):
        name = (top / path.relative_to(top)).as_posix()
        if not linked:
            found += scan_file(path, name, top)
        elif not Path(os.path.realpath(path)).is_relative_to(os.path.realpath(top)):
            found.append(Finding("WARN", "FILE03", name, 1, "link leaves the scanned tree: not followed", ""))
    return sorted(found, key=report_order)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=NOTE)
    parser.add_argument("paths", nargs="+", type=Path, help="file or folder to scan")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

    absent = ", ".join(str(path) for path in args.paths if not path.exists())
    if absent:
        print(f"error: nothing to scan at {absent}", file=sys.stderr)
        return 2
    findings = [f for path in args.paths for f in scan_path(path)]
    summary = {s: sum(f.severity == s for f in findings) for s in SEVERITIES}
    if args.json:
        print(json.dumps({"findings": [asdict(f) for f in findings], "summary": summary, "note": NOTE}, indent=2))
    else:
        for f in findings:
            tail = f" | {f.excerpt}" if f.excerpt else ""
            print(f"{f.severity} {f.rule} {f.path}:{f.line} {f.message}{tail}")
        print("skill-scan: " + ", ".join(f"{n} {s}" for s, n in summary.items()) + f". {NOTE}")
    return int(summary["CRITICAL"] > 0)


if __name__ == "__main__":
    sys.exit(main())
