#!/usr/bin/env python3
"""Decides what is released and under which names, and makes the tag and the draft (PLAN §5.5).

usage: scripts/release.py merged COMMIT    after a push to `main`, with the commit that was there before
       scripts/release.py rehearsal        for a run that publishes nothing
       scripts/release.py tag              tags the commit that is checked out
       scripts/release.py draft            makes the draft of the release
       scripts/release.py published TAG    after a draft was published
       scripts/release.py latest           marks the highest release as the latest one on GitHub

It runs in a checkout of the commit that is released, takes the version from `package.blood`, and talks to
GitHub through `gh`. When something may not be done it says why and exits with 1.

Three of them print lines of the form `name=value`, for the outputs of a step in GitHub Actions:

  version      the version. `merged` leaves it empty when there is nothing to release
  publish      `true` when the version is to be published. From `merged` and `rehearsal`
  image-tags   the other tags of the image that now lead to this version, separated by spaces, or nothing.
               From `published`
"""

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple, Optional

NUMBER = r"(0|[1-9][0-9]*)"
VERSION = re.compile(rf"{NUMBER}\.{NUMBER}\.{NUMBER}(?:-rc\.{NUMBER})?")
PACKAGE = "package.blood"
PACKAGE_VERSION = re.compile(r'^    version: "([^"]*)"$', re.MULTILINE)
# `gh` replaces the braces with the repository of the checkout.
REPOSITORY = "repos/{owner}/{repo}"


class Refused(Exception):
    pass


class Version(NamedTuple):
    major: int
    minor: int
    patch: int
    candidate: Optional[int]  # None for a full release

    @property
    def full(self):
        return self[:3]

    @property
    def rank(self):
        """Compares as versions do: a full release is higher than its candidates."""
        return (*self.full, self.candidate is None, self.candidate or 0)

    @property
    def tag(self):
        return f"v{self}"

    def __str__(self):
        text = ".".join(map(str, self.full))
        return text if self.candidate is None else f"{text}-rc.{self.candidate}"


def parse(text):
    """The version, or None when the text has another form."""
    match = VERSION.fullmatch(text)
    return match and Version(*(None if part is None else int(part) for part in match.groups()))


def say(text):
    print(f"release: {text}", file=sys.stderr)


def output_of(*command, given=None):
    ran = subprocess.run(command, input=given, capture_output=True, text=True)
    if ran.returncode != 0:
        # `gh api` prints the answer of GitHub, which often says more than its own message.
        said = " ".join(filter(None, (ran.stderr.strip(), ran.stdout.strip())))
        raise Refused(f"`{' '.join(command)}` failed: {said}")
    return ran.stdout.strip()


def ask(path, *options):
    return json.loads(output_of("gh", "api", f"{REPOSITORY}/{path}", *options))


def tell(method, path, **values):
    """Changes something on GitHub, and returns the answer, if there is one."""
    command = ("gh", "api", "--method", method, f"{REPOSITORY}/{path}", "--input", "-")
    answer = output_of(*command, given=json.dumps(values))
    return json.loads(answer) if answer else None


def version_in(text):
    found = PACKAGE_VERSION.search(text)
    version = found and parse(found[1])
    if not version:
        raise Refused(f"the version in {PACKAGE}, {found[1] if found else 'which is missing'}, "
                      "is neither like 1.2.3 nor like 1.2.3-rc.1")
    return version


def current_version():
    return version_in(Path(PACKAGE).read_text(encoding="utf-8"))


def checked_out():
    return output_of("git", "rev-parse", "HEAD")


def sha_of(ref):
    """What a tag or branch, such as `tags/v1.2.3`, points at, with its type, or None when it does not exist."""
    # This path answers with all that begin like this one, and not with an error when there is none.
    found = [one["object"] for one in ask(f"git/matching-refs/{ref}") if one["ref"] == f"refs/{ref}"]
    return found[0] if found else None


def commit_of(tag):
    target = sha_of(f"tags/{tag}")
    # The tags of 0.1.0 and before were signed by hand, and are objects of their own.
    while target and target["type"] == "tag":
        target = ask(f"git/tags/{target['sha']}")["object"]
    return target and target["sha"]


def releases():
    """All releases. A token that may only read does not see drafts."""
    return [release for page in ask("releases?per_page=100", "--paginate", "--slurp") for release in page]


def version_of(tag):
    return parse(tag.removeprefix("v")) if tag.startswith("v") else None


def published_versions():
    """Every version that is out, and whether GitHub calls it a pre-release. That is a box on the page of a draft."""
    found = {version_of(release["tag_name"]): release["prerelease"] for release in releases() if not release["draft"]}
    found.pop(None, None)
    return found


def full_releases():
    """The versions that are out and are no pre-releases, neither by their form nor on GitHub."""
    return [version for version, prerelease in published_versions().items()
            if version.candidate is None and not prerelease]


def check_not_released(version):
    if version in published_versions():
        raise Refused(f"{version} is released already; a correction needs a new version")


def tagged_here(version):
    """Whether this commit has the tag of the version already. On another commit it means that the version is taken."""
    check_not_released(version)
    commit, here = commit_of(version.tag), checked_out()
    if commit and commit != here:
        raise Refused(f"{version.tag} is on {commit} already, not on {here}; release the next version")
    return bool(commit)


def moved_tags(version, full):
    """The tags besides the full version that lead to this version, when `full` are the full releases that are out."""
    if version not in full:
        return []
    line = f"{version.major}.{version.minor}"
    tags = [line] if version == max(one for one in full if one[:2] == version[:2]) else []
    # An older version can be published later. Then the tags of the newer one stay where they are.
    return tags + ["latest"] if version == max(full) else tags


def merged(before):
    version = current_version()
    old = version_in(output_of(
        "gh", "api", f"{REPOSITORY}/contents/{PACKAGE}?ref={before}", "--header", "Accept: application/vnd.github.raw"))
    if version.rank <= old.rank:
        say(f"nothing to release: the version was {old} and is {version}")
        return {"version": "", "publish": "false"}
    tagged_here(version)
    say(f"the version was {old} and is {version}, so {version} is released when the checks have passed")
    return {"version": version, "publish": "true"}


def rehearsal():
    version = current_version()
    say(f"a rehearsal with {version}, which publishes nothing")
    return {"version": version, "publish": "false"}


def tag():
    version = current_version()
    if tagged_here(version):
        say(f"{version.tag} is on this commit already")
    else:
        tell("POST", "git/refs", ref=f"refs/tags/{version.tag}", sha=checked_out())
        say(f"{version.tag} is on this commit now")


def draft():
    version = current_version()
    tagged_here(version)
    for release in releases():
        if release["tag_name"] == version.tag:
            # Its text may have been edited since.
            say(f"the draft is there already and stays as it is: {release['html_url']}")
            return
    options = ["--draft", "--verify-tag", "--title", str(version), "--generate-notes"]
    if version.candidate is not None:
        options.append("--prerelease")
    introduction = Path(f"docs/releases/{version}.md")
    if introduction.is_file():
        options += ["--notes-file", str(introduction)]
    since = max((one for one in full_releases() if one.rank < version.rank), default=None)
    if since:
        options += ["--notes-start-tag", since.tag]
    say(f"the draft is {output_of('gh', 'release', 'create', version.tag, *options)}")


def published(tag):
    version = version_of(tag)
    if not version:
        raise Refused(f"{tag} is neither like v1.2.3 nor like v1.2.3-rc.1")
    if version != current_version():
        raise Refused(f"the tag says {version}, but {PACKAGE} says {current_version()}")
    versions = published_versions()
    if version not in versions:
        raise Refused(f"{version} is not published")
    if versions[version] != (version.candidate is not None):
        wrong, right = ("pre-release", "full release") if versions[version] else ("full release", "pre-release")
        raise Refused(f"{version} is a {right} by its number, but GitHub has it as a {wrong}. Edit the release, "
                      'correct "Set as a pre-release", and run the failed job again')
    return {"version": version, "image-tags": " ".join(moved_tags(version, full_releases()))}


def latest():
    version = max(full_releases(), default=None)
    if version:
        output_of("gh", "release", "edit", version.tag, "--latest")
        say(f"{version} is the latest release")
    else:
        say("there are only pre-releases, so none is the latest release")


COMMANDS = {"merged": (merged, 1), "rehearsal": (rehearsal, 0), "tag": (tag, 0), "draft": (draft, 0),
            "published": (published, 1), "latest": (latest, 0)}


def run(commands, arguments, usage):
    """Runs one of the commands and prints what it returns. Gives the exit code."""
    command, count = commands.get(arguments[0], (None, 0)) if arguments else (None, 0)
    if not command or len(arguments) != count + 1:
        print(usage, file=sys.stderr)
        return 2
    try:
        found = command(*arguments[1:])
    except Refused as refused:
        say(refused)
        return 1
    for name, value in (found or {}).items():
        print(f"{name}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(run(COMMANDS, sys.argv[1:], __doc__))
