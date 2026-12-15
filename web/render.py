"""Render the public site from the Formula Insights API.

The renderer is a client of the API's HTTP endpoints only; it never reads the
database (ADR-010). Every page is a directory with an `index.html`, and every
internal link is relative, so the site works under any path on GitHub Pages.
The one exception is `404.html`, which the host serves at any depth: when the
site's public URL is known, its links start from that URL's path.
"""

import shutil
import string
import unicodedata
from datetime import datetime
from itertools import groupby
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from jinja2 import Environment, PackageLoader, select_autoescape

from web.careers import by_nationality, driver_careers, nationality_slug
from web.chart import season_chart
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
env.filters["nationality_slug"] = nationality_slug

STATIC = Path(__file__).parent / "static"


def render_site(
    client: httpx.Client,
    out: Path,
    *,
    data_date: datetime,
    current_year: int,
    site_url: str | None = None,
) -> list[str]:
    """Write every page of the public site under `out`.

    Args:
        client: An HTTP client whose base URL is the API.
        out: The directory to write the site into.
        data_date: When the site's data was taken, shown on every page.
        current_year: The last season to look for; seasons from 1950 up to it
            that have no races are left out. A season is finished when its last
            round has results; until then its standings show leaders.
        site_url: The site's public URL, ending in "/", such as
            "https://fabriciolelis.github.io/formula-insights-api/". With it,
            pages get a canonical URL and an Open Graph image, and the 404
            page links from its path; without it they have neither and the
            404 page links from "/".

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
    if site_url is not None and not site_url.endswith("/"):
        raise ValueError(f"the site URL must end in '/': {site_url}")
    common = {"data_date": data_date, "site_url": site_url}
    shutil.copytree(STATIC, out, dirs_exist_ok=True)
    results = {
        (year, race["round"]): _get(client, f"/seasons/{year}/races/{race['round']}/results")
        for year, season_races in races.items()
        for race in season_races
    }
    latest = _latest_race(races, results)
    _write(out, "about", "about.html", active="about", **common)
    not_found = out / "404.html"
    not_found.write_text(
        env.get_template("404.html").render(
            root=urlsplit(site_url).path if site_url else "/", page_path=None, **common
        ),
        encoding="utf-8",
    )
    standings = {}
    for year, season_races in races.items():
        drivers = _get(client, f"/seasons/{year}/standings/drivers")
        constructors = _get(client, f"/seasons/{year}/standings/constructors")
        results_round = max(
            (race["round"] for race in season_races if results[(year, race["round"])]),
            default=None,
        )
        finished = bool(results[(year, season_races[-1]["round"])])
        lagging_round = _lagging_round(drivers + constructors, results_round)
        standings[year] = {
            "drivers": drivers,
            "constructors": constructors,
            "finished": finished,
            "race_count": len(season_races),
            "lagging_round": lagging_round,
            "status": _status(
                finished, results_round, lagging_round, len(season_races), data_date
            ),
        }
    _write(
        out, "seasons", "seasons.html",
        seasons=[{"year": year, **standings[year]} for year in reversed(seasons)],
        active="seasons", **common,
    )
    latest_season = latest["race"]["season"]
    for year, season_races in races.items():
        rounds = _get(client, f"/seasons/{year}/standings/drivers/rounds")
        chart = season_chart(rounds, standings[year]["drivers"], season_races)
        _write(
            out, f"seasons/{year}", "season.html",
            year=year, races=season_races, chart=chart, active="season",
            **standings[year], **common,
        )
        if year == latest_season:
            _write(
                out, "", "home.html",
                year=year, races=season_races, chart=chart, latest=latest, active="home",
                **standings[year], **common,
            )
        for index, race in enumerate(season_races):
            _write(
                out, f"seasons/{year}/races/{race['round']}", "race.html",
                year=year, races=season_races, race=race, active="race",
                previous_race=season_races[index - 1] if index else None,
                next_race=season_races[index + 1] if index + 1 < len(season_races) else None,
                results=results[(year, race["round"])], **common,
            )
    careers = driver_careers(results, standings)
    calendar = {
        year: {race["round"]: race for race in season_races}
        for year, season_races in races.items()
    }
    _write(
        out, "drivers", "drivers.html",
        groups=_by_initial(sorted(careers.values(), key=_surname_order)),
        letters=string.ascii_uppercase, count=len(careers), active="drivers", **common,
    )
    nationalities = by_nationality(careers)
    _write(out, "drivers/nationalities", "nationalities.html", nationalities=nationalities,
           active="drivers", **common)
    for nationality in nationalities:
        _write(out, f"drivers/nationalities/{nationality['slug']}", "nationality.html",
               nationality=nationality, active="drivers", **common)
    for career in careers.values():
        _write(out, f"drivers/{career['id']}", "driver.html", career=career, active="drivers",
               calendar=calendar, **common)
    return undecided_labels(
        {result["driver"]["nationality"] for race_results in results.values()
         for result in race_results},
        {race["circuit"]["country"] for season_races in races.values() for race in season_races},
    )


def _surname_order(career: dict) -> tuple[str, str]:
    """Sort by surname, then given name, ignoring accents and case (Hülkenberg after Hamilton)."""
    return (_plain(career["family_name"]), _plain(career["given_name"]))


def _by_initial(careers: list[dict]) -> list[tuple[str, list[dict]]]:
    """Group careers already in surname order by the plain initial of the surname (Ü is U)."""
    return [
        (initial, list(group))
        for initial, group in groupby(
            careers, key=lambda career: _plain(career["family_name"])[:1].upper()
        )
    ]


def _plain(text: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFKD", text) if not unicodedata.combining(char)
    ).casefold()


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


def _status(
    finished: bool,
    results_round: int | None,
    lagging_round: int | None,
    race_count: int,
    data_date: datetime,
) -> str:
    """The line under a season's heading: how far its standings go, and the data date.

    Standings that lag the results name their own round, even in a finished
    season; otherwise a finished season is final and one in progress names the
    latest round with results.
    """
    data = f"Data as of {data_date:%Y-%m-%d %H:%M} UTC"
    if lagging_round:
        return f"Standings after round {lagging_round} of {race_count} · {data}"
    if finished:
        return f"Final · {data}"
    if results_round:
        return f"After round {results_round} of {race_count} · {data}"
    return data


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
    html = env.get_template(template).render(
        root="../" * depth or "./", page_path=f"{path}/" if path else "", **context
    )
    target.write_text(html, encoding="utf-8")
