"""Render the public site: `python -m web --api-url URL --out DIR --data-date ISO-8601`."""

import argparse
import os
from datetime import datetime
from pathlib import Path

import httpx

from web.render import render_site


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Read the command-line arguments.

    Args:
        argv: Arguments without the program name; defaults to `sys.argv[1:]`.

    Returns:
        The API base URL, the output directory, the date of the data and the
        site's public URL, if known.
    """
    parser = argparse.ArgumentParser(description="Render the public site from the API.")
    parser.add_argument("--api-url", required=True, help="base URL of the Formula Insights API")
    parser.add_argument("--out", required=True, type=Path, help="directory to write the site to")
    parser.add_argument(
        "--data-date",
        required=True,
        type=datetime.fromisoformat,
        help="when the data was taken, in ISO 8601 with a time zone, e.g. 2026-11-28T07:12:00Z",
    )
    parser.add_argument(
        "--site-url",
        default=os.environ.get("SITE_URL") or None,
        help="the site's public URL ending in '/'; default: the SITE_URL environment variable",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, client: httpx.Client | None = None) -> None:
    """Render the site; seasons are looked for up to the year of the data date.

    Prints a GitHub Actions warning for each nationality or country without a
    flag decision in `web/flags.py`, so a publication reports it in its run and
    summary; `.github/workflows/publication.yml` reads these lines.

    Args:
        argv: Arguments without the program name; defaults to `sys.argv[1:]`.
        client: An HTTP client for the API; by default one is created for `--api-url`.
    """
    args = parse_args(argv)
    owned = client is None
    if owned:
        client = httpx.Client(base_url=args.api_url, timeout=30)
    try:
        for label in render_site(
            client, args.out, data_date=args.data_date, current_year=args.data_date.year,
            site_url=args.site_url,
        ):
            print(f"::warning title=No flag decision::{label}")
    finally:
        if owned:
            client.close()


if __name__ == "__main__":
    main()
