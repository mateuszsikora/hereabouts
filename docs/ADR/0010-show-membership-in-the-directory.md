# 0010: Show membership in the directory

Status: accepted, 2026-12-29

## Problem

The dashboard can learn about a server through an intermediary (spec §1.1). The list alone cannot tell us which pairs can reach each other.

## Decision

In Highlands, give each known server a station in the same landscape. Selecting one filters the services below (spec §7.9). Use the same names, order and availability information as the directory.

Make Highlands the default so visitors can find a service on their first visit without opening Settings. Search narrows a long list by name, address or state, and built-in icons help visitors recognise familiar services without configuring labels or loading external images.

## Rejected alternatives

- **Draw direct links between servers.** An entry can arrive through several intermediaries. Even a recent entry does not prove a direct link.
- **Probe each server from the browser.** This measures what the browser can reach and would send requests to other hosts (spec §7.3).

## Consequences

Visitors who chose Archipelago keep it. Visitors without a saved choice see Highlands after the update (spec §7.8).

The page needs no additional network data. Without JavaScript, the headings and service lists still show which services belong to each server.
