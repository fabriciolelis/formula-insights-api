---
name: Formula Insights
description: Every Formula 1 season since 1950, as a static, dark, table-first reference.
colors:
  night: "#0f1115"
  sheet: "#171a21"
  sheet-raised: "#232835"
  rule: "#262b36"
  ink: "#e6e6e6"
  ink-strong: "#ffffff"
  ink-muted: "#aaaabb"
  ink-faint: "#8a90a0"
  pole-red: "#ff4d4d"
  pole-red-soft: "#ff4d4d55"
  shade: "#00000066"
  series-blue: "#338ced"
  series-orange: "#e76624"
  series-teal: "#00a888"
  series-amber: "#d28e05"
  series-pink: "#e24d8b"
  team-unknown: "#8a8f98"
typography:
  display:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", sans-serif"
    fontSize: "clamp(24px, 6vw, 32px)"
    fontWeight: 700
    lineHeight: 1.2
  headline:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", sans-serif"
    fontSize: "28px"
    fontWeight: 700
    lineHeight: 1.2
  figure:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", sans-serif"
    fontSize: "24px"
    fontWeight: 700
    lineHeight: 1.45
    fontFeature: "\"tnum\""
  title:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", sans-serif"
    fontSize: "22px"
    fontWeight: 700
    lineHeight: 1.45
  body:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
  lede:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.45
  label:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.45
  nav-section:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", sans-serif"
    fontSize: "11px"
    fontWeight: 400
    lineHeight: 1.45
    letterSpacing: "0.5px"
rounded:
  hairline: "2px"
  tag: "4px"
  control: "6px"
  card: "10px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
  xxl: "32px"
components:
  card:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "16px"
  card-intro:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink-muted}"
    rounded: "{rounded.card}"
    padding: "28px"
  nav-item:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink-muted}"
    padding: "6px 16px"
  nav-item-current:
    backgroundColor: "{colors.sheet-raised}"
    textColor: "{colors.ink-strong}"
    padding: "6px 16px"
  podium-step:
    backgroundColor: "{colors.night}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "16px 8px"
  podium-step-first:
    backgroundColor: "{colors.night}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "28px 8px"
  leader-tag:
    textColor: "{colors.pole-red}"
    typography: "{typography.nav-section}"
    rounded: "{rounded.tag}"
    padding: "0 4px"
  pager-link:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink-strong}"
    rounded: "{rounded.card}"
    padding: "12px 16px"
  pager-link-hover:
    backgroundColor: "{colors.sheet-raised}"
    textColor: "{colors.ink-strong}"
    rounded: "{rounded.card}"
    padding: "12px 16px"
  az-letter:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink-strong}"
    rounded: "{rounded.control}"
    size: "32px"
  az-letter-empty:
    textColor: "{colors.ink-faint}"
    rounded: "{rounded.control}"
    size: "32px"
  skip-link:
    backgroundColor: "{colors.pole-red}"
    textColor: "{colors.night}"
    rounded: "{rounded.control}"
    padding: "8px 12px"
---

# Design System: Formula Insights

## Overview

**Creative North Star: "The Race Engineer's Sheet"**

The site reads like the sheet a race engineer keeps on the pit wall: numbers first, aligned in columns, set in tabular figures, with nothing on the page that isn't data or a way to reach more data. One dark field, a few flat panels, hairline rules between rows. The ink is quiet grey. Red appears only where the sheet needs your eye: the leader, P1, the brand, a link inside a sentence, and focus.

Colour carries information. Team colours appear as thin stripes and helmets, because they are how a reader recognises a team at a glance. They are never used for decoration or for page chrome. Flags sit beside names as small rectangles with a hairline ring. The only illustration is a generic helmet, which is an identifier rather than ornament.

The sheet rejects two looks. It is not a **generic SaaS dashboard** (gradient heroes, KPI-tile mosaics, glassmorphism, purple-blue gradients), and it is not a **fan blog or news site** (hero photography, article cards, share buttons, ad-shaped layouts). When in doubt, add a row to a table rather than a new panel.

**Key Characteristics:**
- Dark, single-hue neutral field with two tonal steps for surfaces.
- Tables are the primary component; figures right-aligned in tabular numerals.
- One accent, Pole Red, used sparingly and always with meaning.
- Team colour as small marks (4px stripes, helmets), never as fills.
- Flat: depth comes from tone and 1px borders, not shadows.
- System font only; no web fonts, no JavaScript.

## Colors

A near-black blue-grey night field, two lifted grey surfaces, grey ink in three strengths, and one red.

### Primary
- **Pole Red** (#ff4d4d): the brand wordmark, P-numbers on the podium, the P1 step's border, season years in the seasons table (critique F18 flags these as outside the One Red Rule), links within running text (paragraphs, list items and card labels), always underlined, the leader tag, hover on driver and result links, and the focus ring. Also the skip link's fill, with night-coloured text.
- **Pole Red Soft** (#ff4d4d55): only the leader tag's border.

### Neutral
- **Night** (#0f1115): page background, and the floor of each podium step so steps read as recessed into their card. Also the `theme-color`.
- **Sheet** (#171a21): cards and the sidebar.
- **Sheet Raised** (#232835): the current and hovered nav item, table row rules, and chart grid lines.
- **Rule** (#262b36): 1px borders on cards, the sidebar edge and podium steps.
- **Ink** (#e6e6e6): body text and table cells.
- **Ink Strong** (#ffffff): link text inside tables, hover on links, the current nav item.
- **Ink Muted** (#aaaabb): nav items, the home page's project line, the 404 intro, given names, the legend, chart `<summary>`, the pager's calendar link.
- **Ink Faint** (#8a90a0): section labels, table headers, nav numbers and section titles, status lines under page titles, team names under drivers, chart axes, A–Z letters with no drivers, the footer.
- **Shade** (#00000066): the hairline ring around flags and the scroll hint on narrow tables.

### Data colours
- **Team colours** (in `web/colours.py`, keyed by Jolpica constructor id; Team Unknown (#8a8f98) for any constructor not listed): used only on helmets and 4px constructor stripes.
- **Chart series** (Series Blue #338ced, Series Orange #e76624, Series Teal #00a888, Series Amber #d28e05, Series Pink #e24d8b, in `web/chart.py`): the season chart's top five, in standings order. They were chosen and checked against Sheet for lightness, chroma, colour-vision deficiency and contrast; they deliberately are not team colours, because two of the top five often share a team.

### Named Rules
**The One Red Rule.** Pole Red marks the leader, first place, the brand, links in running text and focus. If a red element on the page answers none of "who leads?", "where am I?", "where does this sentence lead?" or "what is focused?", it shouldn't be red.

**The Stripe Not Fill Rule.** Team colour appears only as a 4px stripe or a 22 to 34px helmet. Never fill a row, card or header with a team colour.

## Typography

**Font:** the system UI stack (`system-ui, -apple-system, "Segoe UI", sans-serif`), the only family. It loads instantly, matches each reader's platform and keeps the sheet looking like an instrument rather than a brochure.

### Hierarchy
- **Display** (700, clamp(24px, 6vw, 32px), balanced wrap): the 404 page's intro heading only.
- **Headline** (700, 28px, the browser's `h1` at 2em): every other page title, such as "2024 season", a Grand Prix name or "British drivers", often with a flag or helmet beside it.
- **Figure** (700, 24px, tabular numerals): headline numbers in the stats row.
- **Title** (700, 22px): champion names and other single facts inside a card.
- **Body** (400, 14px/1.45): tables, nav and running text.
- **Lede** (400, 15px, max 640px measure): the 404 intro paragraph.
- **Rowgroup** (700, 16px, Ink Strong): the initial letter heading each group of the drivers A–Z table.
- **Label** (400, 12px, uppercase, Ink Faint): card labels such as "DRIVERS" and "CALENDAR"; table headers use 12px at weight 500 without uppercase.
- **Nav section** (400, 11px, uppercase, 0.5px tracking): sidebar section titles; the leader tag shares the size at weight 600.
- **Podium** set pieces: P-number 800 at 28px (22px on phones); surname 800, uppercase, 0.5px tracking, clamp(11px, 3.4vw, 16px), 19px max on P1, always on one line.

### Named Rules
**The Tabular Rule.** Every column of numbers is right-aligned (`.n`) and set with `font-variant-numeric: tabular-nums`, so digits line up down the sheet.

## Layout

- **Desktop:** a two-column grid: a 240px sticky sidebar at full viewport height, and `main` with 24px/32px padding and a 1100px max width.
- **Page head:** every page opens with its `h1`, then a status line in Ink Faint ("Standings after round 23 of 24 · Data as of …", "24 drivers · By nationality →"); the home page adds its project line below. No kicker or eyebrow above a heading.
- **Content:** a stack of cards with 16px gaps. Pairs sit in `.cols` (two equal columns), the stats row in four columns, champions in three.
- **Below 760px:** one breakpoint. The sidebar becomes a wrapping top bar, items become 44px-tall tap targets, nav icons, section titles and the race list are hidden, and `main` padding drops to 16px. Paired columns and champions stack. Stats go to two columns. The pager stacks as previous and next side by side with the calendar link below, and A–Z letters grow to 36px. Low-priority table columns (team, status, circuit, races, podiums, starts, race) are hidden by class, and cards scroll sideways only inside themselves, with a shade hint at the right edge.
- **Rhythm:** 4px steps: 4, 8, 12, 16, 24, 32, with 28px for the intro and P1 step padding.
- **Constraint:** no page or card may scroll the page sideways at 320px (checked in CI).

## Elevation & Depth

Flat. Depth comes from tone (Night below Sheet below Sheet Raised) and 1px Rule borders. There are no drop shadows on cards, nav or podium.

**Shadow Vocabulary:**
- `0 0 0 1px #0006` (Shade): a hairline ring around flags, so white flags hold their edge on dark.
- `0 0 0 2px var(--surface)`: the ring around a hovered chart point, separating it from the lines beneath.
- A local gradient of Shade at the right edge of a table card on phones: a scroll hint, not elevation.

**The Tone Not Shadow Rule.** To lift something, move it one tonal step or give it a Rule border; never add a `box-shadow` for depth.

## Shapes

- **Card** (10px): cards, podium steps and pager links.
- **Control** (6px): the skip link, phone nav items and A–Z letters.
- **Tag** (4px): the leader tag and the focus ring's corners.
- **Hairline** (2px): flags and legend swatches.
- Chart points are circles; helmets are a single fixed silhouette (`web/templates/helmet.html`).
- Borders are always 1px; the one exception is the P1 step, whose border turns Pole Red.

## Components

### Card
The sheet's panel: Sheet fill, 1px Rule border, 10px corners, 16px padding, usually opened by a Label. On phones a card that holds a table scrolls inside itself. The **Intro card** (the 404 page only) has 28px padding, a Display heading and a Lede in Ink Muted.

### Navigation (sidebar)
Quiet and always present. Sheet fill and a right Rule border. The brand wordmark sits on top: "FORMULA INSIGHTS" in Pole Red, 700, 0.5px tracking. Items are 6px/16px rows in Ink Muted, each with a 22px-wide Ink Faint glyph or round number. Hover and the current page (`aria-current="page"`) both take a Sheet Raised fill and Ink Strong text. On a season or race page, a "2024 SEASON" section lists Championship and every race by round. The sidebar's rules are scoped to `.side`, so other `nav` elements start unstyled. On phones the section title and race list are hidden, so the Championship item reads "2024 Championship".

### Tables
The core component. Full width, collapsed borders, 6px/8px cells (6px/4px on phones), a Sheet Raised rule under every row, and 12px headers at weight 500 in Ink Faint. Numbers follow the Tabular Rule. Links in cells are Ink Strong and turn Pole Red with an underline on hover.

### Links in running text
A link inside a sentence (in a `p`, a list item or a card label) is Pole Red, underlined with a 3px offset, and turns Ink Strong on hover. Links that stand alone (table cells, the podium, navigation) stay in ink and need no underline.

### Status line
The line under each page title, in Ink Faint body text: where the data stands ("Final · Data as of …", "Standings after round N of M · …") or what the page counts ("17 nationalities · 24 drivers"), with at most one running-text link.

### Latest race card (home)
On the home page, a card between champions and chart: the label "Latest race · Round N · <linked race name> · date", then that race's podium, capped at 600px wide.

### Pager
The end of a race page: previous and next rounds as two Sheet cards (Rule border, 10px corners, 12px/16px padding, at least 44px tall) with "← Round N" in 12px Ink Faint above the race name in Ink Strong, and the season calendar as an underlined Ink Muted link between them. Hover lifts a card to Sheet Raised. A first or last race shows only the neighbour it has. A nationality page reuses it with only the link back to all nationalities.

### A–Z index
A wrapping row of 32px letters (36px on phones) above the drivers table: letters with drivers are Sheet tiles with a Rule border, 6px corners and Ink Strong 600 text; the rest are Ink Faint and hidden from screen readers. Each letter jumps to a rowgroup headed by the Rowgroup style, with an "A–Z ↑" link back in 12px Ink Faint.

### Driver and constructor marks
A driver is a helmet in their team's colour, a flag, then a linked full name, in one non-wrapping inline group (it may wrap on phones). A constructor is a 4px × 14px stripe in team colour, then the name. Team colour appears on the page only through these marks.

### Podium (signature component)
Three steps in reading order P1, P2, P3, laid out by CSS as P2, P1, P3 on a 1fr / 1.2fr / 1fr grid aligned to the bottom. Each step has a Night floor, a Rule border, 10px corners and centred content: the P-number in Pole Red, a 34px helmet, the given name small in Ink Muted, then flag and uppercase surname on one line, then the team in Ink Faint. P1 is taller (28px padding) and has a Pole Red border.

### Season chart
The points after every round for the top five, without JavaScript. Lines are SVG paths (2px, round joins, non-scaling stroke) over Sheet Raised grid lines, and the axes and end labels are HTML. The legend lists swatch, bold abbreviation and name. Hovering a point shows a dot in its series colour and a native title tooltip. A `<details>` element ("Show as a table") under the chart holds the same numbers. On phones, end labels switch to the three-letter abbreviation.

### Leader tag
An inline marker beside a constructor or driver who leads a season still in progress. Pole Red text, a Pole Red Soft 1px border, 4px corners, 11px uppercase at weight 600.

### Skip link and focus
The skip link is hidden above the viewport and drops into view on focus: Pole Red fill, Night text, 6px corners. Every link shows a 2px Pole Red focus ring with a 2px offset on `:focus-visible`.

### Footer
12px Ink Faint, underlined links: the Jolpica F1 credit, the CC BY-NC-SA 4.0 licence, and "Data as of" with the data date in UTC.

## Do's and Don'ts

### Do:
- **Do** put the answer in a table or a single figure before adding any other visual.
- **Do** right-align numbers and set them in tabular numerals.
- **Do** use Pole Red (#ff4d4d) only for the leader, P1, the brand, links in running text (always underlined) and focus.
- **Do** show team colour only as a 4px stripe or a helmet.
- **Do** separate surfaces by tone and 1px Rule (#262b36) borders.
- **Do** give every chart a table of the same numbers.
- **Do** hide low-priority table columns below 760px instead of letting the page scroll sideways.
- **Do** keep 44px tap targets in the phone nav.

### Don't:
- **Don't** build generic SaaS dashboard chrome: gradient heroes, KPI-tile mosaics, glassmorphism, purple-blue gradients.
- **Don't** make it look like a fan blog or news site: hero photos, article cards, share buttons, ad-shaped slots.
- **Don't** add drop shadows for depth.
- **Don't** fill rows, cards or headers with team colours, or use team colours as chart series.
- **Don't** add web fonts or JavaScript.
- **Don't** add a second accent colour.
- **Don't** let podium surnames wrap or break.
