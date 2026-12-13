from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass

import pytest

from app.jolpica import JolpicaClient, UpstreamDataError


def result(driver_id: str) -> dict:
    return {
        "position": "1",
        "positionText": "1",
        "points": "25",
        "status": "Finished",
        "Driver": {
            "driverId": driver_id,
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


def page(total: int, races: list[dict]) -> dict:
    return {"MRData": {"total": str(total), "RaceTable": {"Races": races}}}


class StubJolpicaClient(JolpicaClient):
    def __init__(self, pages: dict[int, dict]) -> None:
        super().__init__(base_url="https://example.test")
        self.pages = pages
        self.requests: list[dict[str, int]] = []

    def _get(self, path: str, params: dict[str, int]) -> dict:
        assert path == "2024/results.json"
        self.requests.append(params)
        return deepcopy(self.pages[params["offset"]])


def test_results_paginates_and_merges_partial_races():
    client = StubJolpicaClient(
        {
            0: page(
                3,
                [
                    {
                        "round": "1",
                        "raceName": "First",
                        "Results": [result("driver-1"), result("driver-2")],
                    }
                ],
            ),
            2: page(
                3,
                [
                    {
                        "round": "2",
                        "raceName": "Second",
                        "Results": [result("driver-3")],
                    }
                ],
            ),
        }
    )

    races = client.results(2024)

    assert client.requests == [{"limit": 100, "offset": 0}, {"limit": 100, "offset": 2}]
    assert [race["round"] for race in races] == ["1", "2"]
    assert [entry["Driver"]["driverId"] for entry in races[0]["Results"]] == [
        "driver-1",
        "driver-2",
    ]
    assert [entry["Driver"]["driverId"] for entry in races[1]["Results"]] == ["driver-3"]


def test_results_rejects_an_incomplete_page_sequence():
    client = StubJolpicaClient(
        {
            0: page(
                3,
                [
                    {
                        "round": "1",
                        "raceName": "First",
                        "Results": [result("driver-1"), result("driver-2")],
                    }
                ],
            ),
            2: page(3, []),
        }
    )

    with pytest.raises(UpstreamDataError, match="empty result page"):
        client.results(2024)


def standings_page(total: int, round_number: str, rows: list[dict]) -> dict:
    return {
        "MRData": {
            "total": str(total),
            "StandingsTable": {
                "StandingsLists": [{"round": round_number, "DriverStandings": rows}]
            },
        }
    }


class StubStandingsClient(JolpicaClient):
    def __init__(self, pages: dict[int, dict]) -> None:
        super().__init__(base_url="https://example.test")
        self.pages = pages

    def _get(self, path: str, params: dict[str, int]) -> dict:
        assert path == "2024/driverStandings.json"
        return deepcopy(self.pages[params["offset"]])


def test_driver_standings_paginate_and_keep_the_round():
    client = StubStandingsClient(
        {
            0: standings_page(3, "24", [{"position": "1"}, {"position": "2"}]),
            2: standings_page(3, "24", [{"position": "3"}]),
        }
    )

    table = client.driver_standings(2024)

    assert table["round"] == 24
    assert [row["position"] for row in table["standings"]] == ["1", "2", "3"]


def test_driver_standings_reject_a_round_change_during_pagination():
    client = StubStandingsClient(
        {
            0: standings_page(3, "23", [{"position": "1"}, {"position": "2"}]),
            2: standings_page(3, "24", [{"position": "3"}]),
        }
    )

    with pytest.raises(UpstreamDataError, match="round changed"):
        client.driver_standings(2024)


class RoundStandingsClient(JolpicaClient):
    def __init__(self, page: dict) -> None:
        super().__init__(base_url="https://example.test")
        self.page = page
        self.paths: list[str] = []

    def _get(self, path: str, params: dict[str, int]) -> dict:
        self.paths.append(path)
        return deepcopy(self.page)


def test_driver_standings_of_one_round_read_that_rounds_path():
    client = RoundStandingsClient(standings_page(2, "5", [{"position": "1"}, {"position": "2"}]))

    table = client.driver_standings(2024, 5)

    assert client.paths == ["2024/5/driverStandings.json"]
    assert table == {"round": 5, "standings": [{"position": "1"}, {"position": "2"}]}


def test_driver_standings_of_one_round_reject_another_round():
    client = RoundStandingsClient(standings_page(1, "6", [{"position": "1"}]))

    with pytest.raises(UpstreamDataError, match="round 6 when round 5 was asked"):
        client.driver_standings(2024, 5)



def races_page(total: int, start: int, count: int) -> dict:
    races = [
        {"round": str(start + i + 1), "raceName": f"Race {start + i + 1}"} for i in range(count)
    ]
    return page(total, races)


def results_page(total: int, start: int, count: int) -> dict:
    results = [result(f"driver-{start + i}") for i in range(count)]
    return page(total, [{"round": "1", "raceName": "First", "Results": results}])


def standings_list_page(key: str) -> Callable[[int, int, int], dict]:
    def build(total: int, start: int, count: int) -> dict:
        rows = [{"position": str(start + i + 1)} for i in range(count)]
        lists = [{"round": "5", key: rows}]
        return {"MRData": {"total": str(total), "StandingsTable": {"StandingsLists": lists}}}

    return build


@dataclass(frozen=True)
class Endpoint:
    """One list endpoint: how to read it, build its pages and count what it returns."""

    read: Callable[[JolpicaClient, int], object]
    build_page: Callable[[int, int, int], dict]
    count_returned: Callable[[object], int]
    empty: object
    noun: str
    plural: str


def count_races(races: object) -> int:
    return len(races)


def count_results(races: object) -> int:
    return sum(len(race["Results"]) for race in races)


def count_standings(standings: object) -> int:
    return len(standings["standings"])


NO_STANDINGS = {"round": None, "standings": []}

ENDPOINTS = {
    "races": Endpoint(JolpicaClient.races, races_page, count_races, [], "race", "races"),
    "results": Endpoint(
        JolpicaClient.results, results_page, count_results, [], "result", "results"
    ),
    "driver_standings": Endpoint(
        JolpicaClient.driver_standings,
        standings_list_page("DriverStandings"),
        count_standings,
        NO_STANDINGS,
        "standings",
        "standings",
    ),
    "constructor_standings": Endpoint(
        JolpicaClient.constructor_standings,
        standings_list_page("ConstructorStandings"),
        count_standings,
        NO_STANDINGS,
        "standings",
        "standings",
    ),
}

every_endpoint = pytest.mark.parametrize("name", ENDPOINTS)


class PagesClient(JolpicaClient):
    """Serves prepared pages by offset, for any path."""

    def __init__(self, pages: dict[int, dict]) -> None:
        super().__init__(base_url="https://example.test")
        self.pages = pages
        self.offsets: list[int] = []

    def _get(self, path: str, params: dict[str, int]) -> dict:
        offset = params["offset"]
        assert offset not in self.offsets, f"offset {offset} requested twice"
        self.offsets.append(offset)
        return deepcopy(self.pages[offset])


def read_endpoint(endpoint: Endpoint, pages: dict[int, dict]) -> tuple[object, PagesClient]:
    client = PagesClient(pages)
    return endpoint.read(client, 2024), client


@every_endpoint
def test_every_list_reads_all_pages_up_to_the_total(name):
    endpoint = ENDPOINTS[name]
    pages = {0: endpoint.build_page(3, 0, 2), 2: endpoint.build_page(3, 2, 1)}
    returned, client = read_endpoint(endpoint, pages)

    assert endpoint.count_returned(returned) == 3
    assert client.offsets == [0, 2]


@every_endpoint
def test_every_list_is_empty_when_the_total_is_zero(name):
    endpoint = ENDPOINTS[name]
    returned, _ = read_endpoint(endpoint, {0: endpoint.build_page(0, 0, 0)})

    assert returned == endpoint.empty


@every_endpoint
def test_every_list_rejects_a_total_that_changes_between_pages(name):
    endpoint = ENDPOINTS[name]
    pages = {0: endpoint.build_page(3, 0, 2), 2: endpoint.build_page(4, 2, 1)}
    with pytest.raises(UpstreamDataError, match=f"^Jolpica {endpoint.noun} total changed"):
        read_endpoint(endpoint, pages)


@every_endpoint
def test_every_list_rejects_an_empty_page_before_the_total(name):
    endpoint = ENDPOINTS[name]
    pages = {0: endpoint.build_page(3, 0, 2), 2: endpoint.build_page(3, 2, 0)}
    expected = f"^Jolpica returned an empty {endpoint.noun} page at offset 2 before 3 rows$"
    with pytest.raises(UpstreamDataError, match=expected):
        read_endpoint(endpoint, pages)


@every_endpoint
def test_every_list_rejects_more_rows_than_the_total(name):
    endpoint = ENDPOINTS[name]
    expected = f"^Jolpica returned 3 {endpoint.plural} although its total is 2$"
    with pytest.raises(UpstreamDataError, match=expected):
        read_endpoint(endpoint, {0: endpoint.build_page(2, 0, 3)})
