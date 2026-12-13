"""Driver standings after every round (docs/superpowers/specs/2026-12-13-round-standings-design.md)."""

import httpx
from sqlalchemy import select

from app import database
from app.importer import Importer
from app.models import DriverRoundStanding, DriverStanding
from tests.fixtures.jolpica.client import FixtureJolpicaClient
from tests.test_importer import FakeJolpica

DRIVER = {"driverId": "test-driver", "givenName": "Test", "familyName": "Driver",
          "nationality": "Test"}
TEAM = {"constructorId": "test-team", "name": "Test Team", "nationality": "Test"}


def standing(points: int, position: str = "1") -> dict:
    return {"position": position, "positionText": position, "points": str(points), "wins": "1",
            "Driver": DRIVER, "Constructors": [TEAM]}


class RoundsJolpica(FakeJolpica):
    """A season of `rounds` races, each won by the test driver (25 points a round).

    Args:
        rounds: Races in the season, all with results.
        season_round: The round of the season-wide standings.
        empty: Rounds Jolpica returns no standings for.
        failing: Rounds whose request fails.
    """

    def __init__(self, rounds: int, season_round: int | None = None,
                 empty: frozenset[int] = frozenset(), failing: frozenset[int] = frozenset(),
                 with_results: bool = True) -> None:
        self.rounds = rounds
        self.season_round = season_round or rounds
        self.empty = empty
        self.failing = failing
        self.with_results = with_results
        self.asked: list[int] = []

    def races(self, season):
        race = super().races(season)[0]
        return [{**race, "round": str(r)} for r in range(1, self.rounds + 1)]

    def results(self, season):
        if not self.with_results:
            return []
        result = super().results(season)[0]
        return [{**result, "round": str(r)} for r in range(1, self.rounds + 1)]

    def driver_standings(self, season, round_number=None):
        if round_number is None:
            if not self.with_results:
                return {"round": None, "standings": []}
            return {"round": self.season_round, "standings": [standing(25 * self.season_round)]}
        self.asked.append(round_number)
        if round_number in self.failing:
            raise httpx.ConnectError("connection refused")
        if round_number in self.empty:
            return {"round": None, "standings": []}
        return {"round": round_number, "standings": [standing(25 * round_number)]}

    def constructor_standings(self, season):
        table = super().constructor_standings(season)
        return {**table, "round": self.season_round if self.with_results else None,
                "standings": table["standings"] if self.with_results else []}


def stored_rounds(session) -> dict[int, float]:
    rows = session.scalars(select(DriverRoundStanding).order_by(DriverRoundStanding.round))
    return {row.round: row.points for row in rows}


def test_every_round_of_2024_is_stored(sqlite_engine):
    with database.SessionLocal() as session:
        outcome = Importer(session, FixtureJolpicaClient()).import_season(2024)
        assert outcome.status == "imported"
        rows = session.scalars(select(DriverRoundStanding)).all()
        assert sorted({row.round for row in rows}) == list(range(1, 25))
        assert outcome.counts["driver_round_standings"] == len(rows)
        first = session.scalar(
            select(DriverRoundStanding).where(
                DriverRoundStanding.round == 1, DriverRoundStanding.position == 1
            )
        )
        assert (first.driver_id, first.points, first.wins) == ("max_verstappen", 26.0, 1)
        last = {(row.driver_id, row.position, row.points) for row in rows if row.round == 24}
        season = {(row.driver_id, row.position, row.points)
                  for row in session.scalars(select(DriverStanding))}
        assert last == season


def test_a_reimport_fetches_no_round_again(sqlite_engine):
    jolpica = RoundsJolpica(4)
    with database.SessionLocal() as session:
        Importer(session, jolpica).import_season(2024)
        assert jolpica.asked == [1, 2, 3]
        jolpica.asked.clear()
        outcome = Importer(session, jolpica).import_season(2024)
        assert jolpica.asked == []
        assert outcome.counts["driver_round_standings"] == 0
        assert stored_rounds(session) == {1: 25.0, 2: 50.0, 3: 75.0, 4: 100.0}


def test_the_latest_round_is_rewritten_from_the_season_standings(sqlite_engine):
    jolpica = RoundsJolpica(2)
    with database.SessionLocal() as session:
        Importer(session, jolpica).import_season(2024)
        jolpica.driver_standings = lambda season, round_number=None: {
            "round": 2, "standings": [standing(48)]  # a penalty after the race
        }
        Importer(session, jolpica).import_season(2024)
        assert stored_rounds(session) == {1: 25.0, 2: 48.0}


def test_a_round_without_standings_makes_the_season_partial(sqlite_engine):
    with database.SessionLocal() as session:
        outcome = Importer(session, RoundsJolpica(3, empty=frozenset({2}))).import_season(2024)
        assert outcome.status == "partial"
        assert outcome.reason == "upstream returned no driver standings for round 2"
        assert stored_rounds(session) == {1: 25.0, 3: 75.0}


def test_a_failed_round_keeps_the_earlier_rounds_and_the_next_run_fetches_the_rest(sqlite_engine):
    jolpica = RoundsJolpica(5, failing=frozenset({3}))
    with database.SessionLocal() as session:
        outcome = Importer(session, jolpica).import_season(2024)
        assert outcome.status == "partial"
        assert outcome.reason == (
            "driver standings of round 3 could not be fetched: "
            "request to Jolpica failed: ConnectError: connection refused"
        )
        assert stored_rounds(session) == {1: 25.0, 2: 50.0, 5: 125.0}

        jolpica.failing = frozenset()
        jolpica.asked.clear()
        outcome = Importer(session, jolpica).import_season(2024)
        assert outcome.status == "imported"
        assert jolpica.asked == [3, 4]
        assert stored_rounds(session) == {1: 25.0, 2: 50.0, 3: 75.0, 4: 100.0, 5: 125.0}


def test_season_standings_from_another_round_still_store_earlier_rounds(sqlite_engine):
    jolpica = RoundsJolpica(3, season_round=2)
    with database.SessionLocal() as session:
        outcome = Importer(session, jolpica).import_season(2024)
        assert outcome.status == "partial"
        assert outcome.reason == "driver standings are for round 2, but results go to round 3"
        assert jolpica.asked == [1, 2]
        assert stored_rounds(session) == {1: 25.0, 2: 50.0}


def test_a_season_without_results_asks_for_no_round(sqlite_engine):
    jolpica = RoundsJolpica(3, with_results=False)
    with database.SessionLocal() as session:
        outcome = Importer(session, jolpica).import_season(2024)
        assert outcome.status == "imported"
        assert jolpica.asked == []
        assert stored_rounds(session) == {}


def api_client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


def test_rounds_endpoint_serves_2024(sqlite_engine):
    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)
    client = api_client()

    rounds = client.get("/seasons/2024/standings/drivers/rounds").json()

    assert [entry["round"] for entry in rounds] == list(range(1, 25))
    assert rounds[0]["standings"][0] == {
        "position": 1, "position_text": "1", "id": "max_verstappen", "points": 26.0, "wins": 1
    }
    season = client.get("/seasons/2024/standings/drivers").json()
    assert [(row["id"], row["position"], row["points"]) for row in rounds[-1]["standings"]] == [
        (row["id"], row["position"], row["points"]) for row in season
    ]


class ExcludedDriverJolpica(RoundsJolpica):
    def driver_standings(self, season, round_number=None):
        table = super().driver_standings(season, round_number)
        excluded = {**standing(0, "E"), "position": "",
                    "Driver": {**DRIVER, "driverId": "excluded-driver"}}
        return {**table, "standings": [excluded, *table["standings"]]}


def test_rounds_endpoint_lists_excluded_drivers_last(sqlite_engine):
    with database.SessionLocal() as session:
        Importer(session, ExcludedDriverJolpica(2)).import_season(2024)

    rounds = api_client().get("/seasons/2024/standings/drivers/rounds").json()

    assert [[row["id"] for row in entry["standings"]] for entry in rounds] == [
        ["test-driver", "excluded-driver"], ["test-driver", "excluded-driver"]
    ]
    assert rounds[0]["standings"][1]["position"] is None


def test_rounds_endpoint_is_empty_for_an_unknown_season(sqlite_engine):
    assert api_client().get("/seasons/1949/standings/drivers/rounds").json() == []
