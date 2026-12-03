"""Country flags for the public site: presentation only (ADR-010 amendment of 2026-12-02).

Jolpica publishes a driver's nationality ("Dutch") and a circuit's country
("UK") as names. These tables map each one to the code of a flag-icons SVG in
`web/static/flags`. A value without a current country, such as East German,
shows no flag rather than a present-day one; it is listed in NO_FLAG so a test
can tell a decision from a value nobody has seen yet.
"""

NATIONALITY_FLAGS = {
    "American": "us", "Argentine": "ar", "Australian": "au", "Austrian": "at",
    "Belgian": "be", "Brazilian": "br", "British": "gb", "Canadian": "ca",
    "Chilean": "cl", "Chinese": "cn", "Colombian": "co", "Czech": "cz",
    "Danish": "dk", "Dutch": "nl", "Finnish": "fi", "French": "fr",
    "German": "de", "Hungarian": "hu", "Indian": "in", "Indonesian": "id",
    "Irish": "ie", "Italian": "it", "Japanese": "jp", "Liechtensteiner": "li",
    "Malaysian": "my", "Mexican": "mx", "Monegasque": "mc", "New Zealander": "nz",
    "Polish": "pl", "Portuguese": "pt", "Russian": "ru", "South African": "za",
    "Spanish": "es", "Swedish": "se", "Swiss": "ch", "Thai": "th",
    "Uruguayan": "uy", "Venezuelan": "ve",
}

COUNTRY_FLAGS = {
    "Argentina": "ar", "Australia": "au", "Austria": "at", "Azerbaijan": "az",
    "Bahrain": "bh", "Belgium": "be", "Brazil": "br", "Canada": "ca",
    "China": "cn", "France": "fr", "Germany": "de", "Hungary": "hu",
    "India": "in", "Italy": "it", "Japan": "jp", "Korea": "kr",
    "Malaysia": "my", "Mexico": "mx", "Monaco": "mc", "Morocco": "ma",
    "Netherlands": "nl", "Portugal": "pt", "Qatar": "qa", "Russia": "ru",
    "Saudi Arabia": "sa", "Singapore": "sg", "South Africa": "za", "Spain": "es",
    "Sweden": "se", "Switzerland": "ch", "Turkey": "tr", "UAE": "ae",
    "UK": "gb", "USA": "us",
}

# Values whose country no longer exists: shown without a flag.
NO_FLAG = {"East German", "Rhodesian"}


def nationality_flag(nationality: str | None) -> str | None:
    """Return the flag code for a driver's nationality, or None for no flag."""
    return NATIONALITY_FLAGS.get(nationality or "")


def country_flag(country: str | None) -> str | None:
    """Return the flag code for a circuit's country, or None for no flag."""
    return COUNTRY_FLAGS.get(country or "")
