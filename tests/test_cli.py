import json
from datetime import date
from typing import ClassVar

import httpx
import pytest

from app import cli
from app.database import SchemaNotReadyError
from app.jolpica import UpstreamDataError, upstream_reason
from tests.test_importer import FakeJolpica


def http_error(status: int, headers: dict[str, str] | None = None) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://example.test/2023/races.json")
    response = httpx.Response(status, headers=headers, request=request)
    return httpx.HTTPStatusError(f"HTTP {status}", request=request, response=response)


class ScriptedJolpica(FakeJolpica):
    """Records every client created and the seasons requested.

    Fails on chosen seasons, and returns standings from a later round on others,
    which makes them partial imports.
    """

    instances: ClassVar[list["ScriptedJolpica"]] = []
    failures: ClassVar[dict[int, Exception]] = {}
    partials: ClassVar[set[int]] = set()

    def __init__(self) -> None:
        self.seasons: list[int] = []
        self.retries = 0
        ScriptedJolpica.instances.append(self)

    def races(self, season):
        self.seasons.append(season)
        if season in self.failures:
            raise self.failures[season]
        return super().races(season)

    def driver_standings(self, season):
        table = super().driver_standings(season)
        return {**table, "round": 2} if season in self.partials else table


@pytest.fixture
def jolpica(monkeypatch, sqlite_engine):
    ScriptedJolpica.instances = []
    ScriptedJolpica.failures = {}
    ScriptedJolpica.partials = set()
    monkeypatch.setattr(cli, "JolpicaClient", ScriptedJolpica)
    return ScriptedJolpica


def test_single_season(jolpica, capsys):
    exit_code(["2024"])

    assert [client.seasons for client in jolpica.instances] == [[2024]]
    records = json_lines(capsys.readouterr().out)
    [season_line] = [record for record in records if "season" in record]
    assert season_line["message"].startswith("Imported season 2024: 1 new races")
    assert season_line["message"].endswith(", 1 new driver round standings")
    assert season_line["season"] == 2024
    [run_summary] = [record for record in records if record["message"] == "Import summary"]
    assert run_summary["counts"]["driver_round_standings"] == 1


def test_range_shares_one_client_so_pacing_covers_the_whole_run(jolpica, capsys):
    exit_code(["2022", "2024"])

    assert [client.seasons for client in jolpica.instances] == [[2022, 2023, 2024]]
    assert capsys.readouterr().out.count("Imported season") == 3


def test_range_stops_at_the_first_failed_season(jolpica, capsys):
    jolpica.failures = {2023: http_error(429, {"Retry-After": "60"})}

    with pytest.raises(SystemExit) as exit_info:
        cli.main(["2022", "2025"])

    assert exit_info.value.code == 1
    assert jolpica.instances[0].seasons == [2022, 2023]
    output = capsys.readouterr()
    assert "Imported season 2022" in output.out
    assert output.err.splitlines() == [
        "Import of season 2023 failed: Jolpica rate limit exceeded (HTTP 429), retry after 60 s",
        "Skipped seasons 2024-2025; rerun from 2023 to continue.",
    ]


def test_failure_of_the_last_season_names_no_skipped_seasons(jolpica, capsys):
    jolpica.failures = {2024: UpstreamDataError("Jolpica race total changed during pagination")}

    with pytest.raises(SystemExit) as exit_info:
        cli.main(["2024"])

    assert exit_info.value.code == 1
    assert capsys.readouterr().err == (
        "Import of season 2024 failed: inconsistent data from Jolpica: "
        "Jolpica race total changed during pagination\n"
    )


def test_range_must_be_ascending(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.parse_arguments(["2024", "2023"])

    assert exit_info.value.code == 2
    assert "last season must not be before the first season" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (http_error(429), "Jolpica rate limit exceeded (HTTP 429)"),
        (http_error(503), "Jolpica returned HTTP 503 for https://example.test/2023/races.json"),
        (httpx.ConnectError("connection refused"),
         "request to Jolpica failed: ConnectError: connection refused"),
    ],
)
def test_upstream_reason(error, reason):
    assert upstream_reason(error) == reason


@pytest.mark.parametrize(
    ("today", "season"),
    [
        (date(2026, 11, 13), 2026),
        (date(2026, 12, 31), 2026),
        (date(2027, 1, 1), 2027),
    ],
)
def test_current_is_the_season_of_the_given_utc_date(today, season):
    assert cli.parse_arguments(["current"], today=today).seasons == range(season, season + 1)


def test_explicit_seasons_still_work_alongside_current():
    parsed = cli.parse_arguments(["1950", "1952"], today=date(2026, 11, 13))
    assert parsed.seasons == range(1950, 1953)


def test_current_takes_no_last_season(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.parse_arguments(["current", "2027"], today=date(2026, 11, 13))

    assert exit_info.value.code == 2


def test_unknown_word_is_rejected(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.parse_arguments(["latest"], today=date(2026, 11, 13))

    assert exit_info.value.code == 2


def json_lines(text: str) -> list[dict]:
    return [json.loads(line) for line in text.splitlines()]


def test_successful_import_ends_with_one_summary_line(jolpica, capsys):
    assert exit_code(["2023", "2024"]) == 0

    records = json_lines(capsys.readouterr().out)
    summaries = [record for record in records if record["message"] == "Import summary"]
    assert summaries == [records[-1]]
    assert records[-1]["outcome"] == "success"
    assert records[-1]["first_season"] == 2023
    assert records[-1]["last_season"] == 2024
    assert records[-1]["seasons_imported"] == 2
    assert records[-1]["counts"]["races"] == 2
    assert records[-1]["partial_seasons"] == []
    assert "reason" not in records[-1]


def test_failed_import_ends_with_one_summary_line_carrying_the_reason(jolpica, capsys):
    jolpica.failures = {2024: http_error(503)}

    with pytest.raises(SystemExit):
        cli.main(["2023", "2025"])

    output = capsys.readouterr()
    records = json_lines(output.out)
    assert [record["message"] for record in records].count("Import summary") == 1
    summary = records[-1]
    assert summary["outcome"] == "failure"
    assert summary["failed_season"] == 2024
    assert summary["seasons_imported"] == 1
    assert summary["reason"] == (
        "Jolpica returned HTTP 503 for https://example.test/2023/races.json"
    )
    assert output.err.startswith("Import of season 2024 failed:")


def test_import_on_an_unmigrated_database_still_ends_with_a_summary(jolpica, capsys, monkeypatch):
    def not_ready():
        raise SchemaNotReadyError("the database has no migrations applied")

    monkeypatch.setattr(cli, "ensure_schema_ready", not_ready)

    with pytest.raises(SystemExit):
        cli.main(["2024"])

    summary = json_lines(capsys.readouterr().out)[-1]
    assert summary["message"] == "Import summary"
    assert summary["outcome"] == "failure"
    assert summary["seasons_imported"] == 0
    assert summary["reason"] == "the database has no migrations applied"


def exit_code(argv: list[str]) -> int:
    """Run the CLI and return its exit code; returning normally is code 0."""
    try:
        cli.main(argv)
    except SystemExit as error:
        return error.code
    return 0


def summary_line(text: str) -> dict:
    [summary] = [record for record in json_lines(text) if record["message"] == "Import summary"]
    return summary


def test_partial_season_exits_3_and_reports_its_reason(jolpica, capsys):
    jolpica.partials = {2024}

    assert exit_code(["2024"]) == 3

    output = capsys.readouterr()
    summary = summary_line(output.out)
    assert summary["outcome"] == "partial"
    assert summary["seasons_imported"] == 1
    assert summary["counts"]["results"] == 1
    assert summary["partial_seasons"] == [
        {"season": 2024, "reason": "driver standings are for round 2, but results go to round 1"}
    ]
    assert "failed_season" not in summary
    assert output.err == (
        "Season 2024 is a partial import: "
        "driver standings are for round 2, but results go to round 1\n"
    )


def test_backfill_continues_past_partial_seasons_and_lists_them_at_the_end(jolpica, capsys):
    jolpica.partials = {2022, 2024}

    assert exit_code(["2022", "2025"]) == 3

    assert jolpica.instances[0].seasons == [2022, 2023, 2024, 2025]
    summary = summary_line(capsys.readouterr().out)
    assert summary["outcome"] == "partial"
    assert summary["seasons_imported"] == 4
    assert [partial["season"] for partial in summary["partial_seasons"]] == [2022, 2024]


def test_backfill_stops_at_a_failed_season_after_a_partial_one(jolpica, capsys):
    jolpica.partials = {2022}
    jolpica.failures = {2023: http_error(503)}

    assert exit_code(["2022", "2025"]) == 1

    assert jolpica.instances[0].seasons == [2022, 2023]
    summary = summary_line(capsys.readouterr().out)
    assert summary["outcome"] == "failure"
    assert summary["failed_season"] == 2023
    assert [partial["season"] for partial in summary["partial_seasons"]] == [2022]


def test_summary_file_holds_the_summary_line_as_json(jolpica, capsys, tmp_path):
    jolpica.partials = {2024}
    summary_file = tmp_path / "summary.json"

    assert exit_code(["2023", "2024", "--summary", str(summary_file)]) == 3

    written = json.loads(summary_file.read_text())
    line = summary_line(capsys.readouterr().out)
    assert written == {
        key: value
        for key, value in line.items()
        if key not in ("timestamp", "level", "logger", "message")
    }
    assert written["outcome"] == "partial"
    assert written["counts"]["races"] == 2
    assert written["rate_limit_retries"] == 0


def test_summary_file_counts_the_429_retries(jolpica, tmp_path, monkeypatch):
    class RetryingJolpica(ScriptedJolpica):
        def races(self, season):
            self.retries += 2
            return super().races(season)

    monkeypatch.setattr(cli, "JolpicaClient", RetryingJolpica)
    summary_file = tmp_path / "summary.json"

    assert exit_code(["2023", "2024", "--summary", str(summary_file)]) == 0

    assert json.loads(summary_file.read_text())["rate_limit_retries"] == 4


def test_summary_file_is_written_when_a_season_fails(jolpica, tmp_path, capsys):
    jolpica.failures = {2024: http_error(503)}
    summary_file = tmp_path / "summary.json"

    assert exit_code(["2024", "--summary", str(summary_file)]) == 1

    written = json.loads(summary_file.read_text())
    assert written["outcome"] == "failure"
    assert written["failed_season"] == 2024
    assert written["reason"] == "Jolpica returned HTTP 503 for https://example.test/2023/races.json"


def test_summary_file_is_written_when_the_schema_is_not_ready(jolpica, tmp_path, monkeypatch):
    def not_ready():
        raise SchemaNotReadyError("the database has no migrations applied")

    monkeypatch.setattr(cli, "ensure_schema_ready", not_ready)
    summary_file = tmp_path / "summary.json"

    assert exit_code(["2024", "--summary", str(summary_file)]) == 1

    assert json.loads(summary_file.read_text())["outcome"] == "failure"


def test_summary_option_is_parsed_alongside_seasons():
    arguments = cli.parse_arguments(["current", "--summary", "out.json"], today=date(2026, 12, 6))

    assert arguments.seasons == range(2026, 2027)
    assert arguments.summary == "out.json"


def test_unexpected_error_still_ends_with_a_summary_line_and_file(jolpica, capsys, tmp_path):
    jolpica.failures = {2024: KeyError("MRData")}
    summary_file = tmp_path / "summary.json"

    assert exit_code(["2023", "2025", "--summary", str(summary_file)]) == 1

    output = capsys.readouterr()
    summary = summary_line(output.out)
    assert summary["outcome"] == "failure"
    assert summary["failed_season"] == 2024
    assert summary["seasons_imported"] == 1
    assert summary["reason"] == "unexpected error: KeyError('MRData')"
    assert json.loads(summary_file.read_text())["reason"] == summary["reason"]
    assert output.err.startswith("Import of season 2024 failed: unexpected error:")
    records = json_lines(output.out)
    [error] = [record for record in records if record["level"] == "ERROR"]
    assert error["season"] == 2024
    assert "Traceback" in error["exception"]
    assert "KeyError: 'MRData'" in error["exception"]
    assert records[-1] == summary
