# 0007: Blood instead of Go

Status: accepted, 2026-12-28

## Problem

The language had to be fixed before any code depended on it. The program has to serve a page, follow Docker and talk to several servers at the same time, in one small static binary that starts on a Raspberry Pi 4.

## Decision

The program is written in Blood. **This is the author's choice, not the result of a measurement.** The trials only looked for a reason against it and found none.

### First trial, Blood 0.0.23

On a Raspberry Pi 4, a page, a JSON exchange and a read from Docker worked and were fast enough: about 0.3 ms for the page and 1.3 MB of memory. The trial did not cover doing several things at once.

### Second trial, Blood 0.0.25

The details are in #1. Criteria 1 to 5 were measured on a Raspberry Pi 4.

| # | Criterion | Result |
|---|---|---|
| 1 | the page answers in under 50 ms while Docker and another server take 4 s | pass: 200 requests, p50 1.23 ms, p99 2.87 ms, max 8.01 ms |
| 2 | a request of the program to itself does not block it | pass: 0.8 to 1.0 ms |
| 3 | Docker's event stream runs in the same process and resumes after a cut | pass: connected again after 1.0 s |
| 4 | requests to 5 silent servers run in parallel with a limit of 5 s | pass: rounds end after 5001 and 5002 ms |
| 5 | the static binary resolves names in a `scratch` container | pass |
| 6 | images for both architectures build on Linux and start on old processors | pass, with `BLOOD_CPU=generic` |

Memory was 3.1 MB with 9 threads while the slow work ran. The binaries have 2.5 MB for arm64 and 3.0 MB for amd64.

## Rejected alternatives

- **Go.** It was the fallback, had one of the criteria failed without a reasonable way around it. None did.

## Consequences

- Blood is pre-alpha, so the toolchain is pinned (PLAN §2.1).
- Its TLS is unaudited. That is one reason why the exchange uses HTTP only ([ADR 0005](0005-no-login-no-remove-button-http-only.md)).
- Few people know the language, so few can contribute to the program.
- 32-bit ARM is not supported.
- Default builds do not start on old processors, so every build sets `BLOOD_CPU=generic` and is checked for it (PLAN §5.3).
