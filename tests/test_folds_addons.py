from menu_scraper import pipeline


def rows(tmp_path, html):
    f = tmp_path / "x.html"; f.write_text("<!doctype html><meta charset=utf-8><body><main><h1>Test</h1>" + html + "</main>")
    r, _ = pipeline.run([str(f)]); return r, [(i["section"], i["name"], [(p["size"], p["amount"]) for p in i["prices"]]) for i in r["items"]]


def test_fold_titles_that_are_sections(tmp_path):
    r, got = rows(tmp_path, "<details><summary>Salads</summary><dl><dt>Caesar</dt><dd>$9.00</dd><dt>Greek</dt><dd>$8.00</dd></dl></details>"
                  "<details><summary>Soups</summary><ul><li>Leek $5.00</li><li>Pea $6.00</li></ul></details>")
    assert got == [("Salads", "Caesar", [(None, "9.00")]), ("Salads", "Greek", [(None, "8.00")]), ("Soups", "Leek", [(None, "5.00")]), ("Soups", "Pea", [(None, "6.00")])]


def test_fold_titles_that_are_items(tmp_path):
    r, got = rows(tmp_path, "<h2>Garage</h2><details><summary>Wash</summary><p>$12.00</p></details><details><summary>Tint</summary><dl><dt>Front</dt><dd>$40.00</dd><dt>Back</dt><dd>$70.00</dd></dl></details>"
                  "<details><summary>Dent repair</summary><p>Quote only</p></details>")
    assert got == [("Garage", "Wash", [(None, "12.00")]), ("Garage", "Tint", [("Front", "40.00"), ("Back", "70.00")]), ("Garage", "Dent repair", [(None, None)])]


def test_addon_under_a_dish_stays_with_the_dish(tmp_path):
    r, got = rows(tmp_path, "<h2>Burgers</h2><div class=card><h3>Classic</h3><p>Pickles.</p><p>$10.00</p><p>Add cheese +$2.00</p></div><div class=card><h3>Veggie</h3><p>$11.00</p></div>")
    assert got == [("Burgers", "Classic", [(None, "10.00")]), ("Burgers", "Veggie", [(None, "11.00")])]
    assert "ADDON_IN_DESCRIPTION" in r["items"][0]["flags"]
