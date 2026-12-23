"""PDF and image menus. Both become positioned words -> columns -> lines -> items."""
import io, re, statistics as st, subprocess, tempfile, os
from collections import defaultdict
from .prices import MARKET, MARKET_I, find, clean, is_size, is_addon, is_non_item, split_line, SEP, amount
from .model import Item, issue, stated_currency, split_dash, no_price, GENERIC_SIZE, AVAIL

PRICEY = re.compile(r"^(?:[$€£]?\s?\d{1,4}(?:[.,]\d{2})?\s?[$€£]?|[.…_·-]+|MP|\+)$")


def columns(words, width):
    """Find empty vertical gutters with real text (not just prices) on both sides."""
    if not words: return []
    med = st.median(w["x1"] - w["x0"] for w in words); h = st.median(w["bottom"] - w["top"] for w in words)
    rows = rowify(words); n = int(width) + 1; cover = [0] * n
    for r in rows:
        x = set()
        for w in r: x.update(range(max(0, int(w["x0"])), min(n, int(w["x1"]) + 1)))
        for i in x: cover[i] += 1
    lo, hi = int(min(w["x0"] for w in words)), int(max(w["x1"] for w in words))
    best = None; i = lo; tries = [0, 1, max(2, len(rows) * .12)]; limit = tries.pop(0)      # cleanest gutter first
    while i < hi or not best and tries:
        if i >= hi: i, limit = lo, tries.pop(0); continue
        if cover[i] <= limit:
            j = i
            while j < hi and cover[j] <= limit: j += 1
            if j - i >= h * 1.2:
                mid = (i + j) / 2
                L = [w for w in words if w["x1"] <= mid]; R = [w for w in words if w["x0"] >= mid]
                t = lambda ws: len([w for w in ws if re.search(r"[A-Za-z]{3}", w["text"])])
                rl = rowify(R) if R else []
                named = sum(any(re.search(r"[A-Za-z]{3}", w["text"]) for w in r) for r in rl)
                firsts = [r[0]["text"] for r in rl]; pr = sum(any(find(w["text"]) for w in r) for r in rl)
                edge = sum(bool(PRICEY.match(f)) for f in firsts) > .4 * max(1, pr)      # that gap is between names and their own prices
                if not edge and t(L) >= 3 and t(R) >= 3 and len(rl) >= 3 and named / len(rl) > .5 and .2 < (mid - lo) / (hi - lo) < .8:
                    if best is None or j - i > best[1] - best[0]: best = (i, j)
            i = j
        else: i += 1
    if not best: return [words]
    mid = (best[0] + best[1]) / 2
    cross = [r for r in rows if any(w["x0"] < mid < w["x1"] for w in r) or centered(r, mid, best)]
    cid = {id(w) for r in cross for w in r}
    rest = [w for w in words if id(w) not in cid]
    L, R = [w for w in rest if w["x1"] <= mid], [w for w in rest if w["x0"] >= mid]
    return [[w for r in cross for w in r]] * bool(cross) + columns(L, width) + columns(R, width)


def centered(r, mid, g):
    r = sorted(r, key=lambda w: w["x0"]); inside = [w for w in r if w["x1"] > g[0] and w["x0"] < g[1]]
    return bool(inside)


def rowify(words):
    rows = []
    for w in sorted(words, key=lambda w: ((w["top"] + w["bottom"]) / 2, w["x0"])):
        c = (w["top"] + w["bottom"]) / 2
        for r in reversed(rows[-3:]):
            rc = st.mean((x["top"] + x["bottom"]) / 2 for x in r)
            if abs(c - rc) < .45 * max(w["bottom"] - w["top"], r[0]["bottom"] - r[0]["top"]): r.append(w); break
        else: rows.append([w])
    return [sorted(r, key=lambda w: w["x0"]) for r in rows]


def to_lines(words, page):
    out = []
    for r in rowify(words):
        txt = clean(" ".join(w["text"] for w in r))
        if txt: out.append(dict(text=txt, words=r, size=round(st.median(w["size"] for w in r), 1), bold=all(w.get("bold") for w in r if re.search(r"[A-Za-z]", w["text"])) and any(re.search("[A-Za-z]", w["text"]) for w in r),
                                top=r[0]["top"], x0=r[0]["x0"], page=page, conf=min(w.get("conf", 100) for w in r), page_level=False))
    return out


def style(l, words=None):
    ws = [w for w in (words or l["words"]) if re.search(r"[A-Za-z]{2}", w["text"]) and not find(w["text"])]
    if not ws: return None
    return (round(st.median(w["size"] for w in ws) * 2) / 2, bool(ws[0].get("bold")))


def parse(cols, url, currency, visual):
    """visual=True for images: no font data, so an unclear line is reported instead of decided."""
    items, issues = [], []
    all_l = [l for c in cols for l in c]
    pl = [l for l in all_l if find(l["text"])]
    name_styles = [style(l) for l in pl if style(l)]
    nstyle = max(set(name_styles), key=name_styles.count) if name_styles else None
    tol = lambda a, b: abs(a - b) <= (max(a, b) * .12 if visual else .3)
    symbols = sum(bool(t["symbol"]) for l in pl for t in find(l["text"])); total = sum(len(find(l["text"])) for l in pl)
    section = None; sizes = sorted({style(l)[0] for l in all_l if style(l)}, reverse=True)
    for ci, col in enumerate(cols):
        cur, heads, last = None, None, None
        def close():
            nonlocal cur
            if cur: items.append(cur.done(currency)); cur = None
        for i, l in enumerate(col):
            t = l["text"]; loc = f"page {l['page']}, column {ci + 1}, line {i + 1}, x {l['x0']:.0f}, y {l['top']:.0f}"
            if visual and cur and len(cur.prices) == 1 and cur.prices[0]["size"] is None and SIZES_ONLY(t):
                cur.text.append(t); cur.flags.append("AMBIGUOUS_SIZE"); continue        # sizes with no prices of their own: do not guess which one was priced
            if not visual and cur and len(cur.prices) == 1 and cur.prices[0]["size"] is None and "/" in t and SIZES_ONLY(t):
                cur.text.append(t); cur.flags.append("AMBIGUOUS_SIZE"); continue
            if re.fullmatch(r"(?i)[-–—\s]*(?:page )?\d{1,3}(?:\s?(?:of|/)\s?\d{1,3})?[-–—\s]*", t):
                issues.append(issue("PAGE_NUMBER", url, f"{loc}: {t!r}", "info")); continue
            if re.match(r"(?i)(?:all |our |menu )?(?:prices?|amounts?)\b.{0,20}\b(?:in|are|include|exclude|subject|shown|USD|CAD|AUD|EUR|GBP|MXN|NZD)\b", t) and len(t) < 90:
                issues.append(issue("NOTE_NOT_USED", url, f"{loc}: a note about prices: {t!r}", "info", raw=t)); continue
            hd = header_row(l, col[i + 1:i + 3])
            if hd and hd[0]: close(); heads = hd[0]; last = "header"; continue
            if hd is not None and not hd[0]: close(); heads = None; last = "header"; continue          # "Item    Each": a header that names no size
            sold = AVAIL.search(t)
            if sold and not find(t):                                  # "Ruby Wave - SOLD OUT" under Ruby Wave's own row is a note about it
                who = clean(t[:sold.start()]).strip(SEP + "()*").casefold(); known = [x for x in items if x["section"] == section and x["name"].casefold() == who]
                if cur and cur.name and cur.name.casefold() == who and cur.prices: cur.avail = sold[0].strip("()"); cur.text.append(t); continue
                if who and len(known) == 1: known[0]["availability"] = sold[0].strip("()"); known[0]["evidence"]["text"] += " | " + t; continue
            if heads and isinstance(heads[0], dict):
                rs = row_slots(l, heads)
                if rs:
                    name, prices, av = rs; close(); cur = Item(section, loc, url); (cur.name, d), cur.prices, cur.avail = split_dash(name), prices, av; cur.text = [t]
                    if d: cur.desc.append(d)
                    if visual:
                        for p in cur.prices:
                            if p["amount"] and (any(w.get("doubt") for w in l["words"] if w["text"].strip(SEP) and w["text"].strip(SEP) in p["raw"]) or symbols >= total * .6 and symbols and not p["symbol"]): p.update(amount=None, flags=["PRICE_UNREADABLE"])
                    last = "price"; continue
            if wide_gap(l) and not MARKET_I.search(t):                                            # two texts far apart on one line: maybe a column that was missed
                close(); last = "other"; issues.append(issue("LAYOUT_NOT_UNDERSTOOD", url, f"{loc}: separate texts on one line: {t!r}", raw=t)); continue
            toks = find(t)
            if visual and symbols and symbols >= total * .6:      # a lost "$" in a photo often turns into a digit
                for k in toks:
                    if not k["symbol"]: k.update(amount=None, flags=["PRICE_UNREADABLE"])
            if visual:
                for k in toks:
                    if k["amount"] and any(w.get("doubt") for w in l["words"] if re.search(r"\d", w["text"]) and w["text"].strip(SEP) in k["raw"] or k["raw"] in w["text"]): k.update(amount=None, flags=["PRICE_UNREADABLE"])
            if not toks and re.search(r"[$€£]", t): toks = []
            cells = size_cells(l)
            if not toks and not cells and (sc := size_cells(l, 1)):                  # "To Start      Half   Full"
                if GENERIC.fullmatch(clean(" ".join(w["text"] for w in sc[1]))): heads = sc[0]; continue      # "Item   Half   Full" is a table header
                heads_next, first = sc; l = dict(l, words=first, text=clean(" ".join(w["text"] for w in first))); t = l["text"]
            else: heads_next = None
            if not toks and cells: heads = cells; continue
            if not toks:
                m = re.search(r"(?:\.{2,}|…|_{2,}|\s)\s*(\d{1,3})$", t); w = l["words"]
                gap = len(w) > 1 and w[-1]["x0"] - w[-2]["x1"] > 3 * (w[-1]["bottom"] - w[-1]["top"])
                if m and (gap or re.search(r"\.{2,}|…|_{2,}", t)):
                    ok = not (visual and symbols)
                    toks = [dict(start=m.start(1), end=m.end(1), raw=m[1], amount=amount(m[1]) if ok else None, symbol=None, code=None, flags=[] if ok else ["PRICE_UNREADABLE"])]
            sty = style(l)
            if toks and is_non_item(t, toks[0]):
                issues.append(issue("PRICE_NOT_A_MENU_ITEM", url, f"{loc}: reads like a fee, offer or minimum: {t!r}", "info", raw=t)); last = "other"; continue
            if toks and all(is_addon(t, k) for k in toks):
                an, ap, at_ = split_line(t, toks); an = (an or "").strip(" +")
                own_row = ap and len(ap) == 1 and an and (cur is None or ADDON_SECTION.search(section or "") or any("ADDON_PRICE" in p["flags"] for p in cur.prices))
                if own_row:                                   # listed on its own under "Extras": something you can buy, priced as an extra
                    close(); cur = Item(section, loc, url); cur.name, cur.prices, cur.text = an, ap, [t]; ap[0]["flags"].append("ADDON_PRICE"); last = "price"
                    if re.search(r"\w", at_): cur.desc.append(at_)
                elif cur: cur.desc.append(t); cur.text.append(t); cur.flags.append("ADDON_IN_DESCRIPTION")
                else: issues.append(issue("PRICE_NOT_A_MENU_ITEM", url, f"{loc}: add-on without an item: {t!r}", "warning", raw=t))
                continue
            if toks:
                a = AVAIL.search(t); t2, av = t, None
                if a and all(a.end() <= k["start"] or a.start() >= k["end"] for k in toks):
                    av = a[0].strip("()"); t2 = t[:a.start()] + " " * (a.end() - a.start()) + t[a.end():]
                name, prices, tail = split_line(t2, toks)
                if prices is None: issues.append(issue("AMBIGUOUS_TEXT", url, f"{loc}: several names and prices in one line: {t!r}", raw=t)); close(); continue
                if heads and not isinstance(heads[0], dict) and any(p["size"] is None for p in prices): label_by_position(l, prices, heads)
                if (not name or is_size(name)) and cur:
                    if is_size(name) and prices[0]["size"] is None: prices[0]["size"] = name
                    cur.prices += prices; cur.text.append(t); last = "price"; continue
                if not name and not prices[0]["size"]: issues.append(issue("PRICE_WITHOUT_NAME", url, f"{loc}: {t!r}", raw=t)); continue
                if not name: issues.append(issue("PRICE_WITHOUT_NAME", url, f"{loc}: {t!r}", raw=t)); continue
                if cur and last == "name" and not cur.prices and not visual and sty and nstyle and not (tol(sty[0], nstyle[0]) and sty[1] == nstyle[1]):
                    cur.desc.append(name); cur.prices += prices; cur.text.append(t); last = "price"; continue
                close(); cur = Item(section, loc, url); (cur.name, d), cur.prices, cur.avail = split_dash(name.strip(" .…_")), prices, av; cur.text = [t]
                if d: cur.desc.append(d)
                if re.search(r"\w", tail): cur.desc.append(tail)
                last = "price"; continue
            heads_here = sty and nstyle and (sty[0] > nstyle[0] * (1.18 if visual else 1.08) or (re.sub(r"\(.*?\)", "", t).isupper() and len(t) < 40 and not all(x["text"].split("  ")[0].isupper() for x in pl[:3])))
            only = AVAIL.fullmatch(t.strip(" *!-"))
            if only and cur: cur.avail = cur.avail or only[0].strip("()"); cur.text.append(t); continue
            nxt = next((x for x in col[i + 1:]), None)
            if heads_here:
                top = all(l["top"] <= x["top"] + 1 for x in all_l if x["page"] == l["page"])
                twins = [x for x in all_l if x is not l and x["page"] == l["page"] and abs(x["top"] - l["top"]) < 3 and style(x) and tol(style(x)[0], sty[0])]
                if top and not twins and len({style(x)[0] for x in all_l if style(x) and x is not l and style(x)[0] > nstyle[0] * 1.08 or x is not l and x["text"].isupper()}) and sty[0] >= sizes[0] * .97:
                    issues.append(issue("PAGE_TITLE", url, f"{loc}: {t!r}", "info")); last = "title"; continue      # the page's own title, not a section
                close(); heads = heads_next
                if l["page_level"] or nxt is None: 
                    last = "title"; continue
                section = re.sub(r"\s*\((?:continued|cont\.?|cont'd)\)", "", t, flags=re.I).strip(SEP); last = "section"; continue
            if l["page_level"]: last = "other"; continue
            same = sty and nstyle and tol(sty[0], nstyle[0]) and sty[1] == nstyle[1]
            smaller = sty and nstyle and (sty[0] < nstyle[0] * (.9 if visual else .97) or (nstyle[1] and not sty[1]))
            mk = MARKET_I.search(t) or MARKET.search(t)
            if mk:
                close(); cur = Item(section, loc, url); cur.name = clean(t[:mk.start()]).strip(SEP); cur.text = [t]
                cur.prices = [dict(size=None, amount=None, raw=mk[0], symbol=None, code=None, flags=["PRICE_NOT_LISTED"])]; last = "price"
                if not cur.name: cur = None; issues.append(issue("UNCLEAR_LINE", url, f"{loc}: {t!r}", raw=t))
                continue
            a = AVAIL.search(t)
            if len(t.split()) >= 6 and re.search(r"[.;!?]", t) and not a and not (smaller and cur):
                issues.append(issue("NOTE_NOT_USED", url, f"{loc}: reads like a note, not an item: {t!r}", "warning", raw=t)); last = "other"; continue
            if smaller and cur: cur.desc.append(t); cur.text.append(t); last = "desc"; continue
            if smaller: issues.append(issue("NOTE_NOT_USED", url, f"{loc}: text not used in any item: {t!r}", "warning", raw=t)); last = "other"; continue
            if same and not visual or (same and a):
                close(); cur = Item(section, loc, url); cur.text = [t]
                if a: cur.avail = a[0].strip("()"); t = clean(t[:a.start()] + " " + t[a.end():])
                cur.name = t.strip(" -–—.…_*"); last = "name"; continue
            if sty and i + 1 < len(col):                      # a name on its own, then "Small $8", "Large $12"
                nx = col[i + 1]["text"]; nn, np_, _ = split_line(nx) if find(nx) else ("x", None, "")
                if np_ and not nn and np_[0]["size"]: close(); cur = Item(section, loc, url); cur.name = t.strip(" .…_"); cur.text = [t]; last = "name"; continue
            issues.append(issue("UNCLEAR_LINE", url, f"{loc}: could be a description or an item with no price: {t!r}", raw=t))
        close()
    return items, issues


ADDON_SECTION = re.compile(r"(?i)\b(add[- ]?ons?|extras?|toppings?|upgrades?|additions?|optional)\b")


def cells_of(words):
    cells = []
    for w in words:
        if cells and w["x0"] - cells[-1][-1]["x1"] <= (w["bottom"] - w["top"]) * .9: cells[-1].append(w)
        else: cells.append([w])
    return [dict(text=clean(" ".join(w["text"] for w in c)), x0=c[0]["x0"], x1=c[-1]["x1"], xc=(c[0]["x0"] + c[-1]["x1"]) / 2, h=c[0]["bottom"] - c[0]["top"], words=c) for c in cells]


def apart(a, b): return min(abs(a["x0"] - b["x0"]), abs(a["xc"] - b["xc"]), abs(a["x1"] - b["x1"]))


def header_row(l, nexts):
    """A line whose words sit on top of the price columns below it. Works by position, so any wording is accepted.
    Returns None (not a header) or [heads]; heads is empty when the header names no size."""
    if find(l["text"]) or MARKET_I.search(l["text"]) or AVAIL.search(l["text"]): return None
    cs = cells_of(l["words"]); ref = next((n for n in nexts if find(n["text"])), None)
    if not ref: return None
    rc = cells_of(ref["words"]); vals = [c for c in rc[1:] if find(c["text"]) or re.fullmatch(r"[-–—]+", c["text"])]
    if not vals: return None
    named = abs(cs[0]["x0"] - rc[0]["x0"]) < cs[0]["h"] * 1.5
    if named and not GENERIC.fullmatch(cs[0]["text"]): return None
    hs = cs[1:] if named else cs
    if not hs or any(len(h["text"].split()) > 3 for h in hs) or not all(any(apart(h, v) < h["h"] * 1.6 for v in vals) for h in hs[:len(vals)]) or len(hs) < len(vals): return None
    if len(hs) < 2 and not named: return None
    return [[h for h in hs] if not all(GENERIC_SIZE.fullmatch(h["text"]) for h in hs) else []]


def row_slots(l, heads):
    """Read a table row by column position: every named size gets its price, or an explicit gap."""
    cs = cells_of(l["words"]); left = min(h["x0"] for h in heads) - 2.5 * cs[0]["h"]
    name = clean(" ".join(c["text"] for c in cs if c["x0"] < left)); right = [c for c in cs if c["x0"] >= left]; got, av = {}, None
    if not name or not right: return None
    for c in right:
        k = min(range(len(heads)), key=lambda k: apart(heads[k], c))
        if k in got: return None
        t = c["text"]; a = AVAIL.search(t); toks = find(t)
        if a: av = a[0].strip("()"); t = clean(t[:a.start()] + " " + t[a.end():]); toks = find(t)
        m = MARKET.search(t) or MARKET_I.search(t)
        if len(toks) == 1 and not split_line(t, toks)[0] and not re.search(r"\w", split_line(t, toks)[2]): p = split_line(t, toks)[1][0]
        elif m: p = dict(size=None, amount=None, raw=m[0], symbol=None, code=None, flags=["PRICE_NOT_LISTED"])
        elif re.fullmatch(r"[-–—\s]+|n/?a", t, re.I): p = no_price(None, t)
        elif not t: continue
        elif re.fullmatch(r"\d{1,3}", t): p = dict(size=None, amount=amount(t), raw=t, symbol=None, code=None, flags=[])
        else: return None
        got[k] = p
    if not got: return None
    if len(got) == 1 and "PRICE_NOT_LISTED" in next(iter(got.values()))["flags"]: return name, list(got.values()), av      # one note for the whole row
    out = []
    for k, h in enumerate(heads):
        p = got.get(k) or no_price(None, None); p["size"] = None if GENERIC_SIZE.fullmatch(h["text"]) else h["text"].strip(SEP); out.append(p)
    return name, out, av


def SIZES_ONLY(t):
    parts = [p for p in re.split(r"\s*[/|,·]\s*|\s{2,}|\s+(?=[A-Z])", t) if p.strip()]
    return len(parts) >= 2 and all(is_size(p) for p in parts)


def wide_gap(l):
    w = l["words"]; al = lambda x: bool(re.search(r"[A-Za-z]{3}", x["text"])) and not is_size(x["text"]) and not AVAIL.search(" ".join(y["text"] for y in w[w.index(x):]))
    return any(b["x0"] - a["x1"] > 3.5 * (b["bottom"] - b["top"]) and al(b) and not re.fullmatch(r"(?i)market|mkt|ask|price", b["text"]) and any(al(x) for x in w[:i + 1]) for i, (a, b) in enumerate(zip(w, w[1:])))


GENERIC = re.compile(r"(?i)(?:menu )?(?:items?|dish(?:es)?|names?|services?|products?|descriptions?|treatments?|plates?|drinks?)")


def size_cells(l, skip=0):
    cells, cur = [], []
    for w in l["words"]:
        if cur and w["x0"] - cur[-1]["x1"] > (w["bottom"] - w["top"]) * .9: cells.append(cur); cur = []
        cur.append(w)
    cells.append(cur); out = [(clean(" ".join(w["text"] for w in c)), (c[0]["x0"] + c[-1]["x1"]) / 2) for c in cells]
    if skip: return (out[1:], cells[0]) if len(out) >= 3 and all(is_size(t) for t, _ in out[1:]) and not is_size(out[0][0]) else None
    return out if len(out) >= 2 and all(is_size(t) for t, _ in out) else None


def label_by_position(l, prices, heads):
    pw = [w for w in l["words"] if find(w["text"]) or re.fullmatch(r"\d{1,3}", w["text"])][-len(prices):]
    if len(pw) != len(prices): return
    gap = min(abs(a[1] - b[1]) for i, a in enumerate(heads) for b in heads[:i]) if len(heads) > 1 else 40
    got = []
    for w in pw:
        c = (w["x0"] + w["x1"]) / 2; h = min(heads, key=lambda h: abs(h[1] - c)); got.append(h[0] if abs(h[1] - c) < gap * .45 else None)
    if None not in got and len(set(got)) == len(got):
        for p, g in zip(prices, got):
            if p["size"] is None: p["size"] = g; p["flags"] = [f for f in p["flags"] if f != "SIZE_NOT_LABELED"]


def finish(pages, url, visual):
    cols = []
    for no, words, width in pages:
        cs = columns(words, width); lines = [to_lines(c, no) for c in cs]
        if len(cs) > 2 or (len(cs) == 2 and min(w["x0"] for w in cs[1]) < width * .4):
            for l in lines[0]: l["page_level"] = True
        cols += lines
    text = " ".join(l["text"] for c in cols for l in c)
    return parse(cols, url, stated_currency(text), visual)


def extract_pdf(data, url):
    import pdfplumber
    pages, issues = [], []
    try: pdf = pdfplumber.open(io.BytesIO(data)); n = len(pdf.pages)
    except Exception as e: return [], [issue("BAD_FILE", url, f"the PDF could not be opened ({type(e).__name__})")]
    if n == 0: return [], [issue("BAD_FILE", url, "the PDF has no pages")]
    for i, p in enumerate(pdf.pages, 1):
        ws = p.extract_words(extra_attrs=["fontname", "size"], x_tolerance_ratio=.2, keep_blank_chars=False)
        if len(ws) < 3:
            if p.images:
                with tempfile.TemporaryDirectory() as d:
                    open(f"{d}/a.pdf", "wb").write(data)
                    subprocess.run(["pdftoppm", "-r", "200", "-f", str(i), "-l", str(i), "-png", f"{d}/a.pdf", f"{d}/p"], check=True)
                    f = next(x for x in os.listdir(d) if x.endswith(".png")); it, iss = extract_image(open(f"{d}/{f}", "rb").read(), url, i)
                return it, iss + ([issue("PAGES_NOT_READ", url, f"scanned PDF: only page {i} of {n} was read")] if n > 1 else [])
            issues.append(issue("EMPTY_PAGE", url, f"page {i} has no readable text", "warning")); continue
        for w in ws: w["bold"] = bool(re.search("bold|black|heavy", w["fontname"], re.I))
        pages.append((i, ws, p.width))
    it, iss = finish(pages, url, False) if pages else ([], [])
    return it, issues + iss


def ocr(img, psm):
    import pytesseract
    d = pytesseract.image_to_data(img, config=f"--psm {psm}", output_type=pytesseract.Output.DICT)
    return [dict(text=t.strip(), conf=float(c), x0=x, x1=x + w, top=y, bottom=y + h, key=(b, p, l)) for t, c, x, y, w, h, b, p, l in
            zip(d["text"], d["conf"], d["left"], d["top"], d["width"], d["height"], d["block_num"], d["par_num"], d["line_num"]) if t.strip() and float(c) >= 0]


def remove_leaders(im):
    """Rows of dots confuse text recognition. Paint them out and remember where they were."""
    import cv2, numpy as np
    from PIL import Image
    g = np.asarray(im); bg = int(np.median(g)); ink = (cv2.absdiff(g, np.full_like(g, bg)) > 70).astype("uint8")
    n, _, st_, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    big = [h for _, _, w, h, a in st_[1:] if h >= 8]; H = float(np.median(big)) if big else 0
    dots = sorted([(x, y, w, h) for x, y, w, h, a in st_[1:] if H and w <= H * .32 and h <= H * .32 and .6 < w / h < 1.7], key=lambda d: (d[1] + d[3] / 2, d[0]))
    runs, out = [], g.copy()
    for d in sorted(dots, key=lambda d: d[0]):
        c = d[1] + d[3] / 2
        for r in runs:
            l = r[-1]
            if abs(l[1] + l[3] / 2 - c) <= 2 and 0 < d[0] - l[0] <= H * 1.1: r.append(d); break
        else: runs.append([d])
    spans = []
    for r in runs:
        gaps = [b[0] - a[0] for a, b in zip(r, r[1:])]
        if len(r) >= 4 and max(gaps) - min(gaps) <= max(3, .25 * float(np.median(gaps))):
            x0, x1, y0, y1 = r[0][0], r[-1][0] + r[-1][2], min(d[1] for d in r), max(d[1] + d[3] for d in r)
            out[max(0, y0 - 2):y1 + 2, max(0, x0 - 2):x1 + 2] = bg; spans.append((x0, x1, y1 - H, y1))
    return Image.fromarray(out), spans


def extract_image(data, url, page=1):
    from PIL import Image, ImageOps
    try: im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))); im.load()
    except Exception as e: return [], [issue("BAD_FILE", url, f"the image could not be opened ({type(e).__name__})")]
    im = ImageOps.autocontrast(im.convert("L"))
    im, leaders = remove_leaders(im)
    f = max(1, min(3, 2200 / im.width)); a = im.resize((int(im.width * f), int(im.height * f)), Image.LANCZOS)
    words = ocr(a, 11); g = 1.35; second = ocr(a.resize((int(a.width * g), int(a.height * g)), Image.BICUBIC), 6)
    words = [w for w in words if re.search(r"[\w$€£/|]", w["text"])]
    words += [dict(text="....", conf=100, x0=a_ * f, x1=b_ * f, top=t_ * f, bottom=u_ * f, key=None) for a_, b_, t_, u_ in leaders]
    if len(words) < 3: return [], [issue("UNREADABLE_IMAGE", url, "no readable text was found in the image")]
    # two readings must agree on every number, otherwise the price is left empty
    for w in words:
        if re.search(r"\d", w["text"]):
            cx, cy = (w["x0"] + w["x1"]) / 2 * g, (w["top"] + w["bottom"]) / 2 * g
            hit = [s for s in second if s["x0"] <= cx <= s["x1"] and s["top"] <= cy <= s["bottom"]]
            norm = lambda t: re.sub(r"^[.…_·]+|[.…_·]+$", "", t)
            w["doubt"] = not any(norm(s["text"]) == norm(w["text"]) for s in hit) or w["conf"] < 60
    # glyph height is not steady word to word: size each line by its words with tall letters
    for r in rowify(words):
        tall = [w["bottom"] - w["top"] for w in r if re.search(r"[A-Zbdfhklt]", w["text"]) and not re.search(r"[gjpqy,$()Q]", w["text"])]
        s = st.median(tall) if tall else st.median(w["bottom"] - w["top"] for w in r) * .85
        for w in r: w["size"], w["bold"] = s, False
    items, issues = finish([(page, words, a.width)], url, True)
    for i in items: i["flags"].append("READ_FROM_IMAGE")
    return items, issues
