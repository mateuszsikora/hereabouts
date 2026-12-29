# 0016: A faster clock for the scenarios

Status: accepted, 2026-12-29

## Problem

A server is dead after an hour and forgotten after a week (spec §6.1). The scenarios with containers run the finished image, and cannot wait that long. They cannot set the clock of a container either, because it is the one of the machine.

## Decision

Two environment variables, for tests only. One is a factor. The program then gets a monotonic clock that runs so many times faster from the start on, and the pauses of its loops are divided by the same factor. The other one is an offset in seconds for the time of day. Both are described in `e2e/README.md` and nowhere else for users, and the program warns loudly when one is set.

All rules take the time as a parameter (PLAN §4.2), so none of them changes: 5 minutes are still 5 minutes, on a faster clock.

Requests between dashboards, and those of a browser, keep the real clock, so the 5 seconds for a request stay 5 seconds. The network does not get faster, and a request that needs 100 ms would otherwise fail at a high factor. That limits the factor: at 60, a request that nobody answers takes as long as one heartbeat, and with a higher one it can take longer, so that heartbeats come late. A scenario that uses more has to say why that does no harm there.

## Rejected alternatives

- **Dividing every constant.** There are more than a dozen in six files. One that is forgotten changes the order of events, and nobody notices.
- **Making the durations configurable.** Then they would be settings that users find and change, and servers with different ones do not work together.
- **A special build with short durations.** It would not be the image that users get.
- **`libfaketime`.** It replaces functions of the C library when a program is loaded, and the binary is static.

## Consequences

- Without the variables the factor is 1 and the offset 0, and the clock gives what the one of the machine gives.
- Whoever adds a loop with a pause has to divide it with `TestTime.pause_ms`. Without that it still works, but is slower than the rest in the scenarios.
- `TestTime.pause_ms` never gives less than 10 ms, or than the pause itself when that is shorter, so a very high factor does not make these loops spin. Such short durations are then no longer exact. The loop that sends has no such limit: it waits for a moment on the clock.
