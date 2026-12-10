#!/usr/bin/env bash
# Render the public site for one publication (ADR-010, #42, #44).
#
#   scripts/publish-site.sh IMAGE RENDERER_DIR OUTPUT_DIR [DUMP_FILE]
#
# IMAGE is the API image the local environment runs; RENDERER_DIR is a checkout
# of the same commit, so the renderer and the API it reads are one release.
# Runs with Docker and uv only, so the workflow and a local check run the same
# steps:
#   1. start an empty PostgreSQL 16, restore DUMP_FILE into it when given (the
#      historical data dump, #44), and apply IMAGE's migrations on top
#      (ADR-007); a dump that does not restore or migrate fails the run;
#   2. import the current season with IMAGE's importer, paced (ADR-006). This is
#      part of the publication, not a daily import, and is not in the ingestion
#      signal. A partial import (exit code 3) is published with the stored
#      standings; any other failure stops the run;
#   3. start IMAGE's API and render the site from it into OUTPUT_DIR, dated
#      when the import finished.
# Any failure exits non-zero and leaves no site behind. Prints the date of the
# data as its last line.
set -euo pipefail

if [ "$#" -lt 3 ] || [ "$#" -gt 4 ]; then
  echo "usage: $0 IMAGE RENDERER_DIR OUTPUT_DIR [DUMP_FILE]" >&2
  exit 2
fi
image=$1 renderer=$2 dump=${4:-}
if [ -n "$dump" ] && [ ! -s "$dump" ]; then
  echo "Historical data dump not found or empty: $dump" >&2
  exit 1
fi
output=$(realpath -m "$3")  # the renderer runs from RENDERER_DIR

# Same image as the local environment's database (platform-gitops postgres overlay).
POSTGRES_IMAGE=postgres:16-alpine@sha256:81e77a4833487b8132fe4b00bedd39dc3f74b8641e387f19312a48f7de218c2e
DB=formula_insights
DB_USER=formula_insights
DB_PASSWORD=formula_insights  # throwaway containers on a private network
API_PORT=${API_PORT:-18000}
run=publish-site-$$

cleanup() {
  local status=$?
  docker rm --force "$run-db" "$run-api" > /dev/null 2>&1 || true
  docker network rm "$run" > /dev/null 2>&1 || true
  if [ "$status" -ne 0 ]; then
    rm -rf "$output"
  fi
}
trap cleanup EXIT

database_url="postgresql+psycopg://$DB_USER:$DB_PASSWORD@$run-db:5432/$DB"

echo "::group::Import the current season with $image"
docker network create "$run" > /dev/null
docker run --detach --name "$run-db" --network "$run" \
  --env POSTGRES_DB="$DB" --env POSTGRES_USER="$DB_USER" --env POSTGRES_PASSWORD="$DB_PASSWORD" \
  "$POSTGRES_IMAGE" > /dev/null
ready=false
for _ in $(seq 60); do
  # pg_isready can pass while the entrypoint restarts the server; a query cannot.
  if docker exec "$run-db" psql -U "$DB_USER" -d "$DB" -c 'select 1' > /dev/null 2>&1; then
    ready=true
    break
  fi
  sleep 1
done
if [ "$ready" != true ]; then
  echo "PostgreSQL did not become ready" >&2
  exit 1
fi
if [ -n "$dump" ]; then
  echo "Restoring $dump"
  docker exec -i "$run-db" pg_restore -U "$DB_USER" -d "$DB" --no-owner --exit-on-error < "$dump"
fi
docker run --rm --network "$run" --env DATABASE_URL="$database_url" "$image" alembic upgrade head
# Exit code 3 is a partial import: races and results were saved and the stored
# standings kept. The publication publishes it (ADR-006 amendment of 2026-12-09).
imported=0
docker run --rm --network "$run" --env DATABASE_URL="$database_url" "$image" python -m app.cli current \
  || imported=$?
case "$imported" in
  0) ;;
  3) echo "::warning::Partial import: publishing the saved races and results with the stored standings" ;;
  *) exit "$imported" ;;
esac
data_date=$(date -u +%Y-%m-%dT%H:%M:%SZ)
echo "::endgroup::"

echo "::group::Render the site"
docker run --detach --name "$run-api" --network "$run" --publish "127.0.0.1:$API_PORT:8000" \
  --env DATABASE_URL="$database_url" "$image" > /dev/null
for _ in $(seq 60); do
  if curl --fail --silent "http://127.0.0.1:$API_PORT/ready" > /dev/null; then
    break
  fi
  sleep 1
done
rm -rf "$output"
(cd "$renderer" && uv run --frozen --extra web python -m web \
  --api-url "http://127.0.0.1:$API_PORT" --out "$output" --data-date "$data_date")
echo "Rendered $(find "$output" -name index.html | wc -l) pages into $output"
echo "::endgroup::"

echo "$data_date"
