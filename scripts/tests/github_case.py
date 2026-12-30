"""What the tests of the release have in common. GitHub itself is played by `fake_github.py`."""

import contextlib
import copy
import io
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fake_github

SCRIPTS = Path(__file__).resolve().parent.parent
RUN = subprocess.run


class GitHubCase(unittest.TestCase):
    """A repository in a directory of its own, and a GitHub that has the same commit on `main`."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.checkout = Path(directory.name)
        self.environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT")}
        self.environment |= {
            "HOME": directory.name, "GITHUB_REF": "refs/heads/main", "GITHUB_REPOSITORY": "someone/hereabouts"}
        self.state = {
            "refs": {}, "tags": {}, "releases": [], "packages": {}, "commits": {}, "trees": [], "pulls": [], "runs": [],
            "earlier": [], "fails": [], "changes": [], "latest": None}
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.checkout)
        self.git("init", "--quiet", "--initial-branch=main")

    def git(self, *arguments):
        options = ("-c", "user.name=a", "-c", "user.email=a@example.com", "-c", "commit.gpgsign=false")
        command = ["git", *options, *arguments]
        return RUN(command, cwd=self.checkout, env=self.environment, check=True, capture_output=True,
                   text=True).stdout.strip()

    def change(self, **values):
        # As if GitHub had sent it: nothing in there is shared with the test.
        self.state.update(copy.deepcopy(values))

    def commit(self, version, **files):
        """A commit that has this version, and other files by name. Returns its ID."""
        texts = {
            "package.blood": f'Package {{\n    name: "x"\n    version: "{version}"\n    toolchain: "9.9.9"\n}}\n',
            "main.blood": f'import x\n\nconst VERSION: str = "{version}"\nconst OTHER: str = "{version}"\n',
            "image/Dockerfile": f'FROM scratch\nLABEL org.opencontainers.image.version="{version}" \\\n      x="y"\n',
        } | files
        for name, text in texts.items():
            (self.checkout / name).parent.mkdir(parents=True, exist_ok=True)
            (self.checkout / name).write_text(text)
        self.git("add", ".")
        self.git("commit", "--quiet", "--allow-empty", "--message", f"version {version}")
        commit = self.git("rev-parse", "HEAD")
        self.state["packages"][commit] = texts["package.blood"]
        return commit

    def release(self, *versions, draft=False, prerelease=None):
        """Versions that are released already, with a tag on some other commit."""
        for version in versions:
            marked = "-rc." in version if prerelease is None else prerelease
            self.state["refs"][f"refs/tags/v{version}"] = f"commit-of-{version}"
            self.state["releases"].append({
                "tag_name": f"v{version}", "draft": draft, "prerelease": marked,
                "html_url": f"https://github.example/{version}"})

    def run_command(self, command, input=None, **options):
        """In place of `subprocess.run` for the scripts: Git is the real one."""
        if command[0] != "gh":
            return RUN(command, input=input, **options)
        try:
            answer, code, problem = fake_github.answer(self.state, list(command[1:]), input), 0, ""
        except fake_github.Failure as failure:
            answer, code, problem = "", 1, str(failure)
        return subprocess.CompletedProcess(command, code, answer + "\n", problem + "\n")

    def run_script(self, name, *arguments):
        """Runs a script in this process, where it meets our GitHub."""
        out, errors = io.StringIO(), io.StringIO()
        with (mock.patch.dict(os.environ, self.environment, clear=True),
              mock.patch.object(sys, "argv", [name, *arguments]),
              mock.patch.object(sys, "path", [str(SCRIPTS), *sys.path]),
              mock.patch("subprocess.run", self.run_command),
              # The scripts wait for GitHub. Here nothing gets better by waiting.
              mock.patch("time.sleep"),
              contextlib.redirect_stdout(out), contextlib.redirect_stderr(errors),
              self.assertRaises(SystemExit) as ended):
            runpy.run_path(str(SCRIPTS / name), run_name="__main__")
        return subprocess.CompletedProcess(name, ended.exception.code, out.getvalue(), errors.getvalue())

    def succeeds(self, name, *arguments):
        ran = self.run_script(name, *arguments)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return ran

    def refuses(self, reason, name, *arguments):
        """The script has to fail and to say this. Returns what it did before."""
        before = len(self.state["changes"])
        ran = self.run_script(name, *arguments)
        self.assertEqual((ran.returncode, ran.stdout), (1, ""), ran.stderr)
        self.assertIn(reason, ran.stderr)
        return self.state["changes"][before:]
