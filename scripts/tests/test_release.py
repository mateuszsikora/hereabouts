import unittest

from github_case import GitHubCase


class Release(GitHubCase):
    def outputs(self, *arguments):
        ran = self.succeeds("release.py", *arguments)
        return dict(line.split("=", 1) for line in ran.stdout.splitlines())

    def refused(self, reason, *arguments):
        self.assertEqual(self.refuses(reason, "release.py", *arguments), [], "something was changed before refusing")


class Merged(Release):
    """What a push to `main` releases."""

    def merge(self, old, new):
        before = self.commit(old)
        self.commit(new)
        return before

    def test_a_higher_version_is_released(self):
        self.release("0.1.0")
        for old, new in (("0.1.0", "0.2.0"), ("0.1.0", "0.2.0-rc.1"), ("0.2.0-rc.1", "0.2.0-rc.2"),
                         ("0.2.0-rc.2", "0.2.0"), ("0.9.0", "0.10.0"), ("0.2.0-rc.9", "0.2.0-rc.10")):
            with self.subTest(old=old, new=new):
                self.assertEqual(self.outputs("merged", self.merge(old, new)), {"version": new, "publish": "true"})
        self.assertEqual(self.state["changes"], [])

    def test_the_same_or_a_lower_version_releases_nothing(self):
        for old, new in (("0.1.0", "0.1.0"), ("0.2.0", "0.1.0"), ("0.2.0", "0.2.0-rc.1")):
            with self.subTest(old=old, new=new):
                self.assertEqual(self.outputs("merged", self.merge(old, new)), {"version": "", "publish": "false"})

    def test_a_version_that_is_out(self):
        self.release("0.2.0", "0.3.0-rc.1")
        self.release("0.4.0", prerelease=True)
        self.refused("0.4.0 is released already", "merged", self.merge("0.1.0", "0.4.0"))
        self.refused("0.2.0 is released already", "merged", self.merge("0.1.0", "0.2.0"))
        self.refused("0.3.0-rc.1 is released already", "merged", self.merge("0.2.0", "0.3.0-rc.1"))

    def test_a_version_that_another_commit_has(self):
        before = self.merge("0.1.0", "0.2.0")
        self.change(refs={"refs/tags/v0.2.0": "another"})
        self.refused("v0.2.0 is on another already", "merged", before)

    def test_a_tag_with_a_signature_leads_to_its_commit(self):
        before = self.merge("0.1.0", "0.2.0")
        self.change(refs={"refs/tags/v0.2.0": "signed"}, tags={"signed": self.git("rev-parse", "HEAD")})
        self.assertEqual(self.outputs("merged", before)["publish"], "true")
        self.change(tags={"signed": "another"})
        self.refused("v0.2.0 is on another already", "merged", before)

    def test_a_run_that_is_repeated_after_tagging(self):
        before = self.merge("0.1.0", "0.2.0")
        self.succeeds("release.py", "tag")
        self.assertEqual(self.outputs("merged", before), {"version": "0.2.0", "publish": "true"})

    def test_a_version_of_another_form(self):
        for version in ("0.2", "v0.2.0", "0.2.0.0", "0.2.00", "0.2.0-beta.1", "0.2.0-rc1", "0.2.0+1", ""):
            with self.subTest(version=version):
                self.refused("is neither like 1.2.3 nor like 1.2.3-rc.1", "merged", self.merge("0.1.0", version))

    def test_the_commit_before_is_unknown(self):
        self.commit("0.2.0")
        self.refused("gh: Not Found (HTTP 404)", "merged", "0" * 40)

    def test_github_does_not_answer(self):
        before = self.merge("0.1.0", "0.2.0")
        self.change(fails=[["GET releases", "gh: Bad Gateway (HTTP 502)", 1]])
        self.refused("gh: Bad Gateway (HTTP 502)", "merged", before)


class Rehearsal(Release):
    def test_nothing_is_published_or_changed(self):
        self.commit("0.1.0")
        self.release("0.1.0")
        self.assertEqual(self.outputs("rehearsal"), {"version": "0.1.0", "publish": "false"})
        self.assertEqual(self.state["changes"], [])


class Tag(Release):
    def test_the_commit_that_is_checked_out(self):
        self.release("0.1.0")
        commit = self.commit("0.2.0")
        self.succeeds("release.py", "tag")
        self.assertEqual(self.state["refs"]["refs/tags/v0.2.0"], commit)

    def test_repeating_it(self):
        self.commit("0.2.0")
        for _ in range(2):
            self.succeeds("release.py", "tag")
        self.assertEqual(self.state["changes"], ["POST git/refs"])

    def test_a_tag_that_only_begins_like_this_one(self):
        commit = self.commit("0.2.0")
        self.change(refs={"refs/tags/v0.2.0-rc.1": "another"})
        self.succeeds("release.py", "tag")
        self.assertEqual(self.state["refs"]["refs/tags/v0.2.0"], commit)

    def test_a_tag_never_moves(self):
        self.commit("0.2.0")
        self.change(refs={"refs/tags/v0.2.0": "another"})
        self.refused("release the next version", "tag")

    def test_a_version_that_is_out(self):
        self.commit("0.2.0")
        self.release("0.2.0")
        self.refused("0.2.0 is released already", "tag")


class Draft(Release):
    def draft(self, version, *out, **files):
        """The options with which the draft of this version is made, when other versions are out."""
        self.release(*out)
        self.commit(version, **files)
        self.succeeds("release.py", "tag")
        self.succeeds("release.py", "draft")
        made = self.state["releases"][-1]
        self.assertEqual((made["tag_name"], made["draft"]), (f"v{version}", True))
        return made["options"]

    def test_only_the_list_of_pull_requests(self):
        self.assertEqual(self.draft("0.2.0", "0.1.0-rc.1", "0.1.0"), [
            "--draft", "--verify-tag", "--title", "0.2.0", "--generate-notes", "--notes-start-tag", "v0.1.0"])

    def test_an_introduction(self):
        options = self.draft("0.2.0", **{"docs/releases/0.2.0.md": "New.\n", "docs/releases/0.1.0.md": "Old.\n"})
        self.assertEqual(options[-2:], ["--notes-file", "docs/releases/0.2.0.md"])

    def test_a_pre_release(self):
        options = self.draft("0.2.0-rc.2", "0.1.0", "0.2.0-rc.1")
        self.assertIn("--prerelease", options)
        self.assertEqual(options[-2:], ["--notes-start-tag", "v0.1.0"])

    def test_the_first_release(self):
        self.assertNotIn("--notes-start-tag", self.draft("0.1.0", "0.1.0-rc.1"))

    def test_the_list_begins_after_the_release_below(self):
        self.assertEqual(self.draft("0.10.0", "0.9.0", "0.2.0", "0.11.0")[-1], "v0.9.0")

    def test_a_draft_that_was_never_published_does_not_count(self):
        self.release("0.2.0", draft=True)
        self.assertEqual(self.draft("0.2.1", "0.1.0")[-1], "v0.1.0")

    def test_repeating_it_keeps_the_draft(self):
        self.draft("0.2.0")
        self.succeeds("release.py", "draft")
        self.assertEqual(self.state["changes"], ["POST git/refs", "release create v0.2.0"])

    def test_without_a_tag(self):
        self.commit("0.2.0")
        self.refuses("tag v0.2.0 doesn't exist", "release.py", "draft")
        self.assertEqual(self.state["releases"], [])

    def test_a_version_that_is_out(self):
        self.commit("0.2.0")
        self.release("0.2.0")
        self.refused("0.2.0 is released already", "draft")


class Published(Release):
    """Spec, section 9.2: which tags of the image move, and which release GitHub calls the latest."""

    def moved(self, version, *others, drafts=()):
        self.commit(version)
        self.release(version, *others)
        self.release(*drafts, draft=True)
        found = self.outputs("published", f"v{version}")
        self.assertEqual(found["version"], version)
        self.succeeds("release.py", "latest")
        return found["image-tags"], self.state["latest"]

    def test_the_first_release(self):
        self.assertEqual(self.moved("0.1.0"), ("0.1 latest", "v0.1.0"))

    def test_a_pre_release_moves_nothing(self):
        self.assertEqual(self.moved("0.2.0-rc.1", "0.1.0"), ("", "v0.1.0"))

    def test_only_pre_releases(self):
        self.assertEqual(self.moved("0.1.0-rc.1"), ("", None))

    def test_after_its_pre_releases(self):
        self.assertEqual(self.moved("0.1.0", "0.1.0-rc.2", "0.1.0-rc.1"), ("0.1 latest", "v0.1.0"))

    def test_a_pre_release_of_a_higher_version_does_not_count(self):
        self.assertEqual(self.moved("0.1.1", "0.2.0-rc.1", "0.1.0"), ("0.1 latest", "v0.1.1"))

    def test_an_older_line(self):
        self.assertEqual(self.moved("0.1.1", "0.2.0", "0.1.0"), ("0.1", "v0.2.0"))

    def test_a_draft_that_is_published_late(self):
        self.assertEqual(self.moved("0.1.1", "0.1.2", "0.1.0"), ("", "v0.1.2"))

    def test_versions_are_compared_as_numbers(self):
        self.assertEqual(self.moved("0.10.0", "0.9.0", "0.2.0"), ("0.10 latest", "v0.10.0"))
        self.assertEqual(self.moved("0.10.10", "0.10.9"), ("0.10 latest", "v0.10.10"))

    def test_drafts_and_other_tags_do_not_count(self):
        self.change(releases=[
            {"tag_name": tag, "draft": False, "prerelease": False} for tag in ("nightly", "9.0.0", "vv9.0.0")])
        self.assertEqual(self.moved("0.1.0", drafts=["0.1.1", "0.2.0"]), ("0.1 latest", "v0.1.0"))

    def test_a_release_that_a_person_marked_as_a_pre_release(self):
        self.release("0.1.0")
        self.commit("0.2.0")
        self.release("0.2.0", prerelease=True)
        self.refused("0.2.0 is a full release by its number, but GitHub has it as a pre-release", "published", "v0.2.0")
        self.succeeds("release.py", "latest")
        self.assertEqual(self.state["latest"], "v0.1.0")
        # Corrected, and the job repeated.
        self.state["releases"][-1]["prerelease"] = False
        self.assertEqual(self.outputs("published", "v0.2.0")["image-tags"], "0.2 latest")
        self.succeeds("release.py", "latest")
        self.assertEqual(self.state["latest"], "v0.2.0")

    def test_a_pre_release_that_a_person_marked_as_a_release(self):
        self.commit("0.2.0-rc.1")
        self.release("0.2.0-rc.1", prerelease=False)
        self.refused("0.2.0-rc.1 is a pre-release by its number, but GitHub has it as a full release",
                     "published", "v0.2.0-rc.1")

    def test_another_release_that_is_marked_as_a_pre_release_does_not_count(self):
        self.release("0.2.0", prerelease=True)
        self.assertEqual(self.moved("0.1.1", "0.1.0"), ("0.1 latest", "v0.1.1"))

    def test_refused(self):
        self.commit("0.1.0")
        self.release("0.1.0", draft=True)
        self.refused("0.1.0 is not published", "published", "v0.1.0")
        self.refused("the tag says 0.2.0, but package.blood says 0.1.0", "published", "v0.2.0")
        for tag in ("0.1.0", "vv0.1.0", "v0.1", "nightly", "v0.1.0\n"):
            with self.subTest(tag=tag):
                self.refused("is neither like v1.2.3 nor like v1.2.3-rc.1", "published", tag)


class Usage(Release):
    def test_wrong_arguments(self):
        for arguments in ((), ("merged",), ("tag", "v0.1.0"), ("v0.1.0",)):
            with self.subTest(arguments=arguments):
                self.assertEqual(self.run_script("release.py", *arguments).returncode, 2)


if __name__ == "__main__":
    unittest.main()
