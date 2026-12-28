# 0006: Own labels only for hiding and naming

Status: accepted, 2026-12-28

## Problem

The dashboard needs the address, the scheme and the name of every service.

## Decision

Users set labels of our own only to hide a service and to name it: `hereabouts.hide` and `hereabouts.name` (spec §2.1). Everything else comes from the variables that nginx-proxy already uses.

## Rejected alternatives

- **Own labels for addresses and schemes.** They would repeat what the variables of nginx-proxy already say.

## Consequences

- A service that works behind nginx-proxy appears without any configuration for hereabouts.
- What those variables do not say is not known. When certificates are configured elsewhere, `DEFAULT_SCHEME` helps for the whole server (spec §8.1).
- `hereabouts.dashboard` is no setting for users: our own image carries it, so that a dashboard does not list itself.
