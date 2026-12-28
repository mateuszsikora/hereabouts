import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "check-refs.py"
spec = importlib.util.spec_from_file_location("check_refs", SCRIPT)
check_refs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_refs)

# Written as an escape, so that check-refs.py finds no references in this file.
S = "\u00a7"

SPEC = "# Spec\n\n## 1. Services\n\n### 1.1 State of a service\n\n## 2. Sending\n"
PLAN = "# Plan\n\n## 1. Technology\n\n## 4. Checks\n\n### 4.2 Continuous integration\n"


def check(text, path="notes.md", spec_text=SPEC, plan_text=PLAN):
    files = {"docs/spec.md": spec_text, "docs/PLAN.md": plan_text, path: text}
    return [(f.kind, f.line, f.text) for f in check_refs.check(files)]


def kinds(*args, **kwargs):
    return [finding[0] for finding in check(*args, **kwargs)]


class References(unittest.TestCase):
    def test_good_reference(self):
        self.assertEqual(check(f"The integration runs as in PLAN {S}4.2, for services see spec {S}1.\n"), [])

    def test_missing_heading(self):
        [(kind, line, text)] = check(f"\nSending is in spec {S}9.\n")
        self.assertEqual((kind, line), ("error", 2))
        self.assertIn("docs/spec.md has no such heading", text)

    def test_documents_are_not_mixed_up(self):
        self.assertEqual(kinds(f"Checks: spec {S}4.2\n"), ["error"])

    def test_bare_reference(self):
        [(kind, _, text)] = check(f"As {S}4.2 says.\n")
        self.assertEqual(kind, "error")
        self.assertIn("which document", text)

    def test_continued_reference(self):
        self.assertEqual(check(f"Checks and integration: PLAN {S}4 and {S}4.2.\n"), [])

    def test_continued_reference_is_checked_too(self):
        self.assertEqual(kinds(f"Checks: PLAN {S}4 and {S}7.\n"), ["error"])

    def test_reference_does_not_continue_in_the_next_paragraph_or_item(self):
        self.assertEqual(kinds(f"Checks: PLAN {S}4.\n\nIntegration: {S}4.2.\n"), ["error"])
        self.assertEqual(kinds(f"- Checks: PLAN {S}4\n- Integration: {S}4.2\n"), ["error"])
        self.assertEqual(kinds(f"| Checks | PLAN {S}4 |\n| Integration | {S}4.2 |\n"), ["error"])

    def test_reference_across_a_line_break(self):
        self.assertEqual(check(f"The integration is in PLAN\n{S}4.2.\n"), [])
        self.assertEqual(check(f"// The integration is in PLAN\n// {S}4.2.\n", path="main.blood"), [])

    def test_inline_code_is_an_example(self):
        self.assertEqual(check(f"Write `PLAN {S}99`, never `{S}4.2`.\n"), [])
        self.assertEqual(check(f"Write `PLAN\n{S}99`.\n"), [])

    def test_code_block_is_an_example(self):
        self.assertEqual(check(f"```\n{S}99\n```\n"), [])
        self.assertEqual(check(f"~~~\n{S}99\n```\n{S}99\n~~~\n"), [])
        self.assertEqual(kinds(f"```\ncode\n```\n{S}4\n"), ["error"])

    def test_bare_reference_inside_a_document_means_the_document(self):
        self.assertEqual(check("", spec_text=SPEC + f"\nThe state is in {S}1.1.\n"), [])
        self.assertEqual(kinds("", spec_text=SPEC + f"\nThe integration is in {S}4.2.\n"), ["error"])

    def test_bare_reference_at_the_start_of_an_item_inside_a_document(self):
        self.assertEqual(check("", spec_text=SPEC + f"\n- {S}1.1 has the state\n"), [])

    def test_list_of_references_inside_the_other_document(self):
        text = SPEC + f"\nChecks and integration are in PLAN {S}4 and {S}4.2.\n"
        self.assertEqual(check("", spec_text=text), [])

    def test_comments_in_code_are_checked(self):
        self.assertEqual(kinds(f"# see {S}4.2\nx = 1\n", path="tool.py"), ["error"])

    def test_other_topic_is_a_hint(self):
        [(kind, _, text)] = check(f"Colours of the page: spec {S}2.\n")
        self.assertEqual(kind, "hint")
        self.assertIn("Sending", text)

    def test_other_form_of_a_topic_word_is_no_hint(self):
        self.assertEqual(check(f"When a server sends: spec {S}2.\n"), [])

    def test_words_of_the_section_and_its_chapter_are_no_hint(self):
        text = SPEC + "\nA heartbeat goes out.\n"
        self.assertEqual(check(f"The heartbeat: spec {S}2.\n", spec_text=text), [])
        self.assertEqual(check(f"Technology and checks: PLAN {S}4.2.\n"), [])

    def test_number_used_twice(self):
        self.assertEqual(kinds("", plan_text=PLAN + "\n## 4. Again\n"), ["error"])

    def test_heading_in_a_code_block_is_not_a_heading(self):
        self.assertEqual(kinds(f"Other: spec {S}3\n", spec_text=SPEC + "\n```\n## 3. Other\n```\n"), ["error"])


class CommandLine(unittest.TestCase):
    def run_in_repository(self, text, track=True):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", directory], check=True)
            (root / "docs").mkdir()
            (root / "docs/spec.md").write_text(SPEC, encoding="utf-8")
            (root / "docs/PLAN.md").write_text(PLAN, encoding="utf-8")
            (root / "image.png").write_bytes(b"\x89PNG\xff\xfe")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            (root / "notes.md").write_text(text, encoding="utf-8")
            if track:
                subprocess.run(["git", "add", "."], cwd=root, check=True)
            return subprocess.run([sys.executable, SCRIPT], cwd=root / "docs", capture_output=True, text=True)

    def test_error_gives_exit_code_1(self):
        result = self.run_in_repository(f"As {S}4.2 says.\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("notes.md:1: error", result.stdout)

    def test_hint_gives_exit_code_0(self):
        result = self.run_in_repository(f"Colours: spec {S}2.\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("hint", result.stdout)

    def test_only_tracked_files_are_read(self):
        self.assertEqual(self.run_in_repository(f"As {S}4.2 says.\n", track=False).returncode, 0)


if __name__ == "__main__":
    unittest.main()
