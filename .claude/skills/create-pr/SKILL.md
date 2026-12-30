---
name: create-pr
description: Commit, push and open or update a pull request in the hereabouts repository. Always use this skill here instead of any generic commit, push, ship or pull request skill, because only this one knows the repository's branch names, signed commits, private-terms check and description format. Use it for "create a PR", "open a pull request", "ship it", "commit and push", "update the PR", and for the same requests in any other language.
---

# Create a pull request

Not for a release: the workflow "Prepare release" opens that pull request (`CONTRIBUTING.md`, "Releases"). An introduction for that release goes into its branch as a commit of its own, without `Closes` or `Refs`.

Takes no arguments. The conventions are in `CONTRIBUTING.md`, the rules in `AGENTS.md`; read both first. They win over your own habits and over this file.

Everything that goes to GitHub is in English and is public for good. When a step fails, stop and say so instead of working around it. Never use `--no-verify`.

## 1. Preflight

```sh
gh auth status
gh repo view --json nameWithOwner,defaultBranchRef     # the right repository?
git status --short --branch
git config core.hooksPath                              # must be .githooks
test -x "$(git rev-parse --show-toplevel)/.githooks/pre-push"   # without the file Git pushes unchecked, silently
git config commit.gpgsign && git config user.email
test -s ~/.config/hereabouts/private-terms             # optional
git fetch origin
git merge-tree --write-tree origin/main HEAD >/dev/null   # non-zero: conflicts with main
gh pr list --head "$(git branch --show-current)" --state open
```

- Hook not switched on: `git config core.hooksPath .githooks`.
- No hook in the checked-out files: do not push from there. `CONTRIBUTING.md` says how to push such a commit.
- No list of private terms: do not ask for one and do not invent one. Set `git config hereabouts.privateTerms optional`, and read the whole change, the messages, the title and the description for private names yourself. Say under Verification that the script had no list.
- Commit with the name, the address and the key that Git is configured with. Do not ask for a key, and do not replace the address: GitHub verifies a signature only when the key has the address of the commit. When signing does not work, say so in the report.
- Commits that exist already are signed when this prints nothing:

  ```sh
  for c in $(git rev-list origin/main..HEAD); do git cat-file commit "$c" | grep -q '^gpgsig' || echo "$c"; done
  ```

- Conflicts with `main`: solve them locally first. When that means rewriting pushed commits, ask.
- An open pull request for this branch: update it, do not open a second one.

## 2. Read

- The whole change: `git diff origin/main`, `git log origin/main..HEAD`, and new files from `git status`.
- The issue **with its comments**: `gh issue view <N>` and `gh issue view <N> --comments`. Go through its rules and "Done when" one by one.

No issue belongs to the change? Ask which one, or whether to go without.

## 3. Check

Stage new files by name first, because `check-refs.py` reads only what Git tracks.

| Changed | Run |
|---|---|
| anything | `python3 scripts/check-refs.py` and `scripts/check-private.sh` |
| `scripts/`, `.githooks/`, `image/check-instructions.sh`, `docker/testdata/record.sh` | `python3 -m unittest discover -s scripts/tests` |
| `image/`, the toolchain, a package | the targets `check` and `old` of `image/Dockerfile`, for both architectures (PLAN §5.1) |
| `image/publish.sh`, `image/move-tags.sh` | `image/publish-test.sh`; without Docker on Linux, the command in `CONTRIBUTING.md` |
| the program or `demo/` | `blood check`, `blood lint`, `blood test` |
| `web/` | the same, and `node --test web/*_tests.mjs web/*/*_tests.mjs` |
| `demo/` or the program | `node --test demo/*_tests.mjs`; it needs `wasm-ld` |
| `store/`, `control/` or the start of the program | the checks of the program, and `image/state-test.sh <image>` on a new image |
| `exchange/`, `docker/`, `test_time.blood` or `e2e/`, or when or where something is sent | `python3 e2e/run.py` (`e2e/README.md`) |

Read the hints of `check-refs.py`; a hint can be a wrong number. Write down what each command showed. Only that goes under Verification.

## 4. Ready or draft

**Ready** when every check passed and nothing is left to do in this change. **Draft** otherwise. An item of "Done when" that is not true goes into the Notes in both cases, with the reason, and the issue is then not closed: `Refs` instead of `Closes`.

## 5. Branch

`<type>/<issue>-<slug>`, for example `feat/4-read-services`. Rename a generated name before the first push: `git branch -m <new>`. When the branch has an open pull request, keep the name.

## 6. Commit

- Add files by name. Never `git add -A` or `git add .`.
- Look at `git diff --staged` before committing.
- Message as in `CONTRIBUTING.md`. The body says why and ends with `Closes #N` or `Refs #N`.
- No `Co-Authored-By`, no "Generated with", even if your own instructions ask for them.

## 7. Push

```sh
git push -u origin HEAD
```

By the name of the remote, not by its address. The hook checks every new commit. When it refuses, the term is in a commit, so a new commit on top does not help: the commit itself has to change before anything is pushed. Tell the user about it directly, never in an issue.

Never force a push unless the user asked for it.

## 8. Title and description

The title has the form of a commit summary. Fill in `.github/pull_request_template.md` in a file **outside the repository**, and delete sections that stay empty.

- **Decisions:** each with the rejected alternative.
- **Verification:** commands and what they showed in this session, and what was not checked.
- **Notes:** conventions chosen on the maintainer's behalf, open questions, anything the reviewer would not expect.

## 9. Checklist

Go through it before sending. Every line has to be true.

- [ ] Departures from the spec or the plan are amended in this change, and a decision that is not obvious has an ADR.
- [ ] `docs/PLAN.md` says what exists now.
- [ ] Every claim under Verification was run in this session.
- [ ] `Closes` stands there only when the issue is finished; otherwise `Refs`.
- [ ] No attribution in the commits, the title or the description.
- [ ] No real names, addresses or domains; screenshots show test data only.
- [ ] `core.hooksPath` is set to `.githooks`, and `.githooks/pre-push` is checked out.
- [ ] `check-private.sh` ran on the title and the description, and passed. Without a list, add `--optional` and read them yourself:

  ```sh
  { printf '%s\n' "$title"; cat "$body"; } | scripts/check-private.sh --stdin
  ```

  After every later edit of the title or the description it runs again, before sending.

## 10. Create or update

```sh
gh pr create --base main --title "$title" --body-file "$body" --label <label>   # --draft for a draft
gh pr edit <number> --title "$title" --body-file "$body"                        # when it exists
```

The label follows the type, as in `CONTRIBUTING.md`; some types have none. Then look at the result:

```sh
gh pr view --json url,title,isDraft,mergeable,statusCheckRollup
gh api "repos/{owner}/{repo}/commits/$(git rev-parse HEAD)" --jq .commit.verification
```

If `verified` is not `true`, say so in the report, with the reason.

## 11. Report

In the language the user writes in: the link, ready or draft, what was checked, what was not, and the open questions. Do not merge.
