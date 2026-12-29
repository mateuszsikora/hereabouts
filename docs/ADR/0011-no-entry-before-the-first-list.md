# 0011: No entry of our own before the first list

Status: accepted, 2026-12-29

## Problem

A message has the entry of its writer (spec §4.1), and that entry always has the services (spec §4.2). After a start there is a time in which nobody knows them, because Docker has not answered. It is usually short, but it lasts as long as Docker is away. What does the server tell the others meanwhile?

## Decision

Nothing about itself. It answers messages, merges what arrives and passes on the entries of others, but its own entry is missing until the first list. The others keep the entry that they have.

The same goes for the name. Without `SERVER_NAME`, Docker is asked for it right after the first list. The entry waits until that attempt has ended, successful or not: the host of the address in between would be two changes as well. A proxy in front of the socket that refuses `/info` does not hold the entry back.

## Rejected alternatives

- **An entry with an empty list.** It says that there are no services, which is wrong. Every restart would clear the list on all pages for a moment and count as two changes, each one sent on by everyone.
- **An entry without `services`.** It is honest, and others accept it. But it replaces the last known list with nothing, and it is as much of a change as the empty one.
- **Refusing messages until then.** A server without Docker would cut off the servers behind it, and it could not learn its last time from a neighbour (spec §3.4).

## Consequences

- When Docker stays away after a start, the others show the last known services, then "last seen", and after an hour the server is dead for them, although its dashboard runs. The page of that server says what is wrong.
- A dashboard that started for the first time without Docker is not on the pages of others at all.
- A server that asks itself, because its own address is in `PEERS`, cannot recognise itself before its first entry: the answer has its ID, but not the `url` that tells it from a clone. Such an answer decides nothing. The address is tried again in the next round, and the form in the page does not store it (spec §5.4, §7.5).
