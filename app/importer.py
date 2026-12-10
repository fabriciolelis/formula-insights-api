"""Idempotent import of a Formula 1 season from Jolpica into the database."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

import httpx
from sqlalchemy import Select, delete, exists, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.jolpica import JolpicaClient, UpstreamDataError, upstream_reason
from app.models import (
    Constructor,
    ConstructorStanding,
    Driver,
    DriverStanding,
    DriverStandingConstructor,
    Race,
    RaceResult,
)


@dataclass(frozen=True)
class SeasonOutcome:
    """How the import of one season ended (ADR-006, amendment of 2026-12-09).

    Attributes:
        status: `imported` when races, results and standings were saved;
            `partial` when races and results were saved but the stored
            standings were kept (a partial import); `failed` when nothing was
            saved.
        counts: New rows per entity: `races`, `results`, `driver_standings`,
            and `constructor_standings`. Updated rows are not counted.
        reason: Why the season was partial or failed; `None` when imported.
    """

    status: Literal["imported", "partial", "failed"]
    counts: dict[str, int]
    reason: str | None = None


class Importer:
    """Imports a season idempotently: re-running it updates rows instead of duplicating them.

    Args:
        session: Database session the import writes to.
        client: Source of Jolpica data (a fixture client in tests).
    """

    def __init__(self, session: Session, client: JolpicaClient) -> None:
        self.session = session
        self.client = client

    def import_season(self, season: int) -> SeasonOutcome:
        """Import races, results, and official standings for one season.

        Races and results are committed first. Standings replace the stored
        ones only when they are complete and from the same round as the latest
        results; otherwise the stored standings are kept (ADR-006).

        Args:
            season: Championship year.

        Returns:
            The season's outcome with its new-row counts. It is `failed`, with
            nothing saved, when races or results cannot be fetched or are
            incomplete; `partial` when races and results were saved but the
            standings could not be fetched, came from another round, or were
            empty although standings were already stored; `imported` otherwise.
        """
        counts = {"races": 0, "results": 0, "driver_standings": 0, "constructor_standings": 0}
        try:
            races = {int(race["round"]): race for race in self.client.races(season)}
            results = self.client.results(season)
        except (UpstreamDataError, httpx.HTTPError) as error:
            return SeasonOutcome("failed", counts, upstream_reason(error))

        for round_number, payload in races.items():
            race, created = self._upsert_race(season, round_number, payload)
            counts["races"] += created
            result_payload = next(
                (item for item in results if int(item["round"]) == round_number), {"Results": []}
            )
            for result in result_payload["Results"]:
                counts["results"] += self._upsert_result(race, result)

        # Results are saved even if the standings below cannot be updated.
        self.session.commit()

        latest_round = max((int(item["round"]) for item in results if item["Results"]), default=None)
        try:
            driver_table = self.client.driver_standings(season)
            constructor_table = self.client.constructor_standings(season)
        except (UpstreamDataError, httpx.HTTPError) as error:
            return SeasonOutcome("partial", counts, f"standings could not be fetched: {error}")

        tables = ((_DRIVERS, driver_table), (_CONSTRUCTORS, constructor_table))
        for kind, table in tables:
            if table["standings"] and table["round"] != latest_round:
                return SeasonOutcome(
                    "partial",
                    counts,
                    f"{kind.name} standings are for round {table['round']}, "
                    f"but results go to round {latest_round}",
                )
            if not table["standings"] and self._has_standings(kind.model, season):
                return SeasonOutcome(
                    "partial", counts, f"upstream returned no {kind.name} standings; kept the stored ones"
                )

        for kind, table in tables:
            counts[f"{kind.name}_standings"] = self._import_standings(season, table, kind)
        self.session.commit()
        return SeasonOutcome("imported", counts)

    def _has_standings(self, model: type[DriverStanding | ConstructorStanding], season: int) -> bool:
        return bool(self.session.scalar(select(exists().where(model.season == season))))

    def _upsert_race(self, season: int, round_number: int, payload: dict) -> tuple[Race, int]:
        race = self.session.scalar(select(Race).where(Race.season == season, Race.round == round_number))
        created = int(race is None)
        race = race or Race(season=season, round=round_number)
        circuit = payload["Circuit"]
        race.name = payload["raceName"]
        race.race_date = date.fromisoformat(payload["date"])
        race.circuit_id = circuit["circuitId"]
        race.circuit_name = circuit["circuitName"]
        location = circuit.get("Location", {})
        race.circuit_locality = location.get("locality")
        race.circuit_country = location.get("country")
        self.session.add(race)
        self.session.flush()
        return race, created

    def _upsert_result(self, race: Race, payload: dict) -> int:
        driver = self._driver(payload["Driver"])
        constructor = self._constructor(payload["Constructor"])
        number = payload["number"]
        result = self.session.scalar(
            select(RaceResult).where(
                RaceResult.race_id == race.id,
                RaceResult.driver_id == driver.id,
                # Rows imported before car numbers were stored have none; claim them.
                or_(RaceResult.number == number, RaceResult.number.is_(None)),
            )
        )
        created = int(result is None)
        result = result or RaceResult(race_id=race.id, driver_id=driver.id, constructor_id=constructor.id)
        result.number = number
        result.constructor_id = constructor.id
        result.position = int(payload["position"]) if payload["position"].isdigit() else None
        result.position_text = payload["positionText"]
        result.points = float(payload["points"])
        result.status = payload["status"]
        self.session.add(result)
        return created

    def _import_standings(self, season: int, table: dict, kind: "_StandingsKind") -> int:
        """Upsert one kind of standings and delete rows no longer published upstream."""
        if not table["standings"]:
            return 0
        model, id_column = kind.model, kind.id_column
        created = 0
        entity_ids = []
        for payload in table["standings"]:
            entity_id = kind.find_entity(self, payload[kind.key]).id
            entity_ids.append(entity_id)
            standing = self.session.scalar(
                select(model).where(model.season == season, id_column == entity_id)
            )
            created += int(standing is None)
            standing = standing or model(season=season, **{id_column.key: entity_id})
            self._apply_standing(standing, table["round"], payload)
            kind.apply_extra(self, standing, payload)
            self.session.add(standing)
            self.session.flush()
        stale = (model.season == season, id_column.not_in(entity_ids))
        kind.delete_children(self.session, select(model.id).where(*stale))
        self.session.execute(delete(model).where(*stale))
        return created

    @staticmethod
    def _apply_standing(
        standing: DriverStanding | ConstructorStanding, round_number: int, payload: dict
    ) -> None:
        """Copy one standings row; entries without a numeric position (excluded) get None."""
        position = payload.get("position", "")
        standing.round = round_number
        standing.position = int(position) if position.isdigit() else None
        standing.position_text = payload["positionText"]
        standing.points = float(payload["points"])
        standing.wins = int(payload["wins"])

    def _apply_constructors(self, standing: DriverStanding, teams: list[dict]) -> None:
        """Set the constructors of a driver's standings row, in Jolpica's order.

        Existing rows are updated in place, so a re-import never inserts a row
        with a key that is still in the session.
        """
        existing = {row.ordinal: row for row in standing.constructors}
        rows = []
        for ordinal, team in enumerate(teams):
            row = existing.get(ordinal) or DriverStandingConstructor(ordinal=ordinal)
            row.constructor_id = self._constructor(team).id
            rows.append(row)
        standing.constructors = rows

    def _driver(self, payload: dict) -> Driver:
        driver = self.session.get(Driver, payload["driverId"])
        if driver is None:
            driver = Driver(
                id=payload["driverId"],
                given_name=payload["givenName"],
                family_name=payload["familyName"],
                nationality=payload.get("nationality"),
            )
            self.session.add(driver)
            self.session.flush()
        return driver

    def _constructor(self, payload: dict) -> Constructor:
        constructor = self.session.get(Constructor, payload["constructorId"])
        if constructor is None:
            constructor = Constructor(
                id=payload["constructorId"],
                name=payload["name"],
                nationality=payload.get("nationality"),
            )
            self.session.add(constructor)
            self.session.flush()
        return constructor


@dataclass(frozen=True)
class _StandingsKind:
    """How one kind of official standings (drivers or constructors) is stored.

    Attributes:
        name: Name used in counts and messages (`driver` or `constructor`).
        model: Table the standings are stored in.
        id_column: The model's column holding the driver or constructor id.
        key: Payload key of the driver or constructor (`Driver` or `Constructor`).
        find_entity: Returns the stored driver or constructor for that payload.
        apply_extra: Stores what only this kind has, after the common fields.
        delete_children: Deletes rows that depend on the standings about to be
            deleted; receives a select of their ids.
    """

    name: str
    model: type[DriverStanding] | type[ConstructorStanding]
    id_column: InstrumentedAttribute[str]
    key: str
    find_entity: Callable[[Importer, dict], Driver | Constructor]
    apply_extra: Callable[[Importer, Any, dict], None] = lambda importer, standing, payload: None
    delete_children: Callable[[Session, Select], None] = lambda session, ids: None


def _delete_driver_constructors(session: Session, standing_ids: Select) -> None:
    """Delete the constructor rows of these driver standings.

    Done explicitly because SQLite does not enforce ON DELETE CASCADE by default.
    """
    session.execute(
        delete(DriverStandingConstructor).where(
            DriverStandingConstructor.driver_standing_id.in_(standing_ids)
        )
    )


_DRIVERS = _StandingsKind(
    name="driver",
    model=DriverStanding,
    id_column=DriverStanding.driver_id,
    key="Driver",
    find_entity=Importer._driver,
    apply_extra=lambda importer, standing, payload: importer._apply_constructors(
        standing, payload["Constructors"]
    ),
    delete_children=_delete_driver_constructors,
)
_CONSTRUCTORS = _StandingsKind(
    name="constructor",
    model=ConstructorStanding,
    id_column=ConstructorStanding.constructor_id,
    key="Constructor",
    find_entity=Importer._constructor,
)
