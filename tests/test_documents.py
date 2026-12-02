from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from studies.documents import CASES, ROOT, validate, validate_case, validate_links
from studies.sizing import load


class DocumentTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_relative_paths_and_anchors(self):
        self.write("docs/target.md", "# Worked example\n## Formula\n")
        origin = self.write("README.md", "[Example](docs/target.md#worked-example)\n"
                           "[Formula](docs/target.md#formula)")
        self.assertEqual(validate_links(self.root, [origin]), 2)

    def test_broken_link_anchor_or_path_escape(self):
        self.write("example.md", "# Existing heading")
        for location in ("example.md#absent", "missing.md", "../outside.md", "/absolute"):
            with self.subTest(location=location):
                origin = self.write("README.md", f"[Example]({location})")
                with self.assertRaises(ValueError):
                    validate_links(self.root, [origin])

    def test_ignore_worked_markdown_inside_code_fences(self):
        origin = self.write("README.md", "```markdown\n[Sample](missing.md)\n```\n")
        self.assertEqual(validate_links(self.root, [origin]), 0)

    def test_repository_has_all_required_case_pairs(self):
        totals = validate(ROOT)
        self.assertEqual(totals["cases"], 5)
        self.assertGreaterEqual(totals["diagrams"], 10)
        self.assertGreater(totals["local_links"], 0)

    def test_missing_case_sections_and_diagrams_are_rejected(self):
        path = ROOT / "case-studies/feed/README.md"
        current = path.read_text(encoding="utf-8")
        model = load(ROOT / "scenarios/feed.json")
        self.write(f"docs/adr/{CASES['feed']}",
                   (ROOT / "docs/adr" / CASES["feed"]).read_text(encoding="utf-8"))
        for plain, error in (
            (current.replace("## Failure and recovery", "## Untitled"), "Missing study sections"),
            (current.replace("```mermaid", "```text"), "needs architecture and sequence diagrams"),
        ):
            with self.subTest(error=error):
                self.write("case-studies/feed/README.md", plain)
                with self.assertRaisesRegex(ValueError, error):
                    validate_case(self.root, "feed", model)

    def test_scenario_inventory_cannot_be_empty_or_enlarged(self):
        with self.assertRaisesRegex(ValueError, "inventories"):
            validate(self.root)
