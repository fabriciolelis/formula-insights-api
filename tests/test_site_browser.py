"""The rendered site in a real browser: layout and accessibility that HTML text can't show.

Each test renders the recorded 2024 season, serves it over HTTP and opens it
in headless Chromium at phone and desktop widths. They need the `browser`
extra and Chromium (`uv run playwright install chromium`); outside CI they are
skipped without them, and in CI their absence is a failure.
"""

import base64
import hashlib
import io
import os
import tarfile
import threading
import urllib.request
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import database
from app.importer import Importer
from app.main import app
from tests.fixtures.jolpica.client import FixtureJolpicaClient
from web.render import render_site

RUNNING_IN_CI = os.getenv("CI") == "true"

try:
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - depends on the extras installed
    if RUNNING_IN_CI:
        raise
    pytest.skip("the browser extra is not installed", allow_module_level=True)

pytestmark = pytest.mark.browser

DATA_DATE = datetime.fromisoformat("2026-11-28T07:12:00+00:00")
PAGES = [
    "", "seasons/", "seasons/2024/", "seasons/2024/races/1/", "about/", "404.html",
    "drivers/", "drivers/max_verstappen/", "drivers/bearman/",
    "drivers/nationalities/", "drivers/nationalities/british/",
]
PODIUM_PAGES = ["", "seasons/2024/races/1/"]
WIDTHS = {"phone-320": 320, "phone-375": 375, "desktop": 1280}

# axe-core from npm, pinned by version and by the registry's sha512 integrity.
AXE_VERSION = "4.14.1"
AXE_INTEGRITY = (
    "sha512-FHfa+lmNjQZfJz1q8wKqIDwC6DExcHt/pkjNQb09a3NPjCKg2rhu5qb2S4r76ASyFNNtuFooJpZe37OgudVGtQ=="
)
AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]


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


@pytest.fixture
def site_url(sqlite_engine, tmp_path):
    """The site rendered from the recorded 2024 season, served on a local port."""
    with database.SessionLocal() as session:
        Importer(session, FixtureJolpicaClient()).import_season(2024)
    with TestClient(app) as client:
        render_site(client, tmp_path, data_date=DATA_DATE, current_year=2025)
    handler = partial(_QuietHandler, directory=str(tmp_path))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="session")
def axe_source(pytestconfig) -> str:
    """axe.min.js, downloaded once and kept in pytest's cache."""
    cached = Path(pytestconfig.cache.mkdir("axe-core")) / f"axe-{AXE_VERSION}.min.js"
    if not cached.is_file():
        url = f"https://registry.npmjs.org/axe-core/-/axe-core-{AXE_VERSION}.tgz"
        with urllib.request.urlopen(url, timeout=60) as response:
            tarball = response.read()
        digest = base64.b64encode(hashlib.sha512(tarball).digest()).decode()
        assert f"sha512-{digest}" == AXE_INTEGRITY, "axe-core tarball does not match its integrity"
        with tarfile.open(fileobj=io.BytesIO(tarball)) as archive:
            member = archive.extractfile("package/axe.min.js")
            assert member is not None
            cached.write_bytes(member.read())
    return cached.read_text(encoding="utf-8")


@pytest.mark.parametrize("width", WIDTHS.values(), ids=WIDTHS.keys())
def test_no_page_or_card_scrolls_sideways(browser, site_url, width):
    page = browser.new_page(viewport={"width": width, "height": 900})
    for path in PAGES:
        page.goto(site_url + path)
        overflow = page.evaluate("""() => ({
            page: document.documentElement.scrollWidth - document.documentElement.clientWidth,
            cards: [...document.querySelectorAll('.card')]
                .map((card, i) => [i, card.scrollWidth - card.clientWidth])
                .filter(([, extra]) => extra > 0),
        })""")
        assert overflow["page"] <= 0, f"/{path} is {overflow['page']}px too wide at {width}px"
        assert not overflow["cards"], f"/{path} at {width}px, [card, extra px]: {overflow['cards']}"
    page.close()


@pytest.mark.parametrize("width", WIDTHS.values(), ids=WIDTHS.keys())
def test_podium_surnames_are_whole_on_one_line(browser, site_url, width):
    page = browser.new_page(viewport={"width": width, "height": 900})
    for path in PODIUM_PAGES:
        page.goto(site_url + path)
        surnames = page.evaluate("""() => [...document.querySelectorAll('.podium .surname')]
            .map(el => {
                // The text of the name only: the flag has a line of its own above it.
                const text = [...el.childNodes].find(n => n.nodeType === Node.TEXT_NODE);
                const range = document.createRange();
                range.selectNodeContents(text);
                const lines = new Set([...range.getClientRects()]
                    .filter(rect => rect.width > 0 && rect.height > 0)
                    .map(rect => Math.round(rect.top)));
                return {name: el.textContent, clipped: el.scrollWidth - el.clientWidth,
                        lines: lines.size};
            })""")
        assert len(surnames) == 3, f"/{path}: {surnames}"
        for surname in surnames:
            assert surname["lines"] == 1, f"/{path} at {width}px wraps {surname}"
            assert surname["clipped"] <= 0, f"/{path} at {width}px clips {surname}"
    page.close()


@pytest.mark.parametrize("width", WIDTHS.values(), ids=WIDTHS.keys())
def test_links_in_running_text_look_like_links(browser, site_url, width):
    """A link among other words is underlined and coloured apart from them (WCAG 1.4.1).

    Links that stand alone, such as names in tables, the podium or navigation,
    are left out: nothing around them reads as plain text.
    """
    page = browser.new_page(viewport={"width": width, "height": 900})
    problems = []
    for path in PAGES:
        page.goto(site_url + path)
        problems += [f"/{path}: {link}" for link in page.evaluate("""() =>
            [...document.querySelectorAll('main a')]
                .filter(a => a.parentElement.matches('p, li, .label')
                    && !a.closest('.podium, nav')
                    && a.parentElement.textContent.trim().length > a.textContent.trim().length)
                .filter(a => {
                    const style = getComputedStyle(a);
                    return !style.textDecorationLine.includes('underline')
                        || style.color === getComputedStyle(a.parentElement).color;
                })
                .map(a => a.textContent.trim())""")]
    page.close()
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("width", WIDTHS.values(), ids=WIDTHS.keys())
def test_the_season_link_in_the_navigation_names_its_year(browser, site_url, width):
    """On phones the "2024 season" heading is hidden, so the link itself carries the year."""
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.goto(site_url + "seasons/2024/races/1/")
    visible = page.locator('nav[aria-label="Primary"]').inner_text()
    page.close()
    assert "2024" in visible


@pytest.mark.parametrize("width", WIDTHS.values(), ids=WIDTHS.keys())
def test_page_navigation_keeps_its_own_size(browser, site_url, width):
    """The pager and the A-Z sit in the page flow, not stretched like the sidebar."""
    page = browser.new_page(viewport={"width": width, "height": 900})
    problems = []
    for path, selector in (("seasons/2024/races/12/", "nav.pager"), ("drivers/", "nav.az")):
        page.goto(site_url + path)
        box = page.evaluate("""s => {
            const el = document.querySelector(s), style = getComputedStyle(el);
            return {position: style.position, height: el.getBoundingClientRect().height}
        }""", selector)
        if box["position"] != "static" or box["height"] > 300:
            problems.append(f"/{path} {selector}: {box}")
    page.close()
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("width", [375, 1280], ids=["phone", "desktop"])
def test_axe_finds_no_wcag_violations(browser, site_url, axe_source, width):
    page = browser.new_page(viewport={"width": width, "height": 900})
    problems = []
    for path in PAGES:
        page.goto(site_url + path)
        page.add_script_tag(content=axe_source)
        violations = page.evaluate(
            "tags => axe.run(document, {runOnly: tags}).then(r => r.violations.map("
            "v => ({id: v.id, impact: v.impact, "
            "targets: v.nodes.slice(0, 3).map(n => n.target)})))",
            AXE_TAGS,
        )
        problems += [f"/{path}: {v['id']} ({v['impact']}) {v['targets']}" for v in violations]
    page.close()
    assert not problems, "\n".join(problems)


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass
