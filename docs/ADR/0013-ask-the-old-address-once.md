# 0013: Ask the old address of a server once more

Status: accepted, 2026-12-29

## Problem

A server recognises that another one has its ID when an entry with that ID and another `url` arrives (spec §3.4). When `a` and its copy both only know `c`, that never happens. `c` keeps one entry for the ID, the last one that arrived, and knows only the address in it. It answers each copy with the entry that this copy has just sent. So the entry changes with every heartbeat of either copy, `c` sends each change to everyone and writes the address to its disk, and one of the two servers is always missing.

## Decision

When the entry of a known ID arrives with another `url`, the next round also goes to the address from before, once and with a request of its own (spec §5.3). If a copy is still there, it finds its own ID with a foreign `url` and draws a new one.

## Rejected alternatives

- **Also use every address where the ID answered last.** It would need no memory of its own. But it would bring back an address that somebody removed with `forget`, and use an old address for as long as something answers there.
- **Return the entry from before in the answer.** That one has the lower `time`, and an older entry of ours that a neighbour still has must not count, because every server that gets another address would see that too.
- **Decide on the server in between.** It cannot tell a move from a copy without asking, and it cannot give another server an ID.

## Consequences

- When a server gets another address, each of the others sends one request more at most (spec §5.3 says when it does not). If nobody answers there, that round lasts up to 5 seconds, and the log has one line about the old address.
- A server in between that can reach neither copy cannot help. Then everything stays as described under "Problem".
