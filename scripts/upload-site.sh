#!/usr/bin/env bash
# Upload the rendered site to the bucket behind CloudFront (ADR-011, #86).
#
#   scripts/upload-site.sh SITE_DIR BUCKET DISTRIBUTION_ID [PAGES_ROOT]
#
# Runs with the AWS CLI and credentials already in the environment (the
# publication's OIDC role):
#   1. upload every rendered file, so the bucket has the new site before
#      anything is removed;
#   2. remove the files the render no longer produces;
#   3. invalidate `/*` and wait until CloudFront serves the new files.
# PAGES_ROOT, such as /formula-insights-api/, is the path of the GitHub Pages
# address the site was rendered for (SITE_URL). Only 404.html links from it,
# because the host serves that page at any depth; the script rewrites those
# links in SITE_DIR to start from "/", where CloudFront serves the site.
# Temporary: once SITE_URL is the CloudFront address (#88), drop PAGES_ROOT.
#
# Browsers keep a page for 10 minutes (Cache-Control), so a visitor sees a new
# publication within 10 minutes of the invalidation.
set -euo pipefail

if [ "$#" -lt 3 ] || [ "$#" -gt 4 ]; then
  echo "usage: $0 SITE_DIR BUCKET DISTRIBUTION_ID [PAGES_ROOT]" >&2
  exit 2
fi
site=$1 bucket=$2 distribution_id=$3 pages_root=${4:-}
# The second sync removes what the first did not upload: an empty or missing
# directory would empty the bucket.
if [ ! -s "$site/index.html" ]; then
  echo "No site to upload: $site/index.html is missing or empty" >&2
  exit 1
fi

if [ -n "$pages_root" ]; then
  # A repository name has only letters, digits, '.', '-' and '_'; the check
  # keeps the sed expression literal apart from the escaped dots.
  if ! [[ "$pages_root" =~ ^/[A-Za-z0-9._-]+/$ ]]; then
    echo "PAGES_ROOT must look like /repository-name/: $pages_root" >&2
    exit 2
  fi
  sed -i "s|=\"${pages_root//./\\.}|=\"/|g" "$site/404.html"
fi

sync=(aws s3 sync "$site" "s3://$bucket" --no-progress --cache-control max-age=600)
"${sync[@]}"
"${sync[@]}" --delete

invalidation=$(aws cloudfront create-invalidation --distribution-id "$distribution_id" --paths '/*' \
  --query Invalidation.Id --output text)
aws cloudfront wait invalidation-completed --distribution-id "$distribution_id" --id "$invalidation"
echo "Uploaded $site to s3://$bucket and invalidated distribution $distribution_id ($invalidation)"
