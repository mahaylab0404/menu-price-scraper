"""Patterns from the second set of real pages, rewritten with invented content."""
import csv
from menu_scraper.export import save
from tests.test_real_patterns import rows, tr


def table(*r): return "<table>" + "".join(r) + "</table>"


def test_options_go_under_their_parent(tmp_path):
    r, _, got = rows(tmp_path, "<h2>Bites</h2>" + table(tr("<b>Plain Puffs</b>", ""), tr("1/2 Dozen", "$4.00"), tr("Dozen", "$7.00"), tr("<em>Dips available: mint, plum</em>", ""), tr("<b>Filled Puffs</b>", ""), tr("1/2 Dozen", "$5.00"), tr("Dozen", "$9.00"), tr("<b>Sides</b>", ""), tr("Slaw", "$2.00"), tr("Beans", "$3.00")))
    assert got == [("Bites", "Plain Puffs", [("1/2 Dozen", "4.00"), ("Dozen", "7.00")]), ("Bites", "Filled Puffs", [("1/2 Dozen", "5.00"), ("Dozen", "9.00")]), ("Sides", "Slaw", [(None, "2.00")]), ("Sides", "Beans", [(None, "3.00")])]
    assert "mint, plum" in r["items"][0]["description"] and r["items"][2]["parent_section"] == "Bites" and r["status"] == "complete"


def test_list_inside_a_list(tmp_path):
    _, _, got = rows(tmp_path, "<h2>Lunch</h2><ul><li>Soup – £5.00</li><li>Baked Yam <ul><li>Butter and Chive – £4.00</li><li>Slow Cooked Bean Chilli – £6.00</li></ul></li></ul><h2>Drinks</h2><ul><li>Bottle – £2.00</li><li>Water – £1.00</li></ul>")
    assert got == [("Lunch", "Soup", [(None, "5.00")]), ("Lunch", "Baked Yam", [("Butter and Chive", "4.00"), ("Slow Cooked Bean Chilli", "6.00")]), ("Drinks", "Bottle", [(None, "2.00")]), ("Drinks", "Water", [(None, "1.00")])]


def test_pence_free_minimum_and_continued_rows(tmp_path):
    h = "<tr><th>Service</th><th>Terms</th><th>Amount</th></tr>"
    r, pages, got = rows(tmp_path, "<h2>Desk</h2><table>" + h + tr("Copying", "per sheet", "15p") + tr("Wi-fi", "-", "Free") + tr("Scan", "First page", "£2.00") + tr("", "Each extra page", "£1.00") + tr("Permit", "Business use", "£10 minimum") + "</table>")
    assert got == [("Desk", "Copying", [(None, "0.15")]), ("Desk", "Wi-fi", [(None, "0.00")]), ("Desk", "Scan", [("First page", "2.00"), ("Each extra page", "1.00")]), ("Desk", "Permit", [(None, "10.00")])]
    assert [i["prices"][0]["unit"] for i in r["items"]] == ["sheet", None, None, None] and [i["prices"][0]["qualifier"] for i in r["items"]] == [None, "free", None, "minimum"] and r["status"] == "complete"
    save(r, pages, tmp_path / "o"); assert list(csv.DictReader(open(tmp_path / "o/menu.csv", encoding="utf-8-sig")))[0]["unit"] == "sheet"


def test_lines_in_one_cell_match_prices_in_the_next(tmp_path):
    _, _, got = rows(tmp_path, "<h2>Files</h2>" + table(tr("Court file<br>Selected pages<br>Whole file", "$5.00 per package<br>$9.00 per package"), tr("Cover letter", "$1.00")))
    assert got[0] == ("Files", "Court file", [("Selected pages", "5.00"), ("Whole file", "9.00")])


def test_price_in_a_sentence_on_a_card_and_in_an_answer(tmp_path):
    r, _, got = rows(tmp_path, "<h2>Pitches</h2><div class=c><h3>Fern Field</h3><p>12 pitches. $20 per night. Water and tables.</p></div><div class=c><h3>Moss Field</h3><p>Starting at $30 per night. No water.</p></div><h3>Where can I shower?</h3><p>Nearby places ask between $5-$9. Please call them first to check their hours.</p>")
    assert got == [("Pitches", "Fern Field", [(None, "20.00")]), ("Pitches", "Moss Field", [(None, "30.00")])] and r["status"] == "partial"


def test_orphan_option_blocks_complete(tmp_path):
    r, _, _ = rows(tmp_path, "<h2>Shop</h2>" + table(tr("Mug", "$4.00"), tr("Dozen", "$9.00")))
    assert r["status"] == "partial" and any(x["code"] == "PARENT_UNCLEAR" for x in r["issues"])
