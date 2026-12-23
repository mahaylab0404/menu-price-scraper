"""Development tests by the builder. They prove the parts work; they do not count toward demo-ready."""
import copy, json, socket, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import pytest
from menu_scraper import pipeline, changes, export
from menu_scraper.validate import validate
D = Path(__file__).parents[1] / "fixtures/dev"
CARDS = (D / "table.html").read_bytes(); HITS = []; AG = set()


class H(BaseHTTPRequestHandler):
    def log_message(s, *a): pass
    def do_GET(s):
        HITS.append(s.path); AG.add(s.headers['User-Agent']); p = s.path
        def send(code, body=b"", ctype="text/html", ln=None, **h):
            s.send_response(code); s.send_header("Content-Type", ctype); s.send_header("Content-Length", str(ln or len(body)))
            for k, v in h.items(): s.send_header(k, v)
            s.end_headers(); s.wfile.write(body)
        if p == "/robots.txt": return send(200, b"User-agent: *\nDisallow: /private\n", "text/plain")
        if p in ("/401", "/403", "/404", "/429", "/500"): return send(int(p[1:]), b"no")
        if p == "/captcha": return send(200, b"<html><body>Verify you are human<div class='g-recaptcha'></div></body></html>")
        if p == "/login": return send(200, b"<html><body><form><input type='password'></form></body></html>")
        if p == "/empty": return send(200)
        if p == "/away": return send(302, Location=f"http://127.0.0.1:{s.server.server_port}/ok")
        if p == "/slow": time.sleep(4); return send(200, CARDS)
        if p == "/drop": s.connection.shutdown(socket.SHUT_RDWR); return
        if p == "/short": return send(200, CARDS[:300], ln=len(CARDS))
        if p == "/zip": return send(200, b"PK\x03\x04zip", "application/zip")
        send(200, CARDS)


@pytest.fixture(scope="module")
def site():
    s = ThreadingHTTPServer(("0.0.0.0", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start(); yield f"http://localhost:{s.server_port}"; s.shutdown()


def get(site, p, **k): return pipeline.run([site + p], [dict(prefix=site, basis="test server")], retries=1, **k)[0]


def test_allowed_page_is_read(site):
    r = get(site, "/ok"); assert r["status"] == "complete" and len(r["items"]) == 7
    assert get(site, "/ok")["fingerprint"] == r["fingerprint"]              # same page again in the same process
    assert all(a.startswith("ZuldeiraMenuReader") for a in AG), AG           # we say who we are


@pytest.mark.parametrize("path,code", [("/401", "ACCESS_DENIED"), ("/403", "ACCESS_DENIED"), ("/429", "RATE_LIMITED"), ("/404", "NOT_FOUND"), ("/500", "SERVER_ERROR"), ("/captcha", "CAPTCHA"), ("/login", "LOGIN_REQUIRED"),
    ("/empty", "EMPTY_CONTENT"), ("/away", "REDIRECT_NOT_AUTHORIZED"), ("/slow", "NETWORK_ERROR"), ("/drop", "NETWORK_ERROR"), ("/short", None), ("/zip", "UNSUPPORTED_TYPE"), ("/private/menu", "ROBOTS_DISALLOWED")])
def test_refusals_and_failures(site, path, code):
    HITS.clear(); r = get(site, path, timeout=2)
    assert r["status"] == "failed" and r["items"] == [], r["issues"]
    if code: assert code in [i["code"] for i in r["issues"]], r["issues"]
    if code in ("ACCESS_DENIED", "RATE_LIMITED"): assert HITS.count(path) == 1            # one try, no retry around a refusal
    if code == "ROBOTS_DISALLOWED": assert path not in HITS


def test_no_permission_means_no_request(site):
    HITS.clear(); r = pipeline.run([site + "/ok"], [])[0]
    assert r["issues"][0]["code"] == "NOT_AUTHORIZED" and not HITS
    r = pipeline.run([site + "/ok"], [dict(prefix=site, basis="")])[0]; assert r["status"] == "failed" and not HITS


def test_one_bad_source_makes_the_run_partial(site):
    r = pipeline.run([site + "/ok", site + "/403"], [dict(prefix=site, basis="t")])[0]; assert r["status"] == "partial" and len(r["items"]) == 7


@pytest.mark.parametrize("f,status,n", [("cards.html", "partial", 6), ("table.html", "complete", 7), ("flat.html", "complete", 5), ("lines.html", "complete", 3), ("grid.html", "failed", 0), ("js.html", "failed", 0), ("two_column.pdf", "complete", 8), ("one_column.pdf", "complete", 8), ("photo.png", "complete", 5), ("s1.html", "complete", 5), ("s2.html", "complete", 4), ("s3.html", "complete", 4), ("s4.html", "complete", 4), ("s5.html", "complete", 2), ("s6.html", "complete", 3), ("s7.html", "complete", 6), ("s8.html", "partial", 3), ("p_sizes.pdf", "complete", 4), ("p_three.pdf", "complete", 12), ("p_pages.pdf", "complete", 16), ("i_dark.png", "complete", 5), ("i_two.png", "complete", 6), ("i_small.png", "complete", 3), ("t1.html", "complete", 5), ("t2.html", "complete", 6), ("t3.pdf", "complete", 6), ("t4.png", "complete", 5), ("bad.pdf", "failed", 0), ("bad.png", "failed", 0)])
def test_layouts(f, status, n):
    a, b = (pipeline.run([D / f])[0] for _ in range(2)); assert (a["status"], len(a["items"])) == (status, n) and a["fingerprint"] == b["fingerprint"]


def test_currency_only_when_stated():
    assert {i["currency"] for i in pipeline.run([D / "table.html"])[0]["items"]} == {"CAD"}
    assert {i["currency"] for i in pipeline.run([D / "flat.html"])[0]["items"]} == {None}


SABOTAGE = {
    "wrong price": lambda r: r["items"][0]["prices"][0].update(amount="99.00"),
    "wrong price and text": lambda r: r["items"][0]["prices"][0].update(amount="99.00", raw="$99"),
    "invented name": lambda r: r["items"][0].update(name="Dragon Pie"),
    "invented description": lambda r: r["items"][0].update(description="Contains saffron"),
    "invented size": lambda r: r["items"][0]["prices"][0].update(size="Jumbo"),
    "invented availability": lambda r: r["items"][0].update(availability="Sold out"),
    "dropped item": lambda r: r["items"].pop(0),
    "filled a missing price": lambda r: next(i for i in r["items"] if i["prices"][0]["raw"] is None)["prices"][0].update(amount="5.00")}


@pytest.mark.parametrize("name", SABOTAGE)
def test_checker_catches_sabotage(name):
    r, pages = pipeline.run([D / "table.html"]); assert not validate(r, pages)
    r = copy.deepcopy(r); SABOTAGE[name](r); assert [x for x in validate(r, pages) if x["severity"] == "error"]


def test_changes_and_unconfirmed_removals():
    a, b = (pipeline.run([D / f])[0] for f in ("cards.html", "cards_v2.html")); d = changes.compare(a, b)
    k = {(c["change"], c["name"]) for c in d["changes"]}
    assert ("price_changed", "Fig Toast") in k and ("not_seen_unconfirmed", "Bread Board") in k and ("added", "Veggie Pot Pie") in k and not d["certain"]
    assert changes.compare(a, a)["changes"] == []


def test_changed_layout_is_reported():
    base = pipeline.run([D / "table.html"])[0]; p = D / "lines.html"; base = copy.deepcopy(base)
    for i in base["items"]: i["evidence"]["source_url"] = str(p)
    r = pipeline.run([p], baseline=base)[0]; assert r["status"] == "partial" and "LAYOUT_MAY_HAVE_CHANGED" in [i["code"] for i in r["issues"]]


def test_export(tmp_path):
    r, pages = pipeline.run([D / "cards.html"]); r["items"][0]["name"] = "=HYPERLINK(1)"; export.save(r, pages, tmp_path)
    t = (tmp_path / "menu.csv").read_text("utf-8-sig"); assert "'=HYPERLINK" in t and all(l.startswith("partial") for l in t.splitlines()[1:])
    assert json.loads((tmp_path / "menu.json").read_text())["status"] == "partial" and list((tmp_path / "sources").iterdir())


def test_text_that_gives_orders_is_only_text():
    i = pipeline.run([D / "s5.html"])[0]["items"][0]; assert i["name"] == "Miso" and [p["amount"] for p in i["prices"]] == ["6.00"]


@pytest.mark.parametrize("f", ["set1/A.html", "set1/B.html", "set1/A2.html", "set1/C.pdf", "set1/D.png", "set2/E.html", "set2/F.html", "set2/G.pdf", "set2/H.png", "set3/I.html", "set3/J.html", "set3/K.pdf", "set3/L.png"])
def test_independent_sets(f):
    from menu_scraper.score import score
    L = D.parent; crit, minor = score(pipeline.run([L / f])[0], json.loads((L / (f.split(".")[0] + ".key.json")).read_text())); assert not crit and not minor


def test_ids_survive_a_redesign():
    L = D.parent / "set1"; u = "https://fixtures.invalid/harbor-pine/menu"
    a, b = ({i["name"]: i["id"] for i in pipeline.run([L / f], names={L / f: u})[0]["items"]} for f in ("A.html", "A2.html"))
    assert all(a[n] == b[n] for n in set(a) & set(b)) and len(set(a) & set(b)) == 5


def test_blank_and_dashed_sizes_are_kept_as_gaps():
    i = {x["name"]: x for x in pipeline.run([D / "t1.html"])[0]["items"]}
    assert [(p["size"], p["amount"]) for p in i["Pad swap"]["prices"]] == [("Compact", "120.00"), ("SUV", "150.00"), ("Truck", None)]
    assert [(p["size"], p["amount"]) for p in i["Rotor turn"]["prices"]] == [("Compact", "60.00"), ("SUV", None), ("Truck", "95.00")]


def test_add_ons_and_from_prices_are_marked():
    q = {x["name"]: x["prices"][0]["qualifier"] for f in ("t1.html", "t2.html") for x in pipeline.run([D / f])[0]["items"]}
    assert q["Oil change"] == "from" and q["Chicken"] == "add-on" and q["Rigatoni"] is None


def test_sold_out_line_belongs_to_the_row_above():
    i = [x for x in pipeline.run([D / "t4.png"])[0]["items"] if x["name"] == "Paddle board"]; assert len(i) == 1 and i[0]["availability"] == "SOLD OUT"
