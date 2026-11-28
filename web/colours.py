"""Team colours for the public site: presentation only, not served by the API (ADR-010).

Keyed by Jolpica's constructor id. Only recent teams are listed; any other
constructor is drawn in grey.
"""

UNKNOWN = "#8a8f98"

TEAM_COLOURS = {
    "alpine": "#0093cc",
    "aston_martin": "#229971",
    "ferrari": "#e8002d",
    "haas": "#b6babd",
    "mclaren": "#ff8000",
    "mercedes": "#27f4d2",
    "rb": "#6692ff",
    "red_bull": "#3671c6",
    "sauber": "#52e252",
    "williams": "#64c4ff",
}


def team_colour(constructor_id: str) -> str:
    """Return the colour drawn for a constructor.

    Args:
        constructor_id: Jolpica's constructor id, for example `red_bull`.

    Returns:
        A CSS hex colour; grey for a constructor not in the table.
    """
    return TEAM_COLOURS.get(constructor_id, UNKNOWN)
