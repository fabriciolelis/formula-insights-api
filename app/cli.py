"""Command-line entry point for importing seasons.

Usage: `python -m app.cli <first> [<last>]` or `current`.

Exit codes (ADR-006, amendment of 2026-12-09): 0 when every season was
imported, 3 when one or more seasons were partial imports and none failed, 1
when a season failed or the import could not start, 2 for a wrong command line.
"""

import argparse
import json
import logging
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import NoReturn

from app.database import SchemaNotReadyError, SessionLocal, ensure_schema_ready
from app.importer import Importer
from app.jolpica import JolpicaClient
from app.logs import configure_logging

logger = logging.getLogger(__name__)

ENTITIES = (
    "races", "results", "driver_standings", "constructor_standings", "driver_round_standings"
)


def summary(season: int, counts: dict[str, int]) -> str:
    """Format the per-entity counts of an import as one line.

    Args:
        season: The imported season.
        counts: New rows per entity, as returned by `Importer.import_season`.

    Returns:
        A human-readable summary line.
    """
    return (
        f"Imported season {season}: {counts['races']} new races, "
        f"{counts['results']} new results, {counts['driver_standings']} new driver standings, "
        f"{counts['constructor_standings']} new constructor standings, "
        f"{counts['driver_round_standings']} new driver round standings"
    )


CURRENT = "current"


def season_argument(value: str) -> int | str:
    """Accept a season year or the word `current`.

    Args:
        value: The command-line value.

    Returns:
        The year as an integer, or `CURRENT`.

    Raises:
        argparse.ArgumentTypeError: If the value is neither.
    """
    if value == CURRENT:
        return CURRENT
    try:
        return int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"expected a season year or '{CURRENT}', got '{value}'"
        ) from None


def parse_arguments(argv: list[str] | None = None, today: date | None = None) -> argparse.Namespace:
    """Read the seasons and options from the command line.

    `current` stands for the season of the current calendar year in UTC, so a
    scheduled daily import needs no yearly change.

    Args:
        argv: Arguments without the program name; defaults to `sys.argv[1:]`.
        today: The date that `current` resolves against; defaults to today in UTC.

    Returns:
        `seasons`, the seasons to import in ascending order, and `summary`, the
        file to write the import summary to as JSON, or `None`.
    """
    parser = argparse.ArgumentParser(
        description="Import Formula 1 seasons from Jolpica, paced as ADR-006 requires."
    )
    parser.add_argument(
        "first",
        type=season_argument,
        help=f"season to import, first season of a range, or '{CURRENT}' for this UTC year",
    )
    parser.add_argument("last", type=int, nargs="?", help="last season of the range (inclusive)")
    parser.add_argument(
        "--summary", metavar="FILE", help="also write the import summary to FILE as JSON"
    )
    args = parser.parse_args(argv)
    if args.first == CURRENT:
        if args.last is not None:
            parser.error(f"'{CURRENT}' imports one season and takes no last season")
        season = (today or datetime.now(UTC).date()).year
        seasons = range(season, season + 1)
    else:
        last = args.first if args.last is None else args.last
        if last < args.first:
            parser.error("last season must not be before the first season")
        seasons = range(args.first, last + 1)
    return argparse.Namespace(seasons=seasons, summary=args.summary)


def main(argv: list[str] | None = None) -> None:
    """Import the season or season range given on the command line.

    All seasons share one Jolpica client, so pacing covers the whole run. A
    partial season does not stop the import: a backfill continues and lists
    every partial season in the summary, then exits with code 3. The import
    stops at the first season that fails and exits with code 1 and the reason,
    so a scheduled run is reported as failed (ADR-006). Seasons imported before
    the failure are kept; imports are idempotent, so a rerun can start from the
    failed season. Nothing is imported unless the database schema is migrated
    (ADR-007).

    Args:
        argv: Arguments without the program name; defaults to `sys.argv[1:]`.
    """
    configure_logging()
    arguments = parse_arguments(argv)
    run = ImportRun(arguments.seasons, arguments.summary)
    try:
        ensure_schema_ready()
    except SchemaNotReadyError as error:
        print(f"Import not started: {error}", file=sys.stderr)
        run.finish("failure", reason=str(error))
        sys.exit(1)
    client = JolpicaClient()
    run.client = client
    for season in arguments.seasons:
        try:
            with SessionLocal() as session:
                outcome = Importer(session, client).import_season(season)
        except Exception as error:
            # The summary line must end every import, even on a bug or a
            # surprise from Jolpica or the database (platform-docs#10). The
            # traceback goes to its own log line, as the summary keeps only the
            # error's repr.
            logger.exception(
                "Unexpected error importing season %s", season, extra={"season": season}
            )
            fail(run, season, f"unexpected error: {error!r}")
        if outcome.status == "failed":
            fail(run, season, outcome.reason)
        run.log_season(season, outcome.counts)
        run.seasons_imported += 1
        if outcome.status == "partial":
            run.partial_seasons.append({"season": season, "reason": outcome.reason})
            print(f"Season {season} is a partial import: {outcome.reason}", file=sys.stderr)
    if run.partial_seasons:
        run.finish("partial")
        sys.exit(3)
    run.finish("success")


class ImportRun:
    """Tracks one import for its log lines and the summary line that ends it.

    The summary line, with the condition of the import's Job, is the ingestion
    signal (platform-docs#10): every import ends with exactly one.
    """

    def __init__(self, seasons: range, summary_file: str | None = None) -> None:
        self.seasons = seasons
        self.summary_file = summary_file
        self.client: JolpicaClient | None = None
        self.seasons_imported = 0
        self.counts = dict.fromkeys(ENTITIES, 0)
        self.partial_seasons: list[dict[str, object]] = []

    def log_season(self, season: int, counts: dict[str, int]) -> None:
        """Log the rows one season added and add them to the run's totals.

        Args:
            season: The season.
            counts: New rows per entity.
        """
        for entity in ENTITIES:
            self.counts[entity] += counts[entity]
        logger.info(summary(season, counts), extra={"season": season, "counts": counts})

    def finish(self, outcome: str, **fields: object) -> None:
        """Log the summary line that ends the import, and write it to the summary file if asked.

        Args:
            outcome: `success`, `partial` or `failure`.
            **fields: Extra fields, such as `reason` and `failed_season`.
        """
        summary = {
            "outcome": outcome,
            "first_season": self.seasons[0],
            "last_season": self.seasons[-1],
            "seasons_imported": self.seasons_imported,
            "counts": self.counts,
            "partial_seasons": self.partial_seasons,
            "rate_limit_retries": self.client.retries if self.client else 0,
            **fields,
        }
        logger.info("Import summary", extra=summary)
        if self.summary_file:
            Path(self.summary_file).write_text(json.dumps(summary, indent=2) + "\n")


def fail(run: ImportRun, season: int, reason: str) -> NoReturn:
    """Report a failed season on stderr, log the summary line, and exit with code 1.

    Args:
        run: The import, which knows all its seasons, to say where a rerun should start.
        season: The season that failed.
        reason: Why the season failed.
    """
    seasons = run.seasons
    run.finish("failure", failed_season=season, reason=reason)
    print(f"Import of season {season} failed: {reason}", file=sys.stderr)
    remaining = range(season + 1, seasons[-1] + 1)
    if remaining:
        skipped = (
            f"season {remaining[0]}"
            if len(remaining) == 1
            else f"seasons {remaining[0]}-{remaining[-1]}"
        )
        print(f"Skipped {skipped}; rerun from {season} to continue.", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
