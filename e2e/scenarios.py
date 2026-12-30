"""The scenarios. Each one builds its network, does something to it, and waits for what has to come of it.

Durations with a unit in their name are those of the program. `real` turns them into seconds of waiting.
"""

import re
import time
from itertools import dropwhile

from network import HELPER, NGINX_PROXY, PATIENCE, PYTHON, SPEEDUP, Failed, docker

SETTLED_S = 30
HEARTBEAT_S = 5 * 60
STALE_S = 15 * 60
DEAD_S = 60 * 60
REMOVED_S = 7 * 24 * 60 * 60

ALL = []


def scenario(number, title, seconds):
    """`seconds` is about how long it takes. The runner begins with the longest ones."""
    def add(function):
        ALL.append((number, title, seconds, function))
        return function
    return add


def real(program_seconds, speedup=SPEEDUP):
    return program_seconds / speedup


def expect(condition, problem):
    if not condition:
        raise Failed(problem)


def wait_for_rises(net, watcher, server, count):
    """Until `watcher` has heard of `server` so many times more: heartbeats have passed, and nothing else did."""
    server_id = server.id
    before = watcher.watch.rises_of(server_id)
    net.wait(f"{watcher.name} hears of {server.name} {count} more times",
             lambda: watcher.watch.rises_of(server_id) >= before + count, count * real(HEARTBEAT_S) + PATIENCE)


def wait_for_log(net, server, line):
    net.wait(f"the log of {server.name} says: {line}", lambda: line in server.log(), every=0.5)


def never(server, problem, is_bad):
    """Looks at everything that the page has shown."""
    for page in server.pages():
        expect(not is_bad(page), f"{server.name} showed {problem}: {page}")


def stays(server, what, is_there):
    """Looks at everything that the page has shown since `what` was there for the first time."""
    pages = list(dropwhile(lambda page: not is_there(page), server.pages()))
    expect(pages, f"{server.name} never showed {what}")
    for page in pages:
        expect(is_there(page), f"{server.name} showed {what}, and later did not: {page}")


def statuses(server, other):
    """The states that `other` had on this page, one after the other. None is: not there."""
    found = []
    for page in server.pages():
        if not found or found[-1] != page.status(other):
            found.append(page.status(other))
    return found


@scenario(1, "a chain: a knows b, and b knows c", 25)
def chain(net):
    a, b, c = (net.server(name) for name in ("server-a", "server-b", "server-c"))
    net.link(a, b, c)
    c.start()
    b.start(peers=[c])
    a.start(peers=[b])
    net.step("all three show all services")
    net.wait_for_all([a, b, c])
    net.step("everybody sends to everybody directly")
    for one in (a, b, c):
        for other in (a, b, c):
            if one is not other:
                wait_for_log(net, one, f"exchanges lists with {other.url}")
    net.step("a and c do not need b")
    b.stop()
    c.start_service("wiki")
    a.start_service("notes")
    net.wait("a shows the new service of c", lambda: a.now().services(c) == ["gallery", "wiki"])
    net.wait("c shows the new service of a", lambda: c.now().services(a) == ["gallery", "notes"])


def with_b_between(net):
    a, b, c = (net.server(name) for name in ("server-a", "server-b", "server-c"))
    net.link(a, b)
    net.link(b, c)
    b.start()
    a.start(peers=[b])
    c.start(peers=[b])
    net.step("all three show all services")
    net.wait_for_all([a, b, c])
    return a, b, c


@scenario(2, "b reaches a and c, but a and c cannot reach each other", 20)
def intermediary(net):
    a, b, c = with_b_between(net)
    net.step("a and c did try to reach each other")
    wait_for_log(net, a, f"cannot send to {c.url}: unreachable")
    wait_for_log(net, c, f"cannot send to {a.url}: unreachable")
    net.step("changes go through b in both directions")
    a.start_service("notes")
    c.start_service("wiki")
    net.wait("a shows the new service of c", lambda: a.now().services(c) == ["gallery", "wiki"])
    net.wait("c shows the new service of a", lambda: c.now().services(a) == ["gallery", "notes"])
    for one, other in ((a, c), (c, a)):
        expect(f"exchanges lists with {other.url}" not in one.log(), f"{one.name} reached {other.name}, so this was no test")


# Slower than usual, so that the machine gets its 5 seconds below and the limit still ends before the second
# heartbeat. The change is made directly after a heartbeat of a. The next ones come 10 and 20 seconds later,
# and the limit is 16.
ONE_WAY_SPEEDUP = 30


@scenario(3, "a reaches b, but b does not reach a", 25)
def one_way(net):
    a, b = net.server("server-a"), net.server("server-b")
    net.reach(a, b)
    b.start(speedup=ONE_WAY_SPEEDUP)
    a.start(peers=[b], speedup=ONE_WAY_SPEEDUP)
    net.step("both show everything")
    net.wait_for_all([a, b])
    wait_for_log(net, b, f"cannot send to {a.url}: unreachable")
    net.step("a change on b is on a with the next heartbeat")
    wait_for_rises(net, a, b, 1)
    b.start_service("wiki")
    limit = real(SETTLED_S + HEARTBEAT_S, ONE_WAY_SPEEDUP) + 5
    net.wait("a shows the new service of b", lambda: a.now().services(b) == ["gallery", "wiki"], limit)
    expect("exchanges lists with" not in b.log(), "b reached a, so this was no test")


@scenario(4, "the only server between two others stops", 100)
def intermediary_stops(net):
    a, b, c = with_b_between(net)
    net.step("b stops, so a and c do not hear of each other any more")
    b.stop()
    for one, others in ((a, (b, c)), (c, (b, a))):
        for other in others:
            net.wait(f"{one.name} shows {other.name} as stale", lambda: one.now().status(other) == "stale", real(STALE_S) + PATIENCE)
    for one, others in ((a, (b, c)), (c, (b, a))):
        for other in others:
            net.wait(f"{one.name} shows {other.name} as dead", lambda: one.now().status(other) == "dead", real(DEAD_S) + PATIENCE)
            expect(one.now().states(other) == {"unknown"}, f"{one.name} still has states for {other.name}: {one.now()}")
    net.step("b comes back, and everything with it")
    b.run()
    net.wait_for_all([a, b, c])
    for one, others in ((a, (b, c)), (c, (b, a))):
        for other in others:
            seen = [status for status in statuses(one, other) if status]
            expect(seen == ["available", "stale", "dead", "available"], f"{one.name} showed {other.name} as {seen}")


# A week takes two minutes, a heartbeat 60 ms and the hour until a server is dead 0.7 s. That is too fast for the
# rule at `SPEEDUP`: here a slow request makes the two living servers look dead to each other for a moment.
# It does no harm, because this part only asks when the third one is forgotten. That counts from its last
# sign of life, which nothing can bring closer or repeat: it is off, and a dead entry is not passed on.
WEEK_SPEEDUP = 5040


@scenario(5, "a server is switched off without notice", 250)
def switched_off(net):
    a, b, c = (net.server(name) for name in ("server-a", "server-b", "server-c"))
    net.link(a, b, c)
    for server, peers in ((c, []), (b, [c]), (a, [b])):
        server.start(peers=peers)
    net.wait_for_all([a, b, c])
    net.step("c loses its power")
    c.freeze()
    for status, seconds in (("stale", STALE_S), ("dead", DEAD_S)):
        for one in (a, b):
            net.wait(f"{one.name} shows c as {status}", lambda: one.now().status(c) == status, real(seconds) + PATIENCE)
    for one, other in ((a, b), (b, a)):
        expect(one.now().states(c) == {"unknown"}, f"{one.name} still has states for c: {one.now()}")
        expect(set(statuses(one, other)) <= {None, "available"}, f"c made {other.name} look like {statuses(one, other)} on {one.name}")
        seen = [status for status in statuses(one, c) if status]
        expect(seen == ["available", "stale", "dead"], f"{one.name} showed c as {seen}")
    net.step("b starts again, and c does not come back with it")
    b.stop()
    b.run()
    a.start_service("notes")
    net.wait("b has heard everything from a", lambda: b.now().services(a) == ["gallery", "notes"])
    wait_for_rises(net, b, a, 3)
    never(b, "c, which is off", lambda page: page.entries(c))
    seen = [status for status in statuses(a, c) if status]
    expect(seen == ["available", "stale", "dead"], f"a showed c as {seen}")

    net.step("the same with a week that is over in two minutes")
    for server, peers in ((c, []), (b, [c]), (a, [b])):
        server.start(peers=peers, speedup=WEEK_SPEEDUP)
    for one in (a, b):
        net.wait(f"{one.name} shows c", lambda: one.now().services(c) == ["gallery"])
    for one in (a, b):
        net.wait(f"{one.name} has the address of c on its disk", lambda: knows_address(one, c), every=0.5)
    killed = time.monotonic()
    c.kill()
    for one in (a, b):
        net.wait(f"{one.name} shows c as dead", lambda: one.now().status(c) == "dead")
    expect(knows_address(a, c) and knows_address(b, c), "the address of c is gone before the week is over")
    for one in (a, b):
        net.wait(f"{one.name} has forgotten c", lambda: not one.now().entries(c), real(REMOVED_S, WEEK_SPEEDUP) + PATIENCE)
        week = (time.monotonic() - killed) / real(REMOVED_S, WEEK_SPEEDUP)
        expect(week > 0.9, f"{one.name} has forgotten c after {week:.2f} of a week")
        net.wait(f"{one.name} has forgotten the address of c", lambda: not knows_address(one, c), every=0.5)
    net.step("b starts again, and c is still gone")
    b.stop()
    b.run()
    b.start_service("wiki")
    net.wait("a has heard everything from b", lambda: a.now().services(b) == ["gallery", "wiki"])
    net.wait("b has heard everything from a", lambda: b.now().services(a) == ["gallery", "notes"])
    never(b, "c, which was forgotten", lambda page: page.entries(c))
    expect(statuses(a, c)[-2:] == ["dead", None], f"a showed c as {statuses(a, c)}")


def knows_address(server, other):
    return other.url in [one["url"] for one in server.state()["learned"]]


@scenario(6, "one server starts again", 40)
def restart(net):
    a, b, c = (net.server(name) for name in ("server-a", "server-b", "server-c"))
    net.link(a, b, c)
    for server, peers in ((c, []), (b, [c]), (a, [b])):
        server.start(peers=peers)
    net.wait_for_all([a, b, c])
    before = a.id
    net.step("a starts again, with another service")
    a.stop()
    a.start_service("notes")
    a.run()
    for one in (a, b, c):
        net.wait(f"{one.name} shows the new service of a", lambda: one.now().services(a) == ["gallery", "notes"])
    for one in (b, c):
        wait_for_rises(net, one, a, 2)
    expect(a.id == before, f"a had the ID {before} and has {a.id} now")
    for one in (a, b, c):
        never(one, "a server twice", lambda page: any(len(page.entries(server)) > 1 for server in (a, b, c)))
        never(one, "a warning", lambda page: page.complaints)
        ids = {entry["id"] for page in one.pages() for entry in page.entries(a)}
        expect(ids == {before}, f"{one.name} showed a with the IDs {ids}")


@scenario(7, "a server starts again without its volume", 45)
def without_volume(net):
    a, b, c = (net.server(name) for name in ("server-a", "server-b", "server-c"))
    net.link(a, b, c)
    for server, peers in ((c, []), (b, [c]), (a, [b])):
        server.start(peers=peers)
    net.wait_for_all([a, b, c])
    before = a.id
    net.step("a gets a new volume")
    a.forget_everything()
    a.start(peers=[b])
    now = a.id
    expect(now != before, f"a still has the ID {before}")
    for one in (b, c):
        net.wait(f"{one.name} shows the new a", lambda: [entry["id"] for entry in one.now().entries(a)] == [now])
    net.wait_for_all([a, b, c])
    net.step("it stays like that for longer than two living servers need to be recognised")
    # That takes two rises with 5 minutes between them (spec §3.5).
    for one in (b, c):
        wait_for_rises(net, one, a, 4)
    for one in (a, b, c):
        net.wait_for_all([a, b, c])
        never(one, "a warning", lambda page: page.complaints)
        never(one, "a server twice", lambda page: len(page.entries(a)) > 1)
    for one in (b, c):
        ids = [entry["id"] for page in one.pages() for entry in page.entries(a)]
        expect(before not in ids[ids.index(now):], f"{one.name} showed the old a again")


def counter(net, server, name, answer):
    """Something in the network of this server that other dashboards can send to. Returns its address and its container."""
    host = f"{name}.example.lan"
    container = net.container(name, "--network", server.prefix, "--network-alias", host,
                              PYTHON, "python", "-c", HELPER, "dashboard", "f" * 32, answer)
    return f"http://{host}:8080", container


def count_messages(container):
    """How many messages it got, all senders together."""
    # Asked inside, because the container has no published port.
    code = "import urllib.request as r; print(sum(__import__('json').load(r.urlopen('http://127.0.0.1:8080')).values()))"
    return int(docker("exec", container, "python", "-c", code))


@scenario(8, "two servers with different addresses and one ID, from a cloned volume", 45)
def cloned_volume(net):
    a, b, c = (net.server(name) for name in ("server-a", "server-b", "server-c"))
    net.link(a, b, c)
    # Every round of every server sends one message to this one too, so its count is the number of rounds.
    # It is in the network of c, which a and b have joined.
    witness, container = counter(net, c, "witness", "1")
    c.start(peers=[witness])
    a.start(peers=[c, witness])
    net.wait_for_all([a, c])
    shared = a.id
    net.step("b starts with a copy of the disk of a")
    b.create(peers=[a, witness])
    a.copy_volume_to(b)
    before, began = count_messages(container), time.monotonic()
    b.run()
    net.wait("a and b have two IDs", lambda: a.now().servers and b.now().servers and a.id != b.id)
    for one in (a, b, c):
        net.wait(f"{one.name} shows all three", lambda: [len(one.now().entries(server)) for server in (a, b, c)] == [1, 1, 1])
    expect([a.id, b.id].count(shared) == 1, f"one of {a.id} and {b.id} should still be {shared}")
    net.step("nobody changes the ID again, and there are few messages")
    for one in (a, b):
        wait_for_rises(net, c, one, 4)
    heartbeats = 3 * (int((time.monotonic() - began) / real(HEARTBEAT_S)) + 1)
    messages = count_messages(container) - before
    # What the clone causes: its own first list, the new ID, and that the others pass both on. Two servers
    # that keep answering each other would send hundreds in this time.
    expect(messages <= heartbeats + 20, f"{messages} rounds of messages, of which only {heartbeats} are heartbeats")
    changed = sum(one.log().count("another server has the ID of this one") for one in (a, b, c))
    expect(changed == 1, f"{changed} new IDs were drawn instead of one")
    for one in (a, b, c):
        stays(one, "all three", lambda page: [len(page.entries(server)) for server in (a, b, c)] == [1, 1, 1])
        expect({entry["status"] for entry in one.now().servers} == {"available"}, f"{one.name} shows {one.now()}")
    warned = [one.name for one in (a, b, c) if any("had the ID of this one" in text for text in one.now().warnings)]
    expect(len(warned) == 1, f"the warning is on the pages of {warned}, and not only on the one with the new ID")


@scenario(9, "two servers with the same address", 60)
def same_address(net):
    address = "dashboard.shared.example.lan"
    a, b = net.server("server-a", host=address), net.server("server-b", host=address)
    c = net.server("server-c")
    # The name leads c to a, as it would with a DNS that has one address for it. Nobody reaches b.
    net.link(a, c)
    net.reach(b, c)
    c.start()
    a.start(peers=[c])
    b.start(peers=[c])

    def both(page):
        return (len(page.entries(a)), len(page.entries(b))) == (1, 1) and any(
            text.startswith("Several dashboards run with the address") and address in text for text in page.warnings)

    net.step("both are shown, with a warning, as soon as both have risen often enough")
    for one in (a, b, c):
        net.wait(f"{one.name} shows a and b, and the warning", lambda: both(one.now()), real(4 * HEARTBEAT_S) + PATIENCE)
    net.step("b stops, and the warning ends")
    b.stop()
    for one in (a, c):
        net.wait(f"{one.name} shows a, and no b and no warning",
                 lambda: one.now().status(a) == "available" and not one.now().entries(b) and not one.now().warnings,
                 real(STALE_S) + PATIENCE)


@scenario(10, "servers with another version of the protocol", 25)
def other_protocol(net):
    a, b = net.server("server-a"), net.server("server-b")
    net.link(a, b)
    # One answers with a message of its version, the other one refuses ours, as this program does.
    newer, _ = counter(net, a, "newer", "2")
    refusing, _ = counter(net, a, "refusing", "refuse")
    b.start()
    a.start(peers=[newer, refusing, b])
    net.step("both are reported, and the exchange with b goes on")
    for address in (newer, refusing):
        wait_for_log(net, a, f"cannot send to {address}: a dashboard with an incompatible version")
    net.wait_for_all([a, b])
    b.start_service("wiki")
    net.wait("a shows the new service of b", lambda: a.now().services(b) == ["gallery", "wiki"])
    a.start_service("notes")
    net.wait("b shows the new service of a", lambda: b.now().services(a) == ["gallery", "notes"])
    net.step("the form says it too")
    for address in (newer, refusing):
        code = a.add(address)
        expect(code == "incompatible", f"the form says {code} about {address}")
    expect("has a version that this one does not understand" in a.open_page("?add=incompatible"), "the page does not say what is wrong")
    net.step("a message of another version is refused, and nothing of it is used")
    stranger = {"id": "e" * 32, "time": 1, "url": "http://stranger.example.lan", "name": "stranger", "services": []}
    status, answer = a.exchange({"protocol": 2, "from": "e" * 32, "servers": [stranger]})
    expect(status == 409 and answer.get("supported") == [1], f"a answered {status} {answer}")
    wait_for_rises(net, a, b, 1)
    for one in (a, b):
        never(one, "a server with another version", lambda page: len(page.servers) > 2)


# Every line that a server without problems may log.
GOOD_LINES = re.compile(r"hereabouts \d+\.\d+\.\d+(?:-rc\.\d+)?|WARNING: THIS IS A TEST\. .*|listening on port 8080"
                        r"|services found: \d+|exchanges lists with (?P<reached>\S+)")
UNREACHABLE = re.compile(r"cannot send to (?P<address>\S+): unreachable: .*")


@scenario(11, "the same PEERS on every server, with its own address in it", 30)
def same_peers(net):
    # Its own address also under a name that a does not know as its own, so that it has to find out.
    alias = "other-name.server-a.example.lan"
    a = net.server("server-a", other_names=[alias])
    b, c = net.server("server-b"), net.server("server-c")
    net.link(a, b, c)
    peers = [a, b, c, f"http://{alias}:8080"]
    for server in (a, b, c):
        server.start(peers=peers)
    net.wait_for_all([a, b, c])
    net.step("nothing goes wrong during the next heartbeats")
    for one, other in ((a, b), (b, c), (c, a)):
        wait_for_rises(net, one, other, 3)
    for server in (a, b, c):
        lines = server.log().splitlines()
        own = [server.url] + ([peers[3]] if server is a else [])
        for at, line in enumerate(lines):
            expect(not any(address in line for address in own), f"{server.name} logs something about its own address: {line}")
            if GOOD_LINES.fullmatch(line):
                continue
            # The first ones to start do not find the others yet. Then they have to find them later, and
            # that has to stay so.
            missing = UNREACHABLE.fullmatch(line)
            later = [good["reached"] for good in map(GOOD_LINES.fullmatch, lines[at:]) if good]
            earlier = [good["reached"] for good in map(GOOD_LINES.fullmatch, lines[:at]) if good]
            expect(missing and missing["address"] in later and missing["address"] not in earlier, f"{server.name} logs: {line}")
    net.wait_for_all([a, b, c])


# The 30 seconds that a change has to last are 7.5 real ones. That is enough to replace a container, also on
# a slow machine. At the usual factor they would be half a second, and every deployment longer than that.
DEPLOYMENT_SPEEDUP = 4


@scenario(12, "a deployment that is shorter than 30 seconds", 35)
def deployment(net):
    a, b, c = (net.server(name) for name in ("server-a", "server-b", "server-c"))
    net.link(a, b, c)
    for server, peers in ((c, []), (b, [c]), (a, [b])):
        server.start(peers=peers, speedup=DEPLOYMENT_SPEEDUP)
    net.wait_for_all([a, b, c])
    net.step("the gallery of a is replaced")
    began = time.monotonic()
    a.stop_service("gallery")
    net.wait("a shows on its own page that the gallery is gone", lambda: a.now().services(a) == [])
    # Now everybody gets a message from a, and it must not say that the gallery is gone.
    a.open_page()
    a.start_service("gallery")
    net.wait("a shows the gallery again", lambda: a.now().services(a) == ["gallery"])
    took = time.monotonic() - began
    expect(took < real(SETTLED_S, DEPLOYMENT_SPEEDUP), f"the deployment took {took:.1f} s, so this machine is too slow for this test")
    net.step("a change that lasts is the next thing that the others see")
    a.start_service("wiki")
    for one in (b, c):
        net.wait(f"{one.name} shows the new service of a", lambda: one.now().services(a) == ["gallery", "wiki"])
        seen = []
        for page in one.pages():
            if page.services(a) is not None and page.services(a) not in seen:
                seen.append(page.services(a))
        expect(seen == [["gallery"], ["gallery", "wiki"]], f"{one.name} showed these services of a: {seen}")
        never(one, "a service of a that does not run", lambda page: page.states(a) - {"running"})


@scenario(13, "through nginx-proxy, with a certificate and a redirect", 40)
def through_nginx_proxy(net):
    # On port 80, so the name belongs to the proxy and not to the dashboard.
    a, b = net.server("server-a", port=80), net.server("server-b")
    net.link(a, b)
    net.container("proxy", "--network", a.prefix, "--network-alias", a.host,
                  "--volume", f"{a.prefix}-docker:/shared", "--env", "DOCKER_HOST=unix:///shared/docker.sock",
                  "--entrypoint", "sh", NGINX_PROXY, "-c",
                  f"mkdir -p /etc/nginx/certs && openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN={a.host} -addext subjectAltName=DNS:{a.host}"
                  f" -keyout /etc/nginx/certs/{a.host}.key -out /etc/nginx/certs/{a.host}.crt"
                  " && exec /app/docker-entrypoint.sh forego start -r", labels=("--label", a.label))
    b.start()
    a.start()

    def add_when_ready():
        # Until nginx-proxy has seen the dashboard it answers with an error, and before that not at all.
        code = b.add(a.host)
        return None if code in ("unreachable", "not-a-dashboard") else code

    net.step("the certificate brings a redirect, and the page of b says what to do")
    code = net.wait("nginx-proxy answers for a", add_when_ready)
    expect(code == "redirect", f"the form says {code}")
    expect("Set HTTPS_METHOD=noredirect on the container of that dashboard" in b.open_page(f"?add={code}"), "the page does not say what to set")
    expect(not b.now().entries(a), "b shows a, although nothing can come through")
    net.step("with HTTPS_METHOD=noredirect it works")
    a.start(env=["HTTPS_METHOD=noredirect"])

    def add_without_redirect():
        # Until nginx-proxy has seen the new container, it still answers for the old one.
        code = add_when_ready()
        return None if code == "redirect" else code

    code = net.wait("nginx-proxy lets b through", add_without_redirect)
    if code == "not-ready":
        code = net.wait("a has read its services", lambda: (now := b.add(a.host)) != "not-ready" and now)
    expect(code == "added", f"the form says {code}")
    net.wait_for_all([a, b])
    a.start_service("notes")
    net.wait("b shows the new service of a", lambda: b.now().services(a) == ["gallery", "notes"])
    b.start_service("wiki")
    net.wait("a shows the new service of b", lambda: a.now().services(b) == ["gallery", "wiki"])


@scenario(14, "a server starts with a clock that is a day behind", 20)
def clock_behind(net):
    a, b = net.server("server-a"), net.server("server-b")
    net.link(a, b)
    # Time passes as always, so there is no heartbeat for 5 minutes that could help.
    b.start(speedup=None)
    a.start(peers=[b], speedup=None)
    net.wait_for_all([a, b])
    net.step("a starts again, a day behind and with another service")
    a.stop()
    a.start_service("notes")
    before = time.time() * 1000
    began = time.monotonic()
    a.start(peers=[b], speedup=None, clock_offset=-86400)
    net.wait("b shows the new service of a", lambda: b.now().services(a) == ["gallery", "notes"], 20)
    took = time.monotonic() - began
    expect(took < HEARTBEAT_S / 2, f"it took {took:.0f} s, so a heartbeat may have helped")
    _, answer = b.exchange({"protocol": 1, "from": "0" * 32, "servers": []})
    sent = next(entry["time"] for entry in answer["servers"] if entry["id"] == a.id)
    expect(sent < before, "the entry of a has a time after its start, so its clock was not behind")
    for one in (a, b):
        never(one, "a warning", lambda page: page.complaints)
        never(one, "a server twice", lambda page: len(page.entries(a)) > 1)
