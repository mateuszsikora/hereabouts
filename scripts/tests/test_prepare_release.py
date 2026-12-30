import re
import unittest
from pathlib import Path

from github_case import SCRIPTS, GitHubCase

SCRIPT = "prepare-release.py"
BRANCH = "refs/heads/build/release-0.2.0"
HELD_BACK = {"id": 7, "name": "CI", "status": "completed", "conclusion": "action_required"}


class Prepare(GitHubCase):
    def setUp(self):
        super().setUp()
        self.release("0.1.0")
        self.main = self.commit("0.1.0", **{"docker/testdata/wiki.json": "{}\n", "docker/testdata/same.json": "{}\n"})
        self.tree = self.git("rev-parse", "HEAD:docker/testdata")
        self.change(runs=[HELD_BACK])

    def record(self, text='{"new": "ä"}\n'):
        (self.checkout / "docker/testdata/wiki.json").write_text(text, encoding="utf-8")


class Check(Prepare):
    def refused(self, reason, version):
        for command in ("check", "open"):
            arguments = (command, version, self.tree) if command == "open" else (command, version)
            self.assertEqual(self.refuses(reason, SCRIPT, *arguments), [])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_accepted(self):
        for version in ("0.1.1", "0.2.0", "0.2.0-rc.1", "0.10.0", "1.0.0"):
            with self.subTest(version=version):
                self.assertEqual(self.succeeds(SCRIPT, "check", version).stdout, f"testdata={self.tree}\n")
        self.assertEqual(self.state["changes"], [])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_another_branch(self):
        self.environment["GITHUB_REF"] = "refs/heads/feat/1-something"
        self.refused("start this on main, not on refs/heads/feat/1-something", "0.2.0")

    def test_another_form(self):
        for version in ("", "0.2", "v0.2.0", " 0.2.0", "0.2.0\n", "0.02.0", "0.2.0-rc1", "0.2.0-beta.1", "0.2.0; true"):
            with self.subTest(version=version):
                self.refused("is neither like 1.2.3 nor like 1.2.3-rc.1", version)

    def test_not_higher(self):
        for version in ("0.1.0", "0.0.9", "0.1.0-rc.2"):
            with self.subTest(version=version):
                self.refused(f"{version} is not higher than 0.1.0, which main has", version)

    def test_from_a_pre_release(self):
        self.commit("0.2.0-rc.2")
        self.refused("0.2.0-rc.1 is not higher than 0.2.0-rc.2", "0.2.0-rc.1")
        for version in ("0.2.0-rc.3", "0.2.0-rc.10", "0.2.0"):
            with self.subTest(version=version):
                self.succeeds(SCRIPT, "check", version)

    def test_released_already(self):
        # As after a pull request that took the version back.
        self.release("0.2.0")
        self.refused("0.2.0 is released already", "0.2.0")

    def test_tagged_already(self):
        self.change(refs={"refs/tags/v0.2.0": "another"})
        self.refused("there is a tag v0.2.0 already", "0.2.0")

    def test_a_branch_with_a_commit_of_a_person(self):
        robot, github, person = {"login": "github-actions[bot]"}, {"login": "web-flow"}, {"login": "someone"}
        made = {"sha": "made", "author": robot, "committer": github}
        # Of a person, of an address without an account, written on the website, and amended.
        for author, committer in ((person, person), (None, None), (person, github), (robot, person), (robot, None)):
            with self.subTest(author=author, committer=committer):
                theirs = {"sha": "theirs", "author": author, "committer": committer}
                self.change(refs={BRANCH: "theirs"}, commits={"theirs": [made, theirs]})
                self.refused("has the commit theirs, which this workflow did not make", "0.2.0")


class Open(Prepare):
    def test_the_whole_way(self):
        self.record()
        ran = self.succeeds(SCRIPT, "open", "0.2.0", self.tree)
        state = self.state
        self.assertEqual(state["changes"], [
            "POST git/trees", "POST git/commits", "POST git/refs", "POST pulls", "POST actions/runs/7/approve"])
        self.assertIn("https://github.example/pull/1", ran.stderr)

        [tree] = state["trees"]
        self.assertEqual(tree["base_tree"], self.git("rev-parse", "HEAD^{tree}"))
        self.assertEqual({one["mode"] for one in tree["tree"]}, {"100644"})
        texts = {one["path"]: one["content"] for one in tree["tree"]}
        self.assertEqual(
            sorted(texts), ["docker/testdata/wiki.json", "image/Dockerfile", "main.blood", "package.blood"])
        self.assertEqual(texts["docker/testdata/wiki.json"], '{"new": "ä"}\n')
        self.assertIn('\n    version: "0.2.0"\n    toolchain: "9.9.9"\n', texts["package.blood"])
        self.assertIn('\nconst VERSION: str = "0.2.0"\nconst OTHER: str = "0.1.0"\n', texts["main.blood"])
        self.assertIn('\nLABEL org.opencontainers.image.version="0.2.0" \\\n', texts["image/Dockerfile"])

        [commit] = state["commits"][state["refs"][BRANCH]]
        self.assertEqual(commit["parents"], [self.main])
        self.assertEqual(commit["tree"], "tree-1")
        # With an author or a committer in the request, GitHub does not sign. These are the ones that GitHub added.
        self.assertEqual(commit["author"], {"login": "github-actions[bot]"})
        self.assertEqual(commit["committer"], {"login": "web-flow"})

        [pull] = state["pulls"]
        self.assertEqual((pull["title"], pull["head"], pull["base"]),
                         ("build(image): release version 0.2.0", "build/release-0.2.0", "main"))
        self.assertIn("docs/releases/0.2.0.md", pull["body"])

    def test_the_message_has_the_form_of_the_repository(self):
        self.succeeds(SCRIPT, "open", "10.20.30-rc.40", self.tree)
        message = self.state["commits"]["made-0"][0]["message"]
        self.assertRegex(message, r"\Abuild\(image\): release version 10\.20\.30-rc\.40\n\n")
        self.assertLessEqual(max(map(len, message.splitlines())), 72)

    def test_repeating_it_replaces_the_commit_and_keeps_the_pull_request(self):
        self.succeeds(SCRIPT, "open", "0.2.0", self.tree)
        self.git("reset", "--quiet", "--hard")
        self.change(changes=[], runs=[HELD_BACK])
        self.record()
        self.succeeds(SCRIPT, "open", "0.2.0", self.tree)
        state = self.state
        self.assertEqual(state["changes"], [
            "POST git/trees", "POST git/commits", "PATCH git/refs/heads/build/release-0.2.0",
            "POST actions/runs/7/approve"])
        self.assertEqual(state["refs"][BRANCH], "made-1")
        self.assertEqual(len(state["pulls"]), 1)

    def test_github_actions_may_not_open_pull_requests(self):
        message = "gh: GitHub Actions is not permitted to create or approve pull requests. (HTTP 403)"
        self.change(fails=[["POST pulls", message, 1]])
        self.refuses("Allow GitHub Actions to create and approve pull requests", SCRIPT, "open", "0.2.0", self.tree)
        self.git("reset", "--quiet", "--hard")
        self.succeeds(SCRIPT, "open", "0.2.0", self.tree)
        self.assertEqual(len(self.state["pulls"]), 1)

    def test_another_problem_with_the_pull_request(self):
        self.change(fails=[["POST pulls", "gh: Bad Gateway (HTTP 502)", 1]])
        self.refuses("gh: Bad Gateway (HTTP 502)", SCRIPT, "open", "0.2.0", self.tree)

    def test_runs_that_come_late_and_a_question_that_fails(self):
        self.change(earlier=[[], [], []], fails=[["GET actions/runs", "gh: Bad Gateway (HTTP 502)", 2]])
        self.succeeds(SCRIPT, "open", "0.2.0", self.tree)
        self.assertIn("POST actions/runs/7/approve", self.state["changes"])

    def test_a_run_that_is_held_back_only_after_waiting_in_the_queue(self):
        self.change(earlier=[[HELD_BACK | {"status": "queued", "conclusion": None}]])
        self.succeeds(SCRIPT, "open", "0.2.0", self.tree)
        self.assertIn("POST actions/runs/7/approve", self.state["changes"])

    def test_answers_that_changed_on_main_in_the_meantime(self):
        self.commit("0.1.0", **{"docker/testdata/same.json": '{"merged": true}\n'})
        self.record()
        self.assertEqual(self.refuses("docker/testdata has changed on main", SCRIPT, "open", "0.2.0", self.tree), [])

    def test_other_changes_on_main_in_the_meantime(self):
        head = self.commit("0.1.0", **{"web/page.blood": "new\n"})
        self.record()
        self.succeeds(SCRIPT, "open", "0.2.0", self.tree)
        self.assertEqual(self.state["commits"]["made-0"][0]["parents"], [head])

    def test_more_than_answers_from_the_recording(self):
        self.commit("0.1.0", **{"docker/testdata/record.sh": "echo\n", "docker/testdata/a/b.json": "{}\n"})
        tree = self.git("rev-parse", "HEAD:docker/testdata")
        for path in ("docker/testdata/record.sh", "docker/testdata/a/b.json", "package.blood"):
            with self.subTest(path=path):
                with (self.checkout / path).open("a") as file:
                    file.write("# more\n")
                changes = self.refuses(f"{path} is different too (M)", SCRIPT, "open", "0.2.0", tree)
                self.assertEqual(changes, [])
                self.git("reset", "--quiet", "--hard")
        (self.checkout / "docker/testdata/wiki.json").unlink()
        self.assertEqual(self.refuses("wiki.json is different too (D)", SCRIPT, "open", "0.2.0", tree), [])
        # A link would bring in a file of the machine, whatever that is.
        (self.checkout / "docker/testdata/wiki.json").symlink_to("/etc/hosts")
        self.assertEqual(self.refuses("wiki.json is different too (T)", SCRIPT, "open", "0.2.0", tree), [])

    def test_runs_that_need_no_approval(self):
        for run in ({"status": "in_progress", "conclusion": None}, {"status": "queued", "conclusion": None},
                    {"status": "completed", "conclusion": "success"}):
            with self.subTest(run=run):
                self.git("reset", "--quiet", "--hard")
                self.change(runs=[HELD_BACK | run], changes=[])
                self.succeeds(SCRIPT, "open", "0.2.0", self.tree)
                self.assertNotIn("POST actions/runs/7/approve", self.state["changes"])

    def test_checks_that_do_not_start(self):
        for runs in ([], [{"id": 8, "name": "Other", "status": "completed", "conclusion": "success"}]):
            with self.subTest(runs=runs):
                self.git("reset", "--quiet", "--hard")
                self.change(runs=runs)
                self.refuses("did not start: no run of CI appeared", SCRIPT, "open", "0.2.0", self.tree)

    def test_an_approval_that_github_refuses(self):
        self.change(fails=[["POST actions/runs", "gh: Resource not accessible by integration (HTTP 403)", 99]])
        self.refuses("not accessible by integration (HTTP 403). On its page, use", SCRIPT, "open", "0.2.0", self.tree)

    def test_a_file_with_another_version_changes_nothing(self):
        for path, text in (("main.blood", 'const VERSION: str = "0.0.9"\n'), ("image/Dockerfile", "FROM x\n")):
            with self.subTest(path=path):
                self.commit("0.1.0", **{path: text})
                changes = self.refuses(f"{path} should have the version 0.1.0 once", SCRIPT, "open", "0.2.0", self.tree)
                self.assertEqual(changes, [])
                self.assertEqual(self.git("status", "--porcelain"), "")


class ThisRepository(GitHubCase):
    """What the scripts expect of files that they do not own."""

    def test_the_files_with_the_version(self):
        root = SCRIPTS.parent
        self.commit("0.0.0", **{"docker/testdata/README.md": "x\n"})
        for path in ("package.blood", "main.blood", "image/Dockerfile"):
            (self.checkout / path).write_text((root / path).read_text(encoding="utf-8"), encoding="utf-8")
        self.git("commit", "--quiet", "--all", "--message", "real")
        self.change(runs=[HELD_BACK])
        self.succeeds(SCRIPT, "open", "99.0.0", self.git("rev-parse", "HEAD:docker/testdata"))
        self.assertEqual(self.git("diff", "--shortstat"), "3 files changed, 3 insertions(+), 3 deletions(-)")

    def test_the_name_of_the_checks(self):
        workflow = (SCRIPTS.parent / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        name = re.search(r'^CHECKS = "(.*)"$', (SCRIPTS / SCRIPT).read_text(encoding="utf-8"), re.MULTILINE)
        self.assertIn(f"name: {name[1]}\n", workflow)


if __name__ == "__main__":
    unittest.main()
