"""HTTP API serving imported Formula 1 races, results, and standings."""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import database
from app.database import SessionLocal, ensure_schema_ready
from app.logs import configure_logging
from app.metrics import instrument
from app.models import (
    Constructor,
    ConstructorStanding,
    Driver,
    DriverRoundStanding,
    DriverStanding,
    DriverStandingConstructor,
    Race,
    RaceResult,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Log as JSON, and refuse to start unless the database schema is migrated (ADR-007).

    Logging is configured here rather than in the container command, so the
    image needs no uvicorn log config; uvicorn's first startup lines, written
    before this runs, stay plain text.
    """
    configure_logging()
    ensure_schema_ready()
    yield


app = FastAPI(title="Formula Insights API", version="0.1.0", lifespan=lifespan)
instrument(app)


def session_dependency():
    """Provide a database session for one request and close it afterwards.

    Yields:
        A SQLAlchemy session.
    """
    with SessionLocal() as session:
        yield session


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check: reports that the process is running, without touching the database."""
    return {"status": "ok"}


@app.get("/ready")
def ready() -> JSONResponse:
    """Readiness check: 200 when the database answers, 503 within 2 s when it does not.

    A failing readiness check takes the pod out of service without restarting
    it; `/health` is the liveness check.
    """
    if database.is_ready():
        return JSONResponse({"status": "ready"})
    return JSONResponse({"status": "unavailable"}, status_code=503)


@app.get("/seasons/{year}/races")
def season_races(year: int, session: Session = Depends(session_dependency)):
    """Races of a season in round order, with date and circuit.

    Each race includes its locality and country.
    """
    races = session.scalars(select(Race).where(Race.season == year).order_by(Race.round)).all()
    return [
        {
            "season": race.season,
            "round": race.round,
            "name": race.name,
            "date": race.race_date,
            "circuit": {
                "id": race.circuit_id,
                "name": race.circuit_name,
                "locality": race.circuit_locality,
                "country": race.circuit_country,
            },
        }
        for race in races
    ]


@app.get("/seasons/{year}/standings/drivers")
def driver_standings(year: int, session: Session = Depends(session_dependency)):
    """Official driver standings, including sprint points and penalties, as published upstream.

    Each driver carries their nationality as Jolpica publishes it, and the
    constructors they raced for in the season, in the order they raced for them.
    Every row carries the round the standings reflect, which lags the latest
    results after a partial import.
    """
    rows = session.execute(
        select(DriverStanding, Driver)
        .join(Driver)
        .where(DriverStanding.season == year)
        .order_by(DriverStanding.position.is_(None), DriverStanding.position)
        .options(
            selectinload(DriverStanding.constructors).joinedload(
                DriverStandingConstructor.constructor
            )
        )
    ).all()
    return [
        {
            "position": standing.position,
            "position_text": standing.position_text,
            "id": driver.id,
            "given_name": driver.given_name,
            "family_name": driver.family_name,
            "nationality": driver.nationality,
            "points": standing.points,
            "wins": standing.wins,
            "round": standing.round,
            "constructors": [
                {"id": row.constructor.id, "name": row.constructor.name}
                for row in standing.constructors
            ],
        }
        for standing, driver in rows
    ]


@app.get("/seasons/{year}/standings/drivers/rounds")
def driver_round_standings(year: int, session: Session = Depends(session_dependency)):
    """Official driver standings after every round of a season, rounds in order.

    Each round is the table Jolpica published after it, so totals include
    sprint points, penalties and dropped results. Drivers carry only their id;
    their names are in the season's standings. A round whose standings are not
    imported yet is left out.
    """
    rows = session.scalars(
        select(DriverRoundStanding)
        .where(DriverRoundStanding.season == year)
        .order_by(
            DriverRoundStanding.round,
            DriverRoundStanding.position.is_(None),
            DriverRoundStanding.position,
        )
    )
    rounds: dict[int, list[dict]] = {}
    for row in rows:
        rounds.setdefault(row.round, []).append(
            {
                "position": row.position,
                "position_text": row.position_text,
                "id": row.driver_id,
                "points": row.points,
                "wins": row.wins,
            }
        )
    return [
        {"round": round_number, "standings": standings}
        for round_number, standings in rounds.items()
    ]


@app.get("/seasons/{year}/standings/constructors")
def constructor_standings(year: int, session: Session = Depends(session_dependency)):
    """Official constructor standings, including sprint points and penalties, as published upstream.

    Every row carries the round the standings reflect, which lags the latest
    results after a partial import.
    """
    rows = session.execute(
        select(ConstructorStanding, Constructor)
        .join(Constructor)
        .where(ConstructorStanding.season == year)
        .order_by(ConstructorStanding.position.is_(None), ConstructorStanding.position)
    ).all()
    return [
        {
            "position": standing.position,
            "position_text": standing.position_text,
            "id": constructor.id,
            "name": constructor.name,
            "points": standing.points,
            "wins": standing.wins,
            "round": standing.round,
        }
        for standing, constructor in rows
    ]


@app.get("/seasons/{year}/races/{round_number}/results")
def race_results(year: int, round_number: int, session: Session = Depends(session_dependency)):
    """Results of one race in finishing order; returns 404 if the race is unknown."""
    race = session.scalar(select(Race).where(Race.season == year, Race.round == round_number))
    if race is None:
        raise HTTPException(status_code=404, detail="race not found")
    rows = session.execute(
        select(RaceResult, Driver, Constructor)
        .join(Driver)
        .join(Constructor)
        .where(RaceResult.race_id == race.id)
        .order_by(RaceResult.position)
    ).all()
    return [
        {
            "position": result.position,
            "position_text": result.position_text,
            "points": result.points,
            "status": result.status,
            "driver": {
                "id": driver.id,
                "given_name": driver.given_name,
                "family_name": driver.family_name,
                "nationality": driver.nationality,
            },
            "constructor": {"id": constructor.id, "name": constructor.name},
        }
        for result, driver, constructor in rows
    ]
