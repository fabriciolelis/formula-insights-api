# Formula Insights API

[![API checks](https://github.com/fabriciolelis/formula-insights-api/actions/workflows/api-checks.yml/badge.svg)](https://github.com/fabriciolelis/formula-insights-api/actions/workflows/api-checks.yml)
[![Publication](https://github.com/fabriciolelis/formula-insights-api/actions/workflows/publication.yml/badge.svg)](https://github.com/fabriciolelis/formula-insights-api/actions/workflows/publication.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

Formula 1 races, results and championship standings, served by a small
FastAPI + PostgreSQL service that is run like a production one: health and
readiness probes, Prometheus metrics, and delivery through Kubernetes and GitOps.

**[See the live site](https://d3rccsqqedus2b.cloudfront.net/)**,
rebuilt from fresh data four times a day.

```bash
docker compose up -d postgres && uv sync --extra dev && uv run alembic upgrade head
uv run python -m app.cli 2024 && uv run uvicorn app.main:app
curl -s localhost:8000/seasons/2024/standings/drivers
```

The rest of the platform:
[platform-infrastructure](https://github.com/fabriciolelis/platform-infrastructure)
provisions the cloud and the cluster, and
[platform-gitops](https://github.com/fabriciolelis/platform-gitops) deploys this
service to it.

## Purpose

This service imports public Formula 1 data into PostgreSQL and provides a small, reliable HTTP API for races, results, and championship standings. It is the first workload running on the Formula Insights Platform.

The project is intentionally small. Its primary purpose is to validate platform delivery, operational, and observability capabilities rather than to become a feature-complete sports application.

## Release 1 endpoints

```text
GET /health
GET /ready
GET /metrics
GET /seasons/{year}/races
GET /seasons/{year}/standings/drivers
GET /seasons/{year}/standings/drivers/rounds
GET /seasons/{year}/standings/constructors
GET /seasons/{year}/races/{round}/results
```

`/health` is the liveness check: it says the process is running and never
touches the database. `/ready` is the readiness check: it returns
`200 {"status": "ready"}` when the database answers `SELECT 1`, and
`503 {"status": "unavailable"}` within 2 seconds when the database fails or
hangs, so Kubernetes stops sending traffic to the pod without restarting it.

Each race's `circuit` carries its `locality` and `country` as Jolpica publishes
them (for example `Sakhir`, `Bahrain`), or `null` for a race imported before
migration 0004 until its season is imported again.

Standings mirror the official championship tables published by Jolpica after
the latest imported round, so they include sprint points, penalties, and
exclusions. Excluded entries have no numeric `position` (for example,
`position_text` is `E`) and are listed last. Each driver standing lists the
`constructors` (`id` and `name`) the driver raced for in the season, in the
order they raced for them, as Jolpica publishes it; a driver who changed team
has more than one. Drivers in standings and race results carry their
`nationality` as Jolpica publishes it (for example `Dutch`), or `null` when it
is unknown.

Races and results are saved first. Standings replace the stored ones only when
they are complete and from the same round as the latest results; otherwise the
previous standings are kept. That season is a partial import: the import
reports its reason, goes on with the next season, and exits with code 3.
Seasons imported before standings were added return empty standings until
they are imported again.

`/standings/drivers/rounds` lists the official driver standings after every
round, rounds in order: `[{"round": 1, "standings": [{"position", "position_text",
"id", "points", "wins"}]}]`, each round ordered like the season's standings. The
latest round is stored from the season's standings, at no extra request; each
earlier round with results is fetched once from Jolpica and never again, since
history is final (ADR-006). A round that cannot be fetched, or that Jolpica
returns empty, makes the season a partial import; the rounds already fetched are
kept and the next import fetches the rest. Seasons imported before migration
0005 have no rounds until they are imported again.

## Responsibilities

- Validate and serve HTTP requests.
- Import data from the configured Formula 1 data source.
- Persist normalized data in PostgreSQL.
- Emit structured logs and Prometheus metrics.
- Provide health and readiness endpoints for Kubernetes.

## Non-responsibilities

- Provisioning cloud infrastructure.
- Applying resources to a Kubernetes cluster.
- Storing deployment configuration or secrets.

Those responsibilities belong to `platform-infrastructure` and `platform-gitops`.

## Local development

The Sprint 1 vertical slice runs without AWS or Kubernetes. It starts a local
PostgreSQL database, imports one historical season from Jolpica, and serves the
documented read endpoints.

```shell
docker compose up -d postgres
uv sync --extra dev
uv run alembic upgrade head
uv run python -m app.cli 2024
uv run uvicorn app.main:app --reload
```

No configuration file is needed: the defaults match the Compose database. The
API, the importer, and Alembic read two environment variables, and nothing
reads a `.env` file:

| Variable | Default |
| --- | --- |
| `DATABASE_URL` | `postgresql+psycopg://formula_insights:formula_insights@localhost:5432/formula_insights` |
| `JOLPICA_BASE_URL` | `https://api.jolpi.ca/ergast/f1` |

To use another database, set the variable in the shell before running the
commands. In PowerShell, use `$env:DATABASE_URL = "postgresql+psycopg://..."`.
On macOS or Linux, use `export DATABASE_URL="postgresql+psycopg://..."`.

The API is then available at `http://localhost:8000`; interactive endpoint
documentation is at `/docs`. Re-running `uv run python -m app.cli 2024` is safe: the
importer updates existing rows rather than creating duplicates.

To import several seasons, such as a historical backfill, pass an inclusive
range in one command:

```shell
uv run python -m app.cli 1950 2024
```

Requests to Jolpica are paced to at most 1 per second, 18 per minute and 450
per rolling hour (ADR-006 and its amendment: Jolpica throttles at about 20 a
minute, which its documentation does not state), using [pyrate-limiter](https://github.com/vutran1710/PyrateLimiter).
Pacing lives in memory and is shared by every season of one command, so run a
backfill as a single range rather than one command per season; it takes more
than an hour by design. The import stops at the first season that fails and
exits with code 1 and a one-line reason, for example
`Import of season 2023 failed: Jolpica rate limit exceeded (HTTP 429), retry after 600 s`.
A partial season does not stop it: each one is reported on standard error, for
example
`Season 2026 is a partial import: driver standings are for round 23, but results go to round 22`,
and the import exits with code 3 at the end if no season failed.

| Exit code | Meaning |
| --- | --- |
| 0 | Every season was imported. |
| 3 | One or more seasons were partial imports, and none failed. |
| 1 | A season failed, or the import could not start. |
| 2 | Wrong command line. |
A `429` is retried after the time Jolpica asks for in `Retry-After` (60 seconds
when it is missing), up to 5 times per request, with a warning for each wait;
a wait above 120 seconds or a sixth `429` fails the import. The retry is a
safety net for limits that change or are shared by IP, such as on
GitHub-hosted runners. Other errors are not retried; rerun from the failed
season.

To import the season of the current calendar year in UTC, as the daily import
does, pass `current` instead of a year. It takes no last season, so the same
scheduled command works every year:

```shell
uv run python -m app.cli current
```

The daily import treats exit code 3 like 1: the Job fails, so a partial import
counts as a failure in the ingestion signal, with its reason (ADR-006,
amendment of 2026-12-09).

`--summary FILE` also writes the summary line's fields to FILE as JSON, so
scripts read named fields instead of parsing the log:

```shell
uv run python -m app.cli 2023 2024 --summary import-summary.json
```

### Logs

The API, uvicorn, and the importer write one JSON object per line to standard
output, with `timestamp` (UTC), `level`, `logger`, `message`, and extra fields
such as `season`. Uvicorn's first startup lines, written before the app starts,
stay plain text.

Every import, successful, partial or failed, ends with exactly one summary
line, which is the ingestion signal for alerts and the ingestion SLO
(platform-docs#10):

```json
{"timestamp": "2026-12-06T06:00:41.512Z", "level": "INFO", "logger": "app.cli", "message": "Import summary", "outcome": "partial", "first_season": 2026, "last_season": 2026, "seasons_imported": 1, "counts": {"races": 0, "results": 20, "driver_standings": 0, "constructor_standings": 0, "driver_round_standings": 0}, "partial_seasons": [{"season": 2026, "reason": "driver standings are for round 23, but results go to round 22"}], "rate_limit_retries": 0}
```

`outcome` is `success`, `partial` or `failure`. `seasons_imported` counts the
partial seasons too, and `partial_seasons` lists them with their reasons.
`rate_limit_retries` counts the Jolpica `429` responses retried.
`failed_season` and `reason` appear only on failure.

### Metrics

`GET /metrics` serves the request metrics in the Prometheus text format, for
the API's SLOs (ADR-009). OpenTelemetry measures every request except
`/health`, `/ready`, and `/metrics`, following its HTTP semantic conventions:
`http_server_request_duration_seconds` is a histogram labelled by route
template (`http_route="/seasons/{year}/races"`, never the raw path), method,
and status code; its `_count` counts requests, and its buckets include 0.5 s,
the latency SLO's threshold.

```bash
curl -s localhost:8000/metrics | grep http_server_request_duration_seconds_count
```

`/metrics` is served on the API's port and is meant for Prometheus only.
Before the API is exposed through an Ingress or any public endpoint, block
`/metrics` there or move it to a separate port.

### Public site

The public site for portfolio visitors (ADR-010) is static HTML rendered from
the API's endpoints by the `web` package. With the API running, render it into
a directory; every page shows the date of the data:

```shell
uv sync --extra dev --extra web
uv run python -m web --api-url http://localhost:8000 --out site --data-date 2026-11-28T07:12:00Z
```

Seasons are looked for from 1950 up to the year of the data date, and only
those with races get a page. Every page is a directory with an `index.html` and
every link is relative, so the site works under any path. Jinja is installed
only with the `web` extra; the container image does not include it.

Every driver with a race result gets a page under `drivers/<id>/`, with their
career season by season, and `drivers/` lists them all by surname. A season's
page draws the points of its top five after every round from
`/standings/drivers/rounds`; a season without stored rounds has no chart. The
chart needs no JavaScript: the lines are SVG, the labels are HTML, hovering a
point shows its value, and a table under the chart holds the same numbers.

`tests/test_site_browser.py` opens the rendered site in headless Chromium at
320, 375 and 1280 pixels wide: no page or card may scroll sideways, podium
surnames stay whole on one line, and axe-core (fetched from npm and checked
against its pinned integrity) must find no WCAG 2.2 AA violation. CI runs them;
locally they are skipped until you install the browser:

```shell
uv sync --extra dev --extra web --extra browser
uv run playwright install chromium
uv run pytest tests/test_site_browser.py
```

### Publication

The **Publication** workflow publishes the public site to
<https://d3rccsqqedus2b.cloudfront.net/> four times a day, at
01:17, 07:17, 13:17 and 19:17 UTC, and on demand (ADR-010, ADR-011). GitHub
starts scheduled runs hours late or drops them; the next run covers a late or
dropped one within six hours. It restores the historical data dump from the
newest `data-*` Release, applies the migrations of the image the `local` environment
runs, imports the current season with that image, renders the site with the
renderer of the same commit, and deploys it to CloudFront; a missing dump, a
dump that does not restore or migrate, or any other failing step stops before
deployment, so the previous publication stays online. A partial import does
not stop it: the site is published with the saved races and results and the
stored standings. Its import is part of the publication, not a daily import,
and is not in the ingestion signal. The
`simulate_failure` input is a drill: it fails after rendering, before
deployment. The same steps run locally with Docker and uv, from a checkout of
the image's commit:

```shell
scripts/publish-site.sh ghcr.io/fabriciolelis/formula-insights-api:<tag> <checkout-of-tag> site formula-insights-1950-2026.dump
```

Without the last argument, the site has only the current season.

The deployment is a separate job in the `public-site` environment. It assumes
the publication role through OIDC, so no AWS credential is stored in GitHub,
then uploads the files to the S3 bucket behind CloudFront, removes the ones the
render no longer produces, and invalidates the cache with
`scripts/upload-site.sh`. The environment holds the bucket and distribution as
variables (`SITE_BUCKET`, `DISTRIBUTION_ID`) and the role ARN as a secret
(`PUBLICATION_ROLE_ARN`), because the ARN holds the account ID. A failed
upload removes nothing.

The site was on GitHub Pages until ADR-011 moved it. The old address now shows
only a link to the same page on CloudFront: the **GitHub Pages** workflow
deploys `pages/index.html` as the root and as `404.html`, whenever the page
changes on `main`.

### Historical data dump

Each publication of the public site restores a dump of every season from 1950
instead of importing them again (ADR-010). The **Historical data dump**
workflow renews it by hand, with the image the `local` environment runs. By
default the dump is incremental: it restores the latest `data-*` Release and
imports only from that Release's last season to the current one. With the
`full` input it imports every season again, from 1950 into an empty database,
which takes over three hours. An incremental dump stops if the image's
migrations change the schema of the Release, because the older seasons would
lack the new data; run a full dump then. The sprint close runbook in
`platform-docs` says when else to choose one.

The workflow then dumps the database in PostgreSQL's custom format, restores
the dump into an empty database and checks that the API serves it, and only
then creates a `data-YYYY-MM-DD` Release with the dump (not marked as latest;
a second one on the same day ends in `-2`). The Release's title and notes state
the kind of dump. A run with a season range is a test from an empty database:
it keeps the dump as a 7-day artifact and creates no Release, like any run
outside `main`. The same steps run locally with Docker and jq, the second
command on top of a previous dump:

```shell
scripts/data-dump.sh ghcr.io/fabriciolelis/formula-insights-api:<tag> 2023 2024 test.dump
scripts/data-dump.sh ghcr.io/fabriciolelis/formula-insights-api:<tag> 2026 2026 new.dump formula-insights-1950-2026.dump
```

To compare two dumps, for example a renewed one with the previous Release,
download both into new directories and print their row counts per table side
by side (Docker only;
see the sprint close runbook in `platform-docs`):

```shell
gh release download data-2026-12-05 -R fabriciolelis/formula-insights-api --pattern 'formula-insights-*.dump' --dir old
gh release download data-2026-12-09 -R fabriciolelis/formula-insights-api --pattern 'formula-insights-*.dump' --dir new
scripts/compare-dumps.sh old/*.dump new/*.dump data-2026-12-05 data-2026-12-09
```

### Database migrations

The schema is managed with [Alembic](https://alembic.sqlalchemy.org/)
migrations in `migrations/` (ADR-007). Apply them before starting the API or
importing:

```shell
uv run alembic upgrade head
```

The API and the importer never create or change tables. They refuse to run
when the database has no migrations applied or is older than the code, and
print the command to run. A database newer than the code is accepted, so the
previous release keeps working after a rollback.

**Existing local databases.** A database created before migrations were
adopted has the tables but no migration history. Recreate it and import again:

```shell
docker compose down --volumes
docker compose up -d postgres
uv run alembic upgrade head
uv run python -m app.cli 2024
```

**Adding a migration.** Change the models, then generate a migration and
review it before committing; autogenerate misses some changes, such as renames:

```shell
uv run alembic revision --autogenerate -m "add fastest lap to race results"
```

Each migration must keep working with the release that is currently running
(expand, then contract): add tables and nullable columns first, and drop or
rename a column only in a later release, once no code uses it. Fix a faulty
migration with a new one; downgrades are not relied on. CI fails when the
models change without a migration (`alembic check`).

Dependencies are locked in `uv.lock`; install [uv](https://docs.astral.sh/uv/) first.
After changing dependencies in `pyproject.toml`, run `uv lock` and commit the
updated lockfile.

Run the first automated check with:

```shell
uv run pytest
uv run ruff check .
```

Tests use recorded Jolpica responses in `tests/fixtures/jolpica`, so they run
offline. The PostgreSQL end-to-end test runs only when `TEST_DATABASE_URL` is
set (in CI it always runs, and fails if the URL is missing). It works in a
throwaway schema that it drops afterwards. Use a separate test database so an
interrupted run never leaves anything in your development data.

On Windows PowerShell:

```powershell
docker compose exec -T postgres createdb -U formula_insights formula_insights_test
$env:TEST_DATABASE_URL = "postgresql+psycopg://formula_insights:formula_insights@localhost:5432/formula_insights_test"
uv run pytest
```

On macOS or Linux:

```bash
docker compose exec -T postgres createdb -U formula_insights formula_insights_test
export TEST_DATABASE_URL="postgresql+psycopg://formula_insights:formula_insights@localhost:5432/formula_insights_test"
uv run pytest
```

To re-record the fixtures, run `uv run python -m tests.fixtures.jolpica.record 2024`.

Public modules, classes, and functions in `app/` need
[Google-style docstrings](https://google.github.io/styleguide/pyguide.html#38-comments-and-docstrings);
`ruff check` enforces them (tests are exempt). Endpoint docstrings also appear
as descriptions on the interactive `/docs` page.

Static analysis uses [Semgrep](https://semgrep.dev/) with the `p/python` and
`p/secrets` rulesets; CI fails on ERROR-severity findings. To run it locally,
install it with `uv tool install semgrep`, then:

```shell
semgrep scan --config p/python --config p/secrets --metrics off
```

The committed `.mcp.json` registers Semgrep's MCP server (`semgrep mcp`) for
AI coding assistants such as Claude Code; it requires the `semgrep` command on
your `PATH`.

## Quality gates

Every pull request must, at minimum:

- run unit tests;
- run an end-to-end import test against a disposable PostgreSQL database;
- build the container image;
- check formatting and static analysis;
- scan dependencies and container image vulnerabilities.

## Delivery

GitHub Actions builds and tests the image. It does not deploy directly to Kubernetes. A reviewed image-version update in `platform-gitops` is reconciled into the cluster by Argo CD.

Every push to `main` whose checks all pass publishes the scanned image to
GitHub Container Registry, tagged with the full commit SHA:

```text
ghcr.io/fabriciolelis/formula-insights-api:<commit-sha>
```

There is no `latest` tag, and a published tag is never overwritten. The image
is built once: the publish job pushes the exact image that Trivy scanned.
Pull requests build and scan the image but never push it.

Each published image carries two signed attestations, stored in GitHub and
next to the image in GHCR:

- **Build provenance:** which repository, workflow, and commit built the image.
- **SBOM:** every OS and Python package in the image (CycloneDX, generated by Trivy).

To verify an image before using it:

```shell
gh attestation verify oci://ghcr.io/fabriciolelis/formula-insights-api:<commit-sha> --owner fabriciolelis
gh attestation verify oci://ghcr.io/fabriciolelis/formula-insights-api:<commit-sha> --owner fabriciolelis --predicate-type https://cyclonedx.org/bom
```

## Documentation

Platform decisions, SLOs, runbooks, and postmortems live in the `platform-docs` repository. See in particular ADR-002 (data source) and ADR-003 (GitOps delivery).

## Security

- Never commit credentials or local `.env` files.
- Read credentials only from environment variables or the runtime secret mechanism.
- Use least-privilege database credentials.
- Treat all upstream data as untrusted input.
