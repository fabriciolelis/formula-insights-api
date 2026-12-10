"""Render the public site from the Formula Insights API.

The renderer is a client of the API's HTTP endpoints only; it never reads the
database (ADR-010). Every page is a directory with an `index.html`, and every
internal link is relative, so the site works under any path on GitHub Pages.
"""

import shutil
from datetime import datetime
from pathlib import Path

import httpx
from jinja2 import Environment, PackageLoader, select_autoescape

from web.colours import team_colour
from web.flags import country_flag, nationality_flag, undecided_labels

FIRST_SEASON = 1950

env = Environment(
    loader=PackageLoader("web"),
    autoescape=select_autoescape(),
    trim_blocks=True,
    lstrip_blocks=True,
)
env.filters["team_colour"] = team_colour
env.filters["nationality_flag"] = nationality_flag
env.filters["country_flag"] = country_flag

STATIC = Path(__file__).parent / "static"


def render_site(
    client: httpx.Client, out: Path, *, data_date: datetime, current_year: int
) -> list[str]:
    """Write every page of the public site under `out`.

    Args:
        client: An HTTP client whose base URL is the API.
        out: The directory to write the site into.
        data_date: When the site's data was taken, shown on every page.
        current_year: The last season to look for; seasons from 1950 up to it
            that have no races are left out. A season is finished when its last
            round has results; until then its standings show leaders.

    Returns:
        The nationalities and countries in the data that have no flag decision
        (see `web.flags.undecided_labels`); empty when every value is decided.

    Raises:
        ValueError: If no season has races, so a publication never replaces
            the site with an empty one.
    """
    races = {}
    for year in range(FIRST_SEASON, current_year + 1):
        if season_races := _get(client, f"/seasons/{year}/races"):
            races[year] = season_races
    seasons = list(races)
    if not seasons:
        raise ValueError(f"no season from {FIRST_SEASON} to {current_year} has races")
    common = {"data_date": data_date}
    shutil.copytree(STATIC / "flags", out / "flags", dirs_exist_ok=True)
    results = {
        (year, race["round"]): _get(client, f"/seasons/{year}/races/{race['round']}/results")
        for year, season_races in races.items()
        for race in season_races
    }
    latest = _latest_race(races, results)
    top_five = _get(client, f"/seasons/{latest['race']['season']}/standings/drivers")[:5]
    _write(out, "", "home.html", latest=latest, top_five=top_five, active="home", **common)
    _write(out, "about", "about.html", active="about", **common)
    standings = {}
    for year, season_races in races.items():
        drivers = _get(client, f"/seasons/{year}/standings/drivers")
        constructors = _get(client, f"/seasons/{year}/standings/constructors")
        results_round = max(
            (race["round"] for race in season_races if results[(year, race["round"])]),
            default=None,
        )
        standings[year] = {
            "drivers": drivers,
            "constructors": constructors,
            "finished": bool(results[(year, season_races[-1]["round"])]),
            "race_count": len(season_races),
            "lagging_round": _lagging_round(drivers + constructors, results_round),
        }
    _write(
        out, "seasons", "seasons.html",
        seasons=[{"year": year, **standings[year]} for year in reversed(seasons)],
        active="seasons", **common,
    )
    for year, season_races in races.items():
        _write(
            out, f"seasons/{year}", "season.html",
            year=year, races=season_races, active="season", **standings[year], **common,
        )
        for race in season_races:
            _write(
                out, f"seasons/{year}/races/{race['round']}", "race.html",
                year=year, races=season_races, race=race, active="race",
                results=results[(year, race["round"])], **common,
            )
    return undecided_labels(
        {result["driver"]["nationality"] for race_results in results.values()
         for result in race_results},
        {race["circuit"]["country"] for season_races in races.values() for race in season_races},
    )


def _lagging_round(rows: list[dict], results_round: int | None) -> int | None:
    """The round the standings reflect, when it is earlier than the latest results.

    After a partial import the stored standings stay at an earlier round while
    newer results are published (ADR-006); the season page then says so. Driver
    and constructor rows are taken together, and the earliest round wins.

    Returns:
        That round, or None when the standings are up to date or empty.
    """
    if not rows or results_round is None:
        return None
    standings_round = min(row["round"] for row in rows)
    return standings_round if standings_round < results_round else None


def _latest_race(races: dict[int, list[dict]], results: dict[tuple[int, int], list]) -> dict:
    """The most recent race that has results, looking back across seasons.

    Before the first race of a season, the latest results are last season's.
    """
    for year in sorted(races, reverse=True):
        for race in reversed(races[year]):
            if race_results := results[(year, race["round"])]:
                return {"race": race, "results": race_results}
    raise ValueError("no race has results")


def _get(client: httpx.Client, path: str):
    response = client.get(path)
    response.raise_for_status()
    return response.json()


def _write(out: Path, path: str, template: str, **context) -> None:
    target = out / path / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    depth = len(Path(path).parts)
    html = env.get_template(template).render(root="../" * depth or "./", **context)
    target.write_text(html, encoding="utf-8")
