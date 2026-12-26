"""Toolkit layout: plugin entry, inventory docs, and the script rules (stdlib only, offline, no shell)."""

import ast
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLKIT = ROOT / "toolkit"
FACTORY_SKILLS = ROOT / "templates" / "factory" / ".claude" / "skills"
OWN = ["ramble-echo", "number-receipts", "lossless-docs"]
AGENTS = ["rag-review"]
SHARED_AGENTS = ["architect", "security"]
SHARED = [
    "architecture-doc",
    "behavior-testing",
    "delivery-ops",
    "reliability-ops",
    "requirements-analysis",
    "security-audit",
    "stakeholder-comms",
    "threat-modeling",
]
EXPECTED = [f"./toolkit/skills/{n}" for n in OWN] + [f"./templates/factory/.claude/skills/{n}" for n in SHARED]
EXPECTED_AGENTS = [f"./toolkit/agents/{n}.md" for n in AGENTS]
EXPECTED_AGENTS += [f"./templates/factory/.claude/agents/{n}.md" for n in SHARED_AGENTS]
# urllib.parse is offline string handling, so only the parts of urllib that connect are listed.
NETWORK = {"ftplib", "http", "imaplib", "nntplib", "poplib", "smtplib", "socket", "socketserver", "ssl"}
NETWORK |= {"telnetlib", "urllib.request", "webbrowser", "wsgiref", "xmlrpc"}
ORIGIN = re.compile(r"(?i)\b(?:adapted|ported|copied|derived|borrowed|idea) from\b|\binspired by\b|github\.com/")


def load_entry() -> dict:
    data = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    return data["plugins"][0]


def imported_names(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.level == 0:
        return [f"{node.module}.{alias.name}" for alias in node.names]
    return []


def script_findings(source: str, local_modules: frozenset[str] = frozenset()) -> list[str]:
    """Rule breaks in one toolkit script."""
    found = []
    for node in ast.walk(ast.parse(source)):
        for name in imported_names(node):
            parts = name.split(".")
            if parts[0] not in sys.stdlib_module_names and parts[0] not in local_modules:
                found.append(f"third-party import: {name}")
            if parts[0] in NETWORK or ".".join(parts[:2]) in NETWORK:
                found.append(f"network module: {name}")
        if not isinstance(node, ast.Call):
            continue
        for kw in node.keywords:
            if kw.arg == "shell" and not (isinstance(kw.value, ast.Constant) and kw.value.value is False):
                found.append("shell=True")
        if ast.unparse(node.func) in {"os.system", "os.popen", "__import__", "importlib.import_module"}:
            found.append(f"forbidden call: {ast.unparse(node.func)}")
    return found


def skill_dirs() -> list[Path]:
    return sorted(p for p in (TOOLKIT / "skills").iterdir() if p.is_dir() and p.name != "__pycache__")


class Marketplace(unittest.TestCase):
    def test_entry_loads_exactly_the_listed_skills_from_the_repo_root(self):
        entry = load_entry()
        self.assertEqual(entry["name"], "toolkit")
        self.assertEqual(entry["source"], "./")
        self.assertEqual(sorted(entry["skills"]), sorted(EXPECTED))
        self.assertEqual(entry["agents"], EXPECTED_AGENTS)
        self.assertFalse((ROOT / ".claude-plugin" / "plugin.json").exists(), "a manifest would add to the list")

    def test_every_listed_path_has_a_skill(self):
        missing = [p for p in load_entry()["skills"] if not (ROOT / p / "SKILL.md").is_file()]
        self.assertEqual(missing, [])

    def test_every_listed_agent_finds_its_skills_in_the_plugin(self):
        listed = {Path(p).name for p in load_entry()["skills"]}
        for path in load_entry()["agents"]:
            with self.subTest(path):
                head = (ROOT / path).read_text(encoding="utf-8").split("\n---\n")[0]
                block = re.search(r"(?m)^skills:\n((?:  - .+\n?)+)", head)
                wanted = set(re.findall(r"(?m)^  - (\S+)$", block[1])) if block else set()
                self.assertLessEqual(wanted, listed)

    def test_review_agents_have_no_edit_tools(self):
        for name in AGENTS:
            head = (TOOLKIT / "agents" / f"{name}.md").read_text(encoding="utf-8").split("---")[1]
            tools = re.search(r"(?m)^tools: (.+)$", head)
            self.assertIsNotNone(tools, name)
            self.assertLessEqual(set(tools[1].split(", ")), {"Read", "Glob", "Grep", "Bash"}, name)
            self.assertIn(f"name: {name}\n", head)

    def test_shared_factory_skills_are_referenced_not_copied(self):
        copies = {p.name for p in skill_dirs()} & {p.name for p in FACTORY_SKILLS.iterdir()}
        self.assertEqual(copies, set())


class Inventory(unittest.TestCase):
    def test_every_skill_folder_is_listed(self):
        listed = load_entry()["skills"]
        readme = (TOOLKIT / "README.md").read_text(encoding="utf-8")
        for folder in skill_dirs():
            with self.subTest(folder.name):
                self.assertIn(f"./toolkit/skills/{folder.name}", listed)
                self.assertIn(f"`{folder.name}`", readme)

    def test_readme_has_a_row_for_every_listed_skill(self):
        readme = (TOOLKIT / "README.md").read_text(encoding="utf-8")
        self.assertEqual([n for n in OWN + SHARED + AGENTS + SHARED_AGENTS if f"| `{n}` |" not in readme], [])

    def test_no_file_says_where_an_idea_came_from(self):
        self.assertTrue(ORIGIN.search("Adapted from https://example.org/x"))
        own_tools = [ROOT / "tools" / "skill_scan.py", ROOT / "tools" / "skill_lint.py"]
        for path in [*TOOLKIT.rglob("*.md"), *TOOLKIT.rglob("*.py"), *own_tools]:
            with self.subTest(path.relative_to(ROOT).as_posix()):
                self.assertIsNone(ORIGIN.search(path.read_text(encoding="utf-8")))
        self.assertEqual([p.name for p in TOOLKIT.iterdir() if p.is_file()], ["README.md"])


class Scripts(unittest.TestCase):
    def test_checker_flags_each_rule_break(self):
        planted = {
            "import requests": "third-party",
            "import socket": "network",
            "import http.client": "network",
            "from urllib import request": "network",
            "import subprocess\nsubprocess.run('x', shell=True)": "shell=True",
            "import os\nos.system('x')": "forbidden call",
        }
        for source, expected in planted.items():
            with self.subTest(source):
                self.assertTrue(any(expected in f for f in script_findings(source)))

    def test_checker_accepts_offline_stdlib_and_siblings(self):
        source = "import json\nfrom urllib import parse\nimport helper\nrun(['x'], shell=False)"
        self.assertEqual(script_findings(source, frozenset({"helper"})), [])

    def test_toolkit_scripts_follow_the_rules(self):
        scripts = sorted(TOOLKIT.rglob("*.py"))
        self.assertTrue(scripts)
        for path in scripts:
            with self.subTest(path.relative_to(ROOT).as_posix()):
                siblings = frozenset(p.stem for p in path.parent.glob("*.py"))
                self.assertEqual(script_findings(path.read_text(encoding="utf-8"), siblings), [])


if __name__ == "__main__":
    unittest.main()
