# Surface brief: driver page

Status: confirmed and built. Fixes critique 2026-12-14T21-21-17Z F8 and F9.

## Job and audience

- F1 readers asking "which races did he win?" and hiring reviewers judging depth. Mode: **Read**, inside the Race Engineer's Sheet (DESIGN.md); no new visual direction.

## Outcome and proof

- Every race a driver started is one click from their page: the result, the points and a link to the race.
- The four KPI tiles go. Their figures move to where the sheet already keeps numbers:
  - the status line under the h1 keeps nationality and years, and adds titles when there are any: "Dutch · 2024 · 1 title", "British · 2007–2024 · 7 titles";
  - the Season by season table gains a `<tfoot>` "Career" row (starts, wins, podiums, points) when the driver has two or more seasons; with one season, that row would repeat the only row, so it is left out.

## Scope and boundaries

- Page order: h1, status line, Season by season card (with the Career row), then a **Race by race** card.
- Race by race: one `<details>` per season, newest first, the newest open. Its summary reads "2024 · Red Bull · 24 starts · 9 wins". Inside, a table: round, Grand Prix (flag and link to the race page), team (only for a season with more than one team), position (as published: 1, 2, R, W, E…), points.
- A shared drive (two cars in one race, 1950s) shows both entries, one row each; the season figures still count it as one start.
- Season years in the Season by season table keep linking to the season page; each `<details>` has an id (`season-2024`) so a link can open it.
- Untouched: the h1 (helmet, flag, name), the nationality link, the sidebar, other pages.
- Out of scope: the career strip (a later shape), R/W/E key (critique F4), grid, margin and fastest lap (need new API data).

## States and ranges

- 1 to about 22 seasons; 1 to about 400 starts. A one-race driver gets one `<details>` with one row.
- Points can be fractional (half points): shown with `%g`, as in the season table.
- No titles: the status line has no titles part ("British · 2024").
- A season still in progress: its summary adds "after round N", as the season table already does.

## Interaction and layout

- `<details>` is native: keyboard and screen-reader support come free; summary is a 44px-tall row in Ink Muted at 14px, the year in Ink Strong.
- Table uses the existing table styles; numbers right-aligned and tabular; on phones the team column hides like other low-priority columns, nothing scrolls the page sideways at 320px.
- Section titles are `<h2 class="label">` with `aria-labelledby` on the section (a start on critique F5 for this page).

## Constraints and open decisions

- No JavaScript, WCAG 2.2 AA (axe in CI), tests on the 2024 fixture: Verstappen (24 starts, 9 wins), Bearman (two teams in one season).
- Builder must not invent: a "best result" pick, race times, grid positions.
