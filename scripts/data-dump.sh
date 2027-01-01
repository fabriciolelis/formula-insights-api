#!/usr/bin/env bash
# Produce and verify the historical data dump (ADR-010, #41, #131).
#
#   scripts/data-dump.sh IMAGE FIRST_SEASON LAST_SEASON OUTPUT_FILE [BASE_DUMP]
#
# With BASE_DUMP, a previous historical data dump, the dump is incremental: the
# seasons before FIRST_SEASON come from it. Without it, the import starts from
# an empty database. Runs with Docker and jq only, so the workflow and a local
# check run the same steps:
#   1. start an empty PostgreSQL 16, restore BASE_DUMP into it when given, and
#      apply IMAGE's migrations (ADR-007). When BASE_DUMP has another schema
#      version, stop: its older seasons would lack what the new version stores,
#      and only a full dump imports them again;
#   2. import FIRST_SEASON..LAST_SEASON with IMAGE's importer, paced (ADR-006).
#      When a season fails, continue from it, up to twice; then import the
#      seasons that ended as partial imports again, up to twice;
#   3. dump the database in PostgreSQL's custom format to OUTPUT_FILE;
#   4. restore the dump into a second empty PostgreSQL, start IMAGE's API on it,
#      and require races for the dump's first season (1950 when incremental), so
#      a dump that cannot be served fails.
# Any failure exits non-zero and leaves no dump behind. In GitHub Actions, a
# summary of the import and the dump goes to the job summary; it is best-effort
# and never fails a verified dump. KIND, when set, describes the kind of dump
# there.
set -euo pipefail

if [ "$#" -lt 4 ] || [ "$#" -gt 5 ]; then
  echo "usage: $0 IMAGE FIRST_SEASON LAST_SEASON OUTPUT_FILE [BASE_DUMP]" >&2
  exit 2
fi
image=$1 first=$2 last=$3 output=$4 base=${5:-}
if [ -n "$base" ] && [ ! -s "$base" ]; then
  echo "Historical data dump not found or empty: $base" >&2
  exit 1
fi
if [ -n "$base" ]; then
  kind=${KIND:-incremental} dump_first=1950
else
  kind=${KIND:-full} dump_first=$first
fi

# Same image as the local environment's database (platform-gitops postgres overlay).
POSTGRES_IMAGE=postgres:16-alpine@sha256:81e77a4833487b8132fe4b00bedd39dc3f74b8641e387f19312a48f7de218c2e
DB=formula_insights
DB_USER=formula_insights
DB_PASSWORD=formula_insights  # throwaway containers on a private network
RETRY_WAIT=${RETRY_WAIT:-60}  # seconds before seasons are imported again, at least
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

restore() {
  docker exec -i "$1" pg_restore -U "$DB_USER" -d "$DB" --no-owner --exit-on-error < "$2"
}

database_url() {
  echo "postgresql+psycopg://$DB_USER:$DB_PASSWORD@$1:5432/$DB"
}

# import_seasons SUMMARY_FILE FIRST [LAST]: returns the importer's exit code,
# 3 for a partial import (app/cli.py).
import_seasons() {
  local file=$1
  shift
  docker run --rm --network "$run" --env DATABASE_URL="$(database_url "$run-source")" \
    --volume "$summary_dir:/summary" \
    "$image" python -m app.cli "$@" --summary "/summary/$file"
}

# budget_wait SECONDS: how long to wait before the importer runs again, after an
# import that ran for SECONDS. A new importer does not know what the last one
# requested, and Jolpica allows 500 requests an hour. The importer spends its
# 450 an hour at 18 a minute (app/jolpica.py), so from the start of each hour:
# wait for the next hour, unless the import was too short to have sent more
# than the 50 requests between the two limits.
budget_wait() {
  if [ "$1" -lt 150 ]; then
    echo "$RETRY_WAIT"
  else
    echo $(( 3600 - $1 % 3600 + RETRY_WAIT ))
  fi
}

# The importer's summary files hold the counts and the Jolpica 429 retries
# (app/cli.py, --summary).
write_summary() {
  [ -n "${GITHUB_STEP_SUMMARY:-}" ] || return 0
  local counts retries
  counts=$(jq -rs '"| New races | \(map(.counts.races) | add) |\n| New results | \(map(.counts.results) | add) |"' \
    "$summary_dir"/import-*.json) \
    || counts="| New rows | could not be read from the import summary |"
  retries=$(jq -s 'map(.rate_limit_retries) | add' "$summary_dir"/import-*.json) || retries="unknown"
  {
    echo "## Historical data dump"
    echo "| | |"
    echo "| --- | --- |"
    echo "| Image | \`$image\` |"
    echo "| Kind | $kind |"
    echo "| Seasons imported | $first to $last |"
    echo "$counts"
    echo "| Import time | $(( seconds / 60 )) min $(( seconds % 60 )) s |"
    echo "| Jolpica \`429\` retried | $retries |"
    echo "| Dump | \`$(basename "$output")\`, $(wc -c < "$output") bytes |"
  } >> "$GITHUB_STEP_SUMMARY"
}

echo "::group::Import seasons $first to $last with $image"
docker network create "$run" > /dev/null
start_postgres "$run-source"
if [ -n "$base" ]; then
  echo "Restoring $base"
  restore "$run-source" "$base"
  dump_revision=$(docker exec "$run-source" psql -U "$DB_USER" -d "$DB" --no-align --tuples-only \
    -c 'select version_num from alembic_version')
  image_revision=$(docker run --rm "$image" alembic heads | awk '{ print $1 }')
  if [ "$dump_revision" != "$image_revision" ]; then
    echo "::error::The previous dump has schema version $dump_revision and the image has" \
      "$image_revision, so its older seasons may lack data: run a full dump." >&2
    exit 1
  fi
  # The importer never fetches a stored round's standings again, so a penalty
  # given after the next race would be missed. Drop them to fetch them again.
  docker exec "$run-source" psql -U "$DB_USER" -d "$DB" --set ON_ERROR_STOP=1 \
    -c "delete from driver_round_standings where season between $first and $last"
fi
docker run --rm --network "$run" --env DATABASE_URL="$(database_url "$run-source")" \
  "$image" alembic upgrade head
started=$(date +%s)
# One timeout in a season's races or results fails the season and ends the
# import with 1 (app/cli.py). The seasons before it are kept, so continue from
# it instead of losing hours of a full dump.
from=$first
for attempt in 0 1 2; do
  imported=0
  range_started=$(date +%s)
  import_seasons "import-range-$attempt.json" "$from" "$last" || imported=$?
  [ "$imported" -eq 1 ] || break
  failed=$(jq -r '.failed_season // empty' "$summary_dir/import-range-$attempt.json")
  if [ -z "$failed" ] || [ "$attempt" -eq 2 ]; then
    exit 1  # it could not start, or it failed three times
  fi
  wait=$(budget_wait $(( $(date +%s) - range_started )))
  echo "Season $failed failed; continuing from it in $wait s"
  sleep "$wait"
  from=$failed
done
case "$imported" in
  0 | 3) ;;
  *) exit "$imported" ;;
esac
partial=()
seasons=$(jq -r '.partial_seasons[].season' "$summary_dir"/import-range-*.json)
if [ -n "$seasons" ]; then
  mapfile -t partial <<< "$seasons"
fi
# A partial import lacks standings Jolpica did not give, often for one timeout;
# importing the season again fetches only the rounds that are missing (ADR-006).
for attempt in 1 2; do
  [ "${#partial[@]}" -gt 0 ] || break
  echo "Partial seasons: ${partial[*]}; importing them again in $RETRY_WAIT s"
  sleep "$RETRY_WAIT"
  still_partial=()
  for season in "${partial[@]}"; do
    import_seasons "import-$attempt-$season.json" "$season" || still_partial+=("$season")
  done
  partial=("${still_partial[@]}")
done
if [ "${#partial[@]}" -gt 0 ]; then
  echo "::error::Still partial after two more imports: ${partial[*]}." >&2
  exit 3
fi
seconds=$(( $(date +%s) - started ))
echo "Import took $(( seconds / 60 )) minutes"
echo "::endgroup::"

echo "::group::Dump the database"
docker exec "$run-source" pg_dump -U "$DB_USER" -d "$DB" --format=custom --no-owner > "$output"
echo "Dump: $output, $(wc -c < "$output") bytes"
echo "::endgroup::"

echo "::group::Verify the dump restores and is served"
start_postgres "$run-verify"
restore "$run-verify" "$output"
docker run --detach --name "$run-api" --network "$run" \
  --env DATABASE_URL="$(database_url "$run-verify")" "$image" > /dev/null
check="import json, sys, urllib.request
races = json.load(urllib.request.urlopen('http://localhost:8000/seasons/$dump_first/races'))
print(f'{len(races)} races served for $dump_first')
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
echo "The API did not serve races for $dump_first from the restored dump" >&2
docker logs "$run-api" >&2 || true
exit 1
