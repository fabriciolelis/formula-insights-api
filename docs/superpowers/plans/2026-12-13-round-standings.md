# Driver standings after every round: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Store Jolpica's official driver standings after every round and serve them at `GET /seasons/{year}/standings/drivers/rounds`.

**Architecture:** A new table `driver_round_standings` (migration 0005). The importer writes the latest round from the season-wide standings it already fetches, and fetches each earlier round with results that is not stored yet, one Jolpica request per round. The latest-round tables and their rules do not change.

**Tech Stack:** Python 3, FastAPI, SQLAlchemy 2, Alembic, httpx, pytest with recorded Jolpica fixtures.

**Spec:** `docs/superpowers/specs/2026-12-13-round-standings-design.md`

## Global Constraints

- The existing endpoints, tables and the partial-import rule (ADR-006) behave exactly as today.
- No standings are computed from results.
- Tests never call the network; per-round responses come from recorded fixtures.
- Per-round rows are committed per round, so an interrupted backfill keeps its progress.

## Review Focus

- A round with results that Jolpica returns empty: the season is `partial` with a reason naming the round (Task 3).
- A failure fetching round 3 of 5: rounds 1 and 2 stay saved, and a re-run fetches only 3 and 4 (Task 3).
- Season standings from another round (today's partial case): earlier rounds are still fetched; the latest round gets no per-round rows (Task 3).
- A season with races but no results yet (calendar only): no per-round request (Task 3).
- Excluded drivers (no position) are listed last in each round (Task 4).

---

### Task 1: Table and migration

**Files:**
- Modify: `app/models.py`
- Create: `migrations/versions/0005_driver_round_standings.py`
- Test: `tests/test_migrations.py` (existing `test_migrations_match_the_models` covers it)

**Interfaces:**
- Produces: model `DriverRoundStanding` (`__tablename__ = "driver_round_standings"`): `id` int PK, `season` int indexed, `round` int, `driver_id` str FK `drivers.id`, `position` int | None, `position_text` str(20), `points` float, `wins` int; `UniqueConstraint("season", "round", "driver_id", name="uq_driver_round_standing")`.

- [ ] **Step 1:** Add the model with a docstring in the style of `DriverStanding`.
- [ ] **Step 2:** Run `uv run pytest tests/test_migrations.py -q`. Expected: `test_migrations_match_the_models` FAILS (model without migration).
- [ ] **Step 3:** Write migration `0005` (revises `0004`), docstring saying historical seasons need a new data dump (ADR-010).
- [ ] **Step 4:** Run `uv run pytest tests/test_migrations.py -q`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: table for driver standings after every round`.

### Task 2: Jolpica client reads one round

**Files:**
- Modify: `app/jolpica.py`, `tests/fixtures/jolpica/record.py`
- Create: `tests/fixtures/jolpica/2024/<round>/driverStandings/offset-0000.json` for rounds 1–23 (recorded)
- Test: `tests/test_jolpica.py`

**Interfaces:**
- Produces: `JolpicaClient.driver_standings(season: int, round_number: int | None = None) -> dict`, same `{"round", "standings"}` shape. With a round it reads `{season}/{round_number}/driverStandings.json` and raises `UpstreamDataError("Jolpica returned standings for round X when round Y was asked")` if the page's round differs.

- [ ] **Step 1: Failing tests**

```python
def test_driver_standings_of_one_round_read_that_rounds_path(): ...
    # a PagesClient-style fake asserts the path is "2024/5/driverStandings.json"
    # and the result is {"round": 5, "standings": [...]}

def test_driver_standings_of_one_round_reject_another_round():
    # page says round 6 when round 5 was asked
    with pytest.raises(UpstreamDataError, match="round 6 when round 5 was asked"): ...
```

- [ ] **Step 2:** Run `uv run pytest tests/test_jolpica.py -q`. Expected: FAIL (unexpected keyword).
- [ ] **Step 3:** Implement in `driver_standings`, reusing `_paginate_standings`.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5:** Make `record.py` also record every round of the season but the last that has results (`driver_standings(season, r)` for `r` in `1..latest-1`), then run `uv run python -m tests.fixtures.jolpica.record 2024` and check `git status` shows only new `2024/<r>/driverStandings` files (the existing ones unchanged or only re-sorted).
- [ ] **Step 6:** Commit `feat: read the driver standings of one round from Jolpica`.

### Task 3: Import standings for every round

**Files:**
- Modify: `app/importer.py`, `app/cli.py` (`ENTITIES`, `summary`)
- Test: `tests/test_round_standings.py` (new), and the count dicts in `tests/test_importer.py`, `tests/test_standings.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: `DriverRoundStanding` (Task 1), `driver_standings(season, round_number)` (Task 2).
- Produces: `SeasonOutcome.counts` gains key `"driver_round_standings"` (new rows). `summary()` appends `, {n} new driver round standings`.

Behaviour (spec, Import): results are saved first as today. Then the season-wide standings are handled exactly as today, except a mismatch no longer returns before the next step; when they are imported, the same driver rows are upserted as the per-round rows of that round (replacing that round's rows). Then every round `r` with results, `r < latest_round`, and no stored per-round rows is fetched, upserted and committed, in round order. The first fetch error or empty round stops the loop and gives reason `driver standings of round {r} could not be fetched: {error}` or `upstream returned no driver standings for round {r}`. The outcome is `partial` with the first reason found (season-wide first), else `imported`.

- [ ] **Step 1: Failing tests** in `tests/test_round_standings.py`, using `FixtureJolpicaClient` for 2024 and small fakes subclassing `FakeJolpica` for the edge cases:

```python
def test_every_round_of_2024_is_stored():
    # 24 rounds; round 1 leader VERSTAPPEN 26 pts; round 24 equals the season table
    # (same driver ids, points and positions as DriverStanding)

def test_a_reimport_fetches_no_round_again():
    # count calls to driver_standings with a round on the second import == 0
    # second outcome counts["driver_round_standings"] == 0

def test_a_round_without_standings_makes_the_season_partial():
    # 3-round fake; round 2 returns {"round": None, "standings": []}
    # status "partial", reason "upstream returned no driver standings for round 2"
    # round 1 rows stored, round 3 (latest) rows stored from the season table

def test_a_failed_round_keeps_the_earlier_rounds_and_the_next_run_fetches_the_rest():
    # 5-round fake failing on round 3 the first time:
    # rounds 1, 2 and 5 stored; second run asks only rounds 3 and 4

def test_season_standings_from_another_round_still_store_earlier_rounds():
    # results to round 3, season standings for round 2 (today's partial case)
    # partial with today's reason; rounds 1 and 2 fetched; no rows for round 3

def test_a_season_without_results_asks_for_no_round():
```

- [ ] **Step 2:** Run `uv run pytest tests/test_round_standings.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement in `Importer`: `_import_round_standings(season: int, round_number: int, standings: list[dict]) -> int` (upsert by `(season, round, driver_id)`, delete that round's rows for drivers not listed, return new rows) and the loop in `import_season`. Update `ENTITIES` and `summary` in `app/cli.py`.
- [ ] **Step 4:** Update the count dicts in the existing tests (`"driver_round_standings": n`), then run `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit `feat: import the driver standings after every round`.

### Task 4: Endpoint

**Files:**
- Modify: `app/main.py`, `README.md` (endpoint list and a sentence on what it returns)
- Test: `tests/test_round_standings.py`

**Interfaces:**
- Produces: `GET /seasons/{year}/standings/drivers/rounds` → `[{"round": int, "standings": [{"position", "position_text", "id", "points", "wins"}]}]`, rounds ascending, standings ordered `position IS NULL, position`; `[]` for an unknown season.

- [ ] **Step 1: Failing tests**

```python
def test_rounds_endpoint_serves_2024():
    # len == 24; [0]["round"] == 1; [0]["standings"][0] == {"position": 1, "position_text": "1",
    #   "id": "max_verstappen", "points": 26.0, "wins": 1}
    # [-1]["standings"] matches /seasons/2024/standings/drivers (id, points, position)

def test_rounds_endpoint_lists_excluded_drivers_last():   # fake with a position_text "E" row

def test_rounds_endpoint_is_empty_for_an_unknown_season():
```

- [ ] **Step 2:** Run `uv run pytest tests/test_round_standings.py -q`. Expected: FAIL (404).
- [ ] **Step 3:** Implement the route next to `driver_standings`.
- [ ] **Step 4:** Run `uv run pytest -q && uv run ruff check .`. Expected: all pass, ruff clean.
- [ ] **Step 5:** Commit `feat: serve the driver standings after every round`.

### Afterwards (not code in this repo)

- platform-docs PR: ADR-006 amendment (about 1,150 more requests for a full backfill, dump about 3 h 40 within its 330-minute timeout; daily import usually adds none).
- After merge: promote the image, then run the data dump workflow for 1950 to the current season.
