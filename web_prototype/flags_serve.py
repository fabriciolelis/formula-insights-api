"""PROTOTYPE, throwaway: the seasons page and flags (after Sprint 5).

Questions:
1. What should the seasons page look like instead of a list of 77 years?
2. How do flags look next to drivers and races?

Three seasons-page variants (?variant=A|B|C or the arrow keys) and the 2024
season page with flags. Data comes straight from PostgreSQL with the real dump
restored (data-2026-11-30), not through the API: the API returns neither the
drivers' nationality nor the races' country yet. Race countries come from the
recorded 2024 fixtures, because the importer does not store them.

Run from the repository root, with the dump restored into PROTO_DB:

    PROTO_DB=postgresql://fi:fi@localhost:55433/fi uv run python web_prototype/flags_serve.py

then open http://localhost:8771/seasons/?variant=A

Flags: SVGs from flag-icons 7.6.0 (MIT), only those used, in web_prototype/flags.
Lives on the prototype/seasons-and-flags branch only.
"""

import html
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import psycopg

ROOT = Path(__file__).resolve().parent.parent
FLAGS = Path(__file__).resolve().parent / "flags"
PORT = 8771
e = html.escape

NATIONALITY = {
    "American": "us", "Argentine": "ar", "Australian": "au", "Austrian": "at",
    "Belgian": "be", "Brazilian": "br", "British": "gb", "Canadian": "ca",
    "Chilean": "cl", "Chinese": "cn", "Colombian": "co", "Czech": "cz",
    "Danish": "dk", "Dutch": "nl", "East German": "de", "Finnish": "fi",
    "French": "fr", "German": "de", "Hungarian": "hu", "Indian": "in",
    "Indonesian": "id", "Irish": "ie", "Italian": "it", "Japanese": "jp",
    "Liechtensteiner": "li", "Malaysian": "my", "Mexican": "mx", "Monegasque": "mc",
    "New Zealander": "nz", "Polish": "pl", "Portuguese": "pt", "Rhodesian": "zw",
    "Russian": "ru", "South African": "za", "Spanish": "es", "Swedish": "se",
    "Swiss": "ch", "Thai": "th", "Uruguayan": "uy", "Venezuelan": "ve",
}
COUNTRY = {
    "Australia": "au", "Austria": "at", "Azerbaijan": "az", "Bahrain": "bh",
    "Belgium": "be", "Brazil": "br", "Canada": "ca", "China": "cn", "Hungary": "hu",
    "Italy": "it", "Japan": "jp", "Mexico": "mx", "Monaco": "mc", "Netherlands": "nl",
    "Qatar": "qa", "Saudi Arabia": "sa", "Singapore": "sg", "Spain": "es",
    "UAE": "ae", "UK": "gb", "USA": "us",
}
TEAM = {"alpine": "#0093cc", "aston_martin": "#229971", "ferrari": "#e8002d",
        "haas": "#b6babd", "mclaren": "#ff8000", "mercedes": "#27f4d2", "rb": "#6692ff",
        "red_bull": "#3671c6", "sauber": "#52e252", "williams": "#64c4ff"}

STYLE = re.search(r"<style>.*?</style>",
                  (ROOT / "web/templates/base.html").read_text(encoding="utf-8"), re.S).group(0)
EXTRA = """<style>
th.n{text-align:right}
.leader{font-size:11px;color:#ff4d4d;border:1px solid #ff4d4d55;border-radius:4px;padding:0 4px;margin-left:6px;font-weight:600}
.flag{width:20px;height:15px;border-radius:2px;vertical-align:middle;box-shadow:0 0 0 1px #0006;flex:none}
.flag.big{width:28px;height:21px}
.decade{margin-bottom:20px}.decade h2{font-size:14px;color:#889;margin:0 0 8px;font-weight:600}
.chips{display:grid;grid-template-columns:repeat(10,1fr);gap:8px}
.chip{background:#171a21;border:1px solid #262b36;border-radius:8px;padding:10px 0;text-align:center;font-weight:700}
.chip:hover{border-color:#ff4d4d}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:12px}
.scard{background:#171a21;border:1px solid #262b36;border-radius:10px;padding:14px;display:block}
.scard:hover{border-color:#ff4d4d}.scard .yr{font-size:22px;font-weight:800;color:#ff4d4d}
.scard .ch{display:flex;gap:8px;align-items:center;margin:8px 0 4px;font-weight:700}
.scard .cc{color:#889;font-size:13px}
.tl td{padding:8px}.tl .yr{font-weight:800;color:#ff4d4d;width:60px}
@media (max-width:760px){.chips{grid-template-columns:repeat(5,1fr)}}
</style>"""


def flag(code, big=False):
    return (f"<img class='flag{' big' if big else ''}' src='/flags/{code}.svg' alt='{code.upper()}'>"
            if code else "")


def helmet(team_id, size=22):
    c = TEAM.get(team_id or "", "#8a8f98")
    return (f"<svg class='helmet' width='{size}' height='{size}' viewBox='0 0 32 32'><path d='M4 20a12 12 0 0 1 24-4v6H14l-2 4H6a2 2 0 0 1-2-2z' fill='{c}'/>"
            "<path d='M15 14h12v5H15z' fill='#111' opacity='.75'/><path d='M6 22h22' stroke='#fff' stroke-width='1.5' opacity='.6'/></svg>")


def load():
    db = psycopg.connect(os.environ["PROTO_DB"])
    champs = {}
    for season, given, family, nat, team in db.execute("""
        select s.season, d.given_name, d.family_name, d.nationality,
               (select c.constructor_id from driver_standing_constructors c
                where c.driver_standing_id = s.id order by c.ordinal desc limit 1)
        from driver_standings s join drivers d on d.id = s.driver_id where s.position = 1"""):
        champs[season] = {"name": f"{given} {family}", "nat": NATIONALITY.get(nat or ""), "team": team}
    cons = {season: (cid, name) for season, cid, name in db.execute("""
        select s.season, c.id, c.name from constructor_standings s
        join constructors c on c.id = s.constructor_id where s.position = 1""")}
    races = dict(db.execute("select season, count(*) from races group by season"))
    # A season is finished when its last round has results; otherwise its
    # standings show a leader, not a champion.
    finished = {season for (season,) in db.execute("""
        select r.season from races r
        where r.round = (select max(round) from races x where x.season = r.season)
          and exists (select 1 from race_results rr where rr.race_id = r.id)""")}
    drivers = list(db.execute("""
        select s.position_text, d.given_name, d.family_name, d.nationality, s.wins, s.points,
               (select c.constructor_id from driver_standing_constructors c
                where c.driver_standing_id = s.id order by c.ordinal desc limit 1),
               (select k.name from driver_standing_constructors c join constructors k on k.id = c.constructor_id
                where c.driver_standing_id = s.id order by c.ordinal desc limit 1)
        from driver_standings s join drivers d on d.id = s.driver_id
        where s.season = 2024 order by s.position nulls last"""))
    fixture = json.loads((ROOT / "tests/fixtures/jolpica/2024/races/offset-0000.json").read_text())
    cal = [(int(r["round"]), r["date"], r["raceName"], r["Circuit"]["circuitName"],
            r["Circuit"]["Location"]["locality"], r["Circuit"]["Location"]["country"])
           for r in fixture["MRData"]["RaceTable"]["Races"]]
    return {"champs": champs, "cons": cons, "races": races, "drivers": drivers, "cal": cal,
            "finished": finished}


D: dict = {}


def shell(body, active):
    nav = (f"<nav><a class='brand' href='/'>FORMULA INSIGHTS</a>"
           f"<a class='item{' on' if active == 'seasons' else ''}' href='/seasons/'><small>☰</small>Seasons</a>"
           f"<a class='item{' on' if active == '2024' else ''}' href='/seasons/2024/'><small>★</small>2024 season</a></nav>")
    return f"<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>{STYLE}{EXTRA}{nav}<main>{body}</main>"


def seasons_a():
    years = sorted(D["races"])
    body = "<h1>Seasons</h1><p class='team'>77 seasons, 1950 to 2026.</p>"
    for start in range(1950, 2030, 10):
        ys = [y for y in years if start <= y < start + 10]
        chips = "".join(f"<a class='chip' href='/seasons/{y}/'>{y}</a>" for y in ys)
        body += f"<section class='decade'><h2>{start}s</h2><div class='chips'>{chips}</div></section>"
    return shell(body, "seasons")


def seasons_b():
    cards = ""
    for y in sorted(D["races"], reverse=True):
        c = D["champs"].get(y)
        con = D["cons"].get(y)
        champ = (f"<div class='ch'>{helmet(c['team'])}{flag(c['nat'])}{e(c['name'])}</div>"
                 if c else "<div class='ch team'>Season in progress</div>")
        team = (f"<div class='cc'><span class='stripe' style='background:{TEAM.get(con[0], '#8a8f98')}'></span>{e(con[1])}</div>"
                if con else "<div class='cc'>No constructors' championship</div>")
        cards += (f"<a class='scard' href='/seasons/{y}/'><div class='yr'>{y}</div>{champ}{team}"
                  f"<div class='cc'>{D['races'][y]} races</div></a>")
    return shell(f"<h1>Seasons</h1><div class='cards'>{cards}</div>", "seasons")


def seasons_c():
    rows = ""
    for y in sorted(D["races"], reverse=True):
        c = D["champs"].get(y)
        con = D["cons"].get(y)
        live = "" if y in D["finished"] else "<span class='leader'>LEADER</span>"
        rows += (f"<tr><td class='yr'><a href='/seasons/{y}/'>{y}</a></td>"
                 f"<td>{('<span class=driver>' + helmet(c['team']) + flag(c['nat']) + e(c['name']) + '</span>' + live) if c else '—'}</td>"
                 f"<td>{('<span class=stripe style=background:' + TEAM.get(con[0], '#8a8f98') + '></span>' + e(con[1]) + live) if con else '—'}</td>"
                 f"<td class='n'>{D['races'][y]}</td></tr>")
    body = ("<h1>Seasons</h1><section class='card'><table class='tl'><tr><th>Season</th><th>Drivers' champion</th>"
            f"<th>Constructors' champion</th><th class='n'>Races</th></tr>{rows}</table></section>")
    return shell(body, "seasons")


def season_2024():
    drv = "".join(
        f"<tr><td>{e(p)}</td><td><span class='driver'>{helmet(t)}{flag(NATIONALITY.get(n or ''))}{e(g)} {e(f)}</span></td>"
        f"<td class='team'>{e(tn or '')}</td><td class='n'>{w}</td><td class='n'>{pts:g}</td></tr>"
        for p, g, f, n, w, pts, t, tn in D["drivers"])
    cal = "".join(
        f"<tr><td>{r}</td><td>{d}</td><td><span class='driver'>{flag(COUNTRY.get(c), True)}{e(name)}</span></td>"
        f"<td>{e(circ)}<div class='team'>{e(loc)}, {e(c)}</div></td></tr>"
        for r, d, name, circ, loc, c in D["cal"])
    body = ("<h1>2024 season</h1><div><section class='card' style='margin-bottom:16px'><div class='label'>Drivers</div><table>"
            f"<tr><th>Pos</th><th>Driver</th><th>Team</th><th class='n'>Wins</th><th class='n'>Pts</th></tr>{drv}</table></section>"
            "<section class='card'><div class='label'>Calendar</div><table><tr><th>Rd</th><th>Date</th><th>Grand Prix</th>"
            f"<th>Circuit</th></tr>{cal}</table></section></div>")
    return shell(body, "2024")


VARIANTS = {"A": "Decade grid", "B": "Season cards with champions", "C": "Champions table"}
SWITCHER = """<div style="position:fixed;bottom:16px;left:50%;transform:translateX(-50%);background:#ff0;color:#000;
font:600 13px system-ui;padding:8px 14px;border-radius:999px;box-shadow:0 4px 16px rgba(0,0,0,.35);display:flex;gap:12px;z-index:99">
<a href="#" onclick="go(-1);return false" style="color:#000">◀</a><span>PROTOTYPE · LABEL</span>
<a href="#" onclick="go(1);return false" style="color:#000">▶</a></div><script>
const keys=["A","B","C"],cur="CUR";function go(d){const u=new URL(location);
u.searchParams.set('variant',keys[(keys.indexOf(cur)+d+3)%3]);location=u}
document.addEventListener('keydown',ev=>{if(ev.key==='ArrowLeft')go(-1);if(ev.key==='ArrowRight')go(1)});
document.querySelectorAll('a[href^="/seasons/"]').forEach(a=>{const u=new URL(a.href);u.searchParams.set('variant',cur);a.href=u});
</script>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        if url.path.startswith("/flags/"):
            f = FLAGS / Path(url.path).name
            if f.is_file():
                data, kind = f.read_bytes(), "image/svg+xml"
            else:
                data, kind = b"", "text/plain"
        else:
            v = parse_qs(url.query).get("variant", ["A"])[0].upper()
            v = v if v in VARIANTS else "A"
            page = {"/seasons/": {"A": seasons_a, "B": seasons_b, "C": seasons_c}[v],
                    "/seasons/2024/": season_2024}.get(url.path, lambda: shell("<p>Prototype: only /seasons/ and /seasons/2024/.</p>", ""))()
            label = f"{v} ({VARIANTS[v]})" if url.path == "/seasons/" else "flags"
            data = (page + SWITCHER.replace("LABEL", label).replace("CUR", v)).encode()
            kind = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    D.update(load())
    print(f"PROTOTYPE: http://localhost:{PORT}/seasons/?variant=A  and  /seasons/2024/")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
