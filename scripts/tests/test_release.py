import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT = ROOT / "scripts/release.py"

TAG_OBJECT = "a" * 40
COMMIT = "b" * 40
OTHER = "c" * 40

# Stand in for the real ones. The answers of `gh` are files, named after the path that is asked for.
GH = """#!/bin/sh
[ "$1" = api ] || exit 9
name=$(printf %s "$2" | tr '/?' '__')
if [ -f "$ANSWERS/$name" ]; then cat "$ANSWERS/$name"; else echo "gh: Not Found (HTTP 404)" >&2; exit 1; fi
"""
GIT = f"""#!/bin/sh
[ "$*" = "rev-parse HEAD" ] && echo {COMMIT}
"""


class Release(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.checkout, self.answers, self.bin = (self.base / name for name in ("checkout", "answers", "bin"))
        for one in (self.checkout / "docs/releases", self.answers, self.bin):
            one.mkdir(parents=True)
        for name, text in (("gh", GH), ("git", GIT)):
            (self.bin / name).write_text(text)
            (self.bin / name).chmod(0o755)

    def answer(self, path, value):
        name = f"repos/{{owner}}/{{repo}}/{path}".replace("/", "_").replace("?", "_")
        (self.answers / name).write_text(json.dumps(value))

    def prepare(self, version, released=(), drafts=()):
        """Everything is right for a release of this version."""
        (self.checkout / "package.blood").write_text(f'Package {{\n    name: "x"\n    version: "{version}"\n}}\n')
        (self.checkout / f"docs/releases/{version}.md").write_text("Something new.\n")
        self.answer(f"git/ref/tags/v{version}", {"object": {"type": "tag", "sha": TAG_OBJECT}})
        self.signature()
        self.answer(f"compare/main...{COMMIT}", {"status": "behind"})
        found = [{"tag_name": tag, "draft": False} for tag in released]
        found += [{"tag_name": tag, "draft": True} for tag in drafts]
        # As `--paginate --slurp` gives them: a list of pages.
        self.answer("releases?per_page=100", [found[:2], found[2:]])

    def signature(self, verified=True, reason="valid", commit=COMMIT):
        self.answer(f"git/tags/{TAG_OBJECT}", {
            "object": {"type": "commit", "sha": commit}, "verification": {"verified": verified, "reason": reason}})

    def run_script(self, *arguments):
        environment = os.environ | {"PATH": f"{self.bin}:{os.environ['PATH']}", "ANSWERS": str(self.answers)}
        return subprocess.run([SCRIPT, *arguments], cwd=self.checkout, env=environment, capture_output=True, text=True)

    def released(self, version, *released, drafts=()):
        self.prepare(version, released, drafts)
        ran = self.run_script(f"v{version}")
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return dict(line.split("=", 1) for line in ran.stdout.splitlines())

    def assert_refused(self, tag, reason):
        ran = self.run_script(tag)
        self.assertEqual((ran.returncode, ran.stdout), (1, ""))
        self.assertIn(reason, ran.stderr)

    def test_first_release(self):
        self.assertEqual(self.released("0.1.0"), {
            "version": "0.1.0", "image-tags": "0.1.0 0.1 latest", "prerelease": "false", "latest": "true", "since": ""})

    def test_pre_release_moves_no_other_tag(self):
        self.assertEqual(self.released("0.2.0-rc.1", "v0.1.0"), {
            "version": "0.2.0-rc.1", "image-tags": "0.2.0-rc.1", "prerelease": "true", "latest": "false",
            "since": "v0.1.0"})

    def test_release_after_its_pre_releases(self):
        found = self.released("0.1.0", "v0.1.0-rc.2", "v0.1.0-rc.1")
        self.assertEqual((found["image-tags"], found["since"]), ("0.1.0 0.1 latest", ""))

    def test_pre_release_of_a_higher_version_does_not_count(self):
        found = self.released("0.1.1", "v0.2.0-rc.1", "v0.1.0")
        self.assertEqual((found["image-tags"], found["since"]), ("0.1.1 0.1 latest", "v0.1.0"))

    def test_correction_of_an_older_line(self):
        found = self.released("0.1.1", "v0.2.0", "v0.1.0")
        self.assertEqual((found["image-tags"], found["latest"], found["since"]), ("0.1.1 0.1", "false", "v0.1.0"))

    def test_older_version_that_comes_late(self):
        found = self.released("0.1.1", "v0.1.2", "v0.1.0")
        self.assertEqual((found["image-tags"], found["latest"], found["since"]), ("0.1.1", "false", "v0.1.0"))

    def test_versions_are_compared_as_numbers(self):
        found = self.released("0.10.0", "v0.9.0", "v0.2.0", "v0.1.0")
        self.assertEqual((found["image-tags"], found["since"]), ("0.10.0 0.10 latest", "v0.9.0"))

    def test_drafts_and_other_tags_are_not_releases(self):
        found = self.released("0.1.0", "nightly", drafts=["v0.1.0", "v0.2.0"])
        self.assertEqual(found["image-tags"], "0.1.0 0.1 latest")

    def test_released_already(self):
        for version in ("0.1.0", "0.1.0-rc.1"):
            with self.subTest(version=version):
                self.prepare(version, [f"v{version}"])
                self.assert_refused(f"v{version}", f"{version} is released already")

    def test_tags_of_another_form(self):
        self.prepare("0.1.0")
        for tag in ("0.1.0", "v0.1", "v0.1.0.0", "v0.1.00", "v0.1.0-beta.1", "v0.1.0-rc1", "v0.1.0+1", "v0.1.0\n", "v"):
            with self.subTest(tag=tag):
                self.assert_refused(tag, "is neither like v1.2.3 nor like v1.2.3-rc.1")

    def test_program_with_another_version(self):
        self.prepare("0.1.0-rc.1")
        self.assert_refused("v0.1.0", "the tag says 0.1.0, but package.blood says 0.1.0-rc.1")

    def test_no_introduction(self):
        self.prepare("0.1.0")
        introduction = self.checkout / "docs/releases/0.1.0.md"
        introduction.write_text("\n")
        self.assert_refused("v0.1.0", "there is no introduction in docs/releases/0.1.0.md")
        introduction.unlink()
        self.assert_refused("v0.1.0", "there is no introduction in docs/releases/0.1.0.md")

    def test_tag_that_is_only_a_name(self):
        self.prepare("0.1.0")
        self.answer("git/ref/tags/v0.1.0", {"object": {"type": "commit", "sha": COMMIT}})
        self.assert_refused("v0.1.0", "is not a signed tag")

    def test_signature_that_github_does_not_verify(self):
        self.prepare("0.1.0")
        self.signature(verified=False, reason="unsigned")
        self.assert_refused("v0.1.0", "does not verify the signature of v0.1.0: unsigned")

    def test_tag_that_moved(self):
        self.prepare("0.1.0")
        self.signature(commit=OTHER)
        self.assert_refused("v0.1.0", f"v0.1.0 is on {OTHER}, but {COMMIT} is checked out")

    def test_commit_that_is_not_on_main(self):
        self.prepare("0.1.0")
        for status in ("ahead", "diverged"):
            with self.subTest(status=status):
                self.answer(f"compare/main...{COMMIT}", {"status": status})
                self.assert_refused("v0.1.0", "which is not on main")
        self.answer(f"compare/main...{COMMIT}", {"status": "identical"})
        self.assertEqual(self.run_script("v0.1.0").returncode, 0)

    def test_github_does_not_answer(self):
        self.prepare("0.1.0")
        for one in self.answers.glob("*releases*"):
            one.unlink()
        self.assert_refused("v0.1.0", "gh: Not Found (HTTP 404)")

    def test_no_tag_given(self):
        self.assertEqual(self.run_script().returncode, 2)


if __name__ == "__main__":
    unittest.main()
