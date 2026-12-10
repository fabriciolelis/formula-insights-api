#!/usr/bin/env bash
# Produce and verify the historical data dump (ADR-010, #41).
#
#   scripts/data-dump.sh IMAGE FIRST_SEASON LAST_SEASON OUTPUT_FILE
#
# Runs with Docker only, so the workflow and a local check run the same steps:
#   1. start an empty PostgreSQL 16 and apply IMAGE's migrations (ADR-007);
#   2. import FIRST_SEASON..LAST_SEASON with IMAGE's importer, paced (ADR-006);
#   3. dump the database in PostgreSQL's custom format to OUTPUT_FILE;
#   4. restore the dump into a second empty PostgreSQL, start IMAGE's API on it,
#      and require races for FIRST_SEASON, so a dump that cannot be served fails.
# Any failure exits non-zero and leaves no dump behind. In GitHub Actions, a
# summary of the import and the dump goes to the job summary (this needs jq);
# the summary is best-effort and never fails a verified dump.
set -euo pipefail

if [ "$#" -ne 4 ]; then
  echo "usage: $0 IMAGE FIRST_SEASON LAST_SEASON OUTPUT_FILE" >&2
  exit 2
fi
image=$1 first=$2 last=$3 output=$4

# Same image as the local environment's database (platform-gitops postgres overlay).
POSTGRES_IMAGE=postgres:16-alpine@sha256:81e77a4833487b8132fe4b00bedd39dc3f74b8641e387f19312a48f7de218c2e
DB=formula_insights
DB_USER=formula_insights
DB_PASSWORD=formula_insights  # throwaway containers on a private network
run=data-dump-$$
# The importer writes its summary here as JSON (--summary); the directory is
# writable by the image's non-root user.
summary_dir=$(mktemp -d)
chmod 777 "$summary_dir"

cleanup() {
  local status=$?
  docker rm --force "$run-source" "$run-verify" "$run-api" > /dev/null 2>&1 || true
  docker network rm "$run" > /dev/null 2>&1 || true
  rm -rf "$summary_dir"
  if [ "$status" -ne 0 ]; then
    rm -f "$output"
  fi
}
trap cleanup EXIT

start_postgres() {
  docker run --detach --name "$1" --network "$run" \
    --env POSTGRES_DB="$DB" --env POSTGRES_USER="$DB_USER" --env POSTGRES_PASSWORD="$DB_PASSWORD" \
    "$POSTGRES_IMAGE" > /dev/null
  for _ in $(seq 60); do
    # pg_isready can pass while the entrypoint restarts the server; a query cannot.
    if docker exec "$1" psql -U "$DB_USER" -d "$DB" -c 'select 1' > /dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  echo "PostgreSQL in $1 did not become ready" >&2
  return 1
}

database_url() {
  echo "postgresql+psycopg://$DB_USER:$DB_PASSWORD@$1:5432/$DB"
}

# The importer's summary file holds the counts and the Jolpica 429 retries
# (app/cli.py, --summary).
write_summary() {
  [ -n "${GITHUB_STEP_SUMMARY:-}" ] || return 0
  local counts retries
  counts=$(jq -r '"| Seasons imported | \(.seasons_imported) |\n| Races | \(.counts.races) |\n| Results | \(.counts.results) |"' \
    "$summary_dir/import.json") \
    || counts="| Imported | could not be read from the import summary |"
  retries=$(jq -r '.rate_limit_retries' "$summary_dir/import.json") || retries="unknown"
  {
    echo "## Historical data dump"
    echo "| | |"
    echo "| --- | --- |"
    echo "| Image | \`$image\` |"
    echo "| Seasons | $first to $last |"
    echo "$counts"
    echo "| Import time | $(( seconds / 60 )) min $(( seconds % 60 )) s |"
    echo "| Jolpica \`429\` retried | $retries |"
    echo "| Dump | \`$(basename "$output")\`, $(wc -c < "$output") bytes |"
  } >> "$GITHUB_STEP_SUMMARY"
}

echo "::group::Import seasons $first to $last with $image"
docker network create "$run" > /dev/null
start_postgres "$run-source"
docker run --rm --network "$run" --env DATABASE_URL="$(database_url "$run-source")" \
  "$image" alembic upgrade head
started=$(date +%s)
docker run --rm --network "$run" --env DATABASE_URL="$(database_url "$run-source")" \
  --volume "$summary_dir:/summary" \
  "$image" python -m app.cli "$first" "$last" --summary /summary/import.json
seconds=$(( $(date +%s) - started ))
echo "Import took $(( seconds / 60 )) minutes"
echo "::endgroup::"

echo "::group::Dump the database"
docker exec "$run-source" pg_dump -U "$DB_USER" -d "$DB" --format=custom --no-owner > "$output"
echo "Dump: $output, $(wc -c < "$output") bytes"
echo "::endgroup::"

echo "::group::Verify the dump restores and is served"
start_postgres "$run-verify"
docker exec -i "$run-verify" pg_restore -U "$DB_USER" -d "$DB" --no-owner --exit-on-error < "$output"
docker run --detach --name "$run-api" --network "$run" \
  --env DATABASE_URL="$(database_url "$run-verify")" "$image" > /dev/null
check="import json, sys, urllib.request
races = json.load(urllib.request.urlopen('http://localhost:8000/seasons/$first/races'))
print(f'{len(races)} races served for $first')
sys.exit(0 if races else 3)"
for _ in $(seq 60); do
  served=0
  docker exec "$run-api" python -c "$check" 2> /dev/null || served=$?
  if [ "$served" -eq 0 ]; then
    echo "::endgroup::"
    write_summary || echo "::warning::The job summary could not be written; the dump is verified."
    exit 0
  fi
  if [ "$served" -eq 3 ]; then
    break  # the API answered, with no races: retrying will not help
  fi
  sleep 1
done
echo "The API did not serve races for $first from the restored dump" >&2
docker logs "$run-api" >&2 || true
exit 1
