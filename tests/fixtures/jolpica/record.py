"""Record Jolpica responses used by the offline test fixtures.

Run from the repository root: uv run python -m tests.fixtures.jolpica.record 2024
"""

import json
import sys
from pathlib import Path

from app.jolpica import JolpicaClient

FIXTURE_ROOT = Path(__file__).parent


def fixture_path(path: str, offset: int) -> Path:
    return FIXTURE_ROOT / path.removesuffix(".json") / f"offset-{offset:04d}.json"


class RecordingJolpicaClient(JolpicaClient):
    def _get(self, path: str, params: dict[str, int]) -> dict:
        payload = super()._get(path, params)
        target = fixture_path(path, params["offset"])
        target.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(payload, indent=1, sort_keys=True) + "\n"
        target.write_text(content, encoding="utf-8", newline="\n")
        return payload


def record_round_standings(client: JolpicaClient, season: int, results: list[dict]) -> None:
    """Record the driver standings of every round with results but the latest.

    The importer reads the latest round from the season's standings, so only
    the earlier rounds are requested one by one.
    """
    rounds = sorted(int(race["round"]) for race in results if race["Results"])
    for round_number in rounds[:-1]:
        client.driver_standings(season, round_number)


def main() -> None:
    season = int(sys.argv[1])
    client = RecordingJolpicaClient()
    client.races(season)
    results = client.results(season)
    client.driver_standings(season)
    client.constructor_standings(season)
    record_round_standings(client, season, results)


if __name__ == "__main__":
    main()
