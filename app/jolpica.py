"""Client for the Jolpica F1 API (Ergast-compatible historical data)."""

import logging
import os
import time
from collections.abc import Callable, Iterator

import httpx
from pyrate_limiter import Duration, Limiter, Rate

# ADR-006: stay under Jolpica's 4 requests/s burst and 500 requests/hour limits,
# and under its undocumented limit of about 20 requests a minute (amendment).
REQUEST_RATES = [Rate(1, Duration.SECOND), Rate(18, Duration.MINUTE), Rate(450, Duration.HOUR)]

# ADR-006 amendment: a 429 is retried after Retry-After, within these limits.
RETRY_AFTER_DEFAULT = 60
RETRY_AFTER_MAX = 120
MAX_RETRIES = 5

logger = logging.getLogger(__name__)


def default_limiter() -> Limiter:
    """Return a limiter that paces requests as ADR-006 requires.

    Returns:
        An in-memory limiter allowing at most 1 request per second, 18 per
        minute and 450 per rolling hour. It waits for capacity instead of failing.
    """
    return Limiter(REQUEST_RATES)


class UpstreamDataError(RuntimeError):
    """Raised when Jolpica returns an incomplete or inconsistent result set."""


class JolpicaClient:
    """Client for the Jolpica Ergast-compatible historical API.

    Every list endpoint is read with offset pagination, and the rows received
    must match the total Jolpica reports, so a season is never imported
    partially (ADR-006).

    Every request waits for the client's limiter, so all requests sent through
    one client share a single budget; use one client for a whole run, including
    a multi-season backfill.

    A `429` is retried after the time in `Retry-After` (60 seconds when it is
    missing), up to 5 times per request; a wait above 120 seconds or a sixth
    `429` is raised to the caller. Any other HTTP error is raised at once
    (ADR-006 and its amendment). `retries` counts every retry the client has
    made, for the import summary.

    Args:
        base_url: API root. Defaults to `JOLPICA_BASE_URL`, then the public
            Jolpica endpoint.
        limiter: Paces the requests. Defaults to `default_limiter()`.
        sleep: Waits before a retry. Defaults to `time.sleep`.
    """

    PAGE_SIZE = 100

    def __init__(
        self,
        base_url: str | None = None,
        limiter: Limiter | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.base_url = base_url or os.getenv("JOLPICA_BASE_URL", "https://api.jolpi.ca/ergast/f1")
        self.limiter = limiter or default_limiter()
        self.sleep = sleep
        self.retries = 0

    def races(self, season: int) -> list[dict]:
        """Return every race of a season.

        Args:
            season: Championship year.

        Returns:
            Race payloads as published by Jolpica, including circuit details.

        Raises:
            UpstreamDataError: If pages are missing or totals are inconsistent.
            httpx.HTTPError: If a request fails.
            RuntimeError: If the rate limiter refuses a request instead of waiting.
        """
        return [
            race
            for metadata in self._pages(f"{season}/races.json", "race", "races", count_races)
            for race in metadata["RaceTable"]["Races"]
        ]

    def results(self, season: int) -> list[dict]:
        """Return every Grand Prix result of a season, grouped by race.

        Results of a race can span several pages; they are merged so each race
        appears once, in round order.

        Args:
            season: Championship year.

        Returns:
            Race payloads, each with its complete `Results` list.

        Raises:
            UpstreamDataError: If pages are missing or the row count does not
                match the reported total.
            httpx.HTTPError: If a request fails.
            RuntimeError: If the rate limiter refuses a request instead of waiting.
        """
        races_by_round: dict[str, dict] = {}
        pages = self._pages(f"{season}/results.json", "result", "results", count_results)
        for metadata in pages:
            for race in metadata["RaceTable"]["Races"]:
                stored_race = races_by_round.setdefault(
                    race["round"],
                    {
                        **{key: value for key, value in race.items() if key != "Results"},
                        "Results": [],
                    },
                )
                stored_race["Results"].extend(race["Results"])
        return [races_by_round[round_number] for round_number in sorted(races_by_round, key=int)]

    def driver_standings(self, season: int, round_number: int | None = None) -> dict:
        """Return the official driver standings after the latest round, or after one round.

        Args:
            season: Championship year.
            round_number: The round to read; the latest round when None.

        Returns:
            `{"round": int | None, "standings": [...]}`; the list is empty and
            the round is None when Jolpica has no standings for the season or
            the round.

        Raises:
            UpstreamDataError: If pages are missing, totals change, the round
                changes during pagination, or the standings are for another
                round than the one asked for.
            httpx.HTTPError: If a request fails.
            RuntimeError: If the rate limiter refuses a request instead of waiting.
        """
        if round_number is None:
            return self._paginate_standings(f"{season}/driverStandings.json", "DriverStandings")
        table = self._paginate_standings(
            f"{season}/{round_number}/driverStandings.json", "DriverStandings"
        )
        if table["round"] not in (None, round_number):
            raise UpstreamDataError(
                f"Jolpica returned standings for round {table['round']} "
                f"when round {round_number} was asked"
            )
        return table

    def constructor_standings(self, season: int) -> dict:
        """Return the official constructor standings after the latest round.

        Args:
            season: Championship year.

        Returns:
            `{"round": int | None, "standings": [...]}`; the list is empty and
            the round is None when Jolpica has no standings for the season
            (there was no constructors' championship before 1958).

        Raises:
            UpstreamDataError: If pages are missing, totals change, or the round
                changes during pagination.
            httpx.HTTPError: If a request fails.
            RuntimeError: If the rate limiter refuses a request instead of waiting.
        """
        return self._paginate_standings(
            f"{season}/constructorStandings.json", "ConstructorStandings"
        )

    def _paginate_standings(self, path: str, key: str) -> dict:
        """Read a paginated standings resource; see `driver_standings` for the result shape."""
        round_number: int | None = None
        standings: list[dict] = []
        pages = self._pages(path, "standings", "standings", lambda m: len(standings_rows(m, key)))
        for metadata in pages:
            page_round = int(metadata["StandingsTable"]["StandingsLists"][0]["round"])
            if round_number is None:
                round_number = page_round
            elif page_round != round_number:
                raise UpstreamDataError("Jolpica standings round changed during pagination")
            standings.extend(standings_rows(metadata, key))
        return {"round": round_number, "standings": standings}

    def _pages(
        self, path: str, noun: str, plural: str, count_rows: Callable[[dict], int]
    ) -> Iterator[dict]:
        """Yield the `MRData` of each page of a list resource, checked against its total.

        Pages are requested by offset until the rows received, as counted by
        `count_rows`, reach the total Jolpica reports on the first page. A
        changed total, an empty page before the total, or more rows than the
        total raises `UpstreamDataError`, so a season is never read partially.
        Nothing is yielded when the total is 0.
        """
        offset = 0
        expected_total: int | None = None
        received = 0
        while expected_total is None or received < expected_total:
            metadata = self._get(path, {"limit": self.PAGE_SIZE, "offset": offset})["MRData"]
            page_total = int(metadata["total"])
            if expected_total is None:
                expected_total = page_total
            elif page_total != expected_total:
                raise UpstreamDataError(f"Jolpica {noun} total changed during pagination")
            if expected_total == 0:
                return
            page_rows = count_rows(metadata)
            if page_rows == 0:
                raise UpstreamDataError(
                    f"Jolpica returned an empty {noun} page at offset {offset}"
                    f" before {expected_total} rows"
                )
            received += page_rows
            if received > expected_total:
                raise UpstreamDataError(
                    f"Jolpica returned {received} {plural} although its total is {expected_total}"
                )
            offset += page_rows
            yield metadata

    def _get(self, path: str, params: dict[str, int]) -> dict:
        """Wait for the limiter, then send one GET request identifying this application (ADR-002).

        A `429` is retried as the class describes. Returns the JSON body;
        raises `httpx.HTTPStatusError` for an error status that is not retried,
        and `RuntimeError` if the limiter refuses a slot instead of waiting.
        """
        headers = {"User-Agent": "formula-insights-api/0.1 (portfolio project)"}
        for attempt in range(MAX_RETRIES + 1):
            if not self.limiter.try_acquire("jolpica", blocking=True):
                raise RuntimeError("rate limiter refused a request")
            with httpx.Client(timeout=30, headers=headers) as client:
                response = client.get(f"{self.base_url}/{path}", params=params)
            if response.status_code != 429 or attempt == MAX_RETRIES:
                break
            wait = retry_after_seconds(response)
            if wait > RETRY_AFTER_MAX:
                break
            logger.warning(
                "Jolpica rate limit exceeded (HTTP 429); retrying in %s s (retry %s of %s)",
                wait, attempt + 1, MAX_RETRIES,
                extra={"wait_seconds": wait, "attempt": attempt + 1, "path": path},
            )
            self.retries += 1
            self.sleep(wait)
        response.raise_for_status()
        return response.json()


def count_races(metadata: dict) -> int:
    """Count the races on one page of a races resource."""
    return len(metadata["RaceTable"]["Races"])


def count_results(metadata: dict) -> int:
    """Count the results on one page of a results resource; a race can span pages."""
    return sum(len(race["Results"]) for race in metadata["RaceTable"]["Races"])


def standings_rows(metadata: dict, key: str) -> list[dict]:
    """Return the standings rows on one page, or an empty list when it has none."""
    lists = metadata["StandingsTable"]["StandingsLists"]
    return lists[0][key] if lists else []


def retry_after_seconds(response: httpx.Response) -> int:
    """Read how long Jolpica asks to wait before retrying.

    Args:
        response: A `429` response.

    Returns:
        The whole seconds in `Retry-After`, or 60 when it is missing or not a
        number of seconds.
    """
    try:
        return max(0, int(response.headers["Retry-After"]))
    except (KeyError, ValueError):
        return RETRY_AFTER_DEFAULT


def upstream_reason(error: httpx.HTTPError | UpstreamDataError) -> str:
    """Describe a failure caused by Jolpica in one line.

    Args:
        error: The HTTP or data error raised while reading from Jolpica.

    Returns:
        A short reason; for `429`, it includes `Retry-After` when Jolpica sends it.
    """
    if isinstance(error, UpstreamDataError):
        return f"inconsistent data from Jolpica: {error}"
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        if status == 429:
            retry_after = error.response.headers.get("Retry-After")
            suffix = f", retry after {retry_after} s" if retry_after else ""
            return f"Jolpica rate limit exceeded (HTTP 429){suffix}"
        return f"Jolpica returned HTTP {status} for {error.request.url}"
    return f"request to Jolpica failed: {type(error).__name__}: {error}"
