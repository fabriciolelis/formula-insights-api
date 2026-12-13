import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text

from app import database
from app.importer import Importer
from app.main import app
from app.models import Race, RaceResult
from tests.fixtures.jolpica.client import FixtureJolpicaClient
from tests.migrations import upgrade

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
# GitHub Actions sets CI=true: there the test must run, so a missing URL fails instead of skipping.
RUNNING_IN_CI = os.getenv("CI") == "true"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not TEST_DATABASE_URL and not RUNNING_IN_CI, reason="TEST_DATABASE_URL is not set"
    ),
]


@pytest.fixture
def postgres_engine(bind_database):
    """Engine bound to a throwaway schema, so the test never touches existing tables."""
    if not TEST_DATABASE_URL:
        pytest.fail("TEST_DATABASE_URL must be set when running in CI")
    schema = f"test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(TEST_DATABASE_URL)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(TEST_DATABASE_URL, connect_args={"options": f"-csearch_path={schema}"})
    upgrade(engine)  # the schema comes from the migrations, as in a real deployment
    bind_database(engine)
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def test_2024_season_import_is_complete_and_idempotent_on_postgres(postgres_engine):
    with database.SessionLocal() as session:
        importer = Importer(session, FixtureJolpicaClient())
        assert importer.import_season(2024).counts == {
            "races": 24, "results": 479, "driver_standings": 24, "constructor_standings": 10,
            "driver_round_standings": 519,
        }
        assert importer.import_season(2024).counts == {
            "races": 0, "results": 0, "driver_standings": 0, "constructor_standings": 0,
            "driver_round_standings": 0,
        }
        assert session.scalar(select(func.count()).select_from(Race)) == 24
        assert session.scalar(select(func.count()).select_from(RaceResult)) == 479

    with TestClient(app) as client:
        races = client.get("/seasons/2024/races").json()
        assert len(races) == 24
        assert races[0]["name"] == "Bahrain Grand Prix"
        results = client.get("/seasons/2024/races/1/results").json()
        assert len(results) == 20
        assert results[0]["driver"]["id"] == "max_verstappen"
        drivers = client.get("/seasons/2024/standings/drivers").json()
        assert (drivers[0]["id"], drivers[0]["points"]) == ("max_verstappen", 437)
        constructors = client.get("/seasons/2024/standings/constructors").json()
        assert (constructors[0]["id"], constructors[0]["points"]) == ("mclaren", 666)
