"""The GitHub Pages address shows only a link to the site on CloudFront (ADR-011,
issue #88). GitHub Pages serves pages/index.html at the root and, as 404.html,
at any other path; the link leads to the same page on CloudFront.

The tests serve the page as GitHub Pages does, under /formula-insights-api/,
and open it in headless Chromium. Like tests/test_site_browser.py, they need
the `browser` extra and Chromium, and outside CI they are skipped without them.
"""

import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

RUNNING_IN_CI = os.getenv("CI") == "true"

try:
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - depends on the extras installed
    if RUNNING_IN_CI:
        raise
    pytest.skip("the browser extra is not installed", allow_module_level=True)

pytestmark = pytest.mark.browser

PAGE = Path(__file__).parents[1] / "pages" / "index.html"
SITE = "https://d3rccsqqedus2b.cloudfront.net/"


class _PagesHandler(BaseHTTPRequestHandler):
    """Serves the link page at the site's root and, as GitHub Pages serves
    404.html, with status 404 at any other path."""

    def do_GET(self):
        body = PAGE.read_bytes()
        self.send_response(200 if self.path == "/formula-insights-api/" else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        try:
            chromium = playwright.chromium.launch()
        except PlaywrightError as error:
            if RUNNING_IN_CI:
                raise
            pytest.skip(f"Chromium is not installed: {error.message.splitlines()[0]}")
        yield chromium
        chromium.close()


@pytest.fixture(scope="module")
def pages():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _PagesHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def links(browser, url, *, javascript=True):
    context = browser.new_context(java_script_enabled=javascript)
    page = context.new_page()
    page.goto(url)
    hrefs = page.eval_on_selector_all("a", "links => links.map(a => a.href)")
    context.close()
    return hrefs


@pytest.mark.parametrize(
    ("path", "target"),
    [
        ("/formula-insights-api/", SITE),
        ("/formula-insights-api/seasons/2024/", SITE + "seasons/2024/"),
        (
            "/formula-insights-api/seasons/2024/races/1/#results",
            SITE + "seasons/2024/races/1/#results",
        ),
        ("/formula-insights-api", SITE),
    ],
)
def test_the_only_link_leads_to_the_same_page_on_cloudfront(browser, pages, path, target):
    assert links(browser, pages + path) == [target]


def test_a_path_cannot_send_the_link_to_another_host(browser, pages):
    assert links(browser, pages + "/formula-insights-api//evil.example/") == [
        SITE + "evil.example/"
    ]


def test_without_javascript_the_link_leads_to_the_home_page(browser, pages):
    assert links(browser, pages + "/formula-insights-api/seasons/2024/", javascript=False) == [SITE]
