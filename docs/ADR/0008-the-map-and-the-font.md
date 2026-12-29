# 0008: A map next to the list, and a font in the program

Status: accepted, 2026-12-29

## Problem

The page was a plain list. It said everything, but nothing at a glance, and nobody would want to look at it. What should it look like, and what may that cost?

## Decision

- This is the design Archipelago ([ADR 0009](0009-several-designs-chosen-by-cookie.md)). The list stays the page. A map next to it shows the same as a sea chart: servers are islands, services are lights (spec §7.7).
- The map is one script without a library. It uses WebGL 2 directly and reads the list that is already in the page.
- The font is Archivo, cut down to European letters and to the weights and widths that the page uses. It is in the source as Base64, because Blood cannot put a file into the binary.

## Rejected alternatives

- **Only a nicer list.** It is still there for everybody without WebGL. But it does not show the network as places, and that is the idea of the program.
- **A library for 3D.** It would be many times larger than our script and the first dependency of the page.
- **A map that asks the API itself.** Then the list and the map could show different things, and there would be two requests instead of one.
- **SVG or a flat canvas.** Relief, light on the slopes and smooth contours need a program for every pixel.
- **Only the fonts of the system.** They look different on every machine, and few have a wide cut for the names of the servers.
- **A font from another host.** The page makes no requests to other hosts (spec §7.3).

## Consequences

- The program grows by about 120 KB, and the first visit loads about 120 KB from the dashboard.
- `Content-Security-Policy` allows a font from our own address.
- `web/archipelago/map.blood` depends on the HTML of the list: `section`, `h2`, `li`, `.name` and the `data-` attributes. A change there has to look at the map too.
- The tests cover where islands and lights are, not the drawing. A change of the drawing needs a look in a browser, light and dark.
- The licence of the font, the SIL Open Font License, is in `web/archipelago/font-license.txt`. The file was made with fonttools from `Archivo[wdth,wght].ttf` of the Google Fonts repository:

```sh
fonttools varLib.instancer Archivo.ttf wght=400:700 wdth=100:125 -o small.ttf
pyftsubset small.ttf --flavor=woff2 --output-file=font.woff2 \
  --unicodes=U+0020-007E,U+00A0-017F,U+2013,U+2014,U+2018,U+2019,U+201C,U+201D,U+2022,U+2026,U+2190-2193 \
  --layout-features=kern,liga,tnum,ccmp,locl,mark,mkmk
```
