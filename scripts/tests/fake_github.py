"""Plays GitHub for the tests of the release: it answers what the scripts ask `gh` for, from a dictionary.

It knows only what they ask for. Anything else is an error, so a test cannot pass by accident.
"""

import json
import re

ROBOT = "github-actions[bot]"


class Failure(Exception):
    pass


def found(rows, wanted):
    row = next((row for row in rows if wanted(row)), None)
    if row is None:
        raise Failure("gh: Not Found (HTTP 404)")
    return row


def api(state, method, path, options, body):
    def is_path(pattern):
        return re.fullmatch(pattern, path)

    refs = state["refs"]
    if method == "GET":
        if path == "releases?per_page=100" and options == ["--paginate", "--slurp"]:
            return [state["releases"][:2], state["releases"][2:]]
        if match := is_path("git/matching-refs/(.*)"):
            return [{"ref": ref, "object": {"type": "tag" if sha in state["tags"] else "commit", "sha": sha}}
                    for ref, sha in refs.items() if ref.startswith(f"refs/{match[1]}")]
        if match := is_path("git/tags/(.*)"):
            return {"object": {"type": "commit", "sha": state["tags"][match[1]]}}
        if match := is_path(r"contents/package\.blood\?ref=(.*)"):
            if options != ["--header", "Accept: application/vnd.github.raw"]:
                raise Failure("the answer would not be the file itself")
            return found(state["packages"].items(), lambda one: one[0] == match[1])[1]
        if match := is_path(r"compare/main\.\.\.(.*)"):
            return {"commits": state["commits"][match[1]]}
        if match := is_path(r"pulls\?state=open&base=main&head=\{owner\}:(.*)"):
            return [pull for pull in state["pulls"] if pull["head"] == match[1]]
        if match := is_path("actions/runs.event=pull_request&head_sha=(.*)&per_page=100"):
            head = {refs.get(f"refs/heads/{pull['head']}") for pull in state["pulls"]}
            # `earlier` has what the first questions get, one list for each.
            runs = state["earlier"].pop(0) if state["earlier"] else state["runs"]
            return {"workflow_runs": runs if match[1] in head else []}
    else:
        state["changes"].append(f"{method} {path}")
        if method == "POST" and path == "git/refs":
            if body["ref"] in refs:
                raise Failure("gh: Reference already exists (HTTP 422)")
            refs[body["ref"]] = body["sha"]
            return {}
        if method == "PATCH" and is_path("git/refs/heads/.*") and body["force"]:
            refs[found(refs, lambda ref: ref == f"refs/{path.removeprefix('git/refs/')}")] = body["sha"]
            return {}
        if method == "POST" and path == "git/trees":
            state["trees"].append(body)
            return {"sha": f"tree-{len(state['trees'])}"}
        if method == "POST" and path == "git/commits":
            sha = f"made-{len(state['commits'])}"
            state["commits"][sha] = [
                {"sha": sha, "author": {"login": ROBOT}, "committer": {"login": "web-flow"}, **body}]
            return {"sha": sha}
        if method == "POST" and path == "pulls":
            state["pulls"].append({**body, "html_url": f"https://github.example/pull/{len(state['pulls']) + 1}"})
            return state["pulls"][-1]
        if match := is_path("actions/runs/(.*)/approve"):
            run = found(state["runs"], lambda run: str(run["id"]) == match[1])
            run.update(status="queued", conclusion=None)
            return {}
    raise Failure(f"the test does not know {method} {path} {options}")


def release(state, command, tag, options):
    state["changes"].append(f"release {command} {tag}")
    if command == "create":
        if "--verify-tag" in options and f"refs/tags/{tag}" not in state["refs"]:
            raise Failure(f"tag {tag} doesn't exist in the repo")
        state["releases"].append({"tag_name": tag, "draft": "--draft" in options,
                                  "prerelease": "--prerelease" in options, "options": options,
                                  "html_url": f"https://github.example/releases/{tag}"})
        return state["releases"][-1]["html_url"]
    if command == "edit" and options == ["--latest"]:
        state["latest"] = found(state["releases"], lambda one: one["tag_name"] == tag)["tag_name"]
        return ""
    raise Failure(f"the test does not know release {command}")


def answer(state, arguments, given):
    """What `gh` prints for these arguments and this input."""
    if arguments[0] == "release":
        named = f"release {arguments[1]}"
        result = lambda: release(state, *arguments[1:3], arguments[3:])
    else:
        method, rest, body = "GET", arguments[1:], None
        if rest[0] == "--method":
            method, rest = rest[1], rest[2:]
        if rest[-2:] == ["--input", "-"]:
            rest, body = rest[:-2], json.loads(given)
        path = rest[0].removeprefix("repos/{owner}/{repo}/")
        named = f"{method} {path}"
        result = lambda: api(state, method, path, rest[1:], body)
    # `fails` has the beginning of a request, what GitHub says to it, and how often.
    for failure in state["fails"]:
        if named.startswith(failure[0]) and failure[2] > 0:
            failure[2] -= 1
            raise Failure(failure[1])
    value = result()
    return value if isinstance(value, str) else json.dumps(value)
