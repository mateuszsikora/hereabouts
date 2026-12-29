"""A network of several servers on one Docker: what the scenarios are written with.

A server is a Docker network of its own, a dashboard, a few services, and a helper that shows both the
dashboard and its services only this server's part of the real Docker (e2e/README.md says why).

Who reaches whom is decided by names. A dashboard has its name only in the network of its own server, so
`a` can reach `b` exactly when the dashboard of `a` has joined the network of `b`.
"""

import http.client
import json
import re
import subprocess
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

HELPER = (Path(__file__).parent / "helper.py").read_text(encoding="utf-8")
PYTHON = "python:3.14-alpine@sha256:9d944bbbe74e157fd2489f44c5217fdf29c5edde90a11f1a99626570ae0ce193"
NGINX_PROXY = "nginxproxy/nginx-proxy:1.11.9@sha256:16a25b066fa4ddf21f35f9190046c34a8f37f2c445d2a3802d2e5c19ff794b9b"

RUN_LABEL = "hereabouts.e2e.run"
SCENARIO_LABEL = "hereabouts.e2e.scenario"
SERVER_LABEL = "hereabouts.e2e.server"

# How much faster time passes in most scenarios: an hour is a minute, a heartbeat comes every 5 seconds,
# and a change is told after half a second.
#
# The limit of 5 seconds for a request does not shrink with it. At 60 these are 5 minutes, which is one
# heartbeat, so a request that nobody answers is over when the next heartbeat is due. At a higher factor it
# can last longer than that, and then heartbeats come late.
SPEEDUP = 60

# How long something may take that does not wait for the clock of the program, in real seconds. Only a
# failure takes that long; it is generous because the machines of CI are slow.
PATIENCE = 40

# How often each page is looked at.
LOOK_EVERY = 0.1


class Failed(Exception):
    """Something is not as the scenario expects it."""


class Stopped(Exception):
    """The run was interrupted."""


def docker(*arguments, errors_too=False, timeout=120):
    """Runs one command of Docker and returns what it prints. `errors_too` is for logs, which are on both outputs."""
    try:
        # In a session of its own, so that Ctrl-C ends the scenarios and not a command that cleans up.
        done = subprocess.run(["docker", *arguments], stdout=subprocess.PIPE, text=True, errors="replace", timeout=timeout,
                              stderr=subprocess.STDOUT if errors_too else subprocess.PIPE, start_new_session=True)
    except subprocess.TimeoutExpired:
        raise Failed(f"docker {' '.join(arguments[:2])} did not end within {timeout} seconds") from None
    if done.returncode != 0:
        raise Failed(f"docker {' '.join(arguments[:2])} ended with {done.returncode}: {(done.stderr or done.stdout).strip()[-600:]}")
    return done.stdout.strip()


def has_image(image):
    try:
        docker("image", "inspect", image)
        return True
    except Failed:
        return False


def remove_everything(label):
    """Removes what has this label, which only this program gives. Returns what went wrong."""
    kinds = [(("ps", "--all"), ("rm", "--force", "--volumes")), (("network", "ls"), ("network", "rm")),
             (("volume", "ls"), ("volume", "rm", "--force"))]
    problems = []
    for listing, removal in kinds:
        try:
            if ours := docker(*listing, "--quiet", "--filter", f"label={label}").split():
                docker(*removal, *ours)
        except Failed as failure:
            problems.append(str(failure))
    return problems


class Network:
    """The servers of one scenario."""

    def __init__(self, run, number, image, stop, tell, deadline=None):
        self.run, self.image, self.stop, self.tell, self.deadline = run, image, stop, tell, deadline
        self.prefix = f"hereabouts-e2e-{run}-{number:02}"
        self.labels = ["--label", f"{RUN_LABEL}={run}", "--label", f"{SCENARIO_LABEL}={self.prefix}"]
        self.servers = []
        self.kept_logs = {}
        self.removed = 0
        self.began = time.monotonic()

    def step(self, text):
        self.tell(f"{time.monotonic() - self.began:6.1f} s  {text}")

    def server(self, name, **options):
        server = Server(self, name, **options)
        self.servers.append(server)
        return server

    def reach(self, one, other):
        """`one` can reach `other`. Has to be said before `one` starts for the first time."""
        one.joins.append(other)

    def link(self, *servers):
        """All of these can reach each other."""
        for one in servers:
            for other in servers:
                if one is not other:
                    self.reach(one, other)

    def wait(self, what, condition, seconds=PATIENCE, every=LOOK_EVERY / 2):
        """Waits until the condition holds, and returns what it returned. `every` is for a condition that
        starts a command of Docker, which costs much more than a look at a page."""
        end = time.monotonic() + seconds
        while not (found := condition()):
            if self.stop.is_set():
                raise Stopped
            if time.monotonic() > end:
                raise Failed(f"not within {seconds:.0f} s: {what}\n{self.describe()}")
            if self.deadline is not None and time.monotonic() > self.deadline:
                raise Failed(f"the run is over its limit, while waiting for this: {what}\n{self.describe()}")
            time.sleep(every)
        return found

    def wait_for_all(self, servers, services=("gallery",), seconds=PATIENCE):
        """Waits until each of these pages shows all of these servers, with these services, and nothing else."""
        wanted = {server.name: sorted(services) for server in servers}
        for server in servers:
            self.wait(f"{server.name} shows {wanted}, all available", lambda: server.now().is_only(wanted), seconds)

    def describe(self):
        return "\n".join(f"  {server.name} shows {server.now()}" for server in self.servers if server.watch)

    def container(self, role, *arguments, labels=()):
        """Creates and starts a container of this scenario."""
        name = f"{self.prefix}-{role}"
        docker("run", "--detach", "--name", name, *self.labels, *labels, *arguments)
        return name

    def remove(self, name):
        """Removes a container of this scenario, and keeps its log for the end."""
        self.keep_log(name)
        docker("rm", "--force", "--volumes", name)

    def keep_log(self, name):
        self.removed += 1
        self.kept_logs[f"{name}.{self.removed}"] = docker("logs", "--timestamps", name, errors_too=True)

    def write_logs(self, directory):
        """The logs of all containers, also of those that the scenario has removed."""
        for name in docker("ps", "--all", "--filter", f"label={SCENARIO_LABEL}={self.prefix}", "--format", "{{.Names}}").split():
            self.keep_log(name)
        directory.mkdir(parents=True, exist_ok=True)
        for name, text in self.kept_logs.items():
            (directory / f"{name.removeprefix(self.prefix + '-')}.log").write_text(text + "\n", encoding="utf-8")

    def close(self):
        for server in self.servers:
            server.stop_watching()
        return remove_everything(f"{SCENARIO_LABEL}={self.prefix}")


class Server:
    """One server. Its network, its volumes, its helper and the service `gallery` are made at once, and the
    dashboard only by `create` or `start`."""

    def __init__(self, network, name, host=None, port=8080, other_names=()):
        self.network, self.name = network, name
        host = host or f"dashboard.{name}.example.lan"
        self.host = host
        self.url = f"http://{host}" + (f":{port}" if port != 80 else "")
        # With another port there is nothing between the dashboard and the others, so it has the name itself.
        self.names = [host, *other_names] if port == 8080 else []
        self.joins = []
        self.services = {}
        self.dashboard = None
        self.published = None
        self.watch = None
        self.generation = 0
        self.prefix = f"{network.prefix}-{name}"
        self.label = f"{SERVER_LABEL}={self.prefix}"
        docker("network", "create", *network.labels, "--label", self.label, self.prefix)
        for volume in ("docker", "data"):
            self.make_volume(volume)
        self.helper = network.container(f"{name}-docker", "--volume", "/var/run/docker.sock:/docker.sock:ro",
                                        "--volume", f"{self.prefix}-docker:/shared", "--network", "none",
                                        PYTHON, "python", "-c", HELPER, "docker", "/shared/docker.sock", self.label)
        self.start_service("gallery")

    def make_volume(self, name):
        docker("volume", "create", *self.network.labels, f"{self.prefix}-{name}")

    # Services

    def start_service(self, name):
        """A container that nginx-proxy would have an address for. It does nothing."""
        self.generation += 1
        self.services[name] = self.network.container(
            f"{self.name}-{name}-{self.generation}", "--network", "none",
            "--env", f"VIRTUAL_HOST={name}.{self.name}.example.lan",
            PYTHON, "sleep", "86400", labels=("--label", self.label, "--label", f"hereabouts.name={name}"))

    def stop_service(self, name):
        self.network.remove(self.services.pop(name))

    # The dashboard

    def start(self, peers=(), speedup=SPEEDUP, clock_offset=None, env=()):
        """Makes a new container for the dashboard, with the same volume as before, and starts it."""
        self.create(peers, speedup, clock_offset, env)
        self.run()

    def create(self, peers=(), speedup=SPEEDUP, clock_offset=None, env=()):
        if self.dashboard:
            self.remove()
        variables = [f"SERVER_NAME={self.name}", f"VIRTUAL_HOST={self.host}", f"SERVER_URL={self.url}", *env,
                     "PEERS=" + ",".join(peer if isinstance(peer, str) else peer.url for peer in peers)]
        if speedup is not None:
            variables.append(f"HEREABOUTS_TEST_SPEEDUP={speedup}")
        if clock_offset is not None:
            variables.append(f"HEREABOUTS_TEST_CLOCK_OFFSET={clock_offset}")
        self.generation += 1
        self.dashboard = f"{self.network.prefix}-{self.name}-dashboard-{self.generation}"
        docker("create", "--name", self.dashboard, *self.network.labels, "--label", self.label,
               "--network", self.prefix, *[f"--network-alias={name}" for name in self.names],
               # A name that is not in one of our networks must not be looked up outside.
               "--dns", "127.0.0.1", "--publish", "127.0.0.1::8080",
               "--volume", f"{self.prefix}-docker:/var/run", "--volume", f"{self.prefix}-data:/data",
               *[f"--env={variable}" for variable in variables], self.network.image)
        # Before the start: joining a network later can change the published port.
        for other in self.joins:
            docker("network", "connect", other.prefix, self.dashboard)

    def run(self):
        """Starts the container that is there, and waits until its page can be asked."""
        # Or the log would begin with a Docker that does not answer.
        self.network.wait(f"the helper of {self.name} is ready", self.has_docker, every=0.5)
        docker("start", self.dashboard)
        port = docker("port", self.dashboard, "8080/tcp").splitlines()[0]
        self.published = int(port.rsplit(":", 1)[1])
        self.watch = Watch(self)
        self.network.wait(f"{self.name} answers", lambda: self.watch.last)

    def has_docker(self):
        try:
            docker("exec", self.helper, "test", "-S", "/shared/docker.sock")
            return True
        except Failed:
            return False

    def stop(self):
        """As with `docker stop`: the program ends in an orderly way."""
        self.stop_watching()
        docker("stop", self.dashboard)

    def kill(self):
        self.stop_watching()
        docker("kill", self.dashboard)

    def freeze(self):
        """Like a machine that lost its power: whoever asks it waits for an answer that never comes."""
        self.stop_watching()
        docker("pause", self.dashboard)

    def remove(self):
        self.stop_watching()
        self.network.remove(self.dashboard)
        self.dashboard = None

    def forget_everything(self):
        """The next container of the dashboard gets an empty volume. The one that is there is removed."""
        self.remove()
        docker("volume", "rm", f"{self.prefix}-data")
        self.make_volume("data")

    def copy_volume_to(self, other):
        """What a cloned SD card does. The dashboard of `other` has to exist, and not to run yet."""
        with tempfile.TemporaryDirectory() as directory:
            file = f"{directory}/state.json"
            docker("cp", f"{self.dashboard}:/data/state.json", file)
            docker("cp", file, f"{other.dashboard}:/data/state.json")

    def state(self):
        """What the dashboard has on its disk."""
        with tempfile.TemporaryDirectory() as directory:
            docker("cp", f"{self.dashboard}:/data/state.json", f"{directory}/state.json")
            return json.loads(Path(directory, "state.json").read_text(encoding="utf-8"))

    def stop_watching(self):
        if self.watch:
            self.watch.close()
            self.watch = None

    def log(self):
        return docker("logs", self.dashboard, errors_too=True)

    # Its page and its API

    def request(self, method, path, body=None, headers=None):
        """Returns the status, the headers and the text."""
        connection = http.client.HTTPConnection("127.0.0.1", self.published, timeout=10)
        try:
            connection.request(method, path, body, headers or {})
            answer = connection.getresponse()
            return answer.status, answer.headers, answer.read().decode()
        finally:
            connection.close()

    def open_page(self, query=""):
        status, _, text = self.request("GET", f"/{query}")
        if status != 200:
            raise Failed(f"the page of {self.name} has the status {status}")
        return text

    def add(self, address):
        """Types an address into the form. Returns the code that the page gets."""
        status, headers, text = self.request(
            "POST", "/peers", urllib.parse.urlencode({"address": address}),
            {"Content-Type": "application/x-www-form-urlencoded", "Origin": f"http://127.0.0.1:{self.published}"})
        found = re.fullmatch(r"/\?add=([\w-]+)", headers.get("Location", ""))
        if status != 303 or not found:
            raise Failed(f"the form of {self.name} answers {status}: {text}")
        return found[1]

    def exchange(self, message):
        status, _, text = self.request("POST", "/api/v1/exchange", json.dumps(message), {"Content-Type": "application/json"})
        return status, json.loads(text)

    def now(self):
        """What the page shows now."""
        return (self.watch and self.watch.last) or Page({"servers": [], "warnings": []})

    @property
    def id(self):
        """The ID that this server has now."""
        return next(entry["id"] for entry in self.now().servers if entry["self"])

    def pages(self):
        """Everything that the page has shown since the dashboard was started, without repetitions."""
        return self.watch.seen


class Page:
    """One answer of `GET /api/v1/servers`."""

    def __init__(self, answer):
        self.servers, self.warnings = answer["servers"], answer["warnings"]
        # Without the ages, which change all the time.
        self.content = [{key: value for key, value in entry.items() if key != "last_seen_seconds"} for entry in self.servers]

    @property
    def complaints(self):
        """The warnings that other servers can be the reason for, and not the one of the first moment."""
        return [text for text in self.warnings if not text.startswith("Docker has not answered yet")]

    def says_the_same_as(self, other):
        return self.content == other.content and self.warnings == other.warnings

    def entries(self, server):
        """The entries that are called like this server. There can be several after a mistake."""
        return [entry for entry in self.servers if entry["name"] == server.name]

    def status(self, server):
        """The state of the only entry of this server, and None when there is none."""
        found = self.entries(server)
        return found[0]["status"] if len(found) == 1 else None

    def services(self, server):
        """The names of its services, sorted, and None when there is not exactly one entry."""
        found = self.entries(server)
        return sorted(one["name"] for one in found[0].get("services", [])) if len(found) == 1 else None

    def states(self, server):
        return {one["state"] for entry in self.entries(server) for one in entry.get("services", [])}

    def is_only(self, wanted):
        """Whether it shows exactly these services of these servers, and all of them run."""
        shown = {entry["name"]: sorted(one["name"] for one in entry.get("services", [])) for entry in self.servers}
        return (shown == wanted and len(self.servers) == len(wanted) and not self.warnings
                and all(entry["status"] == "available" for entry in self.servers)
                and all(one["state"] == "running" for entry in self.servers for one in entry["services"]))

    def __str__(self):
        servers = [f"{entry['name']} ({entry['id'][:8]}, {entry['status']}, {entry['last_seen_seconds']} s: "
                   + (" ".join(f"{one['name']}={one['state']}" for one in entry.get("services", [])) or "nothing") + ")"
                   for entry in self.servers]
        return "; ".join(servers + [f"WARNING {warning}" for warning in self.warnings]) or "nothing"


class Watch:
    """Looks at the page all the time, so that a scenario can also say what must never have been there."""

    def __init__(self, server):
        self.server = server
        self.last = None
        self.seen = []
        self.rises = {}
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self.look, daemon=True)
        self.thread.start()

    def look(self):
        while not self.closed.wait(LOOK_EVERY):
            try:
                status, _, text = self.server.request("GET", "/api/v1/servers")
                page = Page(json.loads(text)) if status == 200 else None
            except (OSError, http.client.HTTPException, ValueError):
                continue  # It is only starting, or stopping.
            if page is None:
                continue
            ages = {entry["id"]: entry["last_seen_seconds"] for entry in (self.last.servers if self.last else [])}
            for entry in page.servers:
                if entry["last_seen_seconds"] < ages.get(entry["id"], 0):
                    self.rises[entry["id"]] = self.rises.get(entry["id"], 0) + 1
            if not self.seen or not self.seen[-1].says_the_same_as(page):
                self.seen.append(page)
            self.last = page

    def rises_of(self, server_id):
        """How often this server was heard of again, as far as the ages on the page show it."""
        return self.rises.get(server_id, 0)

    def close(self):
        self.closed.set()
        self.thread.join(timeout=15)
