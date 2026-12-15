# Contributing

Thanks for your interest. Formula Insights is a small project, so small
contributions matter: a fixed typo, a clearer error message, a missing test.

## Where to start

- Issues labelled
  [`good first issue`](https://github.com/fabriciolelis/formula-insights-api/labels/good%20first%20issue)
  are small and self-contained.
- Questions and ideas go to
  [Discussions](https://github.com/fabriciolelis/formula-insights-api/discussions),
  not issues.
- For anything larger than a bug fix, open an issue first and describe what you
  want to change, so we can agree on the approach before you write the code.

## Set up and run the checks

The [README](README.md#local-development) explains how to start PostgreSQL,
import a season and run the API locally. Before you open a pull request, run:

```bash
uv run pytest
uv run ruff check .
```

Tests use recorded Jolpica responses, so they run offline. CI also runs the
PostgreSQL end-to-end test, builds and scans the container image, runs Semgrep
and checks that every model change has an Alembic migration. The
[README](README.md#database-migrations) explains the migration rules.

## Pull requests

- Every change goes through a pull request, and every required check must pass.
- Keep one change per pull request, and say what it changes and why.
- Use [Conventional Commits](https://www.conventionalcommits.org/) for the
  title, for example `fix(importer): keep standings when a round is missing`.
- Add or update a test for any change in behaviour.
- Never call the network from a test: add a recorded response under
  `tests/fixtures/jolpica` instead.

## Design decisions

Architecture decisions are recorded in
[platform-docs](https://github.com/fabriciolelis/platform-docs/tree/main/adr).
Read the ADR behind the code you change, in particular
[ADR-006](https://github.com/fabriciolelis/platform-docs/blob/main/adr/ADR-006.md)
before you touch the importer: it sets how politely we use Jolpica's free API.

## Licence

By contributing, you agree that your contribution is licensed under the
[Apache License 2.0](LICENSE).
