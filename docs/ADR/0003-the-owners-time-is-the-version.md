# 0003: The owner's time is the version of an entry

Status: accepted, 2026-12-28

## Problem

The same entry arrives over several ways and in any order. Every server has to decide which version is newer, and all have to decide the same.

## Decision

The version of an entry is the time at which its owner published it. It is only ever compared with an earlier time of the same server (spec §3.2). Clocks of different servers are never compared, because a Raspberry Pi has no battery-backed clock.

## Rejected alternatives

- **A separate counter.** It would have to be written to disk regularly.

## Consequences

- A server whose clock went back has to learn its last time from the others (spec §3.4).
- The same mechanism shows that two servers have one ID, for example after cloning an SD card.
- How long ago a server was heard from is measured with the receiver's own monotonic clock (spec §6.1).
