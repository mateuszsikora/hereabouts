# 0002: Every server passes on the whole list

Status: accepted, 2026-12-28

## Problem

Not every server can reach every other one. Each dashboard should still show all of them.

## Decision

A message contains the entries of all servers that the writer knows, not only its own services (spec §4.1). So servers that cannot reach each other still see each other through a third one. Everyone sends to everyone.

## Rejected alternatives

- **Every server sends only its own services.** Servers that cannot reach each other would never see each other.

## Consequences

- With 10 servers one change is about 90 requests. That is fine at home.
- Entries are passed on with fields that the server in the middle does not know (spec §3.1). The price is a limit on the size of an entry (spec §4.4).
- When the only server between two others fails, the servers behind it look dead (spec §1.4).
