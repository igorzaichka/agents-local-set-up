"""RTK PreToolUse wrapper.

1. Subagent Bash commands that mention git pass through unrewritten: Claude Code refuses `rtk git ...`
   inside worktree-isolated subagents (target cannot be shown to be the worktree).
2. Auto mode denies a call whose input a hook rewrote after the classifier reviewed it. For plain
   read-only commands (single command or pipes into output filters, no redirects/chaining/substitution)
   the wrapper adds permissionDecision=allow to the RTK rewrite, so those calls skip the classifier.
   Everything else (not read-only) is not rewritten at all: no output. Deny rules still apply.
   Options that write files or run programs (`sort -o`, `git diff --output`, `tree -o`, `find -fprint`...)
   make a command not read-only.
4. A command that names a credential path, a hidden directory in the home folder or the home folder itself gets no
   output either: `allow` would skip the classifier, and Read() deny rules do not cover every reader (`grep`, `rg`).
   The guard (~/.claude/guard/guard.py, G3 `secret_read`) blocks the known ones.
"""

import json
import re
import shlex
import subprocess
import sys

READ_ONLY = {
    "pytest",
    "ls",
    "cat",
    "head",
    "tail",
    "wc",
    "grep",
    "rg",
    "find",
    "diff",
    "tree",
    "stat",
    "pwd",
    "which",
    "cd",
    "echo",
}
GIT_READ = {"status", "log", "diff", "show", "rev-parse", "ls-files", "blame"}
FILTERS = {"head", "tail", "wc", "grep", "cat", "sort", "uniq", "cut"}
BAD = re.compile(r"[;&`<>]|\$\(|\|\|")
FIND_ACTIONS = {"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprint0", "-fprintf", "-fls"}

CREDENTIAL = re.compile(
    r"""(?ix)
    (?:^|[/\\:=]) (?:
        \.env (?: \.(?!(?:example|sample|template|dist)$)[\w.-]+ )? $
      | \.(?:aws|ssh|azure|kube|gnupg|docker|codex) (?:[/\\]|$)
      | (?:\.netrc|_netrc|\.npmrc|\.pypirc|\.pgpass|\.git-credentials|\.?credentials(?:\.json)?|hosts\.yml) $
      | id_(?:rsa|dsa|ecdsa|ed25519) $
      | \.[^/\\]*[*?\[{]                                   # glob over hidden names: .en*
    )
    | \.(?:pem|key|p12|pfx) $
    | ^(?:~|\$\{?HOME\}?|/(?:c/)?(?:home|users)/[^/]+|[a-z]:[/\\]users[/\\][^/\\]+)
      (?: [/\\]? $ | [/\\]\.(?!claude(?:[/\\]|$)) )        # home folder itself, or a hidden entry except ~/.claude
    """
)


def names_credential(words: list[str]) -> bool:
    return any(CREDENTIAL.search(w) for w in words[1:])


def unsafe_options(words: list[str]) -> bool:
    """Options that make an otherwise read-only command write files or run programs (checked on shlex words)."""
    name, args = words[0], words[1:]
    short = [w[1:] for w in args if w.startswith("-") and not w.startswith("--")]
    if name == "find":
        return any(w in FIND_ACTIONS for w in args)
    if name == "sort":  # -o FILE / -oFILE / -uo FILE, --output[=]FILE (or abbreviated), --compress-program
        return any(w.startswith(("--o", "--com")) for w in args) or any("o" in s for s in short)
    if name == "tree":  # -o FILE; -R with -H writes 00Tree.html per directory
        return any(w.startswith("--o") for w in args) or any("o" in s or "R" in s for s in short)
    if name == "git":  # --output[=]FILE on diff/log/show; -c/--config-env can set diff.external etc.
        return any(w.startswith(("--out", "-c", "--config-env")) for w in args)
    if name == "rg":  # --pre runs a program per file
        return any(w.startswith("--pre") and not w.startswith("--pretty") for w in args)
    if name == "uniq":  # uniq INPUT OUTPUT writes OUTPUT
        return sum(w == "-" or not w.startswith("-") for w in args) > 1
    return False


def read_only_segment(seg: str) -> bool:
    try:
        words = shlex.split(seg)
    except ValueError:
        return False
    if words and words[0] == "rtk":
        words = words[1:]
    if not words or unsafe_options(words) or names_credential(words):
        return False
    if words[0] == "git":
        rest = [w for w in words[1:] if not w.startswith("-")]
        if rest[:2] == ["worktree", "list"]:
            return True
        return bool(rest) and rest[0] in GIT_READ
    return words[0] in READ_ONLY


def read_only_command(cmd: str) -> bool:
    """Chains (`;`, `&&`, `||`) are fine when every part is itself a read-only pipeline."""
    if re.search(r"[`<>]|\$\(|\n|(?<![&|])&(?![&])", cmd):
        return False
    parts = [p for p in re.split(r"&&|\|\||;", cmd) if p.strip()]
    return bool(parts) and all(read_only_pipeline(p) for p in parts)


def read_only_pipeline(cmd: str) -> bool:
    if BAD.search(cmd.replace("|", " ")):
        return False
    segs = [s.strip() for s in cmd.split("|")]
    if not read_only_segment(segs[0]):
        return False
    for s in segs[1:]:
        try:
            w = shlex.split(s)
        except ValueError:
            return False
        if not w or w[0] not in FILTERS or unsafe_options(w) or names_credential(w):
            return False
    return True


def main() -> None:
    raw = sys.stdin.buffer.read()
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = {}
    cmd = str((payload.get("tool_input") or {}).get("command", ""))
    if payload.get("agent_id") and re.search(r"(?<![\w.-])git(?![\w-])", cmd):
        sys.exit(0)  # no output = no rewrite
    if not read_only_command(cmd):
        sys.exit(0)  # no output = no rewrite (auto mode would deny a rewritten non-read-only call)
    res = subprocess.run(["rtk", "hook", "claude"], input=raw, capture_output=True)
    out = res.stdout
    if res.returncode == 0 and out.strip():
        try:
            data = json.loads(out)
            hso = data.get("hookSpecificOutput", {})
            if "updatedInput" in hso and "permissionDecision" not in hso:
                hso["permissionDecision"] = "allow"
                out = json.dumps(data).encode()
        except ValueError:
            pass
    sys.stdout.buffer.write(out)
    sys.stderr.buffer.write(res.stderr)
    sys.exit(res.returncode)


if __name__ == "__main__":
    main()
