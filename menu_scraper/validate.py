"""Independent check. Shares no code with the extractors: it reads the raw source again with other tools."""
import collections, io, json, re, subprocess, tempfile, html.parser

CRIT = "error"
PRICE = re.compile(r"(?:[$€£]|\b(?:USD|CAD|AUD|EUR|GBP)\s?)\s?\d+(?:[.,]\d+)*|\d+(?:[.,]\d+)*\s?[€£]|(?<![\w.,/])\d{1,2}\s?(?:p(?![\w.])|pence\b|¢|cents\b)|(?<![\w.,/$€£:-])\d{1,4}\.\d{2}(?![\w%.,/:])")


class Plain(html.parser.HTMLParser):
    VOID = {"br", "img", "hr", "input", "meta", "link", "wbr", "col", "source", "area", "base", "embed", "track"}
    def __init__(s): super().__init__(); s.out, s.mute, s.hide = [], 0, None
    def handle_starttag(s, t, a):
        a = dict(a); st = (a.get("style") or "").replace(" ", "").lower()
        if s.hide:
            if t == s.hide[0] : s.hide[1] += 1
            return
        if t in ("script", "style", "template", "noscript", "title") or ("hidden" in a or "display:none" in st or "visibility:hidden" in st) and t not in s.VOID: s.hide = [t, 1]
        elif t not in ("em", "i", "a", "u", "small", "b", "strong", "abbr", "font", "mark"): s.out.append(" ")
    def handle_endtag(s, t):
        if s.hide:
            if t == s.hide[0]:
                s.hide[1] -= 1
                if not s.hide[1]: s.hide = None
        elif t not in ("em", "i", "a", "u", "small", "b", "strong", "abbr", "font", "mark"): s.out.append(" ")
    def handle_data(s, d):
        if not s.hide: s.out.append(d)


def raw_text(page):
    b, k = page["body"], page["kind"]
    if k == "html":
        p = Plain(); p.feed(b.decode(page.get("encoding") or "utf-8", "replace")); p.close(); return "".join(p.out)
    with tempfile.TemporaryDirectory() as d:
        f = f"{d}/src"; open(f, "wb").write(b)
        if k == "pdf":
            t = subprocess.run(["pdftotext", "-layout", f, "-"], capture_output=True).stdout.decode("utf-8", "replace")
            if len(t.strip()) > 20: return t
            subprocess.run(["pdftoppm", "-r", "300", "-png", f, f"{d}/p"], check=True)
            import glob; return "\n".join(_ocr(x) for x in sorted(glob.glob(f"{d}/p*.png")))
        return _ocr(f)


def _ocr(f):
    from PIL import Image
    im = Image.open(f).convert("RGB"); s = max(1, 1800 / im.width); im = im.resize((int(im.width * s), int(im.height * s)))
    b = io.BytesIO(); im.save(b, "PNG")
    # two page-reading modes, because rows of dots can hide a price from one of them
    return "\f\f".join(subprocess.run(["tesseract", "-", "-", "--psm", m], input=b.getvalue(), capture_output=True).stdout.decode("utf-8", "replace") for m in ("4", "11"))


sq = lambda t: re.sub(r"[\s\u00a0]+", "", t or "").casefold()
num = lambda r: re.sub(r"[^\d.,]", "", r).strip(".,")


def value(raw):
    """Read a price a second way: decide the decimal mark by position."""
    if re.fullmatch(r"(?i)\W*(free( of charge)?|no charge|complimentary)\W*", raw): return "0.00"
    m = re.fullmatch(r"(\d{1,2})\s?(p|pence|¢|cents)", raw.strip())
    if m: return "0." + m[1].zfill(2)
    n = num(raw)
    m = re.fullmatch(r"(\d+(?:[.,]\d{3})*)(?:[.,](\d{2}))?", n)
    return f"{int(re.sub('[.,]', '', m[1]))}.{m[2] or '00'}" if m else None


def validate(result, pages):
    """Returns extra issues. Any error-level issue stops the run from being called complete."""
    bad = []
    add = lambda c, u, d, sev=CRIT: bad.append(dict(code=c, severity=sev, source_url=u, detail=d))
    by = collections.defaultdict(list)
    for i in result["items"]: by[i["evidence"]["source_url"]].append(i)
    for url, items in by.items():
        if url not in pages: add("EVIDENCE_NOT_FOUND", url, "items point to a source that was not read")
    for url, page in pages.items():
        items = by.get(url, [])
        try: text = raw_text(page)
        except Exception as e: add("SOURCE_NOT_CHECKABLE", url, f"the file is damaged or could not be read again ({type(e).__name__})"); continue
        flat = sq(text); img = page["kind"] == "image"
        structured = any("FROM_STRUCTURED_DATA" in i["flags"] for i in items)
        hay = flat if not structured else sq(page["body"].decode("utf-8", "replace"))
        sev = "warning" if img else CRIT      # a photo is read by two readers that may disagree on letters
        used = collections.Counter()
        for i in items:
            ev = sq(i["evidence"]["text"]); who = i["name"]
            if not who: add("NAME_MISSING", url, i["evidence"]["location"])
            elif sq(who) not in hay: add("NAME_NOT_IN_SOURCE", url, f"{who!r}", sev)
            for w in re.findall(r"\w+", i["description"] or ""):
                if sq(w) not in hay: add("DESCRIPTION_NOT_IN_SOURCE", url, f"{who!r}: {w!r}", sev); break
            if i["availability"] and sq(i["availability"]) not in hay: add("AVAILABILITY_NOT_IN_SOURCE", url, f"{who!r}: {i['availability']!r}", sev)
            for part in i["evidence"]["text"].split(" | "):
                if not structured and sq(part) not in flat and not all(sq(w) in flat for w in part.split()): add("EVIDENCE_NOT_FOUND", url, f"{who!r}: {part!r}", sev); break
            for p in i["prices"]:
                r = p["raw"]
                if p["amount"] is not None and not r: add("PRICE_WITHOUT_EVIDENCE", url, f"{who!r}: {p['amount']}"); continue
                if not r: continue
                if sq(r) not in ev: add("PRICE_NOT_IN_EVIDENCE", url, f"{who!r}: {r!r}")
                if p["amount"] is not None and not structured:
                    if value(r) != p["amount"]: add("PRICE_VALUE_MISMATCH", url, f"{who!r}: {r!r} was saved as {p['amount']}")
                    if sq(r) not in flat: add("PRICE_NOT_IN_SOURCE", url, f"{who!r}: {r!r}")
                if p["size"] and sq(p["size"]) not in hay: add("SIZE_NOT_IN_SOURCE", url, f"{who!r}: {p['size']!r}", sev)
            n = 1 + len(i["evidence"].get("also_at", []))
            for m in PRICE.findall(i["evidence"]["text"]): used[num(m)] += n
        for x in result["issues"]:
            if x["source_url"] == url and x.get("raw"):
                for m in PRICE.findall(x["raw"]): used[num(m)] += 1
        # reasons a tidy-looking result is still not complete
        for i in items:
            if not any(p["amount"] or p["raw"] for p in i["prices"]):
                if re.fullmatch(r"(?i)\W*(menu )?(items?|dish(es)?|names?|services?|products?|descriptions?|prices?|fees?|size)\W*", i["name"] or ""): add("HEADER_READ_AS_ITEM", url, f"{i['name']!r} looks like a table heading, not something for sale")
                elif PRICE.search(i["description"] or "") and "OTHER_PRICE_IN_DESCRIPTION" not in i["flags"]: add("PRICE_ONLY_IN_TEXT", url, f"{i['name']!r} has no price, but its text shows one: {i['description']!r}")
        for i in items:
            if re.match(r"(?i)\W*(-{1,2}|each (extra|additional)|additional (session|tape|page|copy|hour|person)|(half |1/2 |½ )?dozen$|(small|medium|large|regular)$)", i["name"] or ""): add("PARENT_UNCLEAR", url, f"{i['name']!r} looks like an option of something else, not an item of its own")
        none = [i for i in items if not i["section"]]
        if none and (len(none) < len(items) or len(items) >= 8): add("SECTION_UNKNOWN", url, f"{len(none)} of {len(items)} items have no section, starting with {none[0]['name']!r}")
        if structured: continue
        seen = collections.Counter()
        for part in text.split("\f\f"): seen |= collections.Counter(num(m) for m in PRICE.findall(part))
        for v, n in (seen - used).items(): add("PRICE_NOT_CAPTURED", url, f"{v!r} appears {n} more time(s) in the source than in the results")
        if not items: add("NO_ITEMS", url, "the source was read but no menu items were found")
    return bad
