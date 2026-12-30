# hereabouts: plan

Version 1, 2026-12-28.

How the program is built, how it is checked, in which order, and what already works. What it does is in [spec.md](spec.md); the reasons behind the larger decisions are in [ADR/](ADR/).

## 1. What already works

The program checks its configuration, answers `GET /healthz` and stops cleanly on a signal. Its page shows the services of all servers that it knows, grouped by server, also those with `VIRTUAL_HOST_MULTIPORTS`, in Highlands by default or in Archipelago, refreshes itself, and has the JSON behind it at `GET /api/v1/servers`. A form on it adds the address of another dashboard. It follows Docker's events, so a change is on the page at once, and it keeps the settled list. It keeps its ID and the addresses it knows in `/data/state.json`, and `forget` removes one from the running program. Another dashboard can send its list to `POST /api/v1/exchange` and gets ours, with everything that this one knows. It sends its own list by itself, at once after a change and every 5 minutes otherwise, to the addresses in `PEERS`, to those added on the page and to every server that it learned about, so a chain of servers becomes a full mesh. `debug` shows what it knows and how the last request to every address ended. The image for amd64 and arm64 builds, the [README](../README.md) says how to start it on two servers, and [running.md](running.md) has more about running it. Merging the pull request that a workflow opens for a version publishes that image and drafts a release on GitHub, and publishing the draft finishes it (§5.5). A demo with a simulated network runs in the browser alone, without Docker; when the repository is public, CI publishes it from `main` to GitHub Pages (§5.2). Scenarios with containers check the finished image as several servers (§5.4). Everything else in this document is planned, except what is marked "exists". The pull request that finishes a part updates this table.

| Part | Issue | State |
|---|---|---|
| Documents, rules, `create-pr` skill, scripts, hook | #2 | exists |
| Program skeleton and CI | #3 | exists |
| Reading services from Docker | #4 | exists |
| Page of one server, configuration, canonical address | #5 | exists |
| Image for amd64 and arm64, `healthcheck` | #6 | exists |
| Docker events, settled list | #7 | exists |
| File on disk, control socket, `forget` | #8 | exists |
| Merging and availability | #9 | exists |
| Exchange over HTTP, `debug` | #10 | exists |
| When and where to send | #11 | exists |
| Page of all servers, adding an address | #12 | exists |
| Scenarios with containers | #13 | exists |
| README and quick start | #14 | exists |
| Publishing the tested images, and releases on GitHub | #15 | exists |
| Release of version 0.1.0 | #37 | exists |
| Releases without manual steps | #40 | exists |
| Public repository: `SECURITY.md`, the form for bugs, contributing from a fork | #16 | exists; the rest of #16 is settings on GitHub |
| Demo with a simulated network | #30 | exists |
| `VIRTUAL_HOST_MULTIPORTS` | #17 | exists |
| Highlands with search, station filters and stale and offline notices for test data | none | exists |
| Design Archipelago with its map, settings for theme and design | none | exists |

## 2. Technology

### 2.1 Language and toolchain

- The program is written in **Blood**, toolchain **0.0.25**, pinned with `toolchain: "0.0.25"` in `package.blood`. The reasons and the costs are in [ADR 0007](ADR/0007-blood-instead-of-go.md).
- The only dependencies are Blood's own packages, such as `http` and `html`. The page has no framework: the map uses WebGL 2 directly. Its font, Archivo, is in the program ([ADR 0008](ADR/0008-the-map-and-the-font.md)), and the scripts of the repository use only the standard library of Python and common shell tools. The tests of the page's script run in Node, without any package.

### 2.2 Binary and image

- Targets: `aarch64-unknown-linux-musl` and `x86_64-unknown-linux-musl`, static.
- Always built with `BLOOD_CPU=generic`. The default build dies on a Raspberry Pi 4 and needs AVX2 on amd64.
- The compiler runs on the native platform and builds for both architectures. It does not run in emulation.
- The image is `scratch` with the binary and the empty directories `/run` and `/data` (spec §9.2). The binary has no names of functions; the one with names, from the same build, is the one that is checked (§5.3).
- `HEALTHCHECK` has the exec form, `["/hereabouts", "healthcheck"]`, because there is no shell in the image, and no `--start-interval`, which older Docker versions do not know. So a new container becomes `healthy` only after 30 seconds, the default interval.

## 3. Layout

### 3.1 Files of the program

The files of #3 to #13, #15, #17, #30 and #40 exist, the rest is planned. A directory is created by the issue that fills it, not earlier.

| Path | Content | Issue |
|---|---|---|
| `package.blood`, `package.lock` | package and pinned toolchain | #3 |
| `main.blood` | wiring only: reads the environment, has the routes, starts the server and stops it on a signal, follows Docker, logs what changed and moves changes that last to the settled list and publishes that one, sends whenever `exchange/sender` says so, opens the file on disk, stores a new ID after a conflict and the learned addresses, answers subcommands on the control socket, and has the subcommand `healthcheck` | #3 |
| `main_tests.blood` | tests of the routes, without a socket, of following a Docker that the test plays, of real servers on ports of their own that exchange their lists, of the log, and of the subcommands that `main` has. The tests of a module are next to it, in `<module>_tests.blood`; for a directory where that is not so, its row says where they are | #3 |
| `config.blood` | checks the environment variables that `main` read, once, at start | #5 |
| `address.blood` | canonical form of a dashboard address | #5 |
| `test_time.blood` | the faster clock and the wrong time of day that only the scenarios in `e2e/` use ([ADR 0016](ADR/0016-a-faster-clock-for-the-scenarios.md)) | #13 |
| `unix.blood` | one HTTP request over a Unix socket, for `docker/client` and the subcommands in `control/`, whose tests cover it | #4, #8 |
| `docker/` | `client` asks Docker, `parse` turns JSON into containers, `services` turns containers into services; `testdata/` has recorded answers and `record.sh`, which records them again | #4 |
| `docker/multiports` | turns the YAML or JSON of `VIRTUAL_HOST_MULTIPORTS` into hosts and paths, with Blood's `yaml`; it resolves aliases and `<<`, moves lines that only YAML 1.2 refuses, and limits size, depth and work | #17 |
| `docker/events`, `docker/settle` | `events` turns the event stream into news for the task in `main` and has the times for reading and reconnecting; `settle` has the current and the settled list | #7 |
| `web/` | what all designs share: `servers` makes the data behind the page and `GET /api/v1/servers` from what is known about the network, `adding` has the form for an address, `POST /peers` and what comes of it, `origin` the check that protects it, `text` what every design says and links to, `designs` the list of designs and the choice of the visitor, `settings` its form and script, `responses` the headers; `main_tests` covers the routes and headers; `testdata/` has the answer of the API that the tests of a design use | #5, #12 |
| `web/archipelago/` | one design: `page` is its HTML and the list of its files, `style`, `script`, `map` and `font` are those files; `script_tests.mjs` covers the scripts; `testdata/` has the HTML that `page` and `script` must both build | none |
| `web/highlands/` | the landscape, services, filters and settings layout, with its own script tests and expected HTML for the shared test data | none |
| `store/` | `state` is what is kept and its JSON, `file` has it in memory and on disk, with the checks at start | #8 |
| `control/` | `server` is the Unix socket with its routes, `forget` both sides of that subcommand; `debug` the report and the side that asks for it; `control_tests` covers all | #8, #10 |
| `exchange/entry`, `exchange/registry` | `entry` reads one entry and its limits; `registry` merges, and says who is alive, which servers the page shows and what is passed on. `registry_tests` also has the scenarios with several servers | #9 |
| `exchange/wire`, `exchange/network`, `exchange/server`, `exchange/client` | `wire` reads and writes messages and chooses what fits into one; `network` is the value behind the lock: the registry, the turn of every receiver and the last outcome of every address; `server` is the endpoint; `client` sends to one address, merges the answer and names the outcome | #10 |
| `exchange/schedule`, `exchange/targets`, `exchange/sender` | `schedule` says when to send, and `targets` makes one list of addresses per server; `sender` takes the events, wakes the task in `main` and sends one round. `sender_tests` also has a network of several servers in simulated time | #11 |
| `image/` | `Dockerfile` with its `.dockerignore`, `check-instructions.sh` with its list `allowed-instructions.txt`, `smoke-test.sh`, which starts and stops an image, `state-test.sh`, which tests the file, the subcommands and one message in containers, `publish.sh`, which puts two finished images under one name and copies them to a registry, and `move-tags.sh`, which lets other tags lead to a published version, both with their test `publish-test.sh`. The tests of the instruction check are in `scripts/tests/` | #6, #8, #15, #40 |
| `e2e/` | scenarios with containers: `run.py` is the command, `scenarios.py` has one function per scenario, `network.py` makes the servers and watches their pages, `helper.py` runs in small containers next to them. Its `README.md` says how to run them and has the variables that only they use | #13 |
| `demo/` | the demo ([ADR 0014](ADR/0014-the-demo-runs-our-own-code-in-the-browser.md)), which is in neither the program nor the image. `scenario` has the invented servers and what happens to them, `lan` plays their network with the functions of the program, and `main` is the module that answers one request; `lan_tests` covers the first two. `build.mjs` makes the site, `backend.mjs` runs the module in the browser and in Node, `loader.mjs` puts the dashboard into `dashboard.html`, and `index.html` has the bar around it; `site_tests.mjs` covers the built site, the module and the loader | #30 |

### 3.2 Files of the repository

These exist: `docs/`, with the introductions of releases in `docs/releases/`, `scripts/` with its tests, `.githooks/`, `.github/` with the CI, the three workflows of a release and the form for bugs, `.claude/` and `.agents/`, `AGENTS.md`, `CONTRIBUTING.md`, `SECURITY.md`. What each document is for is in the table of `AGENTS.md`.

## 4. Structure of the program

### 4.1 Server and tasks

This is the shape that worked in the trial of #1. The program has had it since #3, so that later issues only add routes and tasks. The server, the signals, the worker pool and all tasks exist.

- `http.BoundServer.run_on_signals` runs one poll loop. The fast routes, such as `/` and `/api/v1/exchange`, are answered on it from memory. They are an `http.App` layer, which `http.Exchange.FromApp` turns into the `http.Exchange` that the server needs; `http.Call.Loopback` tests an `http.App` without a socket.
- A route that waits, so far only `POST /peers`, has `http.BodyPlan.Worker` and runs in an `http.WorkerPool`, through `http.WorkerLane.FromPool`. Its layer, `Routes.Waiting` in `main`, owns handles to the shared values, because Blood does not let a layer that several workers use at once borrow them. At most four forms run at the same time, the next ones wait for those, and above 64 the answer is `503`.
- `/api/v1/exchange` stays off the pool, so that waiting handlers cannot starve it.
- Background work is `fork`ed in the same `scope`: following Docker, storing a new ID and learned addresses, sending, and the control socket as a second server. That one has a poll loop of its own, so `forget` may wait there for the disk without delaying the page.
- One task sends. Everything that is a reason to send is kept in one value behind a lock, `exchange.Sender`, and a channel with room for one wakes the task. So a handler never waits, and no event gets lost when the channel is full. The task asks for the next round only after the last one is over.
- In a round every server has a task of its own with `http.Client.execute`, 128 at the same time at most, with `allow_http` and `allow_private_ips` switched on. `http.Client.execute_all` would let one slow name delay everybody ([ADR 0012](ADR/0012-one-task-per-server-in-a-round.md)).
- Docker and the control socket are asked through a small HTTP client of our own (`unix.blood`), because `http.Client` cannot use a Unix socket. One reading of Docker takes 5 seconds at most, all its requests together, and one answer has 8 MiB at most. It runs next to the server, so a slow Docker does not delay the start, and a request for the page never waits for it.
- One task follows the events and only says that something changed. A second one reads the list, after the stream is open, so that no change is lost between the two. Only when the stream cannot be opened does it try a reading without it, at the start and every 5 minutes (spec §2.7). It collects events for 200 ms before a reading. The stream has no limit on time; a Docker that is gone without closing it is noticed by the reading every 5 minutes. A failed reading opens the stream again too.
- A third task looks twice a second whether a change has lasted long enough. The page and the exchange find both lists in `web.Own`: `lists.current` and `lists.settled`. The same task puts the settled list into our entry at once, and the first time not before Docker was asked for the name (`web.Own.name_pending`). It is the only one that publishes, so an older list cannot replace a newer one. `Network.publish` does nothing when the entry says the same already, and otherwise it is a reason to send.
- In the scenarios our own code gets a faster clock, `test_time.Clock`, and `main` gives the client of `http` and the server on port 8080 the one of the machine. Otherwise both are the same.
- The limits on size and time are the same for every request (spec §9.1), because the server has them in one place. The time runs from the connection or the last answer, so an idle connection ends after 5 seconds too.

### 4.2 Pure modules

Everything that decides something is a function of its parameters, without network, disk or clock: `docker/multiports`, `docker/services`, `docker/settle`, `address`, `config`, `store/state`, `exchange/entry`, `exchange/registry`, `exchange/wire`, `exchange/network`, `exchange/schedule`, `exchange/targets`, `web/servers`, `web/origin`, and `web/adding` except for `add_address`. Time is always a parameter. That is why their tests do not wait, and why the demo (#30) can use them without a clock and a network.

### 4.3 State and clocks

- Shared state is behind `std.sync.Shared.new_mutex`. What is needed is copied under the lock, and rendering and decoding happen outside it, so that a slow client never holds it.
- What is kept on disk has two locks, one for the memory and one for the file. Writing can take seconds on an SD card, and only the lock of the file is held meanwhile. The newest state is always the last one written, and a state that the file has already is not written again.
- The functions of `store/` that change something wait for the disk. They do not belong on the poll loop, which matters for `/api/v1/exchange`: a conflict or a new server there changes only the memory, and a task of its own looks every second whether the file has to follow. It also forgets servers after 7 days.
- Everything about other servers is one value behind one lock, `exchange.Network`. A message is decoded before that lock and written after it.
- Every wait and every age uses the monotonic clock. The wall clock is used only for our own `time` (spec §3.3).

### 4.4 Data from outside

A trap, such as an index out of range or an overflow, ends the whole process with status 101. So data from Docker, from other servers and from the page is read with `get`, `checked_add` and limits on size and time, never with `[]`.

## 5. Verification

### 5.1 Commands

| Command | What it checks | State |
|---|---|---|
| `python3 scripts/check-refs.py` | references between documents | exists |
| `python3 -m unittest discover -s scripts/tests` | the scripts and the hook | exists |
| `scripts/check-private.sh` | private names in the working tree; the hook does the same for commits | exists |
| `blood check`, `blood lint`, `blood test` | the program | exists |
| `node --test web/*_tests.mjs web/*/*_tests.mjs` | the scripts of the page, with a small DOM of its own; not the drawing of the map, because Node has no WebGL | exists |
| `node demo/build.mjs` | the demo builds, for `wasm32-wasip1`; it needs `wasm-ld` | exists |
| `node --test demo/*_tests.mjs` | the demo: every file that its pages name, the time of a refresh, the loader with a small page of its own. It builds the site itself | exists |
| `docker buildx build -f image/Dockerfile --platform linux/<arch> .` | the image builds; `<arch>` is `amd64` or `arm64` | exists |
| the same with `--target check` | no instruction that old processors lack (§5.3) | exists |
| the same with `--target old --load -t <image>`, then `image/smoke-test.sh <image> --init` | the image becomes healthy on an emulated old processor, its log begins with the version of its label, it answers, and stops with exit code 0 within 5 seconds | exists |
| `image/state-test.sh <image>` | the ID and the addresses last, `forget` works after a restart and after a kill, a message is answered and `debug` shows what it brought, and the checks at start (spec §8.6), in real containers; it needs an image for the processor of this machine | exists |
| `image/publish-test.sh` | `image/publish.sh` and `image/move-tags.sh`, with two tiny images and a registry of its own; it needs Docker on Linux, not Docker Desktop | exists |
| `python3 e2e/run.py` | the finished image in networks of several servers (§5.4); one number after it runs one scenario | exists |
| `docker/testdata/record.sh` | nothing by itself: it records the answers of the newest Docker for the tests. "Prepare release" runs it (§5.5) | exists |

### 5.2 CI

The workflow `.github/workflows/checks.yml` runs every command of the table above except `check-private.sh` and `record.sh`. `ci.yml` calls it on pull requests and on pushes to `main`, and `release.yml` for a release (§5.5). No job in it may ask for more permissions than reading, because GitHub then refuses every workflow that calls it without giving them. The list of private terms is not there and must never be. The images are built and checked in a job of their own for each architecture, on an amd64 machine, so the arm64 one is cross-built. `state-test.sh` and the scenarios run only for amd64, because they need an image for the processor of the machine. `publish-test.sh` runs once, next to them. The scenarios have 10 minutes, and three of them run at the same time. The logs of the containers of one that fails are kept with the run, and after 8 minutes the runner gives up by itself, so that there are logs then too.

On `main`, `ci.yml` then publishes the demo to GitHub Pages, in a job of its own that is the only one with the permissions for it. It needs a public repository, otherwise it is skipped, and Pages switched on with "GitHub Actions" as the source, otherwise it fails. `ci.yml` can also be started by hand. On `main` that publishes the demo without a push.

### 5.3 Old processors

Two checks are needed, because neither is enough alone. Both are targets of `image/Dockerfile`, so they run the same way in CI and on any machine with Docker:

- **`old`**: both images start in QEMU as `cortex-a53` and `Nehalem`. A build without `BLOOD_CPU=generic` has to fail there with exit code 132; otherwise the check proves nothing. `--build-arg BLOOD_CPU=` makes such a build.
- **`check`**: the binaries are disassembled, and instructions that old processors lack are allowed only in the functions of `image/allowed-instructions.txt`, where every line says why. QEMU offers crypto instructions that a Raspberry Pi 4 does not have, so the first check does not see them.

For arm64 the disassembler is told to know only ARMv8.0, and everything it cannot read counts as too new. For amd64 it cannot be told so. There the script has a list of names, and finds only what is on it.

### 5.4 Scenarios with containers

`e2e/` starts the finished image as several servers on one Docker: chains, one-way connections, failures, clones, an nginx-proxy in front, a wrong clock. [Its README](../e2e/README.md) says how to run them. Every server sees only its own containers ([ADR 0015](ADR/0015-a-filtered-docker-socket-per-server.md)), and time passes faster ([ADR 0016](ADR/0016-a-faster-clock-for-the-scenarios.md)). One after the other they take 10 to 15 minutes.

They do not cover:

- **Real durations.** An hour takes a minute, so a mistake that needs real hours, such as a leak of memory, does not show. Nor do the exact limits: a scenario sees that a server is stale before it is dead, not that this is after 15 minutes. The unit tests have the limits.
- **Both ways in which a server with a wrong clock learns its last time** (spec §3.4). The scenario does not force one of them. The program sends as soon as it starts, usually before it has published its first entry, and then only that way is used. The other one is left to the unit tests.
- **A real network.** All servers share one machine and one clock. Packets are not lost or late, addresses do not move to another machine by DHCP, and names come from Docker, not from a router. A server that lost its power is a paused container, or one that was killed.
- **IP addresses in `PEERS`**, and several addresses of one server beyond its own second name (spec §5.3).
- **Different versions of hereabouts.** The other protocol is played by a small script, because there is only one protocol so far.
- **Many servers or large lists.** Three dashboards at most, with a few services each. Messages that do not fit are left to the unit tests (spec §4.4).
- **arm64 in CI.** The scenarios run there on amd64. On an arm64 machine they run by hand.
- **Old versions of Docker and nginx-proxy**, and Podman. nginx-proxy has one fixed version, Docker is the one of the machine.
- **Docker that stops or restarts** below a running dashboard, and a proxy in front of its socket that refuses something (spec §2.7).
- **The page in a browser.** They read `GET /api/v1/servers` and send the form themselves, so scripts and design are left to the tests of `web/`.
- **The disk.** `image/state-test.sh` has the broken, full and mounted file (spec §8.6).

### 5.5 Release

A release goes through three workflows. A person starts the first one with a version, merges the pull request that it opens, and publishes the draft that the second one makes. How to do that is in [CONTRIBUTING.md](../CONTRIBUTING.md#releases), the reasons are in [ADR 0018](ADR/0018-release-by-merging-and-publishing-a-draft.md) and [ADR 0017](ADR/0017-publish-the-tested-image.md).

**`prepare-release.yml`**, started by hand on `main` with a version:

| Job | What it does | May write |
|---|---|---|
| `record` | `scripts/prepare-release.py` refuses another branch, a version that is not like `0.2.0` or `0.2.0-rc.1`, is not higher than the one on `main`, or is released or tagged already, and a branch of an earlier run to which a person has added something. Then `docker/testdata/record.sh` records the answers of the newest Docker | nothing |
| `pull-request` | asks the same again, sets the version in `package.blood`, `main.blood` and `image/Dockerfile`, and opens the pull request with that and the answers. It takes over only answers from the job before, and refuses them when `docker/testdata/` has changed on `main` since. GitHub holds back the checks of a pull request that a workflow opened, so it approves them | contents, pull requests, actions |

**`release.yml`**, started by a push to `main` that changes `package.blood`. Its jobs run one after the other, and each needs the one before:

| Job | What it does | May write |
|---|---|---|
| `version` | `scripts/release.py` compares the version with the one before the push. When it is not higher, nothing else runs. It refuses a version that is released already or has its tag on another commit | nothing |
| `checks` | everything that CI checks (§5.2). Then it keeps the two tested images with the run | nothing |
| `tag` | tags the commit | contents |
| `image` | `image/publish.sh` puts the two images under one name and copies them to `ghcr.io`, under the full version only. It refuses a version that is there already with other images | packages |
| `draft` | makes the draft: the introduction from `docs/releases/`, if there is one, then the list of pull requests since the last full release, which GitHub generates. A draft that is there already stays as it is | contents |
| `rehearsal` | only when the workflow was started by hand, and then in place of the three before: `image/publish.sh --rehearsal` puts the images together and stops there | nothing |

**`publish-release.yml`**, started by publishing the draft. The second job needs the first:

| Job | What it does | May write |
|---|---|---|
| `image-tags` | `image/move-tags.sh` lets `X.Y` and `latest` lead to the version, when `scripts/release.py` says so by the rules of spec §9.2. It refuses a release that GitHub has as a pre-release although its number is a full one, or the other way round | packages |
| `latest` | marks the highest full release as the latest one on GitHub, whatever was chosen when publishing | contents |

- The versions in `package.blood`, in `main.blood` and in the label are compared by `blood test`, the label with the log of the running image by `image/smoke-test.sh`, for both architectures, the label with the version of the release by `image/publish.sh`, and the tag with `package.blood` before other tags of the image move.
- Every job can be repeated. It finds out itself what is done already, and asks again what is released, because it can be repeated days later. Then `latest` stays where it is when a higher version is out.
- The first workflow only goes up from the version on `main`, so it makes no corrections of an older line. An older version can still be published after a newer one, when its draft was left lying, and the rules hold then too.
- The tests of the two scripts play GitHub. `image/publish-test.sh` tries the scripts for the image with a registry of its own in place of `ghcr.io`. The workflows as a whole run only on GitHub. A rehearsal tries `release.yml` without its jobs `tag`, `image` and `draft`. A pre-release tries everything except `image/move-tags.sh`, which only a full release needs.

## 6. Milestones

### 6.1 Order

The milestones are the ones on GitHub.

| Milestone | Issues | Result |
|---|---|---|
| M0: Foundation | #1, #2, #3 | language confirmed, documents, an empty program with CI |
| M1: One server | #4, #5, #6, #7 | a usable dashboard for a single server |
| M2: Many servers | #8, #9, #10, #11, #12, #13 | every dashboard shows the whole network, tested in real topologies |
| M3: Release | #30, #14, #15, #37, #40, #16 | documented, published, public, with a demo |
| After v1 | #17 | `VIRTUAL_HOST_MULTIPORTS` |

#9 depends only on `address.blood` and can be written in parallel with #4 to #8.
