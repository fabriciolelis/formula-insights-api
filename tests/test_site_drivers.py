"""Driver pages and the season chart of the public site."""

import re
from itertools import pairwise

from tests import test_site
from web.careers import by_nationality, driver_careers, nationality_slug
from web.chart import LABEL_GAP, SERIES_COLOURS, season_chart

TEAM_A = {"id": "team_a", "name": "Team A"}
TEAM_B = {"id": "team_b", "name": "Team B"}


def person(driver_id: str, family_name: str) -> dict:
    return {
        "id": driver_id,
        "given_name": "Given",
        "family_name": family_name,
        "nationality": "Test",
    }


def result(driver: dict, position: int | None, team: dict = TEAM_A, points: float = 0) -> dict:
    return {"position": position, "position_text": str(position or "R"), "points": points,
            "status": "Finished", "driver": driver, "constructor": team}


def row(driver: dict, position: int | None, points: float, wins: int, round_number: int,
        teams: list[dict]) -> dict:
    return {**driver, "position": position, "position_text": str(position or "E"),
            "points": points, "wins": wins, "round": round_number, "constructors": teams}


ANN = person("ann", "Able")
BOB = person("bob", "Baker")


def test_a_career_counts_starts_wins_podiums_and_titles_per_season():
    results = {
        (2020, 1): [result(ANN, 1), result(BOB, 2)],
        (2020, 2): [result(BOB, 1), result(ANN, 4)],
        (2021, 1): [result(ANN, 3, TEAM_B)],
    }
    standings = {
        2020: {"drivers": [row(ANN, 1, 37, 1, 2, [TEAM_A]), row(BOB, 2, 43, 1, 2, [TEAM_A])],
               "finished": True},
        2021: {"drivers": [row(ANN, 1, 15, 0, 1, [TEAM_B])], "finished": False},
    }

    careers = driver_careers(results, standings)

    ann = careers["ann"]
    assert (ann["starts"], ann["wins"], ann["podiums"], ann["titles"]) == (3, 1, 2, 1)
    assert (ann["first"], ann["last"], ann["last_team"]) == (2020, 2021, "team_b")
    assert [season["year"] for season in ann["seasons"]] == [2020, 2021]
    first, second = ann["seasons"]
    assert (first["starts"], first["wins"], first["podiums"], first["points"]) == (2, 1, 1, 37)
    assert (first["position_text"], first["finished"]) == ("1", True)
    assert second["teams"] == [TEAM_B]
    assert (second["finished"], second["round"]) == (False, 1)


def test_a_shared_drive_counts_as_one_start():
    """Like 1956 round 1: Fangio won in one car and retired in another."""
    results = {(1956, 1): [result(ANN, 1), result(ANN, None)]}
    careers = driver_careers(results, {1956: {"drivers": [], "finished": True}})

    assert (careers["ann"]["starts"], careers["ann"]["wins"]) == (1, 1)
    entries = careers["ann"]["seasons"][0]["results"]
    pairs = [(e["round"], e["position_text"]) for e in entries]
    assert pairs == [(1, "1"), (1, "R")], "both cars listed"


def test_a_season_keeps_every_result_in_round_order():
    results = {(2024, 2): [result(ANN, 3, TEAM_B, 15)], (2024, 1): [result(ANN, 1, TEAM_A, 25)]}
    careers = driver_careers(results, {2024: {"drivers": [], "finished": True}})

    assert careers["ann"]["seasons"][0]["results"] == [
        {"round": 1, "position_text": "1", "points": 25, "constructor": TEAM_A},
        {"round": 2, "position_text": "3", "points": 15, "constructor": TEAM_B},
    ]


def test_a_driver_who_changed_team_lists_both_in_the_order_raced():
    results = {(2024, 1): [result(ANN, 5, TEAM_B)], (2024, 2): [result(ANN, 6, TEAM_A)]}
    careers = driver_careers(results, {2024: {"drivers": [], "finished": True}})

    assert careers["ann"]["seasons"][0]["teams"] == [TEAM_B, TEAM_A]


def test_a_driver_missing_from_the_standings_has_no_points_or_position():
    standings = {1950: {"drivers": [], "finished": True}}
    careers = driver_careers({(1950, 1): [result(ANN, 9)]}, standings)

    season = careers["ann"]["seasons"][0]
    assert (season["points"], season["position_text"]) == (None, None)
    assert careers["ann"]["titles"] == 0


# The season chart.

RACES = [{"round": r, "name": f"Race {r} Grand Prix"} for r in range(1, 5)]


def standings_row(driver_id: str, family_name: str, position: int | None) -> dict:
    return {"id": driver_id, "given_name": "Given", "family_name": family_name,
            "position": position, "position_text": str(position or "E")}


def round_entry(round_number: int, points: dict[str, float]) -> dict:
    return {
        "round": round_number,
        "standings": [
            {"id": driver_id, "points": value} for driver_id, value in points.items()
        ],
    }


def test_nationalities_count_drivers_wins_and_titles_most_drivers_first():
    cal = {**person("cal", "Cole"), "nationality": "East German"}
    dee = {**person("dee", "Dean"), "nationality": "East German"}
    results = {
        (2019, 1): [result(cal, 1)],
        (2020, 1): [result(ANN, 1), result(dee, 2)],
        (2020, 2): [result(BOB, 1)],
    }
    standings = {2020: {"drivers": [row(ANN, 1, 25, 1, 2, [TEAM_A])], "finished": True}}

    groups = by_nationality(driver_careers(results, standings))

    pairs = [(g["name"], g["slug"]) for g in groups]
    assert pairs == [("East German", "east-german"), ("Test", "test")]
    east, test = groups
    assert [career["id"] for career in east["drivers"]] == ["cal", "dee"], "in order of debut"
    assert (east["wins"], east["titles"]) == (1, 0)
    assert (test["wins"], test["titles"]) == (2, 1)


def test_a_nationality_slug_is_plain_lower_case_with_hyphens():
    assert nationality_slug("New Zealander") == "new-zealander"
    assert nationality_slug("Monegasque") == "monegasque"
    assert nationality_slug("Liechtensteiner") == "liechtensteiner"


def test_the_chart_draws_the_top_five_in_standings_order_with_fixed_colours():
    drivers = [standings_row(f"d{n}", f"Driver{n}", n) for n in range(1, 8)]
    rounds = [round_entry(r, {f"d{n}": 10 * r * (8 - n) for n in range(1, 8)}) for r in (1, 2)]

    chart = season_chart(rounds, drivers, RACES)

    assert [series["id"] for series in chart["series"]] == ["d1", "d2", "d3", "d4", "d5"]
    assert [series["colour"] for series in chart["series"]] == list(SERIES_COLOURS)


def test_points_map_to_the_calendar_and_a_nice_scale():
    drivers = [standings_row("ann", "Able", 1)]
    rounds = [round_entry(1, {"ann": 25}), round_entry(2, {"ann": 43})]

    chart = season_chart(rounds, drivers, RACES)

    assert [tick["value"] for tick in chart["y_ticks"]] == [0, 10, 20, 30, 40, 50]
    [series] = chart["series"]
    assert [(p["round"], p["left"], p["top"]) for p in series["points"]] == [
        (1, 0.0, 50.0), (2, 33.33, 14.0)
    ]
    assert series["points"][1]["title"] == "Able · round 2, Race 2 Grand Prix: 43 pts"
    assert series["path"] == "M0,500 L333.3,140"


def test_chart_with_no_points_has_a_positive_vertical_scale():
    drivers = [standings_row("ann", "Able", 1), standings_row("bob", "Baker", 2)]
    rounds = [round_entry(r, {"ann": 0, "bob": 0}) for r in (1, 2)]

    chart = season_chart(rounds, drivers, RACES)

    assert [tick["value"] for tick in chart["y_ticks"]] == [0, 1, 2, 3, 4, 5]
    assert all(series["points"][0]["top"] == 100 for series in chart["series"])


def test_end_labels_never_overlap():
    drivers = [standings_row(f"d{n}", f"Driver{n}", n) for n in range(1, 4)]
    rounds = [round_entry(r, {"d1": 100, "d2": 99, "d3": 98}) for r in (1, 2)]

    tops = sorted(series["label_top"] for series in season_chart(rounds, drivers, RACES)["series"])

    assert all(b - a >= LABEL_GAP - 1e-9 for a, b in pairwise(tops))
    assert 0 <= tops[0] and tops[-1] <= 100


def test_a_driver_who_had_not_raced_yet_has_no_point_for_that_round():
    drivers = [standings_row("ann", "Able", 1), standings_row("bob", "Baker", 2)]
    rounds = [round_entry(1, {"ann": 25}), round_entry(2, {"ann": 25, "bob": 18})]

    bob = season_chart(rounds, drivers, RACES)["series"][1]

    assert [point["round"] for point in bob["points"]] == [2]


def test_the_table_view_has_a_row_per_stored_round():
    drivers = [standings_row("ann", "Able", 1)]
    rounds = [round_entry(1, {"ann": 25}), round_entry(2, {"ann": 43})]

    chart = season_chart(rounds, drivers, RACES)

    assert chart["table"] == [
        {"round": 1, "race": "Race 1 Grand Prix", "values": [25]},
        {"round": 2, "race": "Race 2 Grand Prix", "values": [43]},
    ]


def test_there_is_no_chart_without_two_stored_rounds_or_a_classified_driver():
    drivers = [standings_row("ann", "Able", 1)]
    assert season_chart([round_entry(1, {"ann": 25})], drivers, RACES) is None
    assert season_chart([], drivers, RACES) is None
    rounds = [round_entry(1, {"ann": 25}), round_entry(2, {"ann": 43})]
    assert season_chart(rounds, [standings_row("ann", "Able", None)], RACES) is None


def test_end_labels_at_the_bottom_stay_inside_the_plot():
    drivers = [standings_row(f"d{n}", f"Driver{n}", n) for n in range(1, 6)]
    rounds = [round_entry(r, {f"d{n}": 0 for n in range(1, 6)} | {"d1": 1}) for r in (1, 2)]

    tops = sorted(series["label_top"] for series in season_chart(rounds, drivers, RACES)["series"])

    assert all(b - a >= LABEL_GAP - 1e-9 for a, b in pairwise(tops))
    assert 0 <= tops[0] and tops[-1] <= 100


# The rendered site, from the recorded 2024 season.

site = test_site.site  # the 2024 site fixture, shared with tests/test_site.py
page = test_site.page


def cells(html: str, table_id: str) -> list[list[str]]:
    table = re.search(rf'<table id="{table_id}">(.*?)</table>', html, re.DOTALL).group(1)
    return [
        [re.sub(r"<[^>]+>", " ", cell).split() for cell in re.findall(r"<td[^>]*>(.*?)</td>", row)]
        for row in re.findall(r"<tr>(.*?)</tr>", table, re.DOTALL)
        if "<td" in row
    ]


def plain_text(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def test_every_driver_with_a_result_has_a_page(site):
    pages = {path.parent.name for path in (site / "drivers").glob("*/index.html")}
    pages -= {"nationalities"}

    assert len(pages) == 24
    assert {"max_verstappen", "bearman", "colapinto", "doohan"} <= pages


def test_a_driver_page_shows_the_career_season_by_season(site):
    html = page(site, "drivers/max_verstappen")

    assert "<title>Max Verstappen · Formula Insights</title>" in html
    [season] = cells(html, "career")
    assert season == [["2024"], ["Red", "Bull"], ["24"], ["9"], ["14"], ["437"], ["1"]]
    assert 'class="stats"' not in html, "no KPI tiles"
    assert "<tfoot>" not in html, "one season needs no career row"
    status = html[html.index('<p class="team">'):html.index("</p>", html.index('<p class="team">'))]
    assert status.endswith("Dutch</a> · 2024 · 1 title")


def test_a_driver_page_lists_every_race_of_each_season(site):
    html = page(site, "drivers/max_verstappen")

    assert '<details id="season-2024" open>' in html
    summary = re.search(r"<summary>(.*?)</summary>", html, re.DOTALL).group(1)
    assert plain_text(summary) == "2024 · Red Bull · 24 starts · 9 wins"
    races = cells(html, "races-2024")
    assert len(races) == 24
    assert races[0] == [["1"], ["Bahrain", "Grand", "Prix"], ["1"], ["26"]]
    assert 'href="../../seasons/2024/races/1/">Bahrain Grand Prix</a>' in html
    season_html = html[html.index('id="races-2024"'):]
    assert 'class="team-col"' not in season_html, "one team, no team column"


def test_a_driver_with_two_teams_in_a_season_shows_the_team_per_race(site):
    html = page(site, "drivers/bearman")

    races = cells(html, "races-2024")
    teams = [race[2] for race in races]
    assert teams == [["Ferrari"], ["Haas", "F1", "Team"], ["Haas", "F1", "Team"]]
    summary = re.search(r"<summary>(.*?)</summary>", html, re.DOTALL).group(1)
    assert "2024 · Ferrari, Haas F1 Team · 3 starts · 0 wins" in plain_text(summary)
    status = html[html.index('<p class="team">'):html.index("</p>", html.index('<p class="team">'))]
    assert status.endswith("British</a> · 2024"), "no titles part without titles"


def test_a_career_of_several_seasons_ends_with_a_career_row(tmp_path):
    from datetime import datetime

    from web.render import _write

    def season(year, starts, wins, points, finished=True):
        return {"year": year, "teams": [TEAM_A], "starts": starts, "wins": wins, "podiums": wins,
                "points": points, "position": 1, "position_text": "1", "finished": finished,
                "round": 2, "results": [{"round": 1, "position_text": "1", "points": points,
                                         "constructor": TEAM_A}]}
    career = {**ANN, "last_team": "team_a", "first": 2020, "last": 2021, "starts": 3, "wins": 2,
              "podiums": 2, "titles": 1,
              "seasons": [season(2020, 2, 1, 37), season(2021, 1, 1, 25.5, False)]}
    race = {"round": 1, "name": "Test Grand Prix", "circuit": {"country": "Italy"}}
    _write(tmp_path, "drivers/ann", "driver.html", career=career, active="drivers",
           calendar={2020: {1: race}, 2021: {1: race}}, data_date=datetime(2026, 1, 1), site_url="")
    html = (tmp_path / "drivers/ann/index.html").read_text()

    footer = html[html.index("<tfoot>"):html.index("</tfoot>")]
    assert [c for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", footer)][:1] == ["Career"]
    assert ">3<" in footer and ">2<" in footer and ">62.5<" in footer
    assert html.index('id="season-2021"') < html.index('id="season-2020"'), "newest first"
    assert '<details id="season-2021" open>' in html and '<details id="season-2020">' in html
    assert "1 title" in html and "after round 2" in html


def test_a_driver_who_changed_team_lists_both_teams(site):
    [season] = cells(page(site, "drivers/bearman"), "career")

    assert season[1] == ["Ferrari", "Haas", "F1", "Team"]


def test_driver_names_link_to_their_pages(site):
    assert 'href="../../drivers/max_verstappen/">Max Verstappen</a>' in page(site, "seasons/2024")
    assert 'class="surname" href="../../../../drivers/max_verstappen/"' in page(
        site, "seasons/2024/races/1"
    )


def test_the_drivers_page_lists_everyone_by_surname_ignoring_accents(site):
    names = re.findall(r'drivers/(?!nationalities/)[a-z_]+/">([^<]+)</a>', page(site, "drivers"))

    assert names[:3] == ["Alexander Albon", "Fernando Alonso", "Oliver Bearman"]
    assert names.index("Lewis Hamilton") < names.index("Nico Hülkenberg") < names.index(
        "Liam Lawson"
    )
    assert names.index("Sergio Pérez") < names.index("Oscar Piastri")


def test_the_drivers_page_jumps_to_each_initial_of_a_surname(site):
    html = page(site, "drivers")
    jump = html[html.index('<nav class="az"'):html.index("</nav>", html.index('<nav class="az"'))]
    assert 'aria-label="Surnames by initial"' in jump
    linked = re.findall(r'href="#([A-Z])"', jump)
    initials = re.findall(r'<tbody id="([A-Z])">', html)
    assert linked == initials == sorted(initials)
    assert "A" in linked and "H" in linked and "Q" not in linked
    assert '<span aria-hidden="true">Q</span>' in jump, "a letter without drivers is not a link"
    h = html[html.index('<tbody id="H">'):html.index("</tbody>", html.index('<tbody id="H">'))]
    assert "Lewis Hamilton" in h and "Nico Hülkenberg" in h, "accents file under the plain letter"
    assert 'scope="rowgroup">H' in h and 'href="#az"' in h


def test_the_drivers_page_is_in_the_navigation(site):
    nav = 'aria-current="page" href="../../drivers/"><small aria-hidden="true">◉</small>Drivers'
    assert nav in (
        page(site, "drivers/max_verstappen")
    )
    assert 'href="./drivers/"><small aria-hidden="true">◉</small>Drivers' in page(site, "")


def test_the_season_page_has_the_points_chart_and_its_table(site):
    html = page(site, "seasons/2024")

    assert '<b>VER</b>Max Verstappen' in html
    assert len(re.findall(r'<path d="M[\d,. L]*" stroke="#', html)) == 5
    rows = re.findall(r'<tr><td>(\d+)</td><td class="race-col">', html)
    assert rows == [str(r) for r in range(1, 25)]
    assert 'title="Verstappen · round 1, Bahrain Grand Prix: 26 pts"' in html


def test_the_nationalities_page_lists_most_drivers_first_with_wins_and_titles(site):
    html = page(site, "drivers/nationalities")

    assert "<title>Drivers by nationality · Formula Insights</title>" in html
    rows = cells(html, "nationalities")
    assert rows[0][0] == ["British"] and rows[0][1] == ["4"]
    dutch = next(cells for cells in rows if cells[0] == ["Dutch"])
    assert dutch[1:] == [["1"], ["9"], ["1"]]
    assert 'drivers/nationalities/dutch/">Dutch</a>' in html


def test_a_nationality_page_lists_its_drivers_by_debut(site):
    html = page(site, "drivers/nationalities/british")

    assert "<title>British drivers · Formula Insights</title>" in html
    assert "British drivers</span></h1>" in html
    assert "4 drivers · " in html
    names = re.findall(r'drivers/(?!nationalities/)[a-z_]+/">([^<]+)</a>', html)
    assert names == ["Oliver Bearman", "Lewis Hamilton", "Lando Norris", "George Russell"], (
        "one debut season here, so by surname"
    )
    assert 'href="../../../drivers/nationalities/">All nationalities</a>' in html


def test_the_drivers_page_and_driver_pages_link_to_nationalities(site):
    assert 'href="../drivers/nationalities/">By nationality' in page(site, "drivers")
    link = 'href="../../drivers/nationalities/dutch/">Dutch</a>'
    assert link in page(site, "drivers/max_verstappen")
