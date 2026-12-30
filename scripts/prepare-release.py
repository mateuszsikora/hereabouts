#!/usr/bin/env python3
"""The first step of a release: the pull request that sets the version (PLAN §5.5).

usage: scripts/prepare-release.py check VERSION        may this version be the next one? Changes nothing
       scripts/prepare-release.py open VERSION TREE    the same, then makes the pull request and starts its checks

It is for the workflow "Prepare release", in a checkout of `main`, and talks to GitHub through `gh`. When
something may not be done it says why and exits with 1.

Between the two, another job records the answers of Docker. `check` prints `testdata=TREE`, for the outputs of a
step: what `docker/testdata/` was before. `open` finds the new answers in the checkout, and refuses them when
that directory has changed on `main` since, or when anything else is different.

`open` sets the version in the files that have one, and commits that together with the answers. GitHub makes the
commit, not Git, because GitHub signs what it makes for the account of the workflow. Everything can be repeated:
the branch belongs to the workflow, so the new commit replaces the one of an earlier run, and an open pull
request is used again.
"""

import os
import re
import sys
import time
from pathlib import Path

from release import (PACKAGE, PACKAGE_VERSION, Refused, ask, check_not_released, commit_of, current_version, output_of,
                     parse, run, say, sha_of, tell)

# Where the version is. `blood test` compares the three.
VERSIONS = {
    PACKAGE: PACKAGE_VERSION,
    "main.blood": re.compile(r'^const VERSION: str = "([^"]*)"$', re.MULTILINE),
    "image/Dockerfile": re.compile(r'org\.opencontainers\.image\.version="([^"]*)"'),
}
TESTDATA = "docker/testdata"
# What `record.sh` writes. It runs the newest engine, whatever that is, so nothing else is taken over.
ANSWER = re.compile(rf"{TESTDATA}/(README\.md|[^/]+\.json)")
ROBOT = "github-actions[bot]"
# A commit that GitHub makes and signs has this account as its committer.
GITHUB = "web-flow"
# The name of the workflow that a pull request waits for, in `.github/workflows/ci.yml`.
CHECKS = "CI"
# GitHub starts the runs some seconds after the pull request. This is two minutes.
PAUSE, ATTEMPTS = 5, 24

MESSAGE = """\
build(image): release version {version}

Merging this releases it: the workflow "Release" then runs all checks,
tags the commit, publishes the tested images and drafts the release.

The answers of Docker are recorded again, so that the tests read what
the newest engine says.
"""

DESCRIPTION = """\
Sets the version {version}. **Merging this releases it**: "Release" runs all checks, makes the tag `v{version}`, \
publishes the image as `{version}` only, and makes a draft of the release. Publishing that draft is the last step \
([CONTRIBUTING.md](https://github.com/{repository}/blob/main/CONTRIBUTING.md#releases)).

## Before merging

- Look at the changes in `docker/testdata/`. IDs, times and generated names always change. A field that is new, gone \
or of another type is what the recording is for, and the checks show whether the program can read it.
- Optional: an introduction in `docs/releases/{version}.md`, added to this branch. Without it the draft has only the \
list of pull requests, and you can write there before publishing.

## Verification

The workflow "Prepare release" has set the version and recorded the answers of Docker, and ran no checks itself. \
Those of this pull request are below.
"""


def branch_of(version):
    return f"build/release-{version}"


def next_version(text):
    """The version, when it may be the next one."""
    ref = os.environ.get("GITHUB_REF")
    if ref != "refs/heads/main":
        raise Refused(f"start this on main, not on {ref}")
    version = parse(text)
    if not version:
        raise Refused(f"{text} is neither like 1.2.3 nor like 1.2.3-rc.1")
    current = current_version()
    if version.rank <= current.rank:
        raise Refused(f"{version} is not higher than {current}, which main has")
    check_not_released(version)
    if commit_of(version.tag):
        raise Refused(f"there is a tag {version.tag} already; take the next version")
    # What a person added, such as the introduction, must not get lost when the branch is replaced.
    branch = branch_of(version)
    head = sha_of(f"heads/{branch}")
    if head:
        for commit in ask(f"compare/main...{head['sha']}")["commits"]:
            # There is no account when GitHub does not know the address. A commit that a person has amended keeps its
            # author, but not its committer.
            author, committer = ((commit[role] or {}).get("login") for role in ("author", "committer"))
            if author != ROBOT or committer not in (ROBOT, GITHUB):
                raise Refused(f"{branch} has the commit {commit['sha']}, which this workflow did not make. Merge its "
                              "pull request, or delete the branch and start again")
    return version


def set_version(version):
    old, texts = current_version(), {}
    for path, pattern in VERSIONS.items():
        text = Path(path).read_text(encoding="utf-8")
        found = list(pattern.finditer(text))
        if [match[1] for match in found] != [str(old)]:
            raise Refused(f"{path} should have the version {old} once, but has {[match[1] for match in found]}")
        texts[path] = text[:found[0].start(1)] + str(version) + text[found[0].end(1):]
    for path, text in texts.items():
        Path(path).write_text(text, encoding="utf-8")


def testdata():
    """What `main` has in the directory of the answers, as one ID."""
    return output_of("git", "rev-parse", f"HEAD:{TESTDATA}")


def answers(before):
    """The files with new answers, when nothing but answers is new."""
    if testdata() != before:
        raise Refused(f"{TESTDATA} has changed on main since the answers were recorded, and they would undo that. "
                      'Start "Prepare release" again, instead of repeating this run')
    changes = [line.split("\t", 1) for line in output_of("git", "diff", "--name-status", "HEAD").splitlines()]
    for kind, path in changes:
        if kind != "M" or not ANSWER.fullmatch(path):
            raise Refused(f"the recording may change only answers of Docker, but {path} is different too ({kind})")
    return [path for _, path in changes]


def commit(version, paths):
    """Commits these files on top of the commit that is checked out, and returns the new one."""
    tree = tell("POST", "git/trees", base_tree=output_of("git", "rev-parse", "HEAD^{tree}"), tree=[
        {"path": path, "mode": "100644", "type": "blob", "content": Path(path).read_text(encoding="utf-8")}
        for path in paths])
    # Without an author, because GitHub signs only when none is given.
    made = tell("POST", "git/commits", message=MESSAGE.format(version=version), tree=tree["sha"],
                parents=[output_of("git", "rev-parse", "HEAD")])
    return made["sha"]


def push(branch, sha):
    if sha_of(f"heads/{branch}"):
        tell("PATCH", f"git/refs/heads/{branch}", sha=sha, force=True)
    else:
        tell("POST", "git/refs", ref=f"refs/heads/{branch}", sha=sha)


def pull_request(version, branch):
    """The address of the open pull request, which is a new one unless an earlier run made it."""
    found = ask(f"pulls?state=open&base=main&head={{owner}}:{branch}")
    if found:
        return found[0]["html_url"]
    text = DESCRIPTION.format(version=version, repository=os.environ["GITHUB_REPOSITORY"])
    try:
        return tell("POST", "pulls", title=MESSAGE.format(version=version).splitlines()[0], head=branch, base="main",
                    body=text)["html_url"]
    except Refused as refused:
        if "not permitted to create" in str(refused):
            raise Refused("GitHub Actions may not open pull requests here. Allow it in the settings of the repository, "
                          'Actions, General, "Allow GitHub Actions to create and approve pull requests", and run the '
                          "failed job again")
        raise


def start_checks(sha):
    """GitHub holds the runs of a pull request that a workflow opened until somebody approves them."""
    problem = f"no run of {CHECKS} appeared"
    for _ in range(ATTEMPTS):
        try:
            runs = ask(f"actions/runs?event=pull_request&head_sha={sha}&per_page=100")["workflow_runs"]
            for one in runs:
                if one["conclusion"] == "action_required":
                    tell("POST", f"actions/runs/{one['id']}/approve")
                    say(f"approved the run of {one['name']}")
            # A run that only waits in the queue may still be held back.
            if any(one["name"] == CHECKS and one["status"] in ("in_progress", "completed") for one in runs):
                return
            if any(one["name"] == CHECKS for one in runs):
                problem = None
        except Refused as refused:
            problem = str(refused)
        time.sleep(PAUSE)
    if problem:
        raise Refused(f"the checks of the pull request did not start: {problem}. On its page, use \"Approve workflows "
                      'to run", or close and reopen the pull request when there is no such button')


def check(text):
    say(f"{next_version(text)} can be the next version")
    return {"testdata": testdata()}


def open_pull_request(text, before):
    version = next_version(text)
    branch = branch_of(version)
    paths = answers(before)
    set_version(version)
    sha = commit(version, [*VERSIONS, *paths])
    push(branch, sha)
    say(f"the pull request is {pull_request(version, branch)}")
    start_checks(sha)


if __name__ == "__main__":
    sys.exit(run({"check": (check, 1), "open": (open_pull_request, 2)}, sys.argv[1:], __doc__))
