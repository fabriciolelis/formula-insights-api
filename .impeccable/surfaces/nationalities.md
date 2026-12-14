# Surface brief: drivers by nationality

Status: confirmed and built. Built as briefed; the index also carries a status line ("N nationalities · N drivers · A–Z by surname") and its flags have empty alt text, since the nationality name sits beside them.

## Job and audience

- F1 readers asking "how many Brazilians have raced, and who won?", and reviewers browsing the drivers section. Mode: **Read**, inside the established Race Engineer's Sheet world (DESIGN.md); no new visual direction.

## Outcome and proof

- Two static pages answer it without JavaScript (ADR-010):
  - `/drivers/nationalities/`: one row per nationality: flag, nationality, drivers, wins, drivers' titles. Sorted by drivers, most first; ties by name.
  - `/drivers/nationalities/<slug>/`: "Brazilian drivers", a status line such as "N drivers · N wins · N titles", then the drivers table as on `/drivers/` (driver, seasons, starts, wins), in order of debut season, then surname.
- Names come from Jolpica as published ("Brazilian", "East German"); the slug is that name lower-cased with spaces as hyphens (`new-zealander`, `east-german`). No adjective-to-country table.
- Titles count only finished seasons' drivers' champions; an in-progress season's leader is not a champion.

## Scope and boundaries

- `/drivers/` gains a "By nationality →" link beside the A–Z (a running-text link, underlined in Pole Red); the A–Z itself is untouched.
- Each driver page's nationality (where shown) links to its nationality page; the nationality index links each row by name.
- Untouched: the sidebar (no new item; "Drivers" stays current on both pages), the A–Z grouping, driver pages' layout.
- Anti-goals: a CSS-only `:target` filter, a 40-flag bar on `/drivers/`, a map.

## States and ranges

- About 40 nationalities across 1950 to now; a nationality page holds 1 to ~170 drivers (British is the largest).
- A nationality without a flag (East German, Rhodesian, or one new in the data) shows no flag, never a substitute.
- Zero wins or zero titles show 0, not a blank.
- The fixture site (2024 only) has about 14 nationalities with few drivers each; tests use it.

## Interaction and layout

- Index: a single card with a table, numbers tabular and right-aligned; on phones the titles column stays (it is the answer people come for), wins may hide if 320px needs it.
- Nationality page: the drivers card reuses `.all-drivers` styling without the initial rowgroups; a pager-like "All nationalities" link back at the end.
- Same title, description and Open Graph pattern as other pages: "Brazilian drivers · Formula Insights".

## Constraints and open decisions

- WCAG 2.2 AA (axe in CI), no sideways scroll at 320px, tables keep `<thead>` and scoped headers.
- Builder must not invent: country names, flags for NO_FLAG values, or a "best driver" pick.
