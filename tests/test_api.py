from fastapi.testclient import TestClient

from app import database
from app.importer import Importer
from app.main import app
from tests.test_importer import FakeJolpica


def test_imported_data_is_served_from_api(sqlite_engine):
    with database.SessionLocal() as session:
        Importer(session, FakeJolpica()).import_season(2024)

    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        races = client.get("/seasons/2024/races").json()
        assert races[0]["name"] == "Test Grand Prix"
        assert client.get("/seasons/2024/standings/drivers").json()[0]["points"] == 25
        result = client.get("/seasons/2024/races/1/results").json()[0]
        assert result["driver"]["id"] == "test-driver"


def test_races_carry_their_circuit_locality_and_country(sqlite_engine):
    from tests.fixtures.jolpica.client import FixtureJolpicaClient

    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)

    with TestClient(app) as client:
        bahrain = client.get("/seasons/2024/races").json()[0]

    assert bahrain["circuit"] == {
        "id": "bahrain",
        "name": "Bahrain International Circuit",
        "locality": "Sakhir",
        "country": "Bahrain",
    }


class LocatedJolpica(FakeJolpica):
    def races(self, season):
        races = super().races(season)
        races[0]["Circuit"]["Location"] = {"locality": "Testville", "country": "Testland"}
        return races


def test_a_race_without_a_location_has_none_and_a_reimport_fills_it(sqlite_engine):
    with database.SessionLocal() as session:
        Importer(session, FakeJolpica()).import_season(2024)
    with TestClient(app) as client:
        circuit = client.get("/seasons/2024/races").json()[0]["circuit"]
    assert circuit["locality"] is None and circuit["country"] is None

    with database.SessionLocal() as session:
        Importer(session, LocatedJolpica()).import_season(2024)
    with TestClient(app) as client:
        circuit = client.get("/seasons/2024/races").json()[0]["circuit"]
    assert (circuit["locality"], circuit["country"]) == ("Testville", "Testland")
