#!/usr/bin/env bash
# Compare the row counts of two historical data dumps (ADR-010, platform-docs#64).
#
#   scripts/compare-dumps.sh OLD_DUMP NEW_DUMP [OLD_LABEL NEW_LABEL]
#
# Restores both dumps into one throwaway PostgreSQL 16, as two databases, and
# prints the exact row count of every table side by side as a Markdown table,
# the format of the sprint reviews. The labels head the count columns; they
# default to the file paths. A table missing from one dump shows "absent".
# Runs with Docker only. Any failure exits non-zero; the container is always
# removed. Used when a sprint closes (platform-docs runbooks/sprint-close.md):
#
#   gh release download data-2026-12-05 -R fabriciolelis/formula-insights-api --pattern 'formula-insights-*.dump' --dir old
#   gh release download data-2026-12-09 -R fabriciolelis/formula-insights-api --pattern 'formula-insights-*.dump' --dir new
#   scripts/compare-dumps.sh old/*.dump new/*.dump data-2026-12-05 data-2026-12-09
set -euo pipefail

if [ "$#" -ne 2 ] && [ "$#" -ne 4 ]; then
  echo "usage: $0 OLD_DUMP NEW_DUMP [OLD_LABEL NEW_LABEL]" >&2
  exit 2
fi
old_dump=$1 new_dump=$2
old_label=${3:-$1} new_label=${4:-$2}
for dump in "$old_dump" "$new_dump"; do
  if [ ! -s "$dump" ]; then
    echo "Historical data dump not found or empty: $dump" >&2
    exit 1
  fi
done

# Same image as the local environment's database (platform-gitops postgres overlay).
POSTGRES_IMAGE=postgres:16-alpine@sha256:81e77a4833487b8132fe4b00bedd39dc3f74b8641e387f19312a48f7de218c2e
DB_USER=formula_insights
DB_PASSWORD=formula_insights  # throwaway container, no published port
run=compare-dumps-$$
counts=$(mktemp -d)

cleanup() {
  docker rm --force "$run" > /dev/null 2>&1 || true
  rm -rf "$counts"
}
trap cleanup EXIT

docker run --detach --name "$run" \
  --env POSTGRES_DB=old --env POSTGRES_USER="$DB_USER" --env POSTGRES_PASSWORD="$DB_PASSWORD" \
  "$POSTGRES_IMAGE" > /dev/null
ready=false
for _ in $(seq 60); do
  # pg_isready can pass while the entrypoint restarts the server; a query cannot.
  if docker exec "$run" psql -U "$DB_USER" -d old -c 'select 1' > /dev/null 2>&1; then
    ready=true
    break
  fi
  sleep 1
done
if [ "$ready" != true ]; then
  echo "PostgreSQL did not become ready" >&2
  exit 1
fi
docker exec "$run" createdb -U "$DB_USER" new

# One line per table, "name count", with an exact count(*) of every table in
# the public schema.
count_rows() {
  docker exec "$run" psql -U "$DB_USER" -d "$1" --no-align --tuples-only --field-separator ' ' \
    --set ON_ERROR_STOP=1 -c "
      select table_name,
             (xpath('/row/c/text()',
                    query_to_xml(format('select count(*) as c from public.%I', table_name),
                                 false, true, '')))[1]::text
      from information_schema.tables
      where table_schema = 'public' and table_type = 'BASE TABLE'"
}

for side in old new; do
  if [ "$side" = old ]; then dump=$old_dump; else dump=$new_dump; fi
  echo "Restoring $dump" >&2
  docker exec -i "$run" pg_restore -U "$DB_USER" -d "$side" --no-owner --exit-on-error < "$dump"
  count_rows "$side" > "$counts/$side"
done

# Tables sorted by name with underscores ignored, as the reviews list them
# (constructors before constructor_standings); counts with thousands separators.
printf '| Table | `%s` | `%s` | Difference |\n' "$old_label" "$new_label"
echo '| --- | --- | --- | --- |'
awk '
  function grouped(n,    sign, s, out) {
    sign = n < 0 ? "-" : ""
    s = sprintf("%d", n < 0 ? -n : n)
    out = ""
    while (length(s) > 3) {
      out = "," substr(s, length(s) - 2) out
      s = substr(s, 1, length(s) - 3)
    }
    return sign s out
  }
  FILENAME == ARGV[1] { old[$1] = $2; tables[$1] = 1; next }
  { new[$1] = $2; tables[$1] = 1 }
  END {
    for (t in tables) {
      key = t; gsub(/_/, "", key)
      o = (t in old) ? grouped(old[t]) : "absent"
      n = (t in new) ? grouped(new[t]) : "absent"
      if (!(t in old) || !(t in new)) diff = "n/a"
      else if (new[t] > old[t]) diff = "+" grouped(new[t] - old[t])
      else diff = grouped(new[t] - old[t])
      printf "%s\t| `%s` | %s | %s | %s |\n", key, t, o, n, diff
    }
  }
' "$counts/old" "$counts/new" | LC_ALL=C sort -t "$(printf '\t')" -k1,1 | cut -f2-
