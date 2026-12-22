from sqlalchemy import create_engine, func, select, update
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.importer import Importer
from app.models import Race, RaceResult


class FakeJolpica:
    def races(self, season):
        return [{"round": "1", "raceName": "Test Grand Prix", "date": "2024-03-02",
                 "Circuit": {"circuitId": "test", "circuitName": "Test Circuit"}}]

    def results(self, season):
        return [
            {
                "round": "1",
                "Results": [
                    {
                        "number": "1",
                        "position": "1",
                        "positionText": "1",
                        "points": "25",
                        "status": "Finished",
                        "Driver": {
                            "driverId": "test-driver",
                            "givenName": "Test",
                            "familyName": "Driver",
                            "nationality": "Test",
                        },
                        "Constructor": {
                            "constructorId": "test-team",
                            "name": "Test Team",
                            "nationality": "Test",
                        },
                    }
                ],
            }
        ]

    def driver_standings(self, season):
        return {"round": 1, "standings": [{"position": "1", "positionText": "1", "points": "25",
                "wins": "1", "Driver": {"driverId": "test-driver", "givenName": "Test",
                "familyName": "Driver", "nationality": "Test"},
                "Constructors": [{"constructorId": "test-team", "name": "Test Team",
                                  "nationality": "Test"}]}]}

    def constructor_standings(self, season):
        return {"round": 1, "standings": [{"position": "1", "positionText": "1", "points": "25",
                "wins": "1", "Constructor": {"constructorId": "test-team", "name": "Test Team",
                "nationality": "Test"}}]}


def test_import_is_idempotent():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    importer = Importer(session, FakeJolpica())

    assert importer.import_season(2024).counts == {
        "races": 1, "results": 1, "driver_standings": 1, "constructor_standings": 1,
        "driver_round_standings": 1,
    }
    assert importer.import_season(2024).counts == {
        "races": 0, "results": 0, "driver_standings": 0, "constructor_standings": 0,
        "driver_round_standings": 0,
    }
    assert session.scalar(select(func.count()).select_from(Race)) == 1
    assert session.scalar(select(func.count()).select_from(RaceResult)) == 1


class SharedDriveJolpica(FakeJolpica):
    """Like 1956 round 1: Fangio won in car 34 and retired in car 30."""

    def results(self, season):
        race = super().results(season)[0]
        win = race["Results"][0]
        retired = {**win, "number": "30", "position": "13", "positionText": "R", "points": "0",
                   "status": "Fuel pump"}
        return [{**race, "Results": [{**win, "number": "34"}, retired]}]


def test_a_driver_can_have_two_results_in_one_race():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    importer = Importer(session, SharedDriveJolpica())

    assert importer.import_season(1956).counts["results"] == 2
    assert importer.import_season(1956).counts["results"] == 0
    stored = session.scalars(select(RaceResult).order_by(RaceResult.position)).all()
    stored_pairs = [(result.number, result.position_text) for result in stored]
    assert stored_pairs == [("34", "1"), ("30", "R")]


def test_results_imported_before_car_numbers_are_claimed_not_duplicated():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    importer = Importer(session, FakeJolpica())
    importer.import_season(2024)
    session.execute(update(RaceResult).values(number=None))  # as left by migration 0002
    session.commit()

    assert importer.import_season(2024).counts["results"] == 0
    assert session.scalars(select(RaceResult.number)).all() == ["1"]


def _race(round_number, name):
    return {"round": str(round_number), "raceName": name, "date": f"2023-0{round_number}-01",
            "Circuit": {"circuitId": name.lower(), "circuitName": f"{name} Circuit"}}


class RenumberedJolpica(FakeJolpica):
    """A season whose race list can change between imports, as after a cancellation."""

    def __init__(self, races, with_results=True):
        self.race_list = races
        self.with_results = with_results

    def races(self, season):
        return self.race_list

    def results(self, season):
        return super().results(season) if self.with_results else []


def _stored_rounds(session):
    return session.execute(select(Race.round, Race.name).order_by(Race.round)).all()


def test_a_round_jolpica_no_longer_lists_is_deleted():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    client = RenumberedJolpica([_race(1, "Bahrain"), _race(2, "Imola"), _race(3, "Monaco")])
    Importer(session, client).import_season(2023)

    # Imola is cancelled: Jolpica drops it and Monaco becomes round 2.
    client.race_list = [_race(1, "Bahrain"), _race(2, "Monaco")]
    Importer(session, client).import_season(2023)

    assert _stored_rounds(session) == [(1, "Bahrain"), (2, "Monaco")]


def test_an_empty_race_list_deletes_nothing():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    client = RenumberedJolpica([_race(1, "Bahrain"), _race(2, "Imola")])
    Importer(session, client).import_season(2023)

    client.race_list, client.with_results = [], False
    Importer(session, client).import_season(2023)

    assert _stored_rounds(session) == [(1, "Bahrain"), (2, "Imola")]


def test_a_dropped_round_with_saved_results_is_kept():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    client = RenumberedJolpica([_race(1, "Bahrain"), _race(2, "Imola")])
    Importer(session, client).import_season(2023)

    client.race_list, client.with_results = [_race(2, "Imola")], False
    Importer(session, client).import_season(2023)

    assert _stored_rounds(session) == [(1, "Bahrain"), (2, "Imola")]
    assert session.scalar(select(func.count()).select_from(RaceResult)) == 1
