# 0005: No login, no "remove" button, exchange over HTTP only

Status: accepted, 2026-12-28

## Problem

How much protection does a dashboard in a trusted local network need, and what should it cost?

## Decision

- There is no login. The data is public inside the network.
- There is no "remove" button.
- Dashboards talk to each other over HTTP only.

## Rejected alternatives

- **A login.** It would protect data that is public inside the network anyway.
- **A "remove" button.** Other servers bring a removed address back anyway.
- **An exchange over HTTPS.** It would depend on Blood's TLS, which is unaudited.

## Consequences

- The dashboard must not be reachable from the internet (spec §1.3).
- Anyone on the local network can add a fake server or replace an entry (spec §1.4).
- The form that adds an address still refuses requests from other web pages (spec §7.6).
- An address added by mistake is removed with the subcommand `forget` (spec §8.8).
- A dashboard behind a proxy that redirects to `https` needs `HTTPS_METHOD=noredirect`; the page says so (spec §7.5).
