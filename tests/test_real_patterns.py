"""Patterns first met on real pages, rewritten with invented content."""
from menu_scraper import pipeline
from menu_scraper.validate import validate


def rows(tmp_path, html):
    f = tmp_path / "x.html"; f.write_text("<!doctype html><meta charset=utf-8><body><main><h1>Test</h1>" + html + "</main>")
    r, pages = pipeline.run([str(f)]); return r, pages, [(i["section"], i["name"], [(p["size"], p["amount"]) for p in i["prices"]]) for i in r["items"]]


T = "<table><thead><tr><th>{}</th><th>Price</th></tr></thead><tbody>{}</tbody></table>"
def tr(*x): return "<tr>" + "".join(f"<td>{c}</td>" for c in x) + "</tr>"


def test_panels_name_the_section_and_are_never_merged(tmp_path):
    r, _, got = rows(tmp_path, "<dl><dt>Plates</dt><dd>" + T.format("Hot ones", tr("Rye Melt", "$6.00") + tr("Iced Tea", "$2.00")) + "<p><em>Add chips +$1.50</em></p></dd><dt>Light menu</dt><dd>" + T.format("Light", tr("Rye Melt", "$6.00") + tr("Iced Tea", "$1.50")) + "</dd></dl>")
    assert got == [("Plates", "Rye Melt", [(None, "6.00")]), ("Plates", "Iced Tea", [(None, "2.00")]), ("Plates", "Add chips", [(None, "1.50")]), ("Light menu", "Rye Melt", [(None, "6.00")]), ("Light menu", "Iced Tea", [(None, "1.50")])]
    assert not any("DUPLICATE" in f for i in r["items"] for f in i["flags"])


def test_same_rows_in_two_untitled_lists_are_kept(tmp_path):
    r, _, got = rows(tmp_path, "<table>" + tr("Soup", "$4.00") + "</table><table>" + tr("Soup", "$4.00") + "</table>")
    assert len(got) == 2


def test_plain_header_row_units_and_price_cell_addon(tmp_path):
    r, _, got = rows(tmp_path, "<div><h2>House rules</h2><ul><li>Bring ID</li><li>No pets</li><li>Closed shoes</li></ul></div><table>" + tr("<strong>Service</strong>", "<strong>Fees</strong>") + tr("Bay hire", "$9/hour") + tr("Rear sensor", "add $6.25") + tr("Old tire", "$3/each") + tr("Extra oil", "Will cost more") + "</table>")
    assert got == [("Service", "Bay hire", [(None, "9.00")]), ("Service", "Rear sensor", [(None, "6.25")]), ("Service", "Old tire", [(None, "3.00")]), ("Service", "Extra oil", [(None, None)])]
    assert [i["prices"][0]["unit"] for i in r["items"]] == ["hour", None, "each", None] and r["items"][1]["prices"][0]["qualifier"] == "add-on"


def test_heading_with_a_short_intro_still_names_the_list(tmp_path):
    r, _, got = rows(tmp_path, "<div><h2>Lunch</h2><p>Served 11 to 3.</p></div><table>" + tr("Soup", "$4.00") + "</table>")
    assert got[0][0] == "Lunch"


def test_condition_above_a_list_is_kept(tmp_path):
    r, _, got = rows(tmp_path, "<p>Breakfast served until 9 a.m.</p>" + T.format("Breakfast", tr("Oats", "$3.00")))
    assert r["items"][0]["section_note"] == "Breakfast served until 9 a.m."


def test_checker_blocks_complete(tmp_path):
    r, pages, _ = rows(tmp_path, "<h2>Shop</h2><table>" + tr("Bay", "$9.00") + tr("Sensor", "$6.25") + "</table>")
    assert r["status"] == "complete"
    none = dict(size=None, amount=None, raw=None)
    codes = lambda: {x["code"] for x in validate(r, pages) if x["severity"] == "error"}
    i = r["items"][1]; i["prices"], i["description"] = [dict(i["prices"][0], **none)], "add $6.25"; assert "PRICE_ONLY_IN_TEXT" in codes()
    i["name"], i["description"] = "Service", None; assert "HEADER_READ_AS_ITEM" in codes()
    i["section"] = None; assert "SECTION_UNKNOWN" in codes()
