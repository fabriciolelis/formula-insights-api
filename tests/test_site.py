import re
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, update

from app import database
from app.importer import Importer
from app.main import app
from app.models import ConstructorStanding, Driver, DriverStanding, Race
from tests.fixtures.jolpica.client import FixtureJolpicaClient
from web.__main__ import main, parse_args
from web.flags import COUNTRY_FLAGS, NATIONALITY_FLAGS, NO_FLAG
from web.render import render_site

DATA_DATE = datetime(2026, 11, 28, 7, 12, tzinfo=UTC)


@pytest.fixture
def site(sqlite_engine, tmp_path) -> Path:
    """The public site rendered from the real API over the recorded 2024 season.

    The current year is 2025, which has no data, so it must be left out.
    """
    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)
    with TestClient(app) as client:
        render_site(client, tmp_path, data_date=DATA_DATE, current_year=2025)
    return tmp_path


def page(site: Path, path: str) -> str:
    return (site / path / "index.html").read_text(encoding="utf-8")


def test_season_list_contains_only_seasons_with_races(site):
    seasons = page(site, "seasons")
    assert 'href="2024/"' in seasons
    assert "2025" not in seasons
    assert "2023" not in seasons
    assert not (site / "seasons" / "2025").exists()
    assert not (site / "seasons" / "2023").exists()


def test_season_page_lists_races_in_round_order_with_date_and_circuit(site):
    season = page(site, "seasons/2024")
    bahrain = season.index("Bahrain Grand Prix")
    saudi = season.index("Saudi Arabian Grand Prix")
    abu_dhabi = season.index("Abu Dhabi Grand Prix")
    assert bahrain < saudi < abu_dhabi
    assert "2024-03-02" in season
    assert "Bahrain International Circuit" in season
    assert season.count("Grand Prix</a>") == 24


def test_about_page_explains_the_platform_and_links_its_repositories(site):
    about = page(site, "about")
    for repo in ("formula-insights-api", "platform-gitops", "platform-docs"):
        assert f'href="https://github.com/fabriciolelis/{repo}"' in about


def test_home_is_the_latest_season_with_its_latest_race(site):
    home = page(site, "")
    main = home[home.index('<main id="main">'):]
    assert "<h1>2024 season</h1>" in main
    assert "Final · Data as of 2026-11-28 07:12 UTC" in main
    # the project is one line under the heading, not an intro
    assert 'href="./seasons/">Every Formula 1 season since 1950' in main
    assert 'href="./about/">How it' in main
    assert "Kubernetes" not in main
    # then the season page: champion, latest race, chart, standings, calendar
    order = [main.index(part) for part in (
        'class="champions"', "Latest race · Round 24", 'id="chart-title"',
        'id="drivers"', 'class="card calendar"')]
    assert order == sorted(order)
    latest = section(main, "Latest race", "</section>")
    assert 'href="./seasons/2024/races/24/">Abu Dhabi Grand Prix</a>' in latest
    assert "2024-12-08" in latest
    podium = [latest.index(name) for name in ("NORRIS", "SAINZ", "LECLERC")]
    assert podium == sorted(podium), "podium reads P1, P2, P3; CSS places P1 in the middle"
    assert "George Russell" in section(main, 'id="drivers"', "</table>")
    assert main.count("Grand Prix</a>") == 24 + 1


def test_home_and_the_season_page_show_the_same_season(site):
    def unrooted(html: str) -> str:
        return re.sub(r'(href|src)="(\./|(\.\./)+)', r'\1="', html)

    home, season = unrooted(page(site, "")), unrooted(page(site, "seasons/2024"))
    for part in ('class="champions"', 'id="drivers"', 'id="constructors"', 'class="card calendar"'):
        assert section(home, part, "</section>") == section(season, part, "</section>")


def test_a_finished_season_says_final_with_the_data_date(site):
    assert "Final · Data as of 2026-11-28 07:12 UTC" in page(site, "seasons/2024")


def all_pages(site: Path) -> list[Path]:
    pages = sorted(site.rglob("*.html"))
    assert pages
    return pages


def internal_links(html: str) -> list[str]:
    """The internal page links: `<a href>` only, so the favicon's `<link>` is left out."""
    return [link for link in re.findall(r'<a [^>]*href="([^"]*)"', html)
            if not link.startswith(("https://", "#"))]


def directory_pages(site: Path) -> list[Path]:
    """Every page except 404.html, which the host serves at any depth (web/render.py)."""
    return [path for path in all_pages(site) if path.name != "404.html"]


def test_every_page_is_a_directory_index_and_every_internal_link_resolves(site):
    assert (site / "404.html").is_file()
    for path in directory_pages(site):
        assert path.name == "index.html", path
        links = internal_links(path.read_text(encoding="utf-8"))
        assert links, f"{path} links nowhere"
        for link in links:
            assert not link.startswith("/"), f"{path}: {link} is not relative"
            assert link.endswith("/"), f"{path}: {link} is not a directory link"
            assert (path.parent / link / "index.html").resolve().is_file(), f"{path}: {link}"


def test_every_page_has_the_sidebar_back_home_and_to_the_seasons(site):
    for path in directory_pages(site):
        html = path.read_text(encoding="utf-8")
        nav = html[html.index("<nav"):html.index("</nav>")]
        targets = {(path.parent / link).resolve() for link in internal_links(nav)}
        assert site.resolve() in targets, path
        assert (site / "seasons").resolve() in targets, path


def test_no_page_contains_javascript(site):
    for path in all_pages(site):
        html = path.read_text(encoding="utf-8").lower()
        assert "<script" not in html, path
        assert not re.search(r"\son[a-z]+=", html), path
        assert "javascript:" not in html, path


def test_every_page_credits_jolpica_and_the_licence_and_shows_the_data_date(site):
    for path in all_pages(site):
        html = path.read_text(encoding="utf-8")
        assert 'href="https://github.com/jolpica/jolpica-f1"' in html, path
        assert 'href="https://creativecommons.org/licenses/by-nc-sa/4.0/"' in html, path
        assert "CC BY-NC-SA 4.0" in html, path
        assert "Data as of 2026-11-28 07:12 UTC" in html, path


def test_command_line_renders_the_site_for_the_year_of_the_data_date(sqlite_engine, tmp_path):
    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)
    with TestClient(app) as client:
        main(["--api-url", "http://testserver", "--out", str(tmp_path),
              "--data-date", "2024-12-09T06:30:00Z"], client=client)

    assert "Data as of 2024-12-09 06:30 UTC" in page(tmp_path, "")
    assert 'href="2024/"' in page(tmp_path, "seasons")


def test_an_api_without_any_season_is_an_error_and_writes_nothing(sqlite_engine, tmp_path):
    with TestClient(app) as client, pytest.raises(ValueError, match="no season"):
        render_site(client, tmp_path / "site", data_date=DATA_DATE, current_year=2025)
    assert not (tmp_path / "site").exists()


def test_before_the_first_race_the_home_shows_the_last_season_with_results(sqlite_engine, tmp_path):
    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)
        session.add(Race(season=2025, round=1, name="Australian Grand Prix",
                         race_date=date(2025, 3, 16), circuit_id="albert_park",
                         circuit_name="Albert Park Grand Prix Circuit"))
        session.commit()
    with TestClient(app) as client:
        render_site(client, tmp_path, data_date=DATA_DATE, current_year=2025)

    home = page(tmp_path, "")
    assert "<h1>2024 season</h1>" in home and "2025 season" not in home
    assert "Latest race · Round 24" in home and "Lando Norris" in home
    assert "2025-03-16" not in home and "seasons/2025/races" not in home
    assert 'href="2025/"' in page(tmp_path, "seasons")



def section(html: str, start: str, end: str) -> str:
    return html[html.index(start):html.index(end, html.index(start))]


def test_the_season_page_leads_with_the_championship_then_the_calendar(site):
    season = page(site, "seasons/2024")
    champions = section(season, 'class="champions"', "</section>")
    assert "Max Verstappen" in champions and "437" in champions
    assert "63" in champions and "Lando Norris" in champions, "margin to P2"
    assert "McLaren" in champions and "666" in champions
    assert season.index('class="champions"') < season.index("Bahrain Grand Prix")
    drivers = section(season, 'id="drivers"', "</table>")
    assert drivers.index("Max Verstappen") < drivers.index("Lando Norris")
    assert ">9<" in drivers, "wins"
    constructors = section(season, 'id="constructors"', "</table>")
    assert constructors.index("McLaren") < constructors.index("Ferrari")


def test_a_driver_who_changed_team_wears_the_colour_of_the_last_one(site):
    drivers = section(page(site, "seasons/2024"), 'id="drivers"', "</table>")
    bearman = drivers[drivers.rindex("<tr", 0, drivers.index("Oliver Bearman")):]
    bearman = bearman[:bearman.index("</tr>")]
    assert 'fill="#b6babd"' in bearman, "Haas, his last team, not Ferrari"


def test_each_race_links_to_its_results_in_finishing_order(site):
    season = page(site, "seasons/2024")
    assert season.count('href="../../seasons/2024/races/') >= 24
    results = page(site, "seasons/2024/races/1")
    assert "Bahrain Grand Prix" in results
    table = section(results, 'id="results"', "</table>")
    order = [table.index(name) for name in ("Max Verstappen", "Sergio Pérez", "Carlos Sainz")]
    assert order == sorted(order)
    assert "Red Bull" in table and "Finished" in table and ">26<" in table


def pager(html: str) -> str:
    return section(html, '<nav class="pager"', "</nav>")


def test_a_race_links_to_the_previous_and_next_rounds_after_its_results(site):
    race = page(site, "seasons/2024/races/12")
    nav = pager(race)
    assert race.index('id="results"') < race.index('<nav class="pager"')
    assert 'aria-label="Other races of the 2024 season"' in nav
    previous, following = nav.index('rel="prev"'), nav.index('rel="next"')
    assert previous < following
    assert 'href="../11/" rel="prev"' in nav and "Austrian Grand Prix" in nav
    assert 'href="../13/" rel="next"' in nav and "Hungarian Grand Prix" in nav
    assert "Round 11" in nav and "Round 13" in nav


def test_the_first_and_last_races_link_back_to_the_calendar(site):
    first = pager(page(site, "seasons/2024/races/1"))
    last = pager(page(site, "seasons/2024/races/24"))
    assert 'rel="prev"' not in first and 'href="../2/" rel="next"' in first
    assert 'rel="next"' not in last and 'href="../23/" rel="prev"' in last
    for nav in (first, last):
        assert 'href="../../">2024 calendar</a>' in nav


def test_the_race_podium_leads_with_the_driver(site):
    results = page(site, "seasons/2024/races/1")
    podium = section(results, 'class="podium"', "</section>")
    assert [podium.index(n) for n in ("VERSTAPPEN", "PÉREZ", "SAINZ")] == sorted(
        podium.index(n) for n in ("VERSTAPPEN", "PÉREZ", "SAINZ"))
    assert podium.startswith('class="podium"') and podium.count("<li ") == 3, "an ordered list"
    assert "Max" in podium and "Red Bull" in podium
    assert podium.count("class=\"helmet\"") == 3, "a helmet per driver, no car"


def test_non_classified_finishers_show_their_official_position_text(site):
    brazil = section(page(site, "seasons/2024/races/21"), 'id="results"', "</table>")
    hulkenberg = brazil[brazil.rindex("<tr", 0, brazil.index("Nico Hülkenberg")):]
    assert hulkenberg.startswith("<tr><td>D</td>"), "disqualified in São Paulo in 2024"
    albon = brazil[brazil.rindex("<tr", 0, brazil.index("Alexander Albon")):]
    assert albon.startswith("<tr><td>W</td>"), "did not start"


def test_a_race_without_results_says_so(sqlite_engine, tmp_path):
    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)
        session.add(Race(season=2025, round=1, name="Australian Grand Prix",
                         race_date=date(2025, 3, 16), circuit_id="albert_park",
                         circuit_name="Albert Park Grand Prix Circuit"))
        session.commit()
    with TestClient(app) as client:
        render_site(client, tmp_path, data_date=DATA_DATE, current_year=2025)

    assert "No results yet" in page(tmp_path, "seasons/2025/races/1")
    assert "No standings yet" in page(tmp_path, "seasons/2025")


def season_row(seasons: str, year: int) -> str:
    row = seasons[seasons.rindex("<tr", 0, seasons.index(f'href="{year}/"')):]
    return row[:row.index("</tr>")]


def test_the_seasons_page_is_a_table_of_champions(site):
    seasons = page(site, "seasons")
    row = season_row(seasons, 2024)
    assert "Max Verstappen" in row and "McLaren" in row
    assert ">24<" in row, "number of races"
    assert "Leader" not in seasons


def import_2024_with(change) -> None:
    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)
        change(session)
        session.commit()


def report_2024_with(tmp_path, change) -> list[str]:
    """Render 2024 after `change`; return what render_site reports."""
    import_2024_with(change)
    with TestClient(app) as client:
        return render_site(client, tmp_path, data_date=DATA_DATE, current_year=2024)


def render_2024_with(tmp_path, change) -> Path:
    report_2024_with(tmp_path, change)
    return tmp_path


def test_a_season_whose_last_round_has_no_results_shows_its_leaders(sqlite_engine, tmp_path):
    out = render_2024_with(tmp_path, lambda session: session.add(Race(
        season=2024, round=25, name="Extra Grand Prix", race_date=date(2024, 12, 15),
        circuit_id="extra", circuit_name="Extra Circuit")))

    row = season_row(page(out, "seasons"), 2024)
    assert "Leader" in row and "Max Verstappen" in row
    season = page(out, "seasons/2024")
    assert "Leader" in season and "Drivers' champion" not in season
    assert "After round 24 of 25 · Data as of" in season
    assert "Final" not in season


def standings_after_round_23(session):
    for model in (DriverStanding, ConstructorStanding):
        session.execute(update(model).where(model.season == 2024).values(round=23))


def test_standings_that_lag_the_results_say_which_round_they_reflect(sqlite_engine, tmp_path):
    out = render_2024_with(tmp_path, standings_after_round_23)

    assert "Standings after round 23 of 24 · Data as of" in page(out, "seasons/2024")


def test_standings_up_to_date_with_the_results_carry_no_round_note(site):
    assert "Standings after round" not in page(site, "seasons/2024")


def test_a_season_without_a_constructors_championship_says_so(sqlite_engine, tmp_path):
    out = render_2024_with(tmp_path, lambda session: session.execute(delete(ConstructorStanding)))

    row = season_row(page(out, "seasons"), 2024)
    assert "No constructors' championship" in row


def row_of(html: str, name: str) -> str:
    row = html[html.rindex("<tr", 0, html.index(name)):]
    return row[:row.index("</tr>")]


def test_drivers_show_the_flag_of_their_nationality(site):
    drivers = section(page(site, "seasons/2024"), 'id="drivers"', "</table>")
    assert 'src="../../flags/nl.svg"' in row_of(drivers, "Max Verstappen")
    assert 'src="../../flags/gb.svg"' in row_of(drivers, "Lewis Hamilton")
    podium = section(page(site, "seasons/2024/races/1"), 'class="podium"', "</section>")
    assert podium.count('class="flag"') == 3
    seasons = page(site, "seasons")
    assert 'src="../flags/nl.svg"' in season_row(seasons, 2024)


def test_races_show_the_flag_of_their_country(site):
    calendar = section(page(site, "seasons/2024"), 'class="card calendar"', "</table>")
    assert 'src="../../flags/bh.svg"' in row_of(calendar, "Bahrain Grand Prix")
    title = page(site, "seasons/2024/races/1")
    title = title[title.index("<h1"):title.index("</h1>")]
    assert 'src="../../../../flags/bh.svg"' in title


def verstappen_is(nationality: str):
    def change(session):
        session.execute(update(Driver).where(Driver.id == "max_verstappen")
                        .values(nationality=nationality))
    return change


def bahrain_is_in_atlantis(session):
    session.execute(update(Race).where(Race.season == 2024, Race.round == 1)
                    .values(circuit_country="Atlantis"))


def test_a_nationality_without_a_current_country_shows_no_flag(sqlite_engine, tmp_path):
    out = render_2024_with(tmp_path, verstappen_is("East German"))

    drivers = section(page(out, "seasons/2024"), 'id="drivers"', "</table>")
    assert 'class="flag"' not in row_of(drivers, "Max Verstappen")


def test_a_new_nationality_or_country_is_reported_and_still_rendered(sqlite_engine, tmp_path):
    def kenyan_in_atlantis(session):
        verstappen_is("Kenyan")(session)
        bahrain_is_in_atlantis(session)
    reported = report_2024_with(tmp_path, kenyan_in_atlantis)

    assert reported == ['country "Atlantis"', 'nationality "Kenyan"']
    drivers = section(page(tmp_path, "seasons/2024"), 'id="drivers"', "</table>")
    assert 'class="flag"' not in row_of(drivers, "Max Verstappen")


def test_decided_values_are_not_reported(sqlite_engine, tmp_path):
    assert report_2024_with(tmp_path, verstappen_is("East German")) == []


def test_the_publication_summary_lists_what_the_command_line_warns_about(
    sqlite_engine, tmp_path, capsys
):
    import_2024_with(verstappen_is("Kenyan"))
    with TestClient(app) as client:
        main(["--api-url", "http://testserver", "--out", str(tmp_path / "site"),
              "--data-date", "2024-12-09T06:30:00Z"], client=client)
    (tmp_path / "render.log").write_text(capsys.readouterr().out, encoding="utf-8")

    assert summary_of_undecided_values(tmp_path) == 'nationality "Kenyan"'


def test_the_publication_summary_lists_nothing_when_the_command_line_warns_about_nothing(
    tmp_path,
):
    (tmp_path / "render.log").write_text("2024-12-09T06:30:00Z\n", encoding="utf-8")

    assert summary_of_undecided_values(tmp_path) == ""


def summary_of_undecided_values(directory):
    """Runs the command in publication.yml's summary step on directory/render.log,
    with the shell GitHub uses for `shell: bash` (pipefail included). Trailing
    newlines are dropped, as the step's command substitution drops them."""
    workflow = (Path(__file__).parents[1] / ".github/workflows/publication.yml").read_text()
    command = re.search(r"undecided=\$\((.*?)\)\n", workflow, re.DOTALL).group(1)
    return subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", command],
                          cwd=directory, check=True, capture_output=True,
                          text=True).stdout.rstrip("\n")


def test_every_nationality_and_country_in_the_fixtures_has_a_flag_decision():
    fixtures = Path(__file__).parent / "fixtures" / "jolpica" / "2024"
    nationalities, countries = set(), set()
    for path in fixtures.rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        nationalities.update(re.findall(r'"nationality": "([^"]+)"', text))
        countries.update(re.findall(r'"country": "([^"]+)"', text))
    assert nationalities and countries
    for value in nationalities:
        assert value in NATIONALITY_FLAGS or value in NO_FLAG, value
    for value in countries:
        assert value in COUNTRY_FLAGS or value in NO_FLAG, value


def test_every_flag_is_served_by_the_site_with_its_licence(site):
    for path in all_pages(site):
        for src in re.findall(r'<img[^>]*src="([^"]+)"', path.read_text(encoding="utf-8")):
            assert (path.parent / src).resolve().is_file(), f"{path}: {src}"
    assert (site / "flags" / "LICENSE").is_file()
    assert "flag-icons" in page(site, "about")


def test_driver_standings_show_the_last_team(site):
    drivers = section(page(site, "seasons/2024"), 'id="drivers"', "</table>")
    assert "Haas F1 Team" in row_of(drivers, "Oliver Bearman")
    assert "Ferrari" not in row_of(drivers, "Oliver Bearman")


def test_the_home_and_about_texts_claim_nothing_the_platform_does_not_do(site):
    for text in (page(site, ""), page(site, "about")):
        assert "every day" not in text, "GitHub does not guarantee the daily schedule"
    about = page(site, "about")
    assert "k3d cluster on the maintainer's laptop" in about
    # Only the public site runs in AWS (ADR-011); the API and the cluster do not.
    assert "Nothing runs in the cloud yet" not in about
    assert "an S3 bucket behind Amazon CloudFront" in about
    assert "platform-infrastructure" in about


def test_pages_mark_the_current_page_and_name_their_table_columns(site):
    for path, current in (("", "Home"), ("seasons", "Seasons"), ("seasons/2024", "Championship"),
                          ("seasons/2024/races/1", "Bahrain")):
        html = page(site, path)
        nav = html[html.index("<nav"):html.index("</nav>")]
        assert nav.count('aria-current="page"') == 1
        current_link = nav[nav.index('aria-current="page"'):]
        assert current in current_link[:current_link.index("</a>")]
        assert 'href="#main"' in html and '<main id="main">' in html
        assert html.count("<table") == html.count("<thead"), path


def test_pages_have_a_description_a_favicon_and_open_graph_tags(site):
    for path in ("", "seasons", "seasons/2024", "seasons/2024/races/1", "about"):
        html = page(site, path)
        assert '<meta name="description" content="' in html, path
        assert 'rel="icon"' in html and 'favicon.svg"' in html, path
        assert '<meta property="og:title" content="' in html, path
        assert '<meta name="twitter:card" content="summary">' in html, path
        assert "og:image" not in html and 'rel="canonical"' not in html, "no URL, no image"
    race = page(site, "seasons/2024/races/1")
    assert '<meta property="og:title" content="2024 Bahrain Grand Prix · Formula Insights">' in race
    assert "Podium and full classification of the 2024 Bahrain Grand Prix" in race
    assert (site / "favicon.svg").is_file() and (site / "og.png").is_file()
    assert (site / "flags" / "gb.svg").is_file()


def test_the_site_url_gives_canonical_urls_an_image_and_an_absolute_404(sqlite_engine, tmp_path):
    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)
    url = "https://example.github.io/formula-insights-api/"
    with TestClient(app) as client:
        render_site(client, tmp_path, data_date=DATA_DATE, current_year=2025, site_url=url)

    race = page(tmp_path, "seasons/2024/races/1")
    assert f'<link rel="canonical" href="{url}seasons/2024/races/1/">' in race
    assert f'<meta property="og:image" content="{url}og.png">' in race
    assert '<meta name="twitter:card" content="summary_large_image">' in race
    assert f'<meta property="og:url" content="{url}">' in page(tmp_path, "")
    not_found = (tmp_path / "404.html").read_text(encoding="utf-8")
    assert "Page not found" in not_found
    assert 'href="/formula-insights-api/seasons/"' in not_found
    assert 'href="/formula-insights-api/favicon.svg"' in not_found
    assert "canonical" not in not_found, "a 404 has no URL of its own"


def test_without_a_site_url_the_404_page_links_from_the_root(site):
    not_found = (site / "404.html").read_text(encoding="utf-8")
    assert 'href="/seasons/"' in not_found and 'href="/about/"' in not_found


def test_a_site_url_without_a_trailing_slash_is_an_error(sqlite_engine, tmp_path):
    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)
    with TestClient(app) as client, pytest.raises(ValueError, match="end in '/'"):
        render_site(client, tmp_path, data_date=DATA_DATE, current_year=2025,
                    site_url="https://example.github.io/formula-insights-api")


def test_the_command_line_reads_the_site_url_from_the_environment(monkeypatch):
    monkeypatch.setenv("SITE_URL", "https://example.github.io/x/")
    args = parse_args(["--api-url", "u", "--out", "o", "--data-date", "2024-12-09T06:30:00Z"])
    assert args.site_url == "https://example.github.io/x/"
    monkeypatch.delenv("SITE_URL")
    args = parse_args(["--api-url", "u", "--out", "o", "--data-date", "2024-12-09T06:30:00Z"])
    assert args.site_url is None
