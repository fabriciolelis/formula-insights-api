#!/usr/bin/env bash
# Decide what the historical data dump imports, and from what (ADR-010, #131).
#
#   scripts/plan-data-dump.sh FULL [FIRST_SEASON [LAST_SEASON]]
#
# - FULL is "true": every season from 1950, into an empty database.
# - A season range: a test of that range, from an empty database. LAST_SEASON
#   defaults to the current season.
# - Neither: incremental. The latest data-* Release is downloaded into base/,
#   and the import starts at that Release's last season.
# Prints the plan as key=value lines for GITHUB_OUTPUT: kind (full, test or
# incremental), description, first and last (the seasons to import), base (the
# previous dump, empty unless incremental) and file (the new dump's name).
# Needs jq and gh; gh reads GH_TOKEN and GH_REPO.
set -euo pipefail

fail() {
  echo "::error::$1" >&2
  exit 1
}

if [ "$#" -lt 1 ] || [ "$#" -gt 3 ]; then
  echo "usage: $0 FULL [FIRST_SEASON [LAST_SEASON]]" >&2
  exit 2
fi
if [ "$1" != true ] && [ "$1" != false ]; then
  echo "usage: $0 FULL [FIRST_SEASON [LAST_SEASON]]" >&2
  exit 2
fi

full=$1 first=${2:-} last=${3:-}
current=$(date -u +%Y)
base=

if [ "$full" = true ]; then
  if [ -n "$first$last" ]; then
    fail "A full dump imports every season: leave the season range empty."
  fi
  kind=full description=full
  first=1950 last=$current
  file=formula-insights-1950-$last.dump
elif [ -n "$first$last" ]; then
  last=${last:-$current}
  if ! [[ "$first" =~ ^[0-9]{4}$ && "$last" =~ ^[0-9]{4}$ ]] \
    || (( first < 1950 || last > current || first > last )); then
    fail "Seasons must be years with 1950 <= first <= last <= $current."
  fi
  kind=test description="test of a season range"
  file=formula-insights-$first-$last.dump
else
  # publishedAt, not createdAt: GitHub sets createdAt to the date of the tagged
  # commit, which two Releases can share.
  tag=$(gh release list --limit 100 --json tagName,publishedAt \
    | jq -r '[.[] | select(.tagName | startswith("data-"))] | sort_by(.publishedAt) | last | .tagName // empty')
  if [ -z "$tag" ]; then
    fail "No data-* Release to start from: run a full dump."
  fi
  gh release download "$tag" --pattern 'formula-insights-*.dump' --dir base >&2
  base=$(ls base/formula-insights-*.dump)
  if ! [[ "$base" =~ ^base/formula-insights-1950-([0-9]{4})\.dump$ ]]; then
    fail "Release $tag does not hold one dump that starts in 1950: $base"
  fi
  kind=incremental description="incremental, on top of Release $tag"
  first=${BASH_REMATCH[1]} last=$current
  file=formula-insights-1950-$last.dump
fi

echo "kind=$kind"
echo "description=$description"
echo "first=$first"
echo "last=$last"
echo "base=$base"
echo "file=$file"
