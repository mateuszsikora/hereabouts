import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT = ROOT / "scripts/check-private.sh"
HOOKS = ROOT / ".githooks"

TERM = "secret-host.example.lan"
NOREPLY = "1+someone@users.noreply.github.com"
FOREIGN = "someone@example.org"


class Repository(unittest.TestCase):
    """A repository with the real hook, a bare remote and a home directory of its own."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name)
        self.home, self.work, self.remote = base / "home", base / "work", base / "remote.git"
        self.home.mkdir()
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        self.env |= {"HOME": str(self.home), "XDG_CONFIG_HOME": str(self.home / ".config"),
                     "GIT_CONFIG_NOSYSTEM": "1"}
        self.run_ok("git", "init", "-q", "--bare", str(self.remote), cwd=base)
        self.run_ok("git", "init", "-q", "-b", "main", str(self.work), cwd=base)
        self.git("remote", "add", "origin", str(self.remote))
        (self.work / "scripts").symlink_to(ROOT / "scripts")
        (self.work / ".git/info/exclude").write_text("scripts\n")
        self.git("config", "core.hooksPath", str(HOOKS))
        self.identity(NOREPLY)
        self.write_list(f"\n  {TERM}  \nCafé\n")

    def write_list(self, text):
        path = self.home / ".config/hereabouts/private-terms"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def remove_list(self):
        (self.home / ".config/hereabouts/private-terms").unlink()

    def identity(self, author, committer=None):
        self.env |= {"GIT_AUTHOR_NAME": "Someone", "GIT_AUTHOR_EMAIL": author,
                     "GIT_COMMITTER_NAME": "Someone", "GIT_COMMITTER_EMAIL": committer or author}

    def run_command(self, *command, cwd=None, text=None):
        return subprocess.run(command, cwd=cwd or self.work, env=self.env, input=text,
                              capture_output=True, text=True, encoding="utf-8")

    def run_ok(self, *command, cwd=None):
        result = self.run_command(*command, cwd=cwd)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def git(self, *arguments):
        return self.run_ok("git", *arguments)

    def commit(self, content="text\n", message="docs: change", path="file.txt"):
        target = self.work / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")
        self.git("add", "--", path)
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def push(self, *arguments):
        return self.run_command("git", "push", "-q", *(arguments or ("origin", "HEAD")))

    def check(self, *arguments, text=None):
        return self.run_command(str(SCRIPT), *arguments, text=text)

    def assert_pushed(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)

    def assert_refused(self, result, reason):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(reason, result.stderr)
        self.assertIn("nothing was pushed", result.stderr)
        self.assertNotIn(TERM, result.stderr.lower())


class Hook(Repository):
    def test_clean_commit_on_a_new_branch(self):
        self.commit()
        self.assert_pushed(self.push())

    def test_term_in_a_file(self):
        self.commit(f"see {TERM.upper()} there\n")
        self.assert_refused(self.push(), "file.txt: private term (line 2 of the list)")

    def test_term_in_a_binary_file(self):
        self.commit(b"\x00\xff" + TERM.encode() + b"\x00")
        self.assert_refused(self.push(), "file.txt: private term")
        self.assertIn("file.txt, line 1: private term", self.check().stderr)

    def test_term_with_other_letters(self):
        self.commit("CAFÉ\n")
        self.assert_refused(self.push(), "line 3 of the list")

    def test_term_in_a_file_name(self):
        self.commit(path=f"{TERM}/notes.txt")
        self.assert_refused(self.push(), "a file name: private term")

    def test_term_in_a_file_name_and_in_the_file(self):
        self.commit(f"{TERM}\n", path=f"{TERM}/notes.txt")
        self.assert_refused(self.push(), "a file with a private name: private term")

    def test_term_in_a_message(self):
        self.commit(message=f"docs: change\n\nTried on {TERM}.")
        self.assert_refused(self.push(), "message: private term")

    def test_term_in_the_name_of_the_author(self):
        self.env["GIT_AUTHOR_NAME"] = TERM
        self.commit()
        self.assert_refused(self.push(), "author or committer: private term")

    def test_term_in_the_name_of_a_branch(self):
        self.commit()
        self.assert_refused(self.push("origin", f"HEAD:refs/heads/{TERM}"), "private term")

    def test_term_in_the_message_of_a_tag(self):
        self.commit()
        self.assert_pushed(self.push())
        self.git("tag", "-a", "v1", "-m", TERM)
        self.assert_refused(self.push("origin", "v1"), "private term")

    def test_foreign_address_in_a_tag(self):
        self.commit()
        self.assert_pushed(self.push())
        self.identity(FOREIGN)
        self.git("tag", "-a", "v1", "-m", "version 1")
        self.assert_refused(self.push("origin", "v1"), "the tagger address")

    def test_clean_tag(self):
        self.commit()
        self.git("tag", "-a", "v1", "-m", "version 1")
        self.assert_pushed(self.push("origin", "v1"))

    def test_term_in_an_older_commit_that_a_later_one_removed(self):
        self.commit()
        self.assert_pushed(self.push())
        self.git("switch", "-q", "-c", "other")
        self.commit(f"{TERM}\n")
        self.commit("text\n")
        self.assert_refused(self.push(), "file.txt: private term")

    def test_term_added_while_merging(self):
        self.commit()
        self.git("switch", "-q", "-c", "other")
        self.commit("other\n", path="other.txt")
        self.git("switch", "-q", "main")
        self.commit("main\n", path="main.txt")
        self.git("merge", "-q", "--no-commit", "other")
        self.commit(f"{TERM}\n")
        self.assert_refused(self.push(), "file.txt: private term")

    def test_removing_a_term_that_the_remote_has(self):
        self.write_list("something else\n")
        self.commit(f"{TERM}\n")
        self.assert_pushed(self.push())
        self.write_list(f"{TERM}\n")
        self.commit("text\n")
        self.assert_pushed(self.push())

    def test_deleted_branch(self):
        self.commit()
        self.assert_pushed(self.push("origin", "HEAD", "HEAD:refs/heads/old"))
        self.assert_pushed(self.push("origin", "--delete", "old"))

    def test_no_list(self):
        self.remove_list()
        self.commit()
        self.assert_refused(self.push(), "create it, one term per line")

    def test_no_list_for_an_outside_contributor(self):
        self.remove_list()
        self.git("config", "hereabouts.privateTerms", "optional")
        self.identity(FOREIGN)
        self.commit()
        result = self.push()
        self.assert_pushed(result)
        self.assertIn("warning", result.stderr)

    def test_foreign_address_with_the_list(self):
        self.identity(FOREIGN)
        self.commit()
        result = self.push()
        self.assert_refused(result, "the author address is not a GitHub noreply address")
        self.assertIn("the committer address", result.stderr)

    def test_github_as_the_committer_of_a_squash(self):
        self.identity(NOREPLY, "noreply@github.com")
        self.commit()
        self.assert_pushed(self.push())

    def test_github_is_not_an_author(self):
        self.identity("noreply@github.com")
        self.commit()
        self.assert_refused(self.push(), "the author address")

    def test_signature_shown_by_the_configuration(self):
        self.git("config", "log.showSignature", "true")
        self.commit()
        # A signature that cannot be verified is enough to make Git print a line about it.
        commit = self.run_ok("git", "cat-file", "commit", "HEAD")
        signed = commit.replace("\n\n", "\ngpgsig -----BEGIN SSH SIGNATURE-----\n AAAA\n"
                                " -----END SSH SIGNATURE-----\n\n", 1) + "\n"
        sha = self.run_command("git", "hash-object", "-t", "commit", "-w", "--stdin", text=signed).stdout.strip()
        self.assert_pushed(self.push("origin", f"{sha}:refs/heads/main"))

    def test_push_to_an_address_checks_everything_and_says_so(self):
        self.write_list("something else\n")
        self.commit(f"{TERM}\n")
        self.assert_pushed(self.push())
        self.write_list(f"{TERM}\n")
        self.commit("text\n")
        self.assert_refused(self.push(str(self.remote), "HEAD"), "push by the name of the remote")


class Script(Repository):
    def test_files_of_the_working_tree(self):
        self.commit()
        self.assertEqual(self.check().returncode, 0)
        (self.work / "new.txt").write_text(f"one\n{TERM}\n")
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("new.txt, line 2: private term (line 2 of the list)", result.stderr)

    def test_file_name_in_the_working_tree(self):
        (self.work / f"{TERM}.txt").write_text(f"{TERM}\n")
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("a file name: private term", result.stderr)
        self.assertIn("a file with a private name, line 1", result.stderr)
        self.assertNotIn(TERM, result.stderr)

    def test_target_of_a_link(self):
        (self.work / "link").symlink_to(f"/mnt/{TERM}")
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("link (link): private term", result.stderr)

    @unittest.skipIf(os.geteuid() == 0, "root can read every file")
    def test_file_that_cannot_be_read(self):
        path = self.work / "closed.txt"
        path.write_text(TERM)
        path.chmod(0)
        result = self.check()
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read closed.txt", result.stderr)

    def test_error_of_grep_is_not_a_clean_result(self):
        tools = self.home / "bin"
        tools.mkdir()
        (tools / "grep").write_text("#!/bin/sh\nexit 2\n")
        (tools / "grep").chmod(0o755)
        self.env["PATH"] = f"{tools}:{self.env['PATH']}"
        self.assertEqual(self.check("--stdin", text="text\n").returncode, 2)

    def test_list_with_a_byte_order_mark(self):
        self.write_list(f"\ufeff{TERM}\n")
        self.assertEqual(self.check("--stdin", text=TERM).returncode, 1)

    def test_standard_input(self):
        self.assertEqual(self.check("--stdin", text="feat: a title\n").returncode, 0)
        result = self.check("--stdin", text=f"a title\n\nabout {TERM}\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("standard input, line 3", result.stderr)

    def test_a_term_is_not_a_pattern(self):
        self.assertEqual(self.check("--stdin", text="secret-host-example-lan\n").returncode, 0)

    def test_no_list(self):
        self.remove_list()
        result = self.check("--stdin", text="text\n")
        self.assertEqual(result.returncode, 2)
        self.assertIn("private-terms", result.stderr)

    def test_no_list_but_optional(self):
        self.remove_list()
        result = self.check("--optional", "--stdin", text="text\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("warning", result.stderr)

    def test_optional_still_uses_a_list_that_exists(self):
        self.assertEqual(self.check("--optional", "--stdin", text=TERM).returncode, 1)

    def test_empty_list(self):
        self.write_list("\n  \n")
        self.assertEqual(self.check("--stdin", text="text\n").returncode, 2)

    def test_unknown_commit(self):
        self.commit()
        self.assertEqual(self.check("--commits", "no-such-branch").returncode, 2)


if __name__ == "__main__":
    unittest.main()
