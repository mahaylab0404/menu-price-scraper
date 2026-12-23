# Menu and Price List Scraper

Turns a restaurant menu or service price list into clean, checked data, with the source text kept beside every price. By Zuldeira Technologies.

**Status: working prototype (v0.7), not a finished product.** Check important prices against the source before using them.

## What it does

- Reads web pages, and more basic PDFs and pictures, into items, sections, sizes, prices, units and availability.
- Saves the exact source text and its location for every item.
- Runs a separate checker that marks each run `complete`, `partial` or `failed`.
- Leaves a missing price empty and flags it. It never guesses a price or allergy information.
- Compares two runs and lists what changed.
- Exports JSON and CSV.

## Permission first

A web address is opened only if it is on your permission list. The scraper follows robots.txt, says who it is, and stops when a site refuses, asks for a login or shows a CAPTCHA. It does not try another way in.

## Try it

Needs Python 3.13, plus the `tesseract` and `poppler` programs for PDFs and pictures.

```bash
pip install -r requirements.txt
python -m menu_scraper fixtures/set1/A.html --out out/a
python -m menu_scraper fixtures/set1/A2.html --out out/a2
```

For a web address, add `--permissions list.json`:

```json
[{"prefix": "https://example.com/menu", "basis": "owner gave written permission"}]
```

To report changes since an earlier run, add `--previous old/menu.json`. The result for the first test menu is in [`examples/harbor-pine`](examples/harbor-pine).

## Test results

| Test | Result |
| --- | --- |
| Automated tests | 91 of 91 pass |
| 17 made-up menus with separately written answer keys | No critical errors, three identical runs each. The scraper was corrected against these keys, so this is not a blind score |
| Six real web pages, **first look**, earlier version v0.6 | 280 of 348 prices usable (80.5%). No page was fully right |
| The same six pages after fixes, v0.7 | 346 of 348 prices, by our own looser check, with the answers known |

v0.7 has not had a first-look test on new pages. The real pages belong to other organizations, so they are not included here.

## Known limits

- **It can mark a page `complete` when something is wrong.** This happened on 6 of 17 made-up trap pages, such as an add-on read as its own item, or a name with no price read as a heading.
- PDFs and pictures are much weaker than web pages. On four real files, an earlier version read few of the prices from some layouts.
- It does not run JavaScript, so a page built in the browser is reported as empty.
- English menus only.

## Run the tests

```bash
python -m pytest
bash check_all.sh
```

Every menu in `fixtures` is made up. The code was written with AI assistance, and a second AI assistant wrote the test menus and answer keys separately.

## License

Copyright 2026 Zuldeira Technologies. All rights reserved. The code is shared for viewing as a portfolio sample. Third-party libraries keep their own licenses.
