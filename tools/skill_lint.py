"""Hold skill folders to the rules this repository sets for them.

Usage:
    python tools/skill_lint.py SKILL_FOLDER [...]
    python tools/skill_lint.py --hook CHANGED_FILE [...]   # lint and scan whichever skills hold these files
Status 0 means nothing to fix (warnings may be printed), 1 a rule is broken, 2 the arguments are unusable.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

MAX_NAME, MIN_DESC, MAX_DESC = 64, 50, 1024
MAX_BODY, MAX_TOOLKIT_BODY = 500, 100
# Lowercase words joined by single hyphens.
SLUG = re.compile(r"(?!-)(?!.*--)[a-z0-9-]+(?<!-)")
BUNDLE_DIRS = "assets|references|scripts"
# "Used by the qa agent" is the trigger of a skill that agents preload instead of picking by description.
WHEN = re.compile(
    r"(?i)\b(?:use (?:this |it )?(?:when|for|to|before|after)|when (?:the|a|an|you)\b|triggers? (?:on|when)"
    r"|(?:used|preloaded) by|for (?:the|every|any)\b[^.]{0,40}\b(?:agent|task|change)s?\b|for [\w/ ]{1,30} work\b)"
)
FENCE = re.compile(r"^\s*(?:```|~~~)")
LINK_TARGET = re.compile(r"\]\(([^)\s]+)\)")
# The lookbehind skips project paths such as tools/scripts/x.py and ${VAR}/scripts/x.py.
BUNDLED = re.compile(rf"(?<![\w./\\<}}-])(?:\./)?((?:{BUNDLE_DIRS})/[\w.\-/]*\.\w+)")
BACKSLASH = re.compile(rf"(?<![\w-])(?:{BUNDLE_DIRS}|tools|tests|docs|toolkit|\.claude)\\(?=[\w.])")
CLAUDE_VAR = re.compile(r"\$\{?CLAUDE_\w*")


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Return (top-level keys, body). Covers the YAML that skill frontmatter uses; raises ValueError."""
    lines = text.lstrip("\ufeff").splitlines()
    fences = [number for number, line in enumerate(lines) if line.strip() == "---"]
    if fences[:1] != [0]:
        raise ValueError("SKILL.md must start with a '---' frontmatter line")
    if len(fences) < 2:
        raise ValueError("frontmatter is never closed with '---'")
    end = fences[1]
    data: dict[str, str] = {}
    key = None
    for number, line in enumerate(lines[1:end], 2):
        if not line.strip() or line.startswith("#"):
            continue
        if line[0] in " \t" and key:
            data[key] = f"{data[key]} {line.strip()}".strip()
            continue
        match = re.fullmatch(r"([A-Za-z0-9_-]+):(?:\s+(.*?))?\s*", line)
        if not match:
            raise ValueError(f"frontmatter line {number} is not 'key: value'")
        key, value = match[1], match[2] or ""
        if key in data:
            raise ValueError(f"duplicate frontmatter key '{key}'")
        data[key] = "" if re.fullmatch(r"[|>][+-]?", value) else unquote(key, value)
    rest = lines[end + 1 :]
    return data, "\n".join(rest)


def unquote(key: str, value: str) -> str:
    opener = value[:1]
    if opener in ('"', "'") and value.endswith(opener) and value != opener:
        return value[1:-1]
    if ": " in value and value[:1] not in "[{":
        raise ValueError(f"'{key}' contains ': ' and needs quotes, or YAML loaders reject it")
    return value


def check_frontmatter(data: dict[str, str], folder: str, toolkit: bool) -> tuple[list[str], list[str]]:
    errors = []
    name = data.get("name", "")
    if not (SLUG.fullmatch(name) and len(name) <= MAX_NAME):
        errors.append(f"name '{name}' must be lowercase a-z, 0-9 and single hyphens, up to {MAX_NAME}")
    elif name != folder:
        errors.append(f"name '{name}' differs from folder '{folder}'")
    if toolkit:
        extra = [key for key in data if key not in ("name", "description")]
        errors += [f"frontmatter key '{key}': only name and description" for key in extra]
    broken, doubtful = check_description(data.get("description", ""), toolkit)
    return errors + broken, doubtful


def check_description(text: str, toolkit: bool) -> tuple[list[str], list[str]]:
    """The description decides whether a skill is picked, so it has a size range and must name an occasion."""
    if not text:
        return ["'description' is missing, so nothing would trigger the skill"], []
    broken, doubtful = [], []
    length = len(text)
    if length > MAX_DESC:
        broken.append(f"description has {length} characters, more than the {MAX_DESC} allowed")
    elif length < MIN_DESC:
        doubtful.append(f"description has fewer than {MIN_DESC} characters, too little to trigger reliably")
    if not WHEN.search(text):
        target = broken if toolkit else doubtful
        target.append("description never says when to use the skill; add a 'Use when ...' sentence")
    return broken, doubtful


def fenced_lines(body: str) -> list[str]:
    inside, found = False, []
    for line in body.split("\n"):
        if FENCE.match(line):
            inside = not inside
        elif inside:
            found.append(line)
    return found


def check_body(body: str, skill: Path, toolkit: bool) -> list[str]:
    errors = []
    limit = MAX_TOOLKIT_BODY if toolkit else MAX_BODY
    size = len(body.splitlines())
    if size > limit:
        errors.append(f"body has {size} lines; the most allowed is {limit}")
    links = [m.split("#")[0] for m in LINK_TARGET.findall(body) if not re.match(r"[a-z]+:|[#/<$]", m)]
    for ref in sorted({*links, *BUNDLED.findall(body)} - {""}):
        if "\\" not in ref and not (skill / ref).exists():
            errors.append(f"referenced file '{ref}' does not exist in the skill folder")
    if BACKSLASH.search(body):
        errors += ["a path is written with a backslash; use / so it works on every system"]
    if toolkit:
        used = sorted({m for line in fenced_lines(body) for m in CLAUDE_VAR.findall(line)})
        errors += [f"{var} inside a code fence: other agents cannot expand it" for var in used]
    return errors


def lint(skill: Path) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for one skill folder."""
    skill = Path(skill).resolve()
    toolkit = skill.parts[-3:-1] == ("toolkit", "skills")
    try:
        data, body = parse_frontmatter((skill / "SKILL.md").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ["SKILL.md is missing"], []
    except (OSError, ValueError) as error:
        return [str(error)], []
    header_errors, notes = check_frontmatter(data, skill.name, toolkit)
    return [*header_errors, *check_body(body, skill, toolkit)], notes


def owning_skills(files: list[str]) -> list[Path]:
    """The skill folders (children of a 'skills' folder) that own the files and still exist."""
    found = set()
    for file in files:
        parts = Path(file).parts
        for i in range(len(parts) - 3, -1, -1):
            if parts[i] == "skills":
                found.add(Path(*parts[: i + 2]))
                break
    return sorted(p for p in found if p.is_dir())


def report(skill: Path) -> bool:
    """Print what lint found. True when a rule is broken."""
    broken, doubtful = lint(skill)
    for label, messages in (("FAIL", broken), ("WARN", doubtful)):
        for message in messages:
            print(f"{label} {skill.as_posix()}: {message}")
    return bool(broken)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+", help="skill folders, or changed files with --hook")
    parser.add_argument("--hook", action="store_true", help="lint and scan the skills that own the given files")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

    skills = owning_skills(args.paths) if args.hook else [Path(p) for p in args.paths]
    missing = [str(p) for p in skills if not p.is_dir()]
    if missing:
        print(f"error: not a folder: {', '.join(missing)}", file=sys.stderr)
        return 2
    failed = sum(report(s) for s in skills)
    scanned = 0
    if args.hook and skills:
        import skill_scan  # sibling script; only the hook mode needs it

        scanned = skill_scan.main([str(s) for s in skills])
    return 1 if failed or scanned else 0


if __name__ == "__main__":
    sys.exit(main())
