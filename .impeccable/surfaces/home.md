# Surface brief: Home

Status: confirmed and built (2026-12-14). Source critique: `.impeccable/critique/2026-12-14T19-18-00Z__web-templates.md` (F2, F3, F22, F27).

## Job and audience

- **Mode:** Read/Operate. The visitor wants an answer, not a pitch.
- **F1 reader:** arrives wanting "who is winning, or who won, and what happened last?" This page should answer it in the first screen.
- **Hiring reviewer:** wants the same answer, plus one visible way into how the site is built.

## Outcome and proof

- The home page becomes the current season's page, with the latest race added.
- A reader sees, without scrolling at 1280px:
  - the season's name;
  - whether it is final or "after round N of M";
  - the data date;
  - the champion or leader.
- At 375px, the latest race podium sits within the second screen.
- Proof is the real data the API already serves. Nothing new is fetched.

## Selected direction

This works inside the existing world, "The Race Engineer's Sheet" (DESIGN.md), with no new tokens and no new components.

Sequence, top to bottom (as built: the project line sits under the status line, not above the h1, because the craft floor bans an eyebrow above a heading):

1. **Project line** (small, Ink Muted, one or two lines): "Every Formula 1 season since 1950 →", which links to Seasons. Then "Formula Insights · a platform engineering project · How it's built →", which links to About. Links are styled as links. This line replaces the intro card and its infrastructure paragraph.
2. **h1:** "2024 season". This replaces "Formula 1 history, from a platform engineering project".
3. **Status line** (`.team` style):
   - Finished season: "Final · Data as of 2026-11-28 07:12 UTC".
   - Season in progress: "After round 18 of 24 · Data as of …".
4. **Champion cards:** the season page's three cards as they are (champion or leader, margin to P2, constructors).
5. **Latest race card:** the label reads "Latest race · Round 24 · Abu Dhabi Grand Prix · 2024-12-08". The race name links to the race page. The card holds the existing podium. This card is the focal moment.
6. **Rest of the season page:** the chart, the drivers and constructors standings, then the calendar, exactly as on `/seasons/YYYY/`.

**Implementation consequence:** the season page's body (status, cards, chart, standings, calendar) moves into one shared partial or macro. Home and `seasons/YYYY/` render the same partial, so they cannot drift apart. Home adds the project line and the latest race card.

## Scope and boundaries

- **Target:** `web/templates/home.html`, a new shared season partial extracted from `season.html`, `web/render.py` (the home context gets the season's standings, chart, races and status), and `tests/test_site.py` (`test_home_introduces_the_project…` is rewritten to match).
- **Stays as is:**
  - All other pages. `/seasons/YYYY/` changes only by gaining the shared status line (see open decisions).
  - DESIGN.md tokens and components, the sidebar, the footer, and the page `<title>`, meta description and Open Graph tags.
- **Anti-goals:**
  - No hero, illustration or new tiles.
  - No JavaScript.
  - No promotional copy about the platform beyond the one line.
  - No restating of Kubernetes, Argo CD or Prometheus on home; About keeps that.

## States and ranges

- **Which season:** the season of the latest race with results. This is today's `_latest_race` rule. Between seasons, home shows the last finished season, labelled "Final", until the new season's first race has results.
- **Season in progress:** cards say "Leader of …", and the status reads "After round N of M". N is the latest round with results. When standings lag the results, the round shown is the standings' round, as `lagging_round` does today.
- **No constructors' championship (before 1958):** the existing "No constructors' championship this season." note.
- **No stored rounds:** no chart, as today.
- **Latest race:** always has results, by definition of the rule.
- **Ranges:** 7 to 24 or more races, 20 to 30 or more drivers in standings, and long Grand Prix names in the latest race label. The label must wrap cleanly at 320px.

## Interaction and layout

- **Sidebar on home:** "Home" is active and the "2024 season" section with its race list is shown. On phones the race list stays hidden, as on other pages.
- **Order is the hierarchy:** status → answer (champion) → latest event (podium) → evidence (chart, tables) → calendar.
- **Phones:** cards stack, as on the season page.
- **Link canonicals:** home keeps the root canonical. The season page keeps its own. The duplicated content is intentional and both are legitimate entry points.

## Constraints and open decisions

- **Binding constraints:**
  - No JavaScript.
  - WCAG 2.2 AA: axe in CI.
  - No sideways scroll at 320px.
  - English strings now, in templates, short enough for pt/es later.
  - The data date stays in the footer as well.
- **Built:** the status line ("Final" / "After round N of M · Data as of …") also appears on `/seasons/YYYY/`, because the body is shared. This also closes critique F8 and partly F23.
- **Not decided here:** the date format (ISO is kept; see F14) and the visible-link styling site-wide (F1, the polish pass). Home's own project-line links are styled as links either way.

## Known follow-ups

- Fixed: on phones the nav pill now reads "<year> Championship", since the "<year> season" heading is hidden there (critique F5).
