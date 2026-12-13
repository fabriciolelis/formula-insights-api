# Driver standings after every round

## Intent

The public site will get a chart of the drivers' championship over a season:
points after each round, one line per driver. The only numbers that match the
official table are the official standings after each round, as Jolpica
publishes them. Summing race results does not: it misses sprint points
(2021 onwards) and counts results that older scoring rules dropped (before
1991). The API stores only the standings after the latest round today, so it
must also store them after every round. The chart and the driver pages come
in a later change; this one is data and API only.

## Goals

- Store the official driver standings after every round of every season.
- Serve them from a new API endpoint.
- Keep the import within ADR-006's request budget, and the historical data
  dump within its workflow's 330-minute timeout.

## Non-goals

- Constructor standings per round (option B, not chosen: about 2,800 extra
  requests, a 6-hour dump, and a rewrite of the partial-import rule).
- Any change to the site. That is the next change.
- Picking up corrections to a past round once a later round is stored.

## Anti-goals

- The latest-round tables, their endpoints and the partial-import rule of
  ADR-006 must not change behaviour. The site and the daily import keep
  working exactly as today.
- No standings computed by us from results.

## Approaches

- **A, chosen: a new table for drivers only.** One request per past round,
  about 1,150 for the whole history. The dump goes from about 65 minutes to
  about 3 h 40, within its timeout. The existing tables stay as they are.
- **B: keep every round in the existing tables, drivers and constructors.**
  About 2,800 requests, a dump of about 6 h 20 that overruns the timeout and
  would have to be split, and the partial-import rule rewritten. Not chosen.
- **Computing standings from results:** wrong for sprint and dropped-score
  seasons, so rejected.

## Design

### Data

New table `driver_round_standings`: `id`, `season`, `round`, `driver_id`
(FK to `drivers`), `position` (nullable, for excluded drivers),
`position_text`, `points`, `wins`; unique on `(season, round, driver_id)`,
index on `season`. Alembic migration `0005`. Constructors are not stored per
round (the season table already lists a driver's teams).

### Jolpica client

`driver_standings(season, round=None)`: with a round, reads
`{season}/{round}/driverStandings.json` with the same pagination and checks,
and raises `UpstreamDataError` if the response is for another round.

### Import

After results are saved, for one season:

1. The latest round: when the season's standings are imported (same round as
   the latest results), the same rows are written as that round's per-round
   standings. No extra request, and the latest round is rewritten on every
   run, so post-race penalties are picked up until the next race.
2. Every earlier round that has results and no stored per-round standings is
   fetched, one request per round (more only if a round has over 100
   drivers), and its rows replace any stored for that round.
3. Rounds already stored are not fetched again (ADR-006: history is final).

A round that cannot be fetched, or that Jolpica returns empty although it has
results, makes the season `partial` with its reason; rounds already fetched
stay saved, and the next run fetches the rest. Per-round rows are committed
per round, so a long backfill keeps its progress.

New count `driver_round_standings` (new rows), added to the per-season log
line and the run summary.

Cost: a daily run usually adds no request, because the round that just
stopped being the latest was stored while it was the latest. The first run after deploying fetches the current season's
earlier rounds once (about 22 requests). A full backfill adds about 1,150.

### API

`GET /seasons/{year}/standings/drivers/rounds`, rounds in order:

```json
[
  {"round": 1, "standings": [
    {"position": 1, "position_text": "1", "id": "max_verstappen", "points": 26.0, "wins": 1}
  ]}
]
```

Standings in each round are ordered like the season endpoint (position, with
excluded drivers last). An unknown season returns `[]`, like the other
standings endpoints. Names are left out: the site already has them from the
season's standings.

### Tests

Recorded Jolpica fixtures for the per-round endpoint of the 2024 season
(recorded with `tests/fixtures/jolpica/record.py`), and tests for: the
migration, the client's round check, the import (first run, re-run without
new requests, a missing round makes the season partial, the latest round
comes from the season table), and the endpoint.

### Docs and rollout

- platform-docs: an ADR-006 amendment with the new request budget and dump
  duration, and the glossary if a term is needed.
- After merge: promote the image (the migration runs), then regenerate the
  historical data dump so the Publication has every season's rounds.

## Left to the builder

Names of functions and fixtures, how per-round rows are upserted, and the
exact log wording.
