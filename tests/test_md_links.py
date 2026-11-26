import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import check_md_links  # noqa: E402


class MdLinks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "other.md").write_text(
            "# Other Doc\n\n## Set up: LAN (host)\n\n## Dup\n\n## Dup\n", encoding="utf-8"
        )

    def tearDown(self):
        check_md_links.anchors.cache_clear()
        self.temp.cleanup()

    def lint(self, body: str) -> list[str]:
        md = self.root / "doc.md"
        md.write_text(body, encoding="utf-8")
        return check_md_links.check_file(md)

    def test_valid_links_pass(self):
        body = (
            "# Top\n\n[a](other.md) [b](other.md#set-up-lan-host) [c](#top) [d](other.md#dup-1)\n"
            "[e](https://example.invalid/x) [f](<SLOT:path>) ![img](other.md)\n"
        )
        self.assertEqual(self.lint(body), [])

    def test_missing_file_and_anchor_flagged(self):
        findings = self.lint("[a](nope.md)\n[b](other.md#nope)\n")
        self.assertEqual(len(findings), 2)
        self.assertIn("missing target: nope.md", findings[0])
        self.assertIn("missing anchor: other.md#nope", findings[1])

    def test_code_is_ignored(self):
        self.assertEqual(self.lint("```\n[a](nope.md)\n```\n`[b](nope.md)`\n\n    [c](nope.md)\n"), [])


if __name__ == "__main__":
    unittest.main()
