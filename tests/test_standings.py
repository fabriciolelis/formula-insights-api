import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import database
from app.importer import Importer, SeasonOutcome
from app.jolpica import UpstreamDataError
from app.main import app
from app.models import (
    ConstructorStanding,
    DriverStanding,
    DriverStandingConstructor,
    Race,
    RaceResult,
)
from tests.fixtures.jolpica.client import FixtureJolpicaClient
from tests.test_importer import FakeJolpica


def test_2024_standings_match_the_official_championship_including_sprints(sqlite_engine):
    with database.SessionLocal() as session:
        counts = Importer(session, FixtureJolpicaClient()).import_season(2024).counts
    assert counts["driver_standings"] == 24
    assert counts["constructor_standings"] == 10

    with TestClient(app) as client:
        drivers = client.get("/seasons/2024/standings/drivers").json()
        constructors = client.get("/seasons/2024/standings/constructors").json()

    assert [(d["position"], d["id"], d["points"]) for d in drivers[:2]] == [
        (1, "max_verstappen", 437),
        (2, "norris", 374),
    ]
    assert drivers[0]["wins"] == 9
    assert [(c["position"], c["id"], c["points"]) for c in constructors[:2]] == [
        (1, "mclaren", 666),
        (2, "ferrari", 652),
    ]


def test_every_standings_row_says_which_round_it_reflects(sqlite_engine):
    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)

    with TestClient(app) as client:
        drivers = client.get("/seasons/2024/standings/drivers").json()
        constructors = client.get("/seasons/2024/standings/constructors").json()

    assert {row["round"] for row in drivers} == {24}
    assert {row["round"] for row in constructors} == {24}


class ExcludedConstructorJolpica(FakeJolpica):
    """Mirrors how Jolpica reports an excluded team, e.g. McLaren in 2007."""

    def constructor_standings(self, season):
        team = {"constructorId": "test-team", "name": "Test Team", "nationality": "Test"}
        excluded = {"constructorId": "excluded-team", "name": "Excluded", "nationality": "Test"}
        return {
            "round": 1,
            "standings": [
                {"positionText": "E", "points": "0", "wins": "0", "Constructor": excluded},
                {
                    "position": "1",
                    "positionText": "1",
                    "points": "25",
                    "wins": "1",
                    "Constructor": team,
                },
            ],
        }


def test_excluded_constructors_have_no_position_and_are_listed_last(sqlite_engine):
    with database.SessionLocal() as session:
        Importer(session, ExcludedConstructorJolpica()).import_season(2024)

    with TestClient(app) as client:
        constructors = client.get("/seasons/2024/standings/constructors").json()

    assert [(c["id"], c["position"], c["position_text"]) for c in constructors] == [
        ("test-team", 1, "1"),
        ("excluded-team", None, "E"),
    ]


class FailingStandingsJolpica(FakeJolpica):
    def driver_standings(self, season):
        raise UpstreamDataError("Jolpica standings total changed during pagination")


class LaterRoundStandingsJolpica(FakeJolpica):
    def driver_standings(self, season):
        table = super().driver_standings(season)
        return {**table, "round": 2}


class EmptyStandingsJolpica(FakeJolpica):
    def driver_standings(self, season):
        return {"round": None, "standings": []}

    def constructor_standings(self, season):
        return {"round": None, "standings": []}


def count(session, model):
    return session.scalar(select(func.count()).select_from(model))


def test_a_complete_season_is_imported(sqlite_engine):
    with database.SessionLocal() as session:
        outcome = Importer(session, FakeJolpica()).import_season(2024)
    assert outcome == SeasonOutcome(
        "imported",
        {"races": 1, "results": 1, "driver_standings": 1, "constructor_standings": 1,
         "driver_round_standings": 1},
    )


def test_standings_that_cannot_be_fetched_make_a_partial_import(sqlite_engine):
    with database.SessionLocal() as session:
        outcome = Importer(session, FailingStandingsJolpica()).import_season(2024)
        assert outcome.status == "partial"
        assert outcome.reason == (
            "standings could not be fetched: Jolpica standings total changed during pagination"
        )
        assert outcome.counts["results"] == 1
        assert count(session, RaceResult) == 1
        assert count(session, DriverStanding) == 0


def test_standings_from_another_round_make_a_partial_import(sqlite_engine):
    with database.SessionLocal() as session:
        outcome = Importer(session, LaterRoundStandingsJolpica()).import_season(2024)
        assert outcome.status == "partial"
        assert outcome.reason == "driver standings are for round 2, but results go to round 1"
        assert outcome.counts == {
            "races": 1, "results": 1, "driver_standings": 0, "constructor_standings": 0,
            "driver_round_standings": 0,
        }
        assert count(session, RaceResult) == 1
        assert count(session, DriverStanding) == 0


def test_missing_standings_keep_the_stored_ones_in_a_partial_import(sqlite_engine):
    with database.SessionLocal() as session:
        Importer(session, FakeJolpica()).import_season(2024)
        outcome = Importer(session, EmptyStandingsJolpica()).import_season(2024)
        assert outcome.status == "partial"
        assert outcome.reason == "upstream returned no driver standings; kept the stored ones"
        assert count(session, DriverStanding) == 1
        assert count(session, ConstructorStanding) == 1


class FailingRacesJolpica(FakeJolpica):
    error: Exception

    def __init__(self, error):
        self.error = error

    def races(self, season):
        raise self.error


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (UpstreamDataError("Jolpica race total changed during pagination"),
         "inconsistent data from Jolpica: Jolpica race total changed during pagination"),
        (httpx.ConnectError("connection refused"),
         "request to Jolpica failed: ConnectError: connection refused"),
    ],
)
def test_races_or_results_that_cannot_be_fetched_fail_the_season(sqlite_engine, error, reason):
    with database.SessionLocal() as session:
        outcome = Importer(session, FailingRacesJolpica(error)).import_season(2024)
        assert outcome == SeasonOutcome(
            "failed",
            {"races": 0, "results": 0, "driver_standings": 0, "constructor_standings": 0,
             "driver_round_standings": 0},
            reason,
        )
        assert count(session, Race) == 0


def test_seasons_without_standings_import_cleanly(sqlite_engine):
    """Early seasons have no constructors' championship upstream; that is not an error."""
    with database.SessionLocal() as session:
        outcome = Importer(session, EmptyStandingsJolpica()).import_season(2024)
    assert outcome.status == "imported"
    counts = outcome.counts
    assert counts["results"] == 1
    assert counts["constructor_standings"] == 0


def test_driver_standings_carry_the_constructors_each_driver_raced_for(sqlite_engine):
    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)

    with TestClient(app) as client:
        drivers = {d["id"]: d for d in client.get("/seasons/2024/standings/drivers").json()}

    assert drivers["bearman"]["constructors"] == [
        {"id": "ferrari", "name": "Ferrari"},
        {"id": "haas", "name": "Haas F1 Team"},
    ], "in Jolpica's order, which is the order the driver raced for them"
    assert drivers["max_verstappen"]["constructors"] == [{"id": "red_bull", "name": "Red Bull"}]
    assert all(len(d["constructors"]) == 1 for i, d in drivers.items() if i != "bearman")


def test_reimporting_a_season_keeps_one_row_per_driver_and_constructor(sqlite_engine):
    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)
        Importer(session, FixtureJolpicaClient()).import_season(2024)
        assert count(session, DriverStandingConstructor) == 25  # 24 drivers, Bearman twice


def test_driver_standings_and_results_carry_each_drivers_nationality(sqlite_engine):
    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)

    with TestClient(app) as client:
        drivers = {d["id"]: d for d in client.get("/seasons/2024/standings/drivers").json()}
        results = client.get("/seasons/2024/races/1/results").json()

    assert drivers["max_verstappen"]["nationality"] == "Dutch"
    assert drivers["hamilton"]["nationality"] == "British"
    assert results[0]["driver"]["nationality"] == "Dutch"


def test_a_driver_without_a_known_nationality_has_none(sqlite_engine):
    class NoNationalityJolpica(FakeJolpica):
        def driver_standings(self, season):
            table = super().driver_standings(season)
            del table["standings"][0]["Driver"]["nationality"]
            return table

        def results(self, season):
            rows = super().results(season)
            del rows[0]["Results"][0]["Driver"]["nationality"]
            return rows

    with database.SessionLocal() as session:
        Importer(session, NoNationalityJolpica()).import_season(2024)

    with TestClient(app) as client:
        assert client.get("/seasons/2024/standings/drivers").json()[0]["nationality"] is None
        result = client.get("/seasons/2024/races/1/results").json()[0]
        assert result["driver"]["nationality"] is None


class WithoutBearmanAndHaasJolpica(FixtureJolpicaClient):
    """2024 standings after upstream dropped Bearman and Haas, as after a correction."""

    def driver_standings(self, season):
        table = super().driver_standings(season)
        table["standings"] = [s for s in table["standings"] if s["Driver"]["driverId"] != "bearman"]
        return table

    def constructor_standings(self, season):
        table = super().constructor_standings(season)
        table["standings"] = [
            s for s in table["standings"] if s["Constructor"]["constructorId"] != "haas"
        ]
        return table


def standings_ids(client, kind):
    return [row["id"] for row in client.get(f"/seasons/2024/standings/{kind}").json()]


@pytest.fixture
def standings_before_and_after_upstream_drops_bearman_and_haas(sqlite_engine):
    """Driver constructor rows and API ids, before and after the second import."""
    snapshots = []
    with database.SessionLocal() as session:
        for jolpica in (FixtureJolpicaClient(), WithoutBearmanAndHaasJolpica()):
            Importer(session, jolpica).import_season(2024)
            with TestClient(app) as client:
                snapshots.append({
                    "driver_constructors": count(session, DriverStandingConstructor),
                    "drivers": standings_ids(client, "drivers"),
                    "constructors": standings_ids(client, "constructors"),
                })
    return snapshots


def test_drivers_no_longer_in_the_upstream_standings_are_removed(
    standings_before_and_after_upstream_drops_bearman_and_haas,
):
    before, after = standings_before_and_after_upstream_drops_bearman_and_haas
    assert set(before["drivers"]) - set(after["drivers"]) == {"bearman"}
    assert len(after["drivers"]) == len(before["drivers"]) - 1
    assert after["driver_constructors"] == before["driver_constructors"] - 2, (
        "Bearman raced for Ferrari and Haas; both rows go with him"
    )


def test_constructors_no_longer_in_the_upstream_standings_are_removed(
    standings_before_and_after_upstream_drops_bearman_and_haas,
):
    before, after = standings_before_and_after_upstream_drops_bearman_and_haas
    assert set(before["constructors"]) - set(after["constructors"]) == {"haas"}
    assert len(after["constructors"]) == len(before["constructors"]) - 1
