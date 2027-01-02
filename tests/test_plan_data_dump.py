"""scripts/plan-data-dump.sh decides what the Historical data dump workflow
imports and from which Release it starts (issue #131). The tests run it in
2027, with a fake `gh` on PATH that serves a list of Releases."""

import json
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "plan-data-dump.sh"

FAKE_GH = """#!/usr/bin/env bash
case "$1 $2" in
  "release list") cat "$RELEASES" ;;
  "release download")
    while [ "$#" -gt 1 ]; do
      if [ "$1" = download ]; then tag=$2; fi
      if [ "$1" = --dir ]; then dir=$2; fi
      shift
    done
    mkdir -p "$dir"
    echo "$tag" > "$dir/$ASSET"
    ;;
esac
"""

FAKE_DATE = "#!/usr/bin/env bash\necho 2027\n"


def release(tag, published_at, created_at="2026-12-18T20:50:01Z"):
    return {"tagName": tag, "publishedAt": published_at, "createdAt": created_at}


RELEASES = [
    release("v1.0.0", "2027-02-01T00:00:00Z"),
    release("data-2026-12-19", "2026-12-19T13:06:39Z"),
    release("data-2026-12-13", "2026-12-13T18:59:48Z", "2026-12-13T15:58:36Z"),
]


def plan(tmp_path, full="false", first="", last="", releases=RELEASES,
         asset="formula-insights-1950-2026.dump"):
    """Runs the script; returns the result and its key=value output as a dict."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, script in (("gh", FAKE_GH), ("date", FAKE_DATE)):
        (bin_dir / name).write_text(script, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    (tmp_path / "releases.json").write_text(json.dumps(releases), encoding="utf-8")
    result = subprocess.run(
        ["bash", str(SCRIPT), full, first, last],
        check=False,
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "RELEASES": str(tmp_path / "releases.json"),
            "ASSET": asset,
        },
        capture_output=True,
        text=True,
    )
    return result, dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)


def test_by_default_imports_from_the_last_season_of_the_latest_release(tmp_path):
    result, planned = plan(tmp_path)

    assert result.returncode == 0, result.stderr
    assert planned == {
        "kind": "incremental",
        "description": "incremental, on top of Release data-2026-12-19",
        "first": "2026",
        "last": "2027",
        "base": "base/formula-insights-1950-2026.dump",
        "file": "formula-insights-1950-2027.dump",
    }
    assert (tmp_path / planned["base"]).read_text(encoding="utf-8") == "data-2026-12-19\n"


def test_full_imports_every_season_and_starts_from_no_release(tmp_path):
    result, planned = plan(tmp_path, full="true")

    assert result.returncode == 0, result.stderr
    assert planned == {
        "kind": "full",
        "description": "full",
        "first": "1950",
        "last": "2027",
        "base": "",
        "file": "formula-insights-1950-2027.dump",
    }
    assert not (tmp_path / "base").exists()


@pytest.mark.parametrize(("last", "expected_last"), [("2024", "2024"), ("", "2027")])
def test_a_season_range_is_a_test_from_an_empty_database(tmp_path, last, expected_last):
    result, planned = plan(tmp_path, first="2023", last=last)

    assert result.returncode == 0, result.stderr
    assert planned == {
        "kind": "test",
        "description": "test of a season range",
        "first": "2023",
        "last": expected_last,
        "base": "",
        "file": f"formula-insights-2023-{expected_last}.dump",
    }


@pytest.mark.parametrize(
    ("full", "first", "last"),
    [
        ("true", "2023", "2024"),  # full and a range contradict each other
        ("true", "", "2024"),
        ("false", "", "2024"),  # a range needs its first season
        ("false", "1949", "2024"),
        ("false", "2024", "2028"),
        ("false", "2024", "2023"),
        ("false", "24", ""),
    ],
)
def test_refuses_inputs_that_make_no_sense(tmp_path, full, first, last):
    result, planned = plan(tmp_path, full=full, first=first, last=last)

    assert result.returncode != 0
    assert "::error::" in result.stderr
    assert planned == {}


def test_the_latest_release_is_the_last_published(tmp_path):
    """GitHub's createdAt is the date of the tagged commit, so two dumps made
    from one commit share it; only publishedAt orders them."""
    releases = [
        release("data-2027-01-16-2", "2027-01-16T14:00:00Z"),
        release("data-2027-01-16", "2027-01-16T10:00:00Z"),
    ]
    result, planned = plan(tmp_path, releases=releases)

    assert result.returncode == 0, result.stderr
    assert planned["description"] == "incremental, on top of Release data-2027-01-16-2"


def test_without_a_release_asks_for_a_full_dump(tmp_path):
    result, planned = plan(tmp_path, releases=[release("v1.0.0", "2027-02-01T00:00:00Z")])

    assert result.returncode != 0
    assert "full dump" in result.stderr
    assert planned == {}


def test_refuses_a_release_that_does_not_start_in_1950(tmp_path):
    result, planned = plan(tmp_path, asset="formula-insights-2023-2024.dump")

    assert result.returncode != 0
    assert "formula-insights-2023-2024.dump" in result.stderr
    assert planned == {}


@pytest.mark.parametrize("full", ["--help", "True", "", "yes"])
def test_refuses_invalid_full_flag_before_downloading(tmp_path, full):
    result, _ = plan(tmp_path, full=full)
    assert result.returncode == 2
    assert "usage:" in result.stderr
    assert not (tmp_path / "base").exists()
