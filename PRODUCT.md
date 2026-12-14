# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Portfolio visitors (glossary term in `platform-docs`): anonymous people who read Formula Insights data in a web browser, without an account and without changing anything. Two groups, weighted equally:

- **F1 readers** who come to look something up: who won a season, how a championship unfolded round by round, a race's results, a driver's career.
- **Hiring reviewers** (recruiters, engineering managers) judging the maintainer's platform engineering work. For them the site is evidence that the delivery path is real and well built.

Neither group is subordinate: the site must be a genuine F1 reference and, by being one, show engineering craft.

## Product Purpose

The public site is the static publication of Formula Insights data: every Formula 1 season since 1950, with champions, standings, calendars, race results, driver careers and a points-after-every-round chart per season. It is rendered from the API's read endpoints, so it is also the visible end of the platform's delivery path.

Success means a reader answers their F1 question quickly and accurately. Credibility with reviewers follows from that, not from decoration.

## Positioning

Formula Insights is a small, independent F1 reference whose every page is generated from a real API, on a schedule, from the same release the `local` environment runs. Each page states the date its data was taken. It is not a news, live-timing or fan site, and it is not affiliated with Formula 1, the FIA or any team.

## Operating Context

- Published to GitHub Pages (`fabriciolelis.github.io/formula-insights-api`) by the Publication workflow four times a day (ADR-010, ADR-011). A failed publication leaves the previous one online; data can be several hours old, older when runs fail.
- Rendered by `web/` (Python and Jinja) from the API: `python -m web --api-url ... --out site --data-date ...`.
- Page types: home, seasons list, season, race, drivers list, driver, about, 404.
- Visitors arrive from the maintainer's portfolio, shared links (Open Graph image in `web/static/og.png`) and search; any device from 320px wide up.

## Capabilities and Constraints

- **No JavaScript** on the site (ADR-010). Interactivity is limited to links, hover and native HTML; the season chart is SVG plus HTML labels, with a table of the same numbers.
- **Static and relative**: every page is a directory with `index.html`, every link is relative, so the site works under any path.
- **Data comes only from the API** (Jolpica F1 via the importer). Standings mirror official tables, including excluded entries (`position_text` `E`, listed last). Seasons without stored round standings have no chart. Nationality or country may be null.
- **Languages**: English only now, at the root. Portuguese and Spanish come later under `/pt/` and `/es/`; interface text will move to one file per language then, so layouts must tolerate longer strings.
- **Verification** in CI: internal links checked against a fixture API; headless Chromium at 320, 375 and 1280px (no sideways scroll on any page or card, podium surnames on one line); axe-core finds no WCAG 2.2 AA violation.
- Platform evidence (SLOs, dashboards) is not shown on the site; the About page explains how it is built and links the repositories.

## Brand Commitments

- Name: **Formula Insights**.
- Every page's footer credits Jolpica F1 and CC BY-NC-SA 4.0, with links. The site's generated content is published under CC BY-NC-SA 4.0.
- Country flags are flag-icons SVGs (MIT), served by the site, credited on the About page. Historical nationalities without a current country (for example East German) show no flag rather than a present-day one. No emoji flags.
- Teams are shown with generic helmet icons in team colours, never team logos.
- Every page shows the date its data was taken.

## Evidence on Hand

- Real data: every season from 1950 to the current one, from the historical data dump plus the current-season import.
- Assets: `web/static/favicon.svg`, `web/static/og.png` (source `web/og-image.html`), `web/static/flags/`.
- Copy: `web/templates/about.html`.
- No testimonials, usage numbers, press or user research exist. Do not invent them.

## Product Principles

1. **The data is the product.** Every page answers a concrete F1 question first; nothing on the page competes with that answer.
2. **Accurate to the source.** Show what Jolpica publishes, including exclusions, nulls and partial seasons, honestly, rather than smoothing them over.
3. **Craft is the proof.** For reviewers, the evidence is speed, accessibility, correctness and freshness, not claims about them.
4. **Works without anything.** No JavaScript, no account, any screen from 320px, any path prefix.
5. **Honest about freshness.** The data date is always visible; a stale page never pretends to be live.

## Accessibility & Inclusion

WCAG 2.2 AA, enforced by axe-core in CI. No horizontal scroll at 320px. Charts carry an equivalent data table. Future Portuguese and Spanish translations must fit the same layouts.
