# 0009: Several designs, chosen by the visitor and kept in a cookie

Status: accepted, 2026-12-29

## Problem

There is more than one good proposal for the look of the page, and their HTML has little in common. A visitor should choose one, and a light or dark theme with it. Where does a design end, and where is the choice kept?

## Decision

- A design is a directory in `web/` with its own HTML, style and scripts. The data, the texts, the check of links, the headers and the settings are shared.
- `web/designs.blood` is the only list of designs. To add one, add the directory and one line to each function there. Its tests then cover the new one too.
- The choice is in two cookies, which only the server reads and writes. It sends the page in the chosen design and theme.

What a design has to do:

- `page` puts `data-theme` with the chosen theme on `<html>`, places `settings_html`, gives the form a style, and loads `/settings.js`.
- The style follows `data-theme`, which is `system`, `light` or `dark`. No script of the design sets it.
- `file` answers for every file that the page loads from `/designs/<id>/`. The page loads nothing of another design, not even for a preview in the settings.
- The page keeps the rules of spec §7.1 to §7.4, with the refresh.

## Rejected alternatives

- **One HTML and several styles.** It would be less code, but the proposals differ in more than CSS: a map, a search, a filter.
- **`localStorage`.** The server cannot read it. The page would come in the wrong design first and then change, and without JavaScript there would be no choice.
- **A variable of the container.** The choice belongs to the visitor, not to the server.
- **The file on disk (spec §8.4).** It would need an identity for visitors, and there is no login.
- **`POST` with a check of `Origin`, as for adding an address (spec §7.6).** `GET /settings` changes only the look in the browser that asks. The worst that a prepared link can do is to switch it.

## Consequences

- A change of the page (spec §7) has to be made in every design. That is the price, so a design that nobody chooses should go.
- A design that is gone does no harm: its cookie counts as no choice.
- The dashboards of two servers can look different in one browser.
