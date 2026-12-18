"""scripts/upload-site.sh uploads the rendered site to the bucket behind
CloudFront and invalidates the cache (ADR-011, issue #86). The tests run it
with a fake `aws` on PATH that records each call and can fail one of them."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "upload-site.sh"

FAKE_AWS = """#!/usr/bin/env bash
echo "$*" >> "$AWS_CALLS"
if [ -n "${AWS_FAIL_ON:-}" ] && [[ "$*" == *"$AWS_FAIL_ON"* ]]; then
  exit 1
fi
if [ "$1 $2" = "cloudfront create-invalidation" ]; then
  echo I2EXAMPLE
fi
"""

UPLOAD = "s3 sync {site} s3://site-bucket --no-progress --cache-control max-age=600"


@pytest.fixture
def site(tmp_path) -> Path:
    site = tmp_path / "site"
    (site / "seasons").mkdir(parents=True)
    (site / "index.html").write_text('<a href="seasons/">Seasons</a>', encoding="utf-8")
    (site / "seasons" / "index.html").write_text('<a href="../">Home</a>', encoding="utf-8")
    return site


def upload(tmp_path, *args, fail_on=None):
    """Runs the script with the fake aws; returns the result and the aws calls."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    aws = bin_dir / "aws"
    aws.write_text(FAKE_AWS, encoding="utf-8")
    aws.chmod(0o755)
    calls = tmp_path / "aws-calls"
    calls.touch()
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "AWS_CALLS": str(calls)}
    if fail_on:
        env["AWS_FAIL_ON"] = fail_on
    result = subprocess.run(
        ["bash", str(SCRIPT), *map(str, args)],
        check=False,
        env=env,
        capture_output=True,
        text=True,
    )
    return result, calls.read_text(encoding="utf-8").splitlines()


def test_uploads_then_removes_old_files_then_invalidates_and_waits(tmp_path, site):
    result, calls = upload(tmp_path, site, "site-bucket", "E1EXAMPLE")

    assert result.returncode == 0, result.stderr
    assert calls == [
        UPLOAD.format(site=site),
        UPLOAD.format(site=site) + " --delete",
        (
            "cloudfront create-invalidation --distribution-id E1EXAMPLE --paths /*"
            " --query Invalidation.Id --output text"
        ),
        "cloudfront wait invalidation-completed --distribution-id E1EXAMPLE --id I2EXAMPLE",
    ]


def test_a_failed_upload_removes_nothing_and_keeps_the_cached_site(tmp_path, site):
    result, calls = upload(tmp_path, site, "site-bucket", "E1EXAMPLE", fail_on="s3 sync")

    assert result.returncode != 0
    assert calls == [
        UPLOAD.format(site=site),
    ]


@pytest.mark.parametrize("site_state", ["missing", "no-home-page"])
def test_refuses_a_site_without_a_home_page_before_any_upload(tmp_path, site_state):
    site = tmp_path / "site"
    if site_state == "no-home-page":
        site.mkdir()
        (site / "404.html").write_text("Not found", encoding="utf-8")

    result, calls = upload(tmp_path, site, "site-bucket", "E1EXAMPLE")

    assert result.returncode != 0
    assert "index.html" in result.stderr
    assert calls == []
