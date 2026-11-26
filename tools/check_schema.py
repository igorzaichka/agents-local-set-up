"""Validate JSON config files against an upstream JSON schema, ignoring documented schema-lag keys.

Usage:
    python tools/check_schema.py --schema HTTPS-URL|PATH [--ignore PATH]... FILE...

Upstream schemas (schemastore, opencode.ai) trail the tools: keys the installed tool accepts are
rejected as "additional properties". `--ignore` removes those keys from a copy before validation,
so every other key is still checked. PATH is dot-separated; `*` matches any object key and `[*]`
any array item, e.g. `hooks.*[*].hooks[*].onFailure`. Keep each ignore with its reason next to it
in .pre-commit-config.yaml and drop it once upstream catches up.
Exit 0 valid, 1 schema errors, 2 bad input / schema download failed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

import jsonschema

SEGMENT_RE = re.compile(r"([^.\[\]]+)|\[\*\]")
TIMEOUT_S = 30


def parse_path(path: str) -> list[str]:
    segs = [m.group(1) or "[*]" for m in SEGMENT_RE.finditer(path)]
    if not segs or "".join(s if s == "[*]" else "." + s for s in segs).lstrip(".") != path:
        raise ValueError(f"bad ignore path: {path}")
    return segs


def strip(node, segs: list[str]) -> None:
    """Delete the key at segs from node in place; missing paths are ignored."""
    head, rest = segs[0], segs[1:]
    if head == "[*]":
        children = node if isinstance(node, list) else []
    elif isinstance(node, dict):
        if not rest:
            if head == "*":
                node.clear()
            else:
                node.pop(head, None)
            return
        children = list(node.values()) if head == "*" else [node[head]] if head in node else []
    else:
        return
    for child in children:
        if rest:
            strip(child, rest)


def load_schema(src: str) -> dict:
    if src.startswith("https://"):
        req = urllib.request.Request(src, headers={"User-Agent": "check-schema/1.0"})  # some hosts 403 urllib's UA
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:  # nosec B310 -- https-only schema URL from hook config
            return json.load(r)
    return json.loads(Path(src).read_text(encoding="utf-8"))


def check(data, schema: dict, ignores: list[list[str]]) -> list[str]:
    for segs in ignores:
        strip(data, segs)
    cls = jsonschema.validators.validator_for(schema)
    errors = sorted(cls(schema).iter_errors(data), key=lambda e: list(e.absolute_path))
    return [f"$.{'.'.join(map(str, e.absolute_path))}: {e.message[:300]}" for e in errors]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--schema", required=True, help="schema URL or path")
    ap.add_argument("--ignore", action="append", default=[], help="key path to drop before validation")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args(argv)
    try:
        ignores = [parse_path(p) for p in a.ignore]
        schema = load_schema(a.schema)
    except (OSError, ValueError) as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 2
    rc = 0
    for f in a.files:
        try:
            data = json.loads(Path(f).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            print(f"{f}: ERROR {e}", file=sys.stderr)
            return 2
        errs = check(data, schema, ignores)
        for e in errs:
            print(f"{f}::{e}")
        rc = rc or (1 if errs else 0)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
