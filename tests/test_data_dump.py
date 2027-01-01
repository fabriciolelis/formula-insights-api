"""scripts/data-dump.sh produces the historical data dump (ADR-010), either from
an empty database or on top of a previous dump (issue #131). The tests run it
with a fake `docker` on PATH that records each call and answers the few that
the script reads."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "data-dump.sh"

# One line per call. pg_restore's line ends with the dump it was fed.
FAKE_DOCKER = """#!/usr/bin/env bash
call=$(tr '\\n' ' ' <<< "$*")
case "$call" in
  *pg_restore*) call="$call< $(cat)" ;;
esac
echo "$call" >> "$DOCKER_CALLS"
case "$call" in
  *"alembic heads"*) echo "$IMAGE_REVISION (head)" ;;
  *alembic_version*) echo "$DUMP_REVISION" ;;
  *pg_dump*) echo "new dump" ;;
  *app.cli*)
    echo $(($(cat "$CLOCK") + IMPORT_SECONDS)) > "$CLOCK"
    summary_dir=$(sed -n 's/.*--volume \\([^ :]*\\):.*/\\1/p' <<< "$call")
    file=$summary_dir/$(sed -n 's/.*--summary \\/summary\\/\\([^ ]*\\).*/\\1/p' <<< "$call")
    # The import ends as the next one in IMPORT_EXITS, then 0: its exit code
    # and, after a colon, the season it reports as partial.
    import=$(cut -d ' ' -f "$(grep -c app.cli "$DOCKER_CALLS")" <<< "$IMPORT_EXITS")
    status=${import%%:*} partial='[]' failed=null
    if [[ "$import" = *:* ]]; then
      partial="[{\\"season\\": ${import#*:}, \\"reason\\": \\"timeout\\"}]"
    fi
    if [ "$status" = 1 ]; then failed=$FAILED_SEASON; fi
    echo '{"counts": {"races": 1, "results": 20}, "rate_limit_retries": 1,' \\
      "\\"partial_seasons\\": $partial, \\"failed_season\\": $failed}" > "$file"
    exit "${status:-0}"
    ;;
esac
"""

# The clock moves only when an import runs, and a wait is recorded as a call.
FAKE_DATE = '#!/usr/bin/env bash\ncat "$CLOCK"\n'
FAKE_SLEEP = '#!/usr/bin/env bash\necho "sleep $1" >> "$DOCKER_CALLS"\n'


@pytest.fixture
def base(tmp_path) -> Path:
    base = tmp_path / "formula-insights-1950-2026.dump"
    base.write_text("previous dump", encoding="utf-8")
    return base


@pytest.fixture
def output(tmp_path) -> Path:
    return tmp_path / "new.dump"


def data_dump(tmp_path, *args, dump_revision="0005", import_exits=(0,), **env):
    """Runs the script for IMAGE, whose migrations end at 0005, with the exit
    code of each import in turn, such as 1 or "3:2026" (FAKE_DOCKER); returns
    the result, the docker calls and the job summary."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, script in (("docker", FAKE_DOCKER), ("date", FAKE_DATE), ("sleep", FAKE_SLEEP)):
        (bin_dir / name).write_text(script, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    clock = tmp_path / "clock"
    clock.write_text("0", encoding="utf-8")
    calls = tmp_path / "docker-calls"
    calls.touch()
    summary = tmp_path / "summary.md"
    summary.touch()
    result = subprocess.run(
        ["bash", str(SCRIPT), "IMAGE", *map(str, args)],
        check=False,
        env={
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "DOCKER_CALLS": str(calls),
            "IMAGE_REVISION": "0005",
            "DUMP_REVISION": dump_revision,
            "IMPORT_EXITS": " ".join([*map(str, import_exits), *["0"] * 5]),
            "FAILED_SEASON": "2006",
            "CLOCK": str(clock),
            "IMPORT_SECONDS": "80",
            "GITHUB_STEP_SUMMARY": str(summary),
            **env,
        },
        capture_output=True,
        text=True,
    )
    return result, calls.read_text(encoding="utf-8").splitlines(), summary.read_text("utf-8")


def seasons_imported(calls):
    """The season arguments of each import, in order."""
    return [call.split("app.cli ")[1].split(" --")[0] for call in calls if "app.cli" in call]


def position(calls, *fragments):
    """Index of the only call that contains every fragment."""
    found = [i for i, call in enumerate(calls) if all(part in call for part in fragments)]
    assert len(found) == 1, f"{fragments}: {found} in {calls}"
    return found[0]


def test_incremental_imports_on_top_of_the_previous_dump(tmp_path, base, output):
    result, calls, _ = data_dump(tmp_path, 2026, 2027, output, base)

    assert result.returncode == 0, result.stderr
    restored = position(calls, "pg_restore", "-source ", "< previous dump")
    migrated = position(calls, "alembic upgrade head")
    imported = position(calls, "app.cli 2026 2027")
    assert restored < migrated < imported < position(calls, "pg_dump")
    assert output.read_text(encoding="utf-8") == "new dump\n"


def test_full_imports_into_an_empty_database(tmp_path, output):
    result, calls, _ = data_dump(tmp_path, 1950, 2027, output)

    assert result.returncode == 0, result.stderr
    position(calls, "app.cli 1950 2027")
    position(calls, "pg_restore", "-verify ", "< new dump")  # the only restore
    assert not any("pg_restore" in call and "-source " in call for call in calls)


def test_incremental_stops_before_importing_when_the_migrations_change_the_schema(
    tmp_path, base, output
):
    result, calls, _ = data_dump(tmp_path, 2026, 2027, output, base, dump_revision="0004")

    assert result.returncode != 0
    assert "0004" in result.stderr
    assert "0005" in result.stderr
    assert "full dump" in result.stderr
    assert not any("alembic upgrade" in call or "app.cli" in call for call in calls)
    assert not output.exists()


def test_incremental_fetches_every_round_of_the_imported_seasons_again(tmp_path, base, output):
    """The importer keeps the standings of rounds it already stored, so the
    dump drops them for the seasons it imports: a penalty given later counts."""
    result, calls, _ = data_dump(tmp_path, 2026, 2027, output, base)

    assert result.returncode == 0, result.stderr
    dropped = position(
        calls, "-source ", "delete from driver_round_standings where season between 2026 and 2027"
    )
    assert position(calls, "pg_restore", "-source ") < dropped < position(calls, "app.cli")


@pytest.mark.parametrize(
    ("first", "incremental", "served"),
    [(2026, True, 1950), (1950, False, 1950), (2023, False, 2023)],
)
def test_verifies_that_the_first_season_of_the_dump_is_served(
    tmp_path, base, output, first, incremental, served
):
    result, calls, _ = data_dump(tmp_path, first, 2027, output, *([base] if incremental else []))

    assert result.returncode == 0, result.stderr
    position(calls, "-api python -c", f"/seasons/{served}/races")


def test_the_job_summary_states_the_kind_and_the_seasons_imported(tmp_path, base, output):
    _, _, summary = data_dump(
        tmp_path, 2026, 2027, output, base, KIND="incremental, on top of data-2026-12-19"
    )

    assert "| Kind | incremental, on top of data-2026-12-19 |" in summary
    assert "| Seasons imported | 2026 to 2027 |" in summary
    assert "| New races | 1 |" in summary
    assert "| New results | 20 |" in summary


def test_refuses_a_missing_previous_dump_before_starting_anything(tmp_path, output):
    result, calls, _ = data_dump(tmp_path, 2026, 2027, output, tmp_path / "missing.dump")

    assert result.returncode != 0
    assert "missing.dump" in result.stderr
    assert calls == []


@pytest.mark.parametrize("import_exits", [("3:2026", 0), ("3:2026", "3:2026", 0), ("3:2026", 1, 0)])
def test_imports_only_the_partial_seasons_again(tmp_path, output, import_exits):
    result, calls, summary = data_dump(tmp_path, 1950, 2027, output, import_exits=import_exits)

    assert result.returncode == 0, result.stderr
    assert seasons_imported(calls) == ["1950 2027"] + ["2026"] * (len(import_exits) - 1)
    assert f"| New races | {len(import_exits)} |" in summary  # the rows of every import


def test_fails_when_a_season_is_still_partial_after_two_more_imports(tmp_path, output):
    result, calls, _ = data_dump(tmp_path, 1950, 2027, output, import_exits=["3:2026"] * 3)

    assert result.returncode != 0
    assert "2026" in result.stderr
    assert sum("app.cli" in call for call in calls) == 3
    assert not any("pg_dump" in call for call in calls)
    assert not output.exists()


@pytest.mark.parametrize("failures", [1, 2])
def test_continues_from_the_season_that_failed(tmp_path, output, failures):
    """One timeout in a season's races or results fails the season and stops
    the import (app/cli.py); the seasons before it are kept."""
    result, calls, summary = data_dump(tmp_path, 1950, 2027, output, import_exits=[1] * failures)

    assert result.returncode == 0, result.stderr
    assert seasons_imported(calls) == ["1950 2027"] + ["2006 2027"] * failures
    assert f"| New races | {failures + 1} |" in summary  # the rows of every import


@pytest.mark.parametrize(
    ("import_seconds", "wait"),
    [
        (80, 60),  # an incremental dump: few requests
        (600, 3060),  # the first hour's 450 requests are being spent
        (7800, 3060),  # the same, two hours later
    ],
)
def test_waits_for_a_new_hourly_budget_before_continuing(tmp_path, output, import_seconds, wait):
    """Each import paces its own requests (ADR-006), so continuing at once could
    send two hours' worth to Jolpica, which allows 500 an hour."""
    _, calls, _ = data_dump(
        tmp_path, 1950, 2027, output, import_exits=(1,), IMPORT_SECONDS=str(import_seconds)
    )

    assert [call for call in calls if call.startswith("sleep")] == [f"sleep {wait}"]


def test_fails_when_the_import_fails_a_third_time(tmp_path, output):
    result, calls, _ = data_dump(tmp_path, 1950, 2027, output, import_exits=(1, 1, 1))

    assert result.returncode == 1
    assert len(seasons_imported(calls)) == 3
    assert not any("pg_dump" in call for call in calls)
    assert not output.exists()


def test_imports_the_seasons_that_were_partial_before_and_after_a_failure_again(tmp_path, output):
    result, calls, _ = data_dump(tmp_path, 1950, 2027, output, import_exits=("1:1980", "3:2026"))

    assert result.returncode == 0, result.stderr
    assert seasons_imported(calls) == ["1950 2027", "2006 2027", "1980", "2026"]


def test_an_import_that_could_not_start_is_not_repeated(tmp_path, output):
    """Without a failed season, such as on a schema error, a repeat fails too."""
    result, calls, _ = data_dump(
        tmp_path, 1950, 2027, output, import_exits=(1,), FAILED_SEASON="null"
    )

    assert result.returncode == 1
    assert len(seasons_imported(calls)) == 1
    assert not output.exists()
