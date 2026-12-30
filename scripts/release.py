#!/usr/bin/env python3
"""Decides whether a tag may be released, and under which names (PLAN §5.5).

usage: scripts/release.py TAG

It runs in a checkout of the tagged commit and asks GitHub through `gh`. It changes nothing. It prints
lines of the form `name=value`, for the outputs of a step in GitHub Actions, or says why the tag is
refused and exits with 1:

  version     the version, which is the tag without its `v`
  image-tags  the tags of the image, separated by spaces, the version first
  prerelease  `true` or `false`
  latest      `true` when this is a full release and no full release is higher
  since       the tag of the highest full release below this one, or nothing
"""

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple, Optional

NUMBER = r"(0|[1-9][0-9]*)"
TAG = re.compile(rf"v{NUMBER}\.{NUMBER}\.{NUMBER}(?:-rc\.{NUMBER})?")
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

    def __str__(self):
        text = ".".join(map(str, self.full))
        return text if self.candidate is None else f"{text}-rc.{self.candidate}"


def parse(tag):
    """The version of a tag, or None when the tag has another form."""
    match = TAG.fullmatch(tag)
    return match and Version(*(None if part is None else int(part) for part in match.groups()))


def output_of(*command):
    ran = subprocess.run(command, capture_output=True, text=True)
    if ran.returncode != 0:
        raise Refused(f"`{' '.join(command)}` failed: {ran.stderr.strip() or ran.stdout.strip()}")
    return ran.stdout.strip()


def ask(path, *options):
    return json.loads(output_of("gh", "api", f"{REPOSITORY}/{path}", *options))


def check_files(version):
    found = PACKAGE_VERSION.search(Path("package.blood").read_text(encoding="utf-8"))
    if not found or found[1] != str(version):
        raise Refused(f"the tag says {version}, but package.blood says {found[1] if found else 'nothing'}")
    introduction = Path(f"docs/releases/{version}.md")
    if not introduction.is_file() or not introduction.read_text(encoding="utf-8").strip():
        raise Refused(f"there is no introduction in {introduction}")


def check_tag(tag):
    """A tag with a signature that GitHub verified, on a commit of `main`, which is the one checked out."""
    target = ask(f"git/ref/tags/{tag}")["object"]
    if target["type"] != "tag":
        raise Refused(f"{tag} is not a signed tag: make it with `git tag -s`")
    found = ask(f"git/tags/{target['sha']}")
    if not found["verification"]["verified"]:
        raise Refused(f"GitHub does not verify the signature of {tag}: {found['verification']['reason']}")
    commit, here = found["object"]["sha"], output_of("git", "rev-parse", "HEAD")
    if commit != here:
        raise Refused(f"{tag} is on {commit}, but {here} is checked out")
    # How the commit stands to `main`.
    if ask(f"compare/main...{commit}")["status"] not in ("identical", "behind"):
        raise Refused(f"{tag} is on {commit}, which is not on main")


def released_versions():
    pages = ask("releases?per_page=100", "--paginate", "--slurp")
    tags = [release["tag_name"] for page in pages for release in page if not release["draft"]]
    return [version for version in map(parse, tags) if version]


def names(version, released):
    """What the release is called, when `released` are the versions that are out already."""
    if version in released:
        raise Refused(f"{version} is released already; a correction needs a new version")
    full = [other.full for other in released if other.candidate is None]
    is_full = version.candidate is None
    latest = is_full and all(other < version.full for other in full)
    tags = [str(version)]
    # An older line can get a correction later. Then the tags of the newer one stay where they are.
    if is_full and all(other < version.full for other in full if other[:2] == version[:2]):
        tags.append(f"{version.major}.{version.minor}")
    if latest:
        tags.append("latest")
    below = max((other for other in full if other < version.full), default=None)
    return {
        "version": str(version),
        "image-tags": " ".join(tags),
        "prerelease": str(not is_full).lower(),
        "latest": str(latest).lower(),
        "since": "v" + ".".join(map(str, below)) if below else "",
    }


def main(arguments):
    if len(arguments) != 1:
        print("usage: scripts/release.py TAG", file=sys.stderr)
        return 2
    tag = arguments[0]
    try:
        version = parse(tag)
        if not version:
            raise Refused(f"{tag} is neither like v1.2.3 nor like v1.2.3-rc.1")
        check_files(version)
        check_tag(tag)
        found = names(version, released_versions())
    except Refused as refused:
        print(f"release: {refused}", file=sys.stderr)
        return 1
    for name, value in found.items():
        print(f"{name}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
