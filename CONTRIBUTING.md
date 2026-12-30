# Contributing

This file is the source of truth for branches, commits, pull requests, labels, releases and setup. What the program does is in [docs/spec.md](docs/spec.md); rules for the content are in [AGENTS.md](AGENTS.md), and they hold for people too.

## From a fork

Without write access to this repository, you work in a copy of your own, a fork. Look for an issue first, or open one: the branch and the commits name its number. With the [GitHub CLI](https://cli.github.com/), this makes the fork and downloads it:

```sh
gh repo fork mateuszsikora/hereabouts --clone
cd hereabouts
```

Without it, use "Fork" on the page of the repository, and clone your fork. Then go through the [setup](#setup).

Begin every branch at the newest `main`. First bring your fork up to date, with "Sync fork" on its page or with the first of these commands, with your GitHub name in place of `someone`:

```sh
gh repo sync someone/hereabouts
git fetch origin
git switch --create fix/42-wrong-link origin/main
```

`git push -u origin HEAD` sends the branch to your fork. Then open the pull request on GitHub, against `main` of this repository.

- The checks run there. They may wait until the maintainer approves them. They get no secrets and cannot write anything.
- Leave Actions switched off in your fork, as GitHub makes it. The workflows that publish are made for this repository only.

## Setup

You need Git, Bash and Python 3, for the program Blood (step 4), and for the tests of the page's script and for the demo Node 20 or newer, without packages.

1. **Switch the hook on**, once per clone:

   ```sh
   git config core.hooksPath .githooks
   ```

   Before every push it runs `scripts/check-private.sh` on each commit that the target does not have yet.

   Git takes the hook from the files that are checked out. **On a commit without `.githooks/` there is no check, and Git does not say so.** To push such a commit, stay on a branch that has the hook and name the commit: `git push origin <sha>:refs/heads/<branch>`.

2. **Choose the address of your commits.** It becomes public with them and stays in the history. It has to be one of your GitHub account. If you do not want to show your own, take the `noreply` address that GitHub has for you. It is in the settings of your account, under Emails, and looks like this one:

   ```sh
   git config user.email 1+someone@users.noreply.github.com
   ```

   **Sign your commits**, with a GPG or SSH key that GitHub knows as yours. Any key that you use already is fine. A GPG key has to have the address of the commit too, otherwise GitHub shows the commit as "Unverified":

   ```sh
   git config commit.gpgsign true
   ```

   For an SSH key, Git also has to know which one. Add the same key on GitHub as a signing key, even if you log in with it already:

   ```sh
   git config gpg.format ssh
   git config user.signingkey ~/.ssh/id_ed25519.pub
   ```

3. **The list of private terms** is optional. Without one, say so once per clone, and the hook warns instead of refusing the push:

   ```sh
   git config hereabouts.privateTerms optional
   ```

   Then nothing looks for private names, so read the whole change yourself before every push.

   A list stays outside the repository and is never committed. It has one term per line: names of servers, domains, addresses, user names, e-mail addresses. The case of letters does not matter.

   A term is found inside other words too. A short name such as `pi` would refuse nearly every push, so write it in the longer forms in which it really appears: `pi.example.lan`, `someone@pi`.

   ```sh
   mkdir -p ~/.config/hereabouts
   "${EDITOR:-vi}" ~/.config/hereabouts/private-terms
   ```

   Where the list exists, the hook also refuses commits whose author or committer does not have a GitHub `noreply` address. Without a list it accepts every address.

   By hand, the script needs `--optional` when there is no list: `scripts/check-private.sh --optional`.

4. **Install Blood 0.0.25**, the version that `package.blood` pins. It needs one of these:

   - macOS 15 or newer on Apple Silicon, with the Xcode Command Line Tools;
   - Linux with glibc 2.27 or newer and Clang 16 or newer (`apt install clang` on Ubuntu 24.04), on an Intel Haswell, an AMD Zen, an AWS Graviton2, a Raspberry Pi 5 or a newer processor.

   A Raspberry Pi 4 is too old for the compiler. It can only run the finished program, built elsewhere for old processors (PLAN §2.2).

   ```sh
   curl -fsSL -o /tmp/install-blood.sh https://github.com/anomalyco/blood/raw/v0.0.25/tools/install/install.sh
   sh /tmp/install-blood.sh --version 0.0.25
   export PATH="$HOME/.blood/bin:$PATH"
   ```

   With another version of Blood installed, `blood toolchain install 0.0.25` is enough. Blood then switches to the pinned version by itself.

5. **Download the packages**, once per clone and after every change of `package.lock`:

   ```sh
   blood pkg fetch
   ```

## Running the program

```sh
VIRTUAL_HOST=dashboard.server-a.example.lan SERVER_NAME=server-a blood run
```

Without `VIRTUAL_HOST` or `SERVER_URL` it stops and says what to set (spec §8.1). Open <http://localhost:8080/>: the page shows the containers of the Docker on this machine that have a `VIRTUAL_HOST`. This makes one:

```sh
docker run --rm --detach --name example-gallery -e VIRTUAL_HOST=gallery.example.lan alpine sleep 3600
```

In a second terminal, this answers `200` with the body `ok`:

```sh
curl -i localhost:8080/healthz
```

Outside a container there is usually no `/data`, so the log and the page warn that `/data/state.json` cannot be written, and every start has a new ID. Nothing else depends on it. On macOS there is no `/run` either, so `forget` and `debug` do not work there.

Ctrl-C stops the program, and `docker stop example-gallery` the container.

## The demo

The demo is the dashboard with a simulated network, as a website without a server. Its backend is the code of the program, compiled to WebAssembly. Besides the setup above it needs `wasm-ld`: `brew install lld` on macOS, `apt install lld` on Ubuntu. One command builds it into `demo/site`, a directory for any static server:

```sh
node demo/build.mjs
python3 -m http.server --directory demo/site
```

Open <http://localhost:8000/>. This is also a way to work on a design without Docker: after a change in `web/`, build again and load the page again, with the cache switched off in the developer tools of the browser. Otherwise it can show the old files, even after Shift and reload.

## Branches

`<type>/<issue>-<slug>`, for example `feat/4-read-services`.

Names generated by a tool are changed before the first push. A branch with an open pull request keeps its name, because renaming closes the pull request.

"Prepare release" names its branch `build/release-<version>`, because a release has no issue. The branch belongs to the workflow, which may replace it.

## Commits

[Conventional Commits](https://www.conventionalcommits.org/): `<type>(<scope>): <summary>`.

- The summary is imperative, lowercase, without a full stop, 72 characters at most.
- The body says why, wrapped at 72, and ends with `Closes #N` or `Refs #N`.
- Commits are signed. They have no `Co-Authored-By` and no "Generated with".
- Scopes are `docker`, `exchange`, `web`, `store` and `image`. A change that fits none of them has no scope.

```
feat(docker): skip containers that disappear while reading

A container can be removed between the list and the inspect call. That
is normal during a deployment and must not empty the page.

Closes #4
```

The commits in the pull request of a release are the one exception: they have no `Closes` or `Refs`, because a release has no issue. The first one comes from "Prepare release", and GitHub makes and signs it for the account of the workflow.

## Checks

| Command | When |
|---|---|
| `blood check`, `blood lint`, `blood test` | after a change in the program or `demo/` |
| `node --test web/*_tests.mjs web/*/*_tests.mjs` | after a change in `web/` |
| `node --test demo/*_tests.mjs` | after a change in `demo/` or in the program; it needs `wasm-ld` |
| `python3 scripts/check-refs.py` | always; it reads files that Git tracks, so `git add` new ones first |
| `python3 -m unittest discover -s scripts/tests` | after a change in `scripts/`, `.githooks/`, `image/check-instructions.sh` or `docker/testdata/record.sh` |
| the targets `check` and `old` of `image/Dockerfile` (PLAN §5.1) | after a change in `image/`, or of the toolchain or a package |
| `image/state-test.sh <image>` | after a change in `store/`, `control/` or the start of the program; it needs Docker and a new image |
| `image/publish-test.sh` | after a change in `image/publish.sh` or `image/move-tags.sh`; it needs Docker on Linux (see below) |
| `python3 e2e/run.py` | after a change in `exchange/`, `docker/`, `test_time.blood` or `e2e/`, or in when or where something is sent; it needs Docker and some minutes |
| `scripts/check-private.sh`, with `--optional` when you have no list | before a commit |

CI runs all of them except `check-private.sh`, on every pull request, on `main` and before every release (PLAN §5.2). `state-test.sh` and the scenarios run there only for amd64.

`check-refs.py` also prints hints: a reference whose surroundings have nothing in common with the heading it points at. Look at them. They are not errors.

### What check-private.sh cannot see

- comments on issues and pull requests;
- titles and descriptions that are written or edited in the browser;
- the message that is written when squashing;
- images, archives and other compressed files: a name in a screenshot stays invisible;
- text in UTF-16;
- names that are not on the list.

For text that you send yourself, run it first: `scripts/check-private.sh --stdin <description.md`.

A push to an address instead of a remote name (`git push <url>`) checks the whole history, because Git does not say what the target already has. Push by the name of the remote to avoid that.

### Scenarios with containers

`e2e/` starts several dashboards on one Docker and looks at what their pages show. This runs one scenario, here number 5, and prints every step:

```sh
python3 e2e/run.py 5
```

- `--list` prints all numbers, and without a number all scenarios run, one after the other.
- Without `--image <image>` the image is built first. That is the heavy part, because it compiles the program inside Docker.
- It removes only what it made itself, also after a failure.

More is in [e2e/README.md](e2e/README.md).

### Docker on Linux for publish-test.sh

`image/publish.sh` puts the two images together in a registry on the same machine, which the engine of Docker Desktop does not reach. There, this runs its test in a Docker of its own:

```sh
docker run --detach --privileged --name publish-test --volume "$PWD:/repo:ro" --workdir /repo docker:dind dockerd
docker exec publish-test sh -c 'apk add -q bash curl; until docker version >/dev/null 2>&1; do sleep 1; done; image/publish-test.sh'
docker rm --force --volumes publish-test
```

## Pull requests

- Agents open them with the `create-pr` skill in `.claude/skills/create-pr`. People fill in the template. The one of a release is opened by a workflow ([Releases](#releases)).
- A pull request that changes `protocol` also changes "Which versions work together" in [docs/running.md](docs/running.md#which-versions-work-together).
- The title has the form of a commit summary.
- **Merging is squash only.** With one commit, the message of that commit lands on `main`. With several, the title of the pull request and all messages do. So every message matters.
- The commits of a pull request stay on GitHub for good, also after squashing and after the branch is deleted. Something private has to be found before the push.

## Labels

| Type | Label |
|---|---|
| `feat` | `enhancement` |
| `fix` | `bug` |
| `docs` | `documentation` |

Other types get none. No new labels. Without write access you cannot set one; the maintainer does it then.

## Releases

A release has a version such as `0.2.0`, a pre-release one such as `0.2.0-rc.1`. It takes three clicks. What the workflows do and refuse is in PLAN §5.5, the reasons are in [ADR 0018](docs/ADR/0018-release-by-merging-and-publishing-a-draft.md).

Make a pre-release first when a release changes the image or the workflows. It moves no other tag of the image, so nobody gets it by accident.

### Once per repository

In the settings of the repository, under Actions, General, "Workflow permissions", switch on **"Allow GitHub Actions to create and approve pull requests"**. "Prepare release" cannot open its pull request without it. The permissions above it stay on reading: every workflow asks for what it needs.

### 1. Start "Prepare release"

On the page "Actions", choose "Prepare release", "Run workflow", and type the version. It has to be higher than the one on `main`. After some minutes there is a pull request that sets the version and has new answers of the newest Docker, and its checks run.

### 2. Merge its pull request

- Look at the changes in `docker/testdata/` ([what to look for](docker/testdata/README.md#what-to-look-at)).
- If you want an introduction above the list of pull requests, add it to the branch as `docs/releases/<version>.md`, in a commit of its own: a few sentences for people who use the program, what is new and what to look at when updating. It has no heading. You can also write it into the draft later.
- When the checks fail because of the new answers, repair the program with a pull request of its own and start "Prepare release" again with the same version. It replaces the commit in the open pull request. If you have added something to the branch, it refuses; then update the branch from `main` instead.

Merging starts "Release". It runs all checks again, makes the tag, publishes the image under the full version only, and makes a draft of the release.

### 3. Publish the draft

The draft is on the page "Releases". Before you publish it, you can try the image: `ghcr.io/mateuszsikora/hereabouts:0.2.0` leads to it already, and `0.2` and `latest` do not. When the image has changed, start it on a real Raspberry Pi 4, because CI only emulates one.

Publishing starts "Publish release", which lets `0.2` and `latest` lead to this version, unless a higher one has them. Leave "Set as a pre-release" as it is: the number of the version decides, and the run refuses a release that is marked differently. That run being green is the end of the release.

If the image turns out to be bad, delete the draft and release the next version. The tag and the image of the bad one stay, but nobody gets them without asking for that version.

### A rehearsal

"Release" can be started by hand, on any branch. It runs all checks and puts the tested images together, and publishes nothing. Do that after a change in `release.yml`, `checks.yml` or `image/publish.sh`.

It does not run the jobs `tag`, `image` and `draft`, nor anything of the other two workflows. No test covers these jobs and workflows, so a change in them is tried only by the next pre-release or release. The scripts that they run, `scripts/release.py`, `scripts/prepare-release.py` and `image/move-tags.sh`, have tests. A pre-release moves no tags, so `image/move-tags.sh` runs only in a release.

### When it goes wrong

The run that failed is on the page "Actions", and the failed step says why. **"Re-run failed jobs"** goes on where the run stopped, for every one of the three workflows and at every step, for 30 days. When that does not help:

| What failed | What to do |
|---|---|
| "Prepare release" | Repair the cause and start it again with the same version. |
| "Prepare release", because the checks of the pull request did not start | Use "Approve workflows to run" on the page of the pull request. If there is no such button, close the pull request and open it again. |
| "Release", and there is no draft | Repair the cause with a pull request, and release the next version: `0.2.1` after `0.2.0`, `0.2.0-rc.2` after `0.2.0-rc.1`. |
| "Publish release" | The same. The next version moves the tags too. |

- Do not use "Re-run all jobs" for "Release" once the job `image` has started. It replaces the tested images with new ones, and those are refused under a version that is out. A draft that is there already is still good, because it belongs to the first images: publish it. Without a draft, release the next version.
- A mistake that shows after the release needs the next version. What is published is never replaced.
