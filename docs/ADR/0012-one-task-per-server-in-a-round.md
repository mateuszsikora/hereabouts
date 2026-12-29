# 0012: One task per server in a round of messages

Status: accepted, 2026-12-29

## Problem

A round sends to all servers at the same time, and a dead one must not delay the others (spec §5.2). A server can have several addresses, and when the first one does not work, the next one is tried in the same round (spec §5.3). PLAN §4.1 planned one call of `http.Client.execute_all` with the reactor client for all of it.

## Decision

Every server gets a task of its own. It sends with `http.Client.execute` to one address after the other until the expected server answers. A round is over when all tasks are. At most 128 run at the same time.

## Rejected alternatives

- **`http.Client.execute_all`.** In Blood 0.0.25 it looks up the names of all requests first and sends nothing before the last lookup is over, and that time counts for the 5 seconds of every request. One name that the resolver takes long for would make a round fail for everybody. The second addresses would need a second call after the first one, so a server whose IP address moved would wait for a dead one.
- **A task per server that stays for ever.** A dead server would never hold up a change that arrives during a round. But changes during a round are to be collected into one more round for everyone (spec §5.1), and that is simple only when there are rounds.

## Consequences

- Each server costs a thread during a round. At home that is a handful.
- A round takes as long as its slowest server. For one that is off that is 5 seconds for each of its addresses, because they are tried one after the other, and longer when the resolver of the machine is slow (spec §4.5). Changes meanwhile wait for the next round. Dead addresses are tried only with a heartbeat, and once more after a message of their server (spec §5.2). So a server that is off holds up a round once in 5 minutes. One that can reach us while we cannot reach it does so more often, at most once for every message of it. The address that a server has left can hold up one more round ([ADR 0013](0013-ask-the-old-address-once.md)).
