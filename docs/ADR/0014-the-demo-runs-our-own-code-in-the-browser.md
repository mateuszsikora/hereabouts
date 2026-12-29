# 0014: The demo runs our own code in the browser

Status: accepted, 2026-12-29

## Problem

Somebody who finds the repository should be able to use the dashboard at once, without Docker and without a server that somebody has to run. A website of static files has no backend, and the page needs one: for its HTML, for the refresh and for adding an address. Where does it come from?

## Decision

- The backend is our own Blood code, compiled to WebAssembly. `web/` and `exchange/` are in it as they are. New are only the containers of a few invented servers and the way between them (`demo/`).
- The border between the page and its backend stays HTTP. A loader takes the HTML from the module and writes it into the document, answers `fetch` and catches the two forms. The page and its scripts do not know that they are in a demo.
- The network is a pure function of the time and of the addresses that the visitor added. Every request plays it from its start. It repeats after 150 seconds, so a request never plays more than one cycle and what came shortly before it.
- The time is 60 times as fast as outside. Otherwise a visitor would wait 15 minutes for the first stale server (spec §6.1).
- The dashboard is in a frame, and the bar that says that this is a demo stands above the frame. The map of Archipelago is fixed to the window, and a bar in the same document would cover a part of it.
- `localStorage` has the choice of the design and theme, because there is no server that could read a cookie. The program keeps its cookies ([ADR 0009](0009-several-designs-chosen-by-cookie.md)).

## Rejected alternatives

- **A backend in JavaScript.** It would be a second implementation of the merging, the availability and the sending. It would drift away from the program, and nobody would notice.
- **A page built only in the browser**, from data that is written down beforehand. The refresh scripts can do a part of that already. But the first page, the settings and the form come from the server, so the demo would need a copy of the HTML for every design.
- **A service worker** that answers the requests. It looks cleaner, because the page would not have to be written into a document. But it does not control the first visit, and the form goes to `/peers`, which is outside its scope when the site is under a path such as `/hereabouts/`.
- **A module that keeps the network between two requests.** A request would be cheaper. But a reload loses it, so the replay would be needed anyway, and then there would be two ways to the same state.
- **A public server with the program.** Somebody would have to run it, and every visitor could change what the others see.

## Consequences

- The demo says nothing about the headers and the policy of spec §7.3, because GitHub Pages cannot send ours. It is no test for them.
- A page can be written into a document only once, because the scripts of a design have `const` at the top level. A change of the design and the form load the page again, as in the program.
- A new design is in the demo without a change there, as long as it uses the shared settings and the shared form.
- A change of the page that uses another route, or one more thing from the server, has to be added to `demo/main.blood` and `demo/loader.mjs`.
- The demo needs `wasm-ld` to build. The program does not.
