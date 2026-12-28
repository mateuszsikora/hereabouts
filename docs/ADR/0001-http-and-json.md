# 0001: Servers talk over HTTP and JSON

Status: accepted, 2026-12-28

## Problem

Dashboards on several servers have to find out about each other's services. They run in containers, often in different subnets, behind nginx-proxy.

## Decision

Servers exchange JSON messages over HTTP (spec §4.1). HTTP goes through the proxy that is already there, and it can be checked with `curl`.

## Rejected alternatives

- **Bonjour.** It works inside one subnet and does not reach a normal container network.
- **SWIM and other gossip protocols.** They need their own ports and connections in both directions.
- **A ready-made service registry.** The reasons under "Decision" spoke for HTTP. No separate reason against a registry was recorded.

## Consequences

- One address of another dashboard has to be typed in; nothing is found by itself.
- It is enough that one of two servers can reach the other, because the answer carries as much as the request.
- Bonjour may later become one more source of addresses.
