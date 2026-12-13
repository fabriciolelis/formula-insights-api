"""Geometry of a season's points chart, computed here so the template only places it.

The chart is drawn without JavaScript: the lines are an SVG stretched over the
plot area, and every text (axes, end labels) is HTML placed by percentage, so it
keeps its CSS size on a phone. Points are in the official standings after each
round, never summed from results.
"""

import math
from itertools import pairwise

# Categorical dark-mode slots 1-5 of the dataviz reference palette, validated
# against the card surface #171a21 (lightness, chroma, CVD and contrast pass).
SERIES_COLOURS = ("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b")
PLOT_HEIGHT = 240
"""Height of the plot area in CSS pixels; base.html sets the same."""
LABEL_GAP = 16 / PLOT_HEIGHT * 100
"""Smallest distance between two end labels, as a percentage of the plot height."""


def season_chart(rounds: list[dict], drivers: list[dict], races: list[dict]) -> dict | None:
    """Lay out the points of the season's top five after every round.

    Args:
        rounds: The API's driver standings after each round.
        drivers: The season's driver standings; the first five classified
            drivers are drawn, coloured in that order.
        races: The season's races, which set the x axis to the whole calendar.

    Returns:
        None when fewer than two rounds are stored or no driver is classified.
        Otherwise `series` (per driver: `id`, `name`, `label`, `abbr`, `colour`,
        `points` with `round`, `left`, `top` and `title`, `path` in a 1000 by
        1000 box, and `label_top`), `y_ticks` and `x_ticks` (`value` and
        `top`, or `round` and `left`, as percentages) and `table` (per stored
        round: `round`, `race` and one value per series, None when missing).
    """
    top = [row for row in drivers if row["position"] is not None][: len(SERIES_COLOURS)]
    if len(rounds) < 2 or not top:
        return None
    names = {race["round"]: race["name"] for race in races}
    last_round = max(len(races), rounds[-1]["round"])
    by_round = {
        entry["round"]: {row["id"]: row["points"] for row in entry["standings"]} for entry in rounds
    }
    highest = max(points for standings in by_round.values() for points in standings.values())
    y_max = _nice_max(highest)

    def left(round_number: int) -> float:
        return round((round_number - 1) / (last_round - 1) * 100, 2)

    def height(value: float) -> float:
        return round((1 - value / y_max) * 100, 2)

    series = []
    for colour, row in zip(SERIES_COLOURS, top, strict=False):
        points = [
            {
                "round": round_number,
                "left": left(round_number),
                "top": height(standings[row["id"]]),
                "title": f"{row['family_name']} · round {round_number}, "
                         f"{names.get(round_number, '')}: {standings[row['id']]:g} pts",
            }
            for round_number, standings in by_round.items()
            if row["id"] in standings
        ]
        series.append({
            "id": row["id"],
            "name": f"{row['given_name']} {row['family_name']}",
            "label": row["family_name"],
            "abbr": row["family_name"][:3].upper(),
            "colour": colour,
            "points": points,
            "path": " ".join(
                f"{'M' if i == 0 else 'L'}{point['left'] * 10:g},{point['top'] * 10:g}"
                for i, point in enumerate(points)
            ),
            "label_top": points[-1]["top"] if points else 100.0,
        })
    _spread_labels(series)
    step = y_max / 5 if y_max >= 5 else 1
    return {
        "series": series,
        "y_ticks": [
            {"value": round(i * step, 6), "top": height(i * step)}
            for i in range(round(y_max / step) + 1)
        ],
        "x_ticks": [{"round": r, "left": left(r)} for r in _x_ticks(last_round)],
        "table": [
            {"round": round_number, "race": names.get(round_number, ""),
             "values": [standings.get(item["id"]) for item in series]}
            for round_number, standings in by_round.items()
        ],
    }


def _nice_max(value: float) -> float:
    """The smallest of 1, 2, 2.5 or 5 times a power of ten, times 5, at least `value`."""
    if value <= 0:
        return 5
    magnitude = 10 ** math.floor(math.log10(value / 5))
    for factor in (1, 2, 2.5, 5, 10):
        if 5 * factor * magnitude >= value:
            return 5 * factor * magnitude
    return 50 * magnitude


def _x_ticks(last_round: int) -> list[int]:
    """Round 1, then every k-th round, with at most seven ticks."""
    step = max(1, math.ceil(last_round / 6))
    return [1, *range(step, last_round + 1, step)] if step > 1 else list(range(1, last_round + 1))


def _spread_labels(series: list[dict]) -> None:
    """Move end labels apart vertically so none is closer than LABEL_GAP.

    Five labels need a third of the plot height at most, so they always fit.
    """
    ordered = sorted(series, key=lambda item: item["label_top"])
    for above, below in pairwise(ordered):
        below["label_top"] = max(below["label_top"], above["label_top"] + LABEL_GAP)
    if ordered and ordered[-1]["label_top"] > 100:
        ordered[-1]["label_top"] = 100.0
        for below, above in pairwise(ordered[::-1]):
            above["label_top"] = min(above["label_top"], below["label_top"] - LABEL_GAP)
