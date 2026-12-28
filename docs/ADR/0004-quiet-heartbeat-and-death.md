# 0004: 30 seconds of quiet, a heartbeat every 5 minutes, dead after an hour

Status: accepted, 2026-12-28

## Problem

Other servers should learn about real changes soon, and about a dead server at all, without hearing of every restart of a container.

## Decision

- A change is told to others after 30 seconds of quiet (spec §2.8). A normal deployment is over within 30 seconds and stays invisible to other servers.
- Without changes, a server sends a heartbeat every 5 minutes (spec §5.1).
- A server that was not heard from for an hour is dead (spec §6.1).

## Rejected alternatives

- **Telling others about every change at once.** Every normal deployment would show up on all servers, although nobody else needs to know.

## Consequences

- A new service appears on other servers half a minute after its last change; our own page shows it at once.
- A server that lost power looks alive for about 15 minutes. Then the page says when it was last seen (spec §1.4).
