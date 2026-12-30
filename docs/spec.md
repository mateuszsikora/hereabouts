# hereabouts: specification

What the program does and why. How it is built, and which parts exist already, is in [PLAN.md](PLAN.md). The reasons behind the larger decisions are in [ADR/](ADR/).

This document describes version 1. When an issue and this document disagree, this document wins.

## 1. Overview

### 1.1 What it is

hereabouts is a dashboard for services behind nginx-proxy on a few servers in one local network. It runs as one container on each server. You give it the address of one other dashboard, and every dashboard then shows all services in the network, grouped by server.

A chain a → b → c is enough: the servers tell each other about the rest. It is also enough that one of two servers can reach the other.

### 1.2 What version 1 covers

- Services behind nginx-proxy, also several in one container with `VIRTUAL_HOST_MULTIPORTS`.
- A trusted local network, without a login.
- Dashboards talk to each other over plain HTTP. Links to services may be `https`.

### 1.3 Out of scope

- exposure to the internet;
- Traefik and Caddy;
- Bonjour;
- links to things that are not containers;
- custom icons and widgets;
- managing containers;
- 32-bit ARM, because Blood does not support it.

### 1.4 Known limitations

- A link works only if the browser can reach the service.
- When the only server between two others fails, the servers behind it look dead.
- A server that lost power looks alive for about 15 minutes, then the page says when it was last seen. Through intermediaries the news can take 5 minutes more per hop.
- The container must be able to resolve the names of the other dashboards. `.local` names do not work, and Compose sometimes needs `dns:`.
- Dashboards reach each other over IPv4 only.
- Links are wrong when nginx-proxy listens on a port other than 80 and 443, also when only one container or host has such an external port.
- Anyone on the local network can add a fake server or replace an entry. This is accepted in a trusted network.
- The container needs `docker.sock` and runs as root, like nginx-proxy (§9.3).

### 1.5 Words

| Word | Meaning |
|---|---|
| server | one machine with one dashboard |
| entry | what one server says about itself (§4.2) |
| owner | the server that an entry describes; only the owner changes it |
| rise | an entry with a higher `time` than the one we have for the same ID |
| current list | the services that Docker reports now (§2.8) |
| settled list | the services that other servers are told about (§2.8) |
| manual address | an address of a dashboard that somebody added in the page |
| learned address | an address of a dashboard that came from another server's entry |

## 2. Services

### 2.1 Variables and labels that count

These are read from the container of the service:

| On the container | Effect |
|---|---|
| `VIRTUAL_HOST` | one address per name, separated by commas; spaces around names and empty names are dropped |
| `VIRTUAL_PATH` | added to every address; `/` and empty add nothing |
| `LETSENCRYPT_HOST` | `https` for the names listed in it |
| `CERT_NAME` | `https` for all names of the container |
| `HTTPS_METHOD=nohttps` | `http`, whatever else would say `https` |
| `VIRTUAL_HOST_MULTIPORTS` | YAML or JSON with host → path → settings; one address per host and path. It replaces `VIRTUAL_HOST` and `VIRTUAL_PATH` completely |
| label `hereabouts.hide=true` | the container is ignored |
| label `hereabouts.name=…` | the name on the list |

- Without any of these, the scheme is `DEFAULT_SCHEME` (§8.1).
- `VIRTUAL_PROTO` is ignored: it is the protocol between the proxy and the container.
- A container without `VIRTUAL_HOST` and `VIRTUAL_HOST_MULTIPORTS` is not a service.
- Containers with the label `hereabouts.dashboard=true` are ignored. Our own image carries it, so a dashboard never lists itself.

For `VIRTUAL_HOST_MULTIPORTS` the behaviour of nginx-proxy 1.11.9 decides: an address that works there is on the list.

- A host without anything under it has the path `/`. A path without settings is valid, and the settings (`port`, `proto`, `dest`) do not matter for a link.
- Only a key that starts with `/` or `~` is a path. Everything else under a host is ignored, such as `external_http_port` and `external_https_port`. A host that has only such keys has no address, because nginx-proxy answers 404 for it.
- Hosts and paths are text, also when YAML has another type for the word, such as `on` or `1`.
- YAML aliases (`*name`) and merge keys (`<<`, with one map or a list of them) are resolved. What is written out wins over what is merged, and in a list the first map wins. An alias that is a key itself needs a space before the colon (`*name :`).
- Of several YAML documents the first one counts.
- A key that is there twice costs only the map around it, as in nginx-proxy: a path twice loses its host, a setting twice loses its path, and a host twice loses everything.
- When the value cannot be read, the container is not shown, and the log has one warning with its name, but not the value. There is no fallback to `VIRTUAL_HOST`, because nginx-proxy has none either. This covers broken YAML, a value without the name of any host, and anything but a map where hosts, paths, settings or merged maps belong. One such mistake costs the whole value, even where nginx-proxy keeps the hosts in front of it.
- The work is limited, because a few lines with aliases can stand for gigabytes. A value above 128 KiB, with which Linux starts no program, or one that stands for more than 1 MiB counts as one that cannot be read. Every key, address and map in it counts 100 bytes and its text, so a few thousand addresses fit.

A service has links (`urls`) and patterns (`patterns`). A pattern is an address that cannot be a link:

- a wildcard, such as `*.example.lan` or `www.example.*`;
- a regular expression, which starts with `~`;
- an address whose path cannot be the path of a link: a regular expression such as `~^/api`, a path without `/` in front, or one with a space or another character that a URL does not allow;
- a name that is not a host name. A host name has letters, digits, `-`, `.` and `_`, starts with a letter or a digit, and has no two dots in a row. `_` is allowed because browsers open such names and Compose makes them.

### 2.2 State

| Docker | Ours |
|---|---|
| running, health `healthy` / `unhealthy` / `starting` | `healthy` / `unhealthy` / `starting` |
| running, no healthcheck | `running` |
| `restarting`, `created` | `starting` |
| `paused`, `exited`, `dead`, `removing` | `stopped` |

A stopped container stays on the list until it is removed.

There is one more state, `unknown`, for the services of a dead server (§6.1).

### 2.3 A service is a set of addresses, not a container

- Containers with exactly the same set of addresses are one service. This covers scaling and the moment when a new container replaces an old one.
- Its state is the best one, in this order: `healthy`, `running`, `starting`, `unhealthy`, `stopped`.
- Its name is the alphabetically first of the containers' names, whatever their state. Otherwise the name would jump during a deployment.
- Hidden containers are dropped **before** merging.
- Sets that overlap only partly stay two services.

### 2.4 Name

1. The label `hereabouts.name`;
2. otherwise the Compose service, from the label `com.docker.compose.service`;
3. otherwise the container name without the leading `/`.

When a Compose name appears twice on one server (two projects with a `web`), those services become `<project>/<service>`. The project comes from the label `com.docker.compose.project`. Repetitions are looked for **after** merging, so that scaling does not add a prefix.

### 2.5 Order

Services are sorted by name, then by first address. Names are compared without regard to the case of A to Z, here and in §2.3; only when they are equal that way does case decide. `urls` and `patterns` are sorted, without repetitions. The same containers always give exactly the same list, whatever order Docker returns them in, because lists are compared (§2.8).

### 2.6 Secrets

Environment variables that are not in the table of §2.1 never leave the function that reads them: not in the result, not in the log, not in an error. They often contain passwords.

### 2.7 Reading and following Docker

- The program reads all containers, stopped ones included. A container that disappears while the list is being read is skipped; that is not an error.
- It follows Docker's events about containers. An event only means "read the list again".
- Every 5 minutes it reads the whole list anyway, in case an event was lost.
- After a break it connects again, first after 1 second, then with growing pauses up to 30 seconds. After every reconnection it reads the whole list.
- The log has one line when Docker goes away and one when it comes back, not one per attempt.
- While Docker is away the last list stays, the page shows a warning (§7.2), and nothing counts as a change.
- Docker is away from the moment when the events end or a reading fails, until the events are followed again and the list has been read.
- Something in front of the socket may give the list but refuse the events. Then the list is read at the start and every 5 minutes. A change that is found this way counts like any other (§2.8), and the warning stays, because the list may be out of date.

### 2.8 Current list and settled list

- The **current list** is what Docker says now. Our own page shows it.
- The **settled list** is what other servers get. The exchange uses only this one.

A normal deployment takes a service down and up within seconds. Nobody else needs to know, so a change has to last before it is told to others:

- A change of the current list starts a wait of **30 seconds**. Every further change starts the 30 seconds again.
- The wait never lasts longer than **2 minutes** from the first change. Then the current list becomes the settled one, whatever is going on.
- When the wait ends and the current list equals the settled one, nothing happened: nobody is told.
- The first list after start is settled at once.
- While waiting, others still get the last settled list.
- A change that comes exactly when a wait ends, or later, does not belong to it: the list from before the change is settled, and a new wait starts.
- A wait goes on while Docker is away. The change was seen before, so it is told when its time is over, and the 2 minutes hold in any case. What is different after Docker came back is a new change.

```
 0 s   container stopped        → wait
 3 s   new container starts     → wait again
12 s   healthy                  → wait again
42 s   quiet, same list as before the deployment → nothing is sent
```

## 3. Exchange: which entry wins

### 3.1 Handling entries

- An entry of another server is stored and passed on as **raw JSON, byte for byte**, with fields we do not know. Decoding it into a structure and encoding it again would lose fields that a newer version added.
- An entry without a valid `id`, `time` or `url` (§4.2) is dropped.
- A mistake in any other field does not stop the entry from being passed on. Only the bad service or link is left out on our page.
- A change of the rules for `id`, `time` or `url` therefore needs a new `protocol` number. Otherwise older servers would silently drop new entries.
- An entry above 64 KiB is dropped. The rest of the message is used. An entry that is nested too deep is the one exception: it costs the whole message (§4.4).

### 3.2 Which version wins

- Higher `time` wins.
- Same `time`, different content: the raw bytes are compared, the greater wins. Then all servers arrive at the same result.
- `time` is compared **only** with an earlier `time` of the same ID, never with our clock or with another server's.

### 3.3 Our own time

Our own `time` is the current time in milliseconds, or the last one plus 1 if that is higher. It never goes back.

### 3.4 Our own entry comes back

An entry with **our** ID can arrive that we did not send: with a higher `time`, or with the same `time` and different content. There are two explanations. Either we restarted with a clock that went back, or another server has the same ID, for example because of a cloned SD card.

| When | What we do |
|---|---|
| same `url`, within 15 minutes of our start | take over only the `time`, never the services, and send our entry again |
| a different `url`, or later than 15 minutes after our start | conflict: draw a new ID, store it, log an error, show a warning |

- Sending again and drawing an ID happen at most once a minute, so no loop can arise.
- After the change the old ID is an ordinary foreign entry. The server no longer reacts to it as its own.
- An older entry of ours (lower `time`) that a neighbour still has is normal and is ignored.
- The answer to the message that showed the conflict has the new ID already. The file gets it within seconds.
- Until we have published an entry since our start, there is nothing to compare with: only the `time` is taken over from an entry with the same `url`, however long ago the start was, and one with a different `url` is ignored.
- One more case is always a conflict: an answer whose writer has our ID and a different `url` (§5.4).
- Two servers with the same ID that only know a third one learn of each other through that one, because it also sends to the address that the ID had until then (§5.3). For that it has to reach one of the two. When it reaches neither, nobody notices the conflict.

### 3.5 Two IDs with the same address

This is what remains after a server lost its file: same address, new ID. Addresses are compared in canonical form (§8.3).

- The one whose `time` rose last is shown. The other is hidden and not passed on.
- When both appeared at the same moment, the lower ID wins until the next rise.
- The rule also covers our own entry against a foreign one. That is the server that lost its file and sees its former self. A server never hides its own entry.
- **Two live servers** with one address are recognised when, since we knew both, each of them rose at least twice, with at least 5 minutes between its first and last rise. The first sight does not count. Then both are shown and passed on, with a warning.
- The warning ends when one of them has not risen for 15 minutes. Then the normal rule applies again.

### 3.6 What counts as a change of content

The content of an entry changed when its `name`, `url`, `services` or `truncated` changed. A new `time` alone is not a change, and neither is a change in fields we do not know. An entry that we see for the first time is new content. This decides whether an entry is passed on at once (§5.1).

## 4. Format

### 4.1 Message

Two servers tell each other everything they know in one request, `POST /api/v1/exchange`. The request and the answer have the same shape:

```json
{
  "protocol": 1,
  "from": "7f3c0a5e9b1d4c628f70a1b2c3d4e5f6",
  "servers": [
    {
      "id": "7f3c0a5e9b1d4c628f70a1b2c3d4e5f6",
      "time": 1798459200000,
      "name": "server-a",
      "url": "http://dashboard.server-a.example.lan",
      "services": [
        { "name": "gallery", "urls": ["http://gallery.example.lan"], "state": "healthy" }
      ]
    }
  ]
}
```

- The text is UTF-8. `protocol` is the version of the format; this document describes version 1. Dashboards with the same `protocol` work together, whatever their own versions are.
- `from` is the ID of whoever wrote the message, in the form of §4.2.
- `servers` has the writer's own entry with the settled list (§2.8), and every entry that is to be passed on: those of servers that are not dead (§6.1) and not hidden (§3.5).
- The answer always includes the entry of the server that asked, if we know it, even when we consider it dead. That is how a server with a wrong clock learns its last `time`.
- As long as Docker has not answered since the start, there is no settled list. The message then has no entry of the writer, and everything else as usual. An empty or missing list of services would look like a change to the others. They keep what they know, and without a rise the server becomes stale and dead for them (§6.1) until Docker answers ([ADR 0011](ADR/0011-no-entry-before-the-first-list.md)).
- Without `SERVER_NAME` the entry also waits until the first attempt to read the name from Docker has ended (§8.1), so that others do not see the name change right after a start. When that attempt fails, the entry goes out with the host of the address as its name.
- An answer without the entry of its writer is as valid as any other. Only when its `from` is our own ID does something stay open, namely whether we asked ourselves (§5.4).
- The order of `servers` means nothing. That an entry is missing means nothing either: it may not have fit (§4.4).
- Unknown fields are ignored in the message and kept in the entries (§3.1).

### 4.2 Entry

| Field | Required | Content |
|---|---|---|
| `id` | yes | 32 lowercase hexadecimal digits |
| `time` | yes | a whole number of milliseconds since 1970, at most 2^53 |
| `url` | yes | the address of the dashboard, starting with `http://` and otherwise valid by the rules of §8.3. The missing `http://` that is added to a typed address is not added here: such an entry is dropped |
| `name` | no | the name of the server |
| `services` | no | a list of services |
| `truncated` | no | `true` when the list of services is not complete (§4.4) |

A service has `name`, `urls`, `state` (§2.2) and, only when there are any, `patterns`.

"Not required" is about receiving: such an entry is still stored and passed on. Our own entry always has `name` and `services`.

`name` and `state` of a service are texts, `urls` and `patterns` lists of texts. A service without `name`, `urls` or a known `state`, and a link that starts with neither `http://` nor `https://`, are left out on the page and stay in the entry.

### 4.3 Receiving

The answer to a message is `200` with our own message, as `application/json`. Everything else is refused, and nothing of it is merged. A refusal has a JSON object with `error`, a text for people, except for `413` and `408`.

| Status | When |
|---|---|
| `415` | `Content-Type` is not `application/json`; a parameter such as `charset` is ignored. This also keeps forms on other web pages from sending messages |
| `413` | the body is above 512 KiB |
| `408` | the request is not complete after 5 seconds (§4.4); the connection is closed |
| `409` | a `protocol` we do not support, with `{"error": "unsupported protocol", "supported": [1]}`. Then nothing else of the message is looked at, because another version may differ in everything |
| `400` | anything else that is not our JSON, for example without `from` or `servers`, or with a `from` that is not an ID |

- One bad entry does not make the message bad (§3.1), with one exception: a message that is nested deeper than 128 levels (§4.4) is not JSON for us, and an entry in it can be the cause.
- We merge first and then build the answer, so that the answer already has the result.

### 4.4 Limits

Sizes count bytes, not characters.

- **512 KiB** for a request and the same for an answer. nginx allows 1 MB by default.
- **64 KiB** for one entry. When our own is larger, services are removed from the end of the alphabet until it fits, and `"truncated": true` is added. Our page still has the whole list and shows the error "too many services". Others see that the list is not complete.
- **128 levels** of nested objects and lists for a message, where its outermost object is the first level. So an entry has 126 levels at most, counted from its own object. A deeper message is refused as a whole with `400`, and as an answer it is not a valid one (§4.5). Nobody may write a deeper entry, and an implementation that can read one drops it and does not pass it on: its messages would be refused by the others. The entries of §4.2 need 4 levels; the rest is room for later fields.
- When the whole list does not fit, entries of **other** servers are left out. First come the entries with new content (§3.6), then the rest in turn: each message to a given server starts where the last one to that server ended. So no entry is left out for good, as long as the turn is kept.
- "New" means that no message of ours to that server had this content yet. An entry that was not passed on for a while, because it was dead or hidden, is not new when it comes back with the same content. The oldest news come first. The turn goes by ID and begins again after the highest one. An entry that does not fit ends the message, so that smaller ones do not overtake it for ever.
- Requests and answers to one server share its turn. A request without a valid answer does not count. When another server answers than the one that the request was made for, the entries count as sent to the one that answered, and its turn stays where it was.
- Of servers whose entry we do not have, only the 100 that we heard from last keep their turn. For any other of them it begins again, and so does the line in the log.
- The log has one line when messages to a server begin to be too large, not one per message.
- Our own entry and the entry of the receiver are always in.
- **5 seconds** for a whole request, from connecting to the last byte. Whoever sends gives up then, and whoever receives closes the connection when a request is not complete by then.

### 4.5 Outcome of a request

Requests always go over `http://`. Redirects are not followed. The outcome is one of these:

| Outcome | When |
|---|---|
| `ok(from)` | a valid answer |
| `redirects_to_https` | a 3xx with a `Location` that starts with `https://` |
| `incompatible_version` | `409`, or an answer with another `protocol` |
| `not_a_dashboard` | any other answer that is not ours |
| `unreachable(reason)` | the name does not resolve, no connection, or too slow |

- A valid answer has the status `200` and is a message (§4.1). Its `Content-Type` does not matter.
- "Too slow" is 5 seconds (§4.4). A connection that breaks before the answer is complete counts as unreachable too. When the resolver of the machine itself needs longer than 5 seconds, the outcome comes as late as its answer.
- The entries of a valid answer are merged like those of a request, but its `from` can also show a cloned server (§3.4).
- A server with another version is only reported; the exchange with everybody else goes on.

### 4.6 Trying it by hand

This asks a dashboard for everything it knows and tells it nothing:

```sh
curl -s http://dashboard.server-a.example.lan/api/v1/exchange \
  -H 'Content-Type: application/json' \
  -d '{"protocol":1,"from":"00000000000000000000000000000000","servers":[]}'
```

When the list does not fit into one message (§4.4), asking again brings the next part.

## 5. Sending

### 5.1 When we send

| Event | When we send |
|---|---|
| start | at once |
| our settled list changed (§2.8) | at once; the 30 seconds were already waited |
| an entry of another server arrived with new content (§3.6) | at once, to everyone else |
| heartbeat | every 5 minutes |
| someone opened the page (`GET /`) | at once, but not more often than every 10 seconds |

- At start, on our own change, on a heartbeat and when the page is opened, our `time` is set to now before sending (§3.3).
- `GET /api/v1/servers` does not send anything. Otherwise every pinned tab would make all servers talk all the time.
- An entry that has only a newer `time` is not passed on at once, but with the next message. The same holds for a change in fields we do not know. So no message can circle for ever.
- Being asked is no reason to send.
- Changes that arrive while a round is running are collected into **one** further round.
- To one server there is never more than one request at a time, as far as we know which addresses belong to it. §5.3 has the exceptions, and the form of §7.5 is one more: it asks at once, also during a round.

### 5.2 Where we send

- To the addresses from `PEERS`, the manual ones, and those of all known servers, dead ones included. Our own is left out, and so are repetitions (canonical form, §8.3).
- All requests of a round run at the same time. A dead server does not delay the others.
- A dead address is tried with every heartbeat, and in between only after a message of its server. The log has one line when its outcome changes, not one per attempt.
- An address is dead when its last request had another outcome than `ok` (§4.5). Without a message of its server it is tried at most once from one heartbeat to the next. The start counts as a heartbeat.
- A valid message from a server shows that it runs, and allows one more try before the next heartbeat. So our changes reach it at once, also when it started after us. When the server has several addresses, each of them gets one more try (§5.3). The message is still no reason to send (§5.1): the try waits for a round that starts for another reason. An answer to a request of ours is not such a message.
- When only one of two servers can reach the other, the one that cannot therefore tries more often than with every heartbeat, but at most once more for every message.
- For the log, being unreachable for another reason is not another outcome: a machine that is off gives several of them. `debug` shows the last one (§8.8).

### 5.3 One server with several addresses

An example is an IP address typed by hand and the name from the entry.

- `from` in the answer tells which server is behind an address. A server with several addresses gets one request per round, as soon as we know that they belong to it. The exceptions are a dead address at which it answers again and the address that it has just left, see below.
- We use the address that worked last. "Worked" means that **the expected ID** answered.
- When it does not work, we try the others in the same round, each at most once.
- When another ID answers, because the router gave the IP address to another machine, the address now belongs to that ID. For the former one we try its other addresses at once.
- A dead address does not belong to anybody for sure. When its server is reached at another one, the dead address is still tried with every heartbeat, with a request of its own, because another server may have it now. When the same server answers there again, it gets two requests in that round.
- When the entry of a server we know arrives with another address, the next round also goes once to the address that it gave until then, with a request of its own ([ADR 0013](ADR/0013-ask-the-old-address-once.md)). Two servers with the same ID would otherwise replace each other's entry with every heartbeat, and neither would ever hear of the other (§3.4). Whoever is still at the old address gets the new entry and decides. A server that really moved is not there any more, or knows the entry as its own. The old address is left out when it is dead, when another server or we ourselves answered there last, and when it is in a list anyway (§5.2). It does not become a known address again, so one that was removed with `forget` does not come back.
- A server can begin to give an address at which another one answered last. That answer no longer counts: until somebody answers there again, the address is one of the server that gives it, like one that was never tried. This does not make a dead address due earlier (§5.2), nor one at which we ourselves answered (§5.4).
- A server can give an address as its own in its entry although another server answers there, for example after a mistake in DNS. The address belongs to the one that answers, but that one is asked there only when it has no other address that works. In addition, once an hour the message for it goes there instead, to see whether the first server has its address back.

### 5.4 Our own address in the list

- `PEERS` may contain our own address, also as an IP address, so that every server can have the same configuration.
- When the answer comes from ourselves, we skip the address without a line in the log. We check it again once an hour, because an IP address can move to another machine.
- The answer comes from ourselves when `from` is our ID, the entry of that ID in it has our `url`, and its `time` is not higher than ours.
- Our ID in `from` with a **different** `url` is always a cloned server, also with a lower `time`. This is the conflict of §3.4. An old entry of ours that a neighbour returns does not count, because then `from` is the neighbour's ID.
- Our ID in `from` **without** an entry of that ID decides nothing. It can be ourselves before our first entry (§4.1), or a cloned server before its own. There is no conflict and no line in the log, and the address is not skipped for an hour but tried again in the next round. Once the entry is there, the answer shows which of the two it is.

## 6. Availability

### 6.1 States of a server

All ages are measured with **our** monotonic clock, from the moment we saw the last rise. A Raspberry Pi that corrects a wrong date must not declare every server dead.

| State | Condition | Effect |
|---|---|---|
| available | a rise within the last hour | shown and passed on |
| stale | available, but no rise for 15 minutes | as above, and the page says when it was last seen |
| dead | no rise for an hour | greyed out, not passed on, except to its owner |
| removed | no rise for 7 days | forgotten, together with its learned address |

- Seeing an entry for the first time counts as a rise.
- Only a rise counts. Hearing the same version again from another neighbour does not.
- Services of a dead server are shown with the state `unknown`.
- A dead entry is not passed on, because two servers would otherwise keep a removed one alive between themselves for ever.

## 7. Page

### 7.1 Servers and services

```
server-a
  ● gallery       healthy   gallery.example.lan
server-b  you are here
  ● zigbee        running   zigbee.server-b.example.lan
server-c  offline, last seen 2 h ago
  ○ notes         unknown   notes.example.lan

[ address of another dashboard        ] [Add]
```

- Servers are sorted by name, and the order is the same on every dashboard. Our own server is only marked, not moved to the top.
- Names are compared as in §2.5. Servers with the same name, such as two `raspberrypi`, are sorted by ID and show the host of their address next to the name, with its port when it has one. When the address is the same too (§3.5), the first 8 digits of the ID follow.
- The heading of a group is a link to that server's dashboard.
- A server without a rise for 15 minutes says "last seen 17 min ago". A dead one is greyed out and says "offline", and its services are `unknown`. The links stay.
- The state is always written as text, never shown by colour alone.
- Every address of a service is a link. The text is the address without the scheme, and the accessible name contains the name of the service. A pattern is shown as text, without a link.
- There is no "remove" button. `forget` is for cleaning up (§8.8).
- The full directory and its links work without JavaScript. Refresh (§7.4) and interactive features of individual designs need JavaScript.
- It is light or dark, following the system unless the visitor chose one (§7.8), and readable at 320 px width without scrolling sideways.
- Every design (§7.8) follows these rules. The sketch above is about the content, not the look.

### 7.2 Messages and warnings

- Docker does not answer: the last list stays, with a warning above it. When there was no list yet, the page says so instead of "no services".
- An empty list says how to make a service appear: `VIRTUAL_HOST` on a container.
- A truncated list says that it is not complete. Our own page shows the error "too many services", with how many are missing for the others (§4.4).
- Two live servers with one address (§3.5), and a conflict of IDs (§3.4): each warning says what to do about it.
- The file cannot be written (§8.6): a warning.

### 7.3 Safety

- Names and addresses come from container labels and from other machines. They are treated as hostile, in the HTML and in the script.
- Only `http` and `https` links are ever rendered.
- The page makes no requests to other hosts: no fonts, no CDN, no images from outside. The font comes from the dashboard itself.
- `Content-Security-Policy` allows only our own style, scripts, font and requests, and has `frame-ancestors 'none'`.
- The page and the API have `X-Content-Type-Options: nosniff` and `Cache-Control: no-store`. Only the font may be kept by the browser, for a day.
- **Never `Referrer-Policy: no-referrer`.** With it, browsers send `Origin: null` with the form, and adding a server would stop working (§7.6).

### 7.4 Refresh and the page's API

- A small script asks `GET /api/v1/servers` every 10 seconds and updates the list.
- It stops while the tab is hidden and refreshes at once when the tab is shown again.
- When the server does not answer, the list stays and the page says that it is not up to date.
- The refresh does not clear the address field while someone is typing.
- `GET /api/v1/servers` never starts an exchange with other servers (§5.1).

```json
{
  "servers": [
    {
      "id": "7f3c0a5e9b1d4c628f70a1b2c3d4e5f6",
      "name": "server-a",
      "url": "http://dashboard.server-a.example.lan",
      "self": true,
      "status": "available",
      "last_seen_seconds": 0,
      "truncated": false,
      "services": [
        { "name": "gallery", "urls": ["http://gallery.example.lan"], "state": "healthy" }
      ]
    }
  ],
  "warnings": []
}
```

`servers` has the order of the page (§7.1). `distinction` is there only when another server has the same name, and is the text that the page shows next to it. `status` is `available`, `stale` or `dead` (§6.1). `patterns` is left out of a service when it is empty. `services` is left out while nobody knows them, because Docker has not answered since the start; an empty list means that there are none (§7.2). `warnings` is a list of texts, each one as the page shows it (§7.2).

### 7.5 Adding an address

`POST /peers` is a normal form with one field, `address`. It works without JavaScript.

1. The address is brought to the canonical form (§8.3).
2. One exchange is sent to it, and its outcome is waited for, 5 seconds at most (§4.5 has the one case that takes longer).
3. On success the address is stored as a manual address (§8.4).
4. The answer is `303` to `/?add=<code>`, so that a reload does not send the form again.

| Code | Text on the page, in short |
|---|---|
| `added` | Added. If its services are missing here, they appear as soon as that dashboard has read them from Docker. |
| `self` | This is the dashboard you are looking at. (Nothing is stored.) |
| `invalid` | This is not an address. Shows an example. |
| `https` | Dashboards talk over `http://`. |
| `not-a-dashboard` | Something answers there, but it is not hereabouts. |
| `unreachable` | No connection. If that server can reach this one, add this address over there instead. |
| `redirect` | The address redirects to `https`. Set `HTTPS_METHOD=noredirect` on that dashboard. |
| `incompatible` | That dashboard has a version that this one does not understand. |
| `not-ready` | The dashboard there is not ready, for example because it has not read its services from Docker yet. Try again in a moment. (Nothing is stored.) |

- An unknown code shows nothing. The page never repeats text from the URL, so a prepared link cannot put words on it.
- Only `added` stores the address.
- "Self" is recognised as in §5.4. When the answer has our ID and decides nothing there, usually because it has no entry of that ID, the code is `not-ready`. Our own address in the canonical form is `self` without a request, because nothing is ever sent to it (§5.2).
- The message stands at the top of the page, above everything that grows with the number of servers. The form is below the list.
- The answer is merged like any other (§4.5), so after `added` the page already shows the servers that came with it. The new one itself can be missing: until it has read its services from Docker, its answer has no entry of its own (§4.1), and an entry can be hidden because of its address (§3.5).
- When the file cannot be written, the code is `added` too, and the page has the warning of §7.2.
- Other requests are answered as usual while the form waits.

### 7.6 Protection of the form

- The `Origin` header must match `Host`. Host and port are compared, without the scheme and without the default ports 80 and 443. So `https://dash.example.lan` and `Host: dash.example.lan` match.
- A missing `Origin` or `Origin: null` is refused with `403`.

There is no login, but a web page somewhere on the internet must not be able to add a server through the visitor's browser.

### 7.7 Map of the design Archipelago

In this design a map stands next to the list, or above it on a narrow screen. It shows the list as a sea chart. A server is an island, a service is a light on it, and the beam of a lighthouse turns on the server that the page comes from.

- It is an extra. Everything on it is in the list too, so it is hidden from screen readers and takes no focus. Without JavaScript, without WebGL 2 or in a browser that does not know the media query `scripting` the list has the whole page.
- It is drawn from the list in the page and asks for nothing itself. It changes when the list changes.
- A light that is on is healthy or running. One that blinks inside a ring is starting, a red diamond is unhealthy, an empty ring is stopped or unknown. A dead server is a grey island.
- The same servers and services give the same islands on every dashboard and after every visit. A new one can move the others.
- The name of an unhealthy service comes before those of other services. A name that would cover another one is left out, and pointing at the light shows it.
- The names of servers come before those of services, and our own comes first. They follow the same rule: one that would cover another one is left out, and pointing at a light of that server shows it. The address that tells two servers with one name apart (§7.1) is left out before a name is, and always on a narrow screen.
- Pointing at a service in the list lights it up on the map, and the other way round. A click on a light opens the first address of the service. Dragging turns the map.
- After 45 seconds without a touch, and in a hidden tab, nothing is drawn any more. With "reduce motion" in the system nothing moves by itself.

### 7.8 Settings

A visitor chooses a theme and a design in the settings, which are on the page in every design.

| Setting | Choices |
|---|---|
| Theme | `system`, which is the default, `light`, `dark` |
| Design | `highlands`, which is the default (§7.9), `archipelago` (§7.7) |

- The choice belongs to one browser and one dashboard. It is in the cookies `hereabouts-theme` and `hereabouts-design` for a year. The names say whose they are, because every program on the same host shares cookies, also on another port. Other visitors and other servers do not see it, and nothing is written to disk.
- `GET /settings?theme=…&design=…` sets the cookies and answers `303` to `/`. What is missing stays as it was.
- The page loads only the files of the chosen design. Those of the others are loaded when somebody chooses them.
- An unknown word, in a cookie or in the address, counts as missing. The page never repeats it.
- With JavaScript a choice holds at once: a theme without a reload, a design with one, and then the settings are still open. Without JavaScript there is a button "Save".
- The page already comes in the chosen theme and design, so nothing flickers while it loads.

### 7.9 Highlands

Highlands shows services as cards or a list. A built-in icon chosen from the service name helps visitors scan the directory. Unrecognised names get a generic icon.

- With JavaScript each server has a station in the landscape. Selecting a station filters the directory. Positions do not indicate physical locations or direct connections.
- Search matches any part of a name or address and the beginning of a state, so `healthy` does not match the state `unhealthy`.
- Needs attention shows stopped, unhealthy and unknown services. Both counts cover all servers matching the search. All services clears the station and attention filters and keeps the search.
- A refresh keeps the search, layout and filters while the selected server remains in the directory.

## 8. Configuration and disk

### 8.1 Environment variables

These are set on the container of the dashboard:

| Variable | Default | Meaning |
|---|---|---|
| `VIRTUAL_HOST` | required unless `SERVER_URL` is set | the address of this dashboard; the first name counts |
| `SERVER_URL` | `http://` + first name of `VIRTUAL_HOST` | when the address differs from `VIRTUAL_HOST` |
| `SERVER_NAME` | the host name of the machine, from `Name` in Docker's `GET /info` | the name on the list |
| `DEFAULT_SCHEME` | `http` | scheme of links to services when certificates are configured outside the containers' variables; `http` or `https` |
| `PEERS` | empty | addresses of other dashboards, separated by commas |

When `SERVER_NAME` is not set and Docker does not answer at start, the host of our address is the name until Docker answers. Other servers get no entry of ours before Docker was asked (§4.1).

### 8.2 Reasons to stop at start

The program stops at start with exit code 1 and a message that says what to change, when:

- neither `VIRTUAL_HOST` nor `SERVER_URL` is set;
- `VIRTUAL_PATH` is set to something other than `/`: the dashboard needs a host name of its own;
- `SERVER_URL` has a path or does not start with `http://`;
- the first name in `VIRTUAL_HOST` is not a host name (§2.1), such as a wildcard or a regular expression, and there is no `SERVER_URL`;
- `DEFAULT_SCHEME` is neither `http` nor `https`;
- an address in `PEERS` is not valid (§8.3).

Some problems with the file on disk are reasons to stop too (§8.6).

### 8.3 Canonical address of a dashboard

Two addresses of dashboards are the same when their canonical forms are equal:

- the host in lowercase, no `:80`, no `/` at the end;
- a missing `http://` is added;
- `https://` is an error that says dashboards talk over `http`;
- a path, a query, a user name or a wildcard is an error.

`http://Dash.example.lan:80/`, `dash.example.lan` and `http://dash.example.lan` are one address.

### 8.4 The file

`/data/state.json`:

```json
{
  "version": 1,
  "id": "7f3c0a5e9b1d4c628f70a1b2c3d4e5f6",
  "manual": ["http://dashboard.server-b.example.lan"],
  "learned": [
    { "id": "91be27d04a6c4f0e8d135b79c2e4f680", "url": "http://dashboard.server-c.example.lan" }
  ]
}
```

- `id` is 128 random bits as 32 lowercase hexadecimal digits, drawn at the first start.
- `manual` holds the addresses added in the page (§7.5). They never expire.
- `learned` holds addresses from other servers' entries. They disappear together with the entry, after 7 days without a sign of life (§6.1). After a restart the 7 days begin again, because the time of the last sign of life is not stored.
- Addresses from `PEERS` are **not** stored: the environment is their source.
- Addresses are in the canonical form (§8.3). Another spelling in a file that somebody edited is accepted and brought to that form.
- An unknown field is ignored, and gone after the next write.

### 8.5 When and how the file is written

- It is written at start and when an address or the ID changes, and at no other time. SD cards wear out.
- A write that failed is not repeated by itself. The next change writes everything, and so does adding the same address once more, or forgetting one that the file still has. The warning is there until a write succeeds, so it says to restart the container after solving the cause.
- A temporary file is written in the same directory, flushed to disk and renamed over the old one, and the directory is flushed. A power cut leaves the old file or the new one, never half of one.

### 8.6 Checks of the file at start

The program does one complete write at every start, including the rename. Trying only the temporary file is not enough: the error for a file that is itself a mount (`EBUSY`) appears only at the rename.

| Situation | What happens |
|---|---|
| `/data/state.json` is a mounted single file | exit with code 1; the message says to mount a directory and shows the right line: `-v hereabouts:/data` |
| `/data/state.json` is a directory (Docker creates one when the file to mount does not exist) | the same, and the message explains where the directory came from |
| the file cannot be read as our JSON | a clear message, the file is renamed to `state.json.corrupt`, the program starts with a new ID |
| `version` is higher than we know | exit with code 1: the file belongs to a newer version |
| any other error when writing, such as a full disk | a warning in the log and on the page; the program goes on |

- "Cannot be read as our JSON" means every file that is not as §8.4 says, for example with an ID or an address that is not valid, and also one that the disk does not give back.
- A mounted single file is a reason to stop also when the write fails earlier for another reason, such as a read-only container. The program finds it in the list of its mounts then.
- A file that cannot be read is never overwritten. When it cannot be renamed, that counts as an error when writing, and the next write tries it again.

### 8.7 Control socket

`forget` and `debug` are separate processes, started with `docker exec`. They cannot see the memory of the running program, so they ask it.

- The program listens on the Unix socket `/run/hereabouts.sock`. The network cannot reach it, not even with `network_mode: host`.
- The socket is in the container, not in the volume, because network file systems often do not support sockets.
- At start the program removes an old socket file first. It is still there after `docker restart` and after a crash.
- If the socket cannot be created, the program goes on and logs a warning. A read-only container needs `tmpfs: /run`.

### 8.8 Subcommands

An unknown subcommand prints the list of subcommands and exits with 2.

**`hereabouts forget <address>`** removes a manual address from memory and from the file, and prints what it did.

- The address may be written in any form that §8.3 accepts.
- Not a manual address: exit code 1, with a message. When it comes from `PEERS`, the message says to change `PEERS`. When it was learned from another server, it says that it disappears by itself.
- A manual address that also comes from `PEERS` or from another server is removed, and the same messages say why it is still used.
- The file cannot be written: exit code 1. The address is gone from memory, and the message says that it may come back after a restart. The same command tries the file again when the file still has the address. When it never got there, nothing is left to forget, and the address counts as unknown.
- The program does not answer: exit code 1, "hereabouts is not running in this container".
- Without an address, or with more than one, it prints the list of subcommands and exits with 2.

**`hereabouts debug`** prints, for people:

- our ID, address, version and start time;
- every known entry: name, ID, address, status, time since the last rise, size, hidden or not, and dropped versions that were too large;
- every address we send to: where it comes from (`PEERS`, manual, learned), which ID answered, the last outcome and when.

An address without a request so far is "not tried yet". IDs of which only too large versions arrived are listed too, because nothing else says why such a server is missing. Names from other servers are cut after 100 characters, and control characters in them become `?`, because they could change what the terminal shows.

It asks through the control socket (§8.7) and is not available over the network. When the program does not answer, it ends like `forget`.

**`hereabouts healthcheck`** asks `http://127.0.0.1:8080/healthz` with a limit of 3 seconds and exits with 0 or 1.

## 9. Program and image

### 9.1 Requests, signals and log

- The program listens on port 8080 on all addresses.
- `GET /healthz` answers `200` with the body `ok`. It says that the process can answer, nothing more. In particular it stays `200` when Docker does not respond.
- `POST /api/v1/exchange` is for other dashboards (§4). Its limits of 512 KiB and 5 seconds hold for every request.
- An unknown path answers `404`, a known path with the wrong method `405`.
- `SIGTERM` and `SIGINT` stop the program with exit code 0, after open requests got up to 5 seconds to finish.
- The log goes to standard error, one line per event. The first line says the version.

### 9.2 Image

- One static binary in an otherwise empty image, for `linux/amd64` and `linux/arm64`. It starts on a Raspberry Pi 4 and on amd64 processors without AVX.
- The image contains the empty directories `/run` and `/data`.
- It exposes exactly one port, 8080, so that nginx-proxy finds it without `VIRTUAL_PORT`.
- It has the label `hereabouts.dashboard=true` (§2.1) and the usual `org.opencontainers.image.*` labels.
- Its health check runs `hereabouts healthcheck` (§8.8).
- It is published as `ghcr.io/mateuszsikora/hereabouts`, for both architectures under one name. A release such as 0.1.0 has the tags `0.1.0`, `0.1` and `latest`. `0.1` is the highest release of its line and `latest` the highest of all, so a correction of an older line moves the first and not the second. A pre-release has only the tag with its full version, such as `0.1.0-rc.1`. The tag with the full version is there before the release is published, so that the image can be tried. The other tags move when it is published.
- The tag with the full version, the label `org.opencontainers.image.version`, the log (§9.1) and `debug` (§8.8) all say the same version.

### 9.3 Root and the Docker socket

The container needs `docker.sock` and runs as root, like nginx-proxy: the `docker` group has a different number on every host. Access to `docker.sock` means control over the host. Mounting it with `:ro` protects only the file, not Docker, and is not described as protection.
