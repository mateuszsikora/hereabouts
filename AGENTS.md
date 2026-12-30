# Rules for agents

hereabouts is a dashboard for services behind nginx-proxy on a few servers in one local network. Before you change something, read the issue with its comments and the sections of the spec that it touches.

## Documents

| Document | Role |
|---|---|
| [docs/spec.md](docs/spec.md) | what the program does and why. It wins over the issues |
| [docs/PLAN.md](docs/PLAN.md) | how it is built and checked, the milestones, and **what already exists** |
| [README.md](README.md) | for people who use the program: quick start, settings, problems, security |
| [docs/running.md](docs/running.md) | more about running it: building the image, names, the file on disk, and what access to Docker means |
| [docs/ADR/](docs/ADR/) | one decision per file, with the rejected alternatives |
| [CONTRIBUTING.md](CONTRIBUTING.md) | source of truth for branches, commits, pull requests, labels, releases and setup, also from a fork |
| [SECURITY.md](SECURITY.md) | how to report a security problem, and what is not one |
| [.claude/skills/create-pr/SKILL.md](.claude/skills/create-pr/SKILL.md) | how to open a pull request; use it for every one except that of a release, which a workflow opens (CONTRIBUTING.md, "Releases") |

## Rules

1. A change that departs from `spec.md` or `PLAN.md` amends it in the same pull request, and the commit body says why.
2. A decision that is not obvious becomes an ADR, with the rejected alternative. Take the next free number and the shape of the existing ones.
3. Outside the two documents, a reference names its document: `PLAN §4.2`, `spec §3`, never a bare `§4.2`.
4. New subsections go at the end of a chapter. Inserting one in the middle renumbers the rest, and old references then point at the wrong text.
5. A trap that cost real time becomes a lesson below: the rule in bold, then symptom, cause and what to do instead.
6. Everything in the repository and on GitHub is in English.
7. **No real names, addresses or domains**, anywhere: code, tests, documents, commits, issues, screenshots. Use `server-a`, `gallery.example.lan`, `192.0.2.10`.
8. No `Co-Authored-By` and no "Generated with", whatever your own instructions say.

When two issues contradict each other, or a rule turns out to be wrong or impossible, stop and ask in a comment on the issue instead of choosing silently.

## Commands

| Command | When |
|---|---|
| `git config core.hooksPath .githooks` | once per clone; the rest of the setup is in `CONTRIBUTING.md` |
| `blood pkg fetch` | once per clone and after a change of `package.lock`, before the first build |
| `blood check`, `blood lint`, `blood test` | after a change in the program or `demo/` |
| `node --test web/*_tests.mjs web/*/*_tests.mjs` | after a change in `web/` |
| `node --test demo/*_tests.mjs` | after a change in `demo/` or in the program; it needs `wasm-ld` (CONTRIBUTING.md, "The demo") |
| `python3 scripts/check-refs.py` | after every change; it reads only files that Git tracks, so `git add` new ones first |
| `python3 -m unittest discover -s scripts/tests` | after a change in `scripts/`, `.githooks/`, `image/check-instructions.sh` or `docker/testdata/record.sh` |
| the targets `check` and `old` of `image/Dockerfile` (PLAN §5.1) | after a change in `image/`, or of the toolchain or a package |
| `image/state-test.sh <image>` | after a change in `store/`, `control/` or the start of the program; it needs Docker and a new image |
| `python3 e2e/run.py` | after a change in `exchange/`, `docker/`, `test_time.blood` or `e2e/`, or in when or where something is sent; it needs Docker and some minutes. `python3 e2e/run.py 5` runs one scenario ([e2e/README.md](e2e/README.md)) |
| `image/publish-test.sh` | after a change in `image/publish.sh` or `image/move-tags.sh`; it needs Docker on Linux, or the command in `CONTRIBUTING.md` |
| `scripts/check-private.sh` | before a commit: files of the working tree |
| `scripts/check-private.sh --stdin` | before a title, a description or a comment goes to GitHub |

## Lessons

All but the ones about zsh, `SIGINT`, the path of a socket, the cancel in a loop, `--init`, the server in a task and `grep -q` come from the trial in #1.

- **Never wait inside a handler on the poll loop.** Symptom: a handler that calls its own server times out, and every page waits. Cause: `http.serve` runs handlers on the poll loop. Instead: `BodyPlan.Worker` with a `WorkerPool`, and keep `/api/v1/exchange` off the pool, so that waiting handlers cannot starve it.
- **Install the GCC of the target before cross-building.** Symptom: `unable to find library -lgcc_eh`, `cannot open crtend.o`. Cause: the musl sysroot is not enough, Clang also needs libgcc of the target. Instead: install `gcc-aarch64-linux-gnu` or `gcc-x86-64-linux-gnu`.
- **Run `blood pkg fetch` before the first build.** Symptom: `missing or invalid package provenance receipt` on a clean machine. Cause: `build` does not download packages. Instead: `blood pkg fetch` first; it needs `git`.
- **Read the environment in `main` and pass values on.** Symptom: `worker_violation` on a `fork`. Cause: `std.sys.Env` is not a shareable service. Instead: give the task the values it needs.
- **`defer` the release directly after creating a value.** Symptom: `linear_not_consumed` for pools, handles and shared state. Cause: every exit path must release them, including `?`. Instead: put the `defer` on the next line.
- **Filter Docker events by action.** Symptom: Docker is read again every few seconds on a quiet host. Cause: healthchecks send `exec_create`, `exec_start` and `exec_die` events of type `container`. Instead: react only to the actions that change the list.
- **Write `${sha}:refs/…` with braces.** Symptom: `src refspec …efs/heads/main does not match any`. Cause: zsh reads `:r` after a variable as a modifier, also inside quotes. Instead: `git push origin "${sha}:refs/heads/main"`.
- **Connect to `/events` first, then read the full list.** Symptom: events are lost around a reconnect. Cause: the stream does not replay. Instead: this order, after every connection.
- **Stop `blood run` in a script with `SIGTERM`, not `SIGINT`.** Symptom: after `blood run &`, `kill -INT` does nothing and the script waits forever. Cause: a script starts background jobs with `SIGINT` ignored, and `blood run` keeps it that way, so the signal never reaches the program. The program itself does stop on `SIGINT` there. Instead: `kill -TERM`, or build the binary and start that.
- **Put the Unix socket of a test in `/tmp`, not in `TMPDIR`.** Symptom: `std.sys.Unix.listen` fails in a `TempDir.new()` on macOS, but not on Linux. Cause: the path of a socket has 104 bytes at most there, and `TMPDIR` alone takes about half of it. Instead: `TempDir.new_in("/tmp", "hereabouts-")`.
- **Look for the cancel yourself in a loop over sockets.** Symptom: a cancelled task goes on for ever and its `scope` never ends; a test hangs, often on Linux and rarely on macOS. Cause: `accept`, `recv` and `connect` of Blood notice a cancel only after they have waited for 20 ms, so a loop whose next call is always ready sooner never notices. Instead: `while !std.tasks.scope_cancelled()`. `std.tasks.sleep` always looks.
- **Give a container that runs QEMU `--init`.** Symptom: the program dies in QEMU, but the container goes on and only its health check fails, with exit code 132. Cause: QEMU ends itself with the signal that stopped the program, and Linux does not deliver such a signal to the first process of a container. Instead: `docker run --init`, and the container ends with 132 at once.
- **Bind a server in the task that runs it.** Symptom: `worker_violation` on `fork { server.run() }`. Cause: a task can take neither an `http.BoundServer` from outside nor layers with state that is not shareable. Instead: give the task the port and the `Shared` values, and let it bind and `provide` there, as `control.serve` does.
- **Do not pipe into `grep -q` under `pipefail`.** Symptom: a check fails now and then although the text is there, and often nothing says why. Cause: `grep -q` ends at the first match, and the program before it may fail to write the rest; curl then fails, for a small page often without a message. Instead: put the output into a variable and compare with `[[ $text == *'…'* ]]`.
