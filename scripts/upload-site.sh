#!/usr/bin/env bash
# Upload the rendered site to the bucket behind CloudFront (ADR-011, #86).
#
#   scripts/upload-site.sh SITE_DIR BUCKET DISTRIBUTION_ID
#
# Runs with the AWS CLI and credentials already in the environment (the
# publication's OIDC role):
#   1. upload every rendered file, so the bucket has the new site before
#      anything is removed;
#   2. remove the files the render no longer produces;
#   3. invalidate `/*` and wait until CloudFront serves the new files.
# Browsers keep a page for 10 minutes (Cache-Control), so a visitor sees a new
# publication within 10 minutes of the invalidation.
set -euo pipefail

if [ "$#" -ne 3 ]; then
  echo "usage: $0 SITE_DIR BUCKET DISTRIBUTION_ID" >&2
  exit 2
fi
site=$1 bucket=$2 distribution_id=$3
# The second sync removes what the first did not upload: an empty or missing
# directory would empty the bucket.
if [ ! -s "$site/index.html" ]; then
  echo "No site to upload: $site/index.html is missing or empty" >&2
  exit 1
fi

sync=(aws s3 sync "$site" "s3://$bucket" --no-progress --cache-control max-age=600)
"${sync[@]}"
"${sync[@]}" --delete

invalidation=$(aws cloudfront create-invalidation --distribution-id "$distribution_id" --paths '/*' \
  --query Invalidation.Id --output text)
aws cloudfront wait invalidation-completed --distribution-id "$distribution_id" --id "$invalidation"
echo "Uploaded $site to s3://$bucket and invalidated distribution $distribution_id ($invalidation)"
