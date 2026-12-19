#!/usr/bin/env python3
r"""Report how late the scheduled publications started, for the sprint review.

    gh run list -R fabriciolelis/formula-insights-api --workflow publication.yml \\
      --event schedule --limit 100 --json databaseId,conclusion,createdAt \\
      | scripts/schedule-report.py --since 2026-12-09T21:36Z --until 2026-12-19T13:00Z

Reads the runs as JSON on stdin and the schedule from the `cron` line of
`.github/workflows/publication.yml` (a daily "M H,H,... * * *" only). Each run
belongs to the latest slot at or before its start: GitHub starts a scheduled run
late or not at all, never early. A slot with no run is a dropped run. A run that
starts after the next slot is counted against that later slot, so a drop that
hides behind a very late run is not seen.

Prints the review's Markdown table of runs between --since and --until (UTC),
then one summary line. Used when a sprint closes (platform-docs
runbooks/sprint-close.md, step 5).
"""

import argparse
import json
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

WORKFLOW = Path(__file__).parents[1] / ".github" / "workflows" / "publication.yml"


def read_cron(workflow: Path) -> tuple[int, list[int]]:
    """Returns the minute and the hours of the workflow's daily cron line."""
    match = re.search(r'cron:\s*"(\d+) ([\d,]+) \* \* \*"', workflow.read_text(encoding="utf-8"))
    if not match:
        sys.exit(f"No daily cron line in {workflow}")
    return int(match.group(1)), sorted(int(hour) for hour in match.group(2).split(","))


def slots(minute: int, hours: list[int], since: datetime, until: datetime) -> list[datetime]:
    """Every slot of the schedule in [since, until]."""
    found = []
    day = since.replace(hour=0, minute=0, second=0, microsecond=0)
    while day <= until:
        for hour in hours:
            slot = day.replace(hour=hour, minute=minute)
            if since <= slot <= until:
                found.append(slot)
        day += timedelta(days=1)
    return found


def parse_time(value: str) -> datetime:
    """A `gh` or command-line timestamp, as UTC."""
    return datetime.fromisoformat(value).astimezone(UTC)


def delay_text(delay: timedelta) -> str:
    """A delay as "5 h 09 min", the review's format."""
    minutes = int(delay.total_seconds() // 60)
    return f"{minutes // 60} h {minutes % 60:02d} min"


def report(
    runs: list[dict], minute: int, hours: list[int], since: datetime, until: datetime
) -> str:
    """The Markdown table and summary line for the runs started in [since, until]."""
    # Slots from a day before `since`, so the first run finds its slot.
    all_slots = slots(minute, hours, since - timedelta(days=1), until)
    window = [run for run in runs if since <= parse_time(run["createdAt"]) <= until]
    window.sort(key=lambda run: run["createdAt"])
    lines = [
        "| Run | Slot (UTC) | Started (UTC) | Late by | Result |",
        "| --- | --- | --- | --- | --- |",
    ]
    taken = set()
    delays = []
    for run in window:
        started = parse_time(run["createdAt"])
        slot = max(s for s in all_slots if s <= started)
        taken.add(slot)
        delays.append(started - slot)
        lines.append(
            f"| {run['databaseId']} | {slot:%Y-%m-%d %H:%M} | {started:%Y-%m-%d %H:%M} "
            f"| {delay_text(started - slot)} | {run['conclusion']} |"
        )
    in_window = [s for s in all_slots if since <= s <= until]
    dropped = [s for s in in_window if s not in taken]
    succeeded = sum(run["conclusion"] == "success" for run in window)
    summary = f"{len(window)} runs, {succeeded} succeeded"
    if delays:
        summary += f"; late by {delay_text(min(delays))} to {delay_text(max(delays))}"
    summary += f"; {len(dropped)} of {len(in_window)} slots had no run."
    return "\n".join([*lines, "", summary])


def main() -> None:
    """Prints the report of the runs on stdin."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--since", required=True, type=parse_time, help="UTC, e.g. 2026-12-09T21:36Z"
    )
    parser.add_argument(
        "--until", required=True, type=parse_time, help="UTC, e.g. 2026-12-19T13:00Z"
    )
    parser.add_argument("--workflow", type=Path, default=WORKFLOW)
    args = parser.parse_args()
    minute, hours = read_cron(args.workflow)
    print(report(json.load(sys.stdin), minute, hours, args.since, args.until))


if __name__ == "__main__":
    main()
