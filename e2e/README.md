# Scenarios with containers

The unit tests show that the rules are right. These scenarios are for the finished image: they start several dashboards on one Docker and look at what their pages show in chains, with one-way connections, after failures and with clones. What they do not cover is in PLAN §5.4.

## Run them

You need Docker and Python 3.9 or newer, without packages. From the root of the repository:

| Command | What it does |
|---|---|
| `python3 e2e/run.py` | builds the image from the working tree, runs all scenarios, removes the image again |
| `python3 e2e/run.py 5` | only scenario 5, and prints every step |
| `python3 e2e/run.py --image ghcr.io/mateuszsikora/hereabouts` | all scenarios with an image that is there already |
| `python3 e2e/run.py --list` | prints the scenarios with their numbers |

- One scenario runs at a time. `--jobs 3` runs three, and needs about 30 small containers at the same time. On a machine where Docker has little memory, such as Docker Desktop with 2 or 3 GB, leave it at one.
- All of them take 10 to 15 minutes that way, depending on how busy the machine is, and scenario 5 alone takes about 4.
- Building the image is the heavy part, because it compiles the program inside Docker. To run the scenarios several times, build it once as in [running.md](../docs/running.md#build-the-image) and use `--image`.
- When a scenario fails, the runner says why. When it waited in vain, that is what it waited for and what every page showed. The logs of all its containers, also of those that it had removed, go to a new directory, or to the one of `--logs`.
- `--limit 480` gives up after 8 minutes, counted from the start and with the build. A build that has begun is still finished. What is still running then fails and leaves its logs, and what has not begun fails too. After Ctrl-C there are no logs.
- The first run downloads two images, plain Python and nginx-proxy. They stay.

## What it leaves alone

Every container, network and volume of a run has a name that begins with `hereabouts-e2e-`, the ID of the run and the number of the scenario, and a label with the ID. An image that the run builds is called `hereabouts-e2e-` and the ID. The runner removes only what has the label of its own run, and that image, also after a failure, after Ctrl-C and when the terminal is closed. So two runs do not disturb each other, and your own containers are not touched.

The runner cannot clean up when it is ended at once, for example with `kill -9` or `Ctrl-\`, or when Docker does not answer any more. This lists what is left:

```sh
docker ps --all --filter label=hereabouts.e2e.run
docker network ls --filter label=hereabouts.e2e.run
docker volume ls --filter label=hereabouts.e2e.run
docker image ls 'hereabouts-e2e-*'
```

## How a server is made

| Part | What it is |
|---|---|
| network | one Docker network per server |
| dashboard | the image that is tested, with a volume of its own at `/data`. Its name, such as `dashboard.server-a.example.lan`, exists only in the network of its server |
| services | containers with a `VIRTUAL_HOST` that only sleep |
| helper | a container with [helper.py](helper.py). It has the real `docker.sock` and offers another one, which shows only the containers with the label of this server ([ADR 0015](../docs/ADR/0015-a-filtered-docker-socket-per-server.md)) |

Server a reaches server b when the dashboard of a has joined the network of b too. The other way round there is then still no name, so a one-way connection is one dashboard that has joined and one that has not.

## Time

Two environment variables of the program exist only for these scenarios. **Never set them on a real dashboard.** The program logs a line that begins with `WARNING: THIS IS A TEST` for each of them.

| Variable | Meaning |
|---|---|
| `HEREABOUTS_TEST_SPEEDUP` | a whole number from 1 to 10000. The durations of our rules are divided by it: heartbeats, the 30 seconds and 2 minutes of a change, all ages of servers, and how often Docker is read and tried again |
| `HEREABOUTS_TEST_CLOCK_OFFSET` | whole seconds, also negative, that are added to the time of day |

- These do not shrink, because the network, Docker and the browser do not get faster either:
  - the limits for one request: the 5 seconds between dashboards and of the page in a browser, the 3 seconds of `healthcheck`, and those for Docker
  - the 5 seconds that open requests get when the program stops
  - the 10 seconds between two refreshes of a page in a browser. At 60 the ages on it jump by 10 minutes each time.
- The limits of the control socket (spec §8.7) do shrink, so do not use `forget` and `debug` with a factor far above 60.
- `last_seen_seconds` in the API and "last seen" on the page count in the faster time.
- The usual factor is 60: an hour is a minute. Scenarios that need another one say why at its definition in [scenarios.py](scenarios.py), and why it is not higher is at `SPEEDUP` in [network.py](network.py). The reasons for a faster clock are in [ADR 0016](../docs/ADR/0016-a-faster-clock-for-the-scenarios.md).

## Write another one

A scenario is a function in `scenarios.py` with a number, a title and about how many seconds it takes.

- Wait for a condition with `net.wait`, which has a time limit. Never sleep for a fixed time.
- What must **not** happen needs something to wait for too: another change that arrives later, or heartbeats with `wait_for_rises`. Then `never` looks at everything that a page has shown since the last start of its dashboard. What it showed before a restart has to be checked before the restart. For something that has to be there and stay, use `stays`.
- Check that the situation was the one you wanted. For example, a scenario about two servers that cannot reach each other also looks for that in their logs.
