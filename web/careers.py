"""Each driver's career, built from the race results and season standings the site already reads."""

import unicodedata


def driver_careers(
    results: dict[tuple[int, int], list[dict]], standings: dict[int, dict]
) -> dict[str, dict]:
    """Summarise every driver who has a race result, season by season.

    Starts, wins and podiums come from the race results, counted once per race,
    so a shared drive (two cars in one race, as in the 1950s) is one start.
    Points and championship position come from the official season standings;
    a driver missing from them has neither.

    Args:
        results: Race results by `(season, round)`, as the API returns them.
        standings: By season, `{"drivers": [...], "finished": bool}`, the
            drivers being the API's season standings.

    Returns:
        By driver id: `id`, `given_name`, `family_name`, `nationality`,
        `last_team` (constructor id of the last race), `first` and `last`
        season, career `starts`, `wins`, `podiums` and `titles` (finished
        seasons won), and `seasons`, in year order, each with `year`, `teams`
        (`{"id", "name"}` in the order raced for), `starts`, `wins`, `podiums`,
        `points`, `position`, `position_text`, `finished`, `round` (the
        round the standings reflect) and `results`: every entry in round
        order, each `{"round", "position_text", "points", "constructor"}`; a
        shared drive has two entries for one round.
    """
    careers: dict[str, dict] = {}
    for (year, round_number), race_results in sorted(results.items()):
        best: dict[str, dict] = {}
        for entry in race_results:
            driver_id = entry["driver"]["id"]
            career = careers.setdefault(driver_id, _new_career(entry["driver"]))
            season = _season(career, year)
            if entry["constructor"] not in season["teams"]:
                season["teams"].append(entry["constructor"])
            career["last_team"] = entry["constructor"]["id"]
            season["results"].append({
                "round": round_number, "position_text": entry["position_text"],
                "points": entry["points"], "constructor": entry["constructor"],
            })
            position = entry["position"]
            kept = best.get(driver_id)
            if kept is None or (position or 999) < (kept["position"] or 999):
                best[driver_id] = entry
        for driver_id, entry in best.items():
            season = careers[driver_id]["seasons"][-1]
            season["starts"] += 1
            season["wins"] += entry["position"] == 1
            season["podiums"] += entry["position"] is not None and entry["position"] <= 3

    for year, season_standings in standings.items():
        for row in season_standings["drivers"]:
            career = careers.get(row["id"])
            season = None
            if career:
                season = next((s for s in career["seasons"] if s["year"] == year), None)
            if season is None:
                continue
            season.update(
                points=row["points"], position=row["position"],
                position_text=row["position_text"], round=row["round"],
            )

    for career in careers.values():
        seasons = career["seasons"]
        for season in seasons:
            season["finished"] = standings.get(season["year"], {}).get("finished", False)
        career["first"], career["last"] = seasons[0]["year"], seasons[-1]["year"]
        for total in ("starts", "wins", "podiums"):
            career[total] = sum(season[total] for season in seasons)
        career["titles"] = sum(
            1 for season in seasons if season["finished"] and season["position"] == 1
        )
    return careers


def by_nationality(careers: dict[str, dict]) -> list[dict]:
    """Group careers by nationality as Jolpica publishes it ("Brazilian", "East German").

    Drivers without a nationality are left out.

    Returns:
        One group per nationality, most drivers first, then by name: `name`,
        `slug`, `drivers` (in order of debut season, then surname), and their
        total `wins` and `titles`.
    """
    groups: dict[str, list[dict]] = {}
    for career in careers.values():
        if career["nationality"]:
            groups.setdefault(career["nationality"], []).append(career)
    return sorted(
        (
            {
                "name": name,
                "slug": nationality_slug(name),
                "drivers": sorted(
                    drivers,
                    key=lambda c: (c["first"], _plain(c["family_name"]), _plain(c["given_name"])),
                ),
                "wins": sum(career["wins"] for career in drivers),
                "titles": sum(career["titles"] for career in drivers),
            }
            for name, drivers in groups.items()
        ),
        key=lambda group: (-len(group["drivers"]), group["name"]),
    )


def nationality_slug(nationality: str) -> str:
    """The URL path segment of a nationality: "New Zealander" is new-zealander."""
    return "-".join(_plain(nationality).split())


def _plain(text: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFKD", text) if not unicodedata.combining(char)
    ).casefold()


def _new_career(driver: dict) -> dict:
    return {
        "id": driver["id"],
        "given_name": driver["given_name"],
        "family_name": driver["family_name"],
        "nationality": driver["nationality"],
        "last_team": None,
        "seasons": [],
    }


def _season(career: dict, year: int) -> dict:
    seasons = career["seasons"]
    if not seasons or seasons[-1]["year"] != year:
        seasons.append({
            "year": year, "teams": [], "starts": 0, "wins": 0, "podiums": 0,
            "points": None, "position": None, "position_text": None,
            "finished": False, "round": None, "results": [],
        })
    return seasons[-1]
