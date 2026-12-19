"""scripts/schedule-report.py reports how late the scheduled publications
started and which slots had no run, for the sprint review (platform-docs
runbooks/sprint-close.md). The tests feed it `gh run list` JSON on stdin."""

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "schedule-report.py"


def run_report(tmp_path, runs, since, until, cron='"17 1,7,13,19 * * *"'):
    workflow = tmp_path / "publication.yml"
    workflow.write_text(f"on:\n  schedule:\n    - cron: {cron}\n", encoding="utf-8")
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--since",
            since,
            "--until",
            until,
            "--workflow",
            str(workflow),
        ],
        input=json.dumps(runs),
        capture_output=True,
        text=True,
        check=False,
    )


def run(run_id, created_at, conclusion="success"):
    return {"databaseId": run_id, "createdAt": created_at, "conclusion": conclusion}


def test_each_run_is_late_against_the_latest_slot_before_it(tmp_path):
    runs = [run(1, "2026-12-17T07:18:41Z"), run(2, "2026-12-17T18:26:47Z", "failure")]

    result = run_report(tmp_path, runs, "2026-12-17T07:00Z", "2026-12-17T20:00Z")

    assert result.returncode == 0, result.stderr
    assert "| 1 | 2026-12-17 07:17 | 2026-12-17 07:18 | 0 h 01 min | success |" in result.stdout
    assert "| 2 | 2026-12-17 13:17 | 2026-12-17 18:26 | 5 h 09 min | failure |" in result.stdout


def test_the_summary_counts_runs_delays_and_slots_without_a_run(tmp_path):
    runs = [run(1, "2026-12-17T07:18:41Z"), run(2, "2026-12-17T18:26:47Z", "failure")]

    result = run_report(tmp_path, runs, "2026-12-17T07:00Z", "2026-12-17T20:00Z")

    # Slots 07:17, 13:17 and 19:17; the run of 18:26 is late for 13:17, so 19:17 had none.
    assert result.stdout.strip().endswith(
        "2 runs, 1 succeeded; late by 0 h 01 min to 5 h 09 min; 1 of 3 slots had no run."
    )


def test_runs_outside_the_window_are_left_out(tmp_path):
    runs = [run(1, "2026-12-16T21:44:16Z"), run(2, "2026-12-17T07:18:41Z")]

    result = run_report(tmp_path, runs, "2026-12-17T00:00Z", "2026-12-17T08:00Z")

    assert "| 1 |" not in result.stdout
    assert "1 runs, 1 succeeded" in result.stdout
    assert result.stdout.strip().endswith("1 of 2 slots had no run.")


def test_a_schedule_that_is_not_daily_is_refused(tmp_path):
    result = run_report(tmp_path, [], "2026-12-17T00:00Z", "2026-12-18T00:00Z", cron='"17 1 * * 1"')

    assert result.returncode != 0
    assert "No daily cron line" in result.stderr
