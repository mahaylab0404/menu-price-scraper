"""HTML -> items. Works from page structure, not from selectors written for one site."""
import json, re
import html5lib
from bs4 import BeautifulSoup, NavigableString, Comment, Tag
from .prices import clean, find, is_size, is_addon, is_non_item, split_line, SEP, MARKET_I, PRICE_HEAD, NAME_HEAD, NOT_ITEM, amount
from .model import join_options, Item, issue, stated_currency, no_price, AVAIL

HEAD = ["h1", "h2", "h3", "h4", "h5", "h6"]
INLINE = {"em", "i", "a", "u", "sup", "sub", "small", "abbr", "mark", "font", "wbr"}
HARD = {"li", "tr", "article", "td", "th"}
SKIP = {"script", "style", "template", "noscript", "svg", "head", "select", "button", "iframe"}
CHROME = {"nav", "footer", "aside"}


def cls(e): return " ".join(e.get("class") or []) + " " + (e.get("id") or "") + " " + (e.get("itemprop") or "" if isinstance(e.get("itemprop"), str) else "")
def sig(e): return (e.name, tuple(sorted(e.get("class") or [])))
def name_like(e): return e.name in ("h3", "h4", "h5", "h6", "dt") or e.name == "summary" and e.get("data-item-name") == "1" or bool(re.search(r"(?<![a-z])(name|title|item-?title|dish)(?![a-z])", cls(e), re.I))
def hidden(e):
    st = re.sub(r"\s", "", e.get("style") or "").lower()
    return e.name in SKIP or e.has_attr("hidden") or e.get("aria-hidden") == "true" and not e.get_text(strip=True) or "display:none" in st or "visibility:hidden" in st


def path(e):
    out = []
    while e is not None and e.name not in ("[document]", "html"):
        n = e.name
        if e.get("id"): out.append(f"{n}#{e['id']}"); break
        same = [x for x in e.parent.find_all(e.name, recursive=False)] if e.parent else [e]
        out.append(n if len(same) == 1 else f"{n}:nth-of-type({[id(x) for x in same].index(id(e)) + 1})"); e = e.parent
    return " > ".join(reversed(out))


def chunks(root, stop=lambda e: False):
    """Visible text as (text, element, in_strike). Inline markup is joined; blocks, spans and <br> split."""
    out, buf = [], []
    def flush():
        t = clean("".join(x[0] for x in buf))
        if t: out.append((t, buf[0][1], False))
        buf.clear()
    def walk(e):
        for c in e.children:
            if isinstance(c, Comment): continue
            if isinstance(c, NavigableString):
                if type(c) is NavigableString: 
                    if c.strip() or buf: buf.append((str(c), e))
            elif isinstance(c, Tag):
                if hidden(c) or stop(c): flush(); continue
                if c.name == "br": flush(); continue
                if c.name in ("del", "s", "strike"):
                    flush(); t = clean(c.get_text(" "))
                    if t: out.append((t, c, True))
                    continue
                if c.name in INLINE:
                    if c.name == "sup": buf.append((" ", c))
                    # an inline tag holding a price is its own chunk
                    if find(c.get_text()) and not find("".join(x[0] for x in buf)): flush(); walk(c); flush()
                    else: walk(c)
                else: flush(); walk(c); flush()
    walk(root); flush()
    return out


def price_chunks(e): return [c for c in chunks(e) if not c[2] and (find(c[0]) or MARKET_I.search(c[0]) and len(c[0]) < 40)]


NOTE = re.compile(r"(?i)\b(served|available|until|before|after|only|daily|weekdays?|weekends?|includes?|excludes?|subject to|minimum)\b|\d\s?[ap]\.?m\b|\s=\s")


def notes_before(tb, seen=None):
    """Short conditions printed right above a list, such as "Breakfast served until 10 a.m.", apply to every row of it."""
    out = []
    for e in tb.previous_siblings:
        if isinstance(e, NavigableString):
            if e.strip() and not isinstance(e, Comment): break
            continue
        t = clean(e.get_text(" "))
        if e.name == "hr" or not t: continue
        if e.name not in ("p", "div", "small", "em") or len(t) > 140 or not NOTE.search(t) or find(t): break
        out.append(t)
        if seen is not None: seen |= {id(e)} | {id(x) for x in e.find_all(True)}
    return " | ".join(reversed(out)) or None


def section_of(el, inside, fallback=None):
    for h in el.find_all_previous(HEAD + ["caption", "legend", "summary", "dt"]):
        if h.name == "dt":                                    # an open-and-close list: the title of the panel this sits in
            dd = h.find_next_sibling(["dt", "dd"])
            if dd is None or dd.name != "dd" or not any(p is dd for p in el.parents) or id(h) in inside and not dd.find("table"): continue
        if id(h) in inside or hidden(h): continue
        if h.name == "summary" and (h.get("data-item-name") or not any(p is h.parent for p in el.parents)): continue      # only names what is folded inside it
        if h.name == "h1": return fallback
        box = h.parent                                       # a heading over its own block of text, closed before this list starts, is about that text
        if box.name in ("div", "section", "article", "aside") and not any(p is box for p in el.parents) and not find(box.get_text(" ")):
            after = [c for c in chunks(box) if c[1] is not h and not any(p is h for p in c[1].parents)]
            if len(after) >= 3: return fallback
        t = clean(h.get_text(" "))
        if t and re.search(r"[.]$", t) and len(t.split()) > 6: continue      # a sentence set as a heading is not a title
        if t: return t
    return fallback


def item_folds(body):
    """Fold-out boxes: does the clickable title name one item, or a whole section? Decided by the boxes next to it:
    if a neighbour holds nothing but its own price, the titles are item names, and names inside a box are its options."""
    out, seen = set(), set()
    def inner(d): return [c for c in chunks(d, stop=lambda e: e.name == "summary") if not c[2]]
    def simple(d): return d.find("summary", recursive=False) and not d.find(["li", "tr", "article", "details"] + HEAD)
    def bare(t): return bool(find(t)) and (not split_line(t)[0] or is_size(split_line(t)[0]))
    for d in body.find_all("details"):
        if id(d) in seen: continue
        group = d.parent.find_all("details", recursive=False); seen |= {id(x) for x in group}
        def alone(x):
            cs = inner(x)
            return simple(x) and not x.find(["dt", "strong", "b"]) and cs and bare(cs[0][0]) and sum(bool(find(c[0])) for c in cs) == 1
        if not any(alone(x) for x in group): continue
        for x in group:
            if simple(x) and all(bare(clean(dd.get_text(" "))) for dd in x.find_all("dd")): out.add(id(x)); x.find("summary", recursive=False)["data-item-name"] = "1"
    return out


def extract(data, url, encoding=None):
    text = data.decode(encoding or "utf-8", errors="replace") if isinstance(data, bytes) else data
    soup = BeautifulSoup(text, "html5lib"); body = soup.body
    items, issues, used, noted, note_ids = [], [], set(), [], set(); folds = item_folds(body)
    ld = jsonld(soup, url, issues)
    page_text = clean(" ".join(c[0] for c in chunks(body)))
    currency = stated_currency(page_text)
    if not currency:
        codes = {m.get("content", "").upper() for m in soup.find_all(attrs={"itemprop": "priceCurrency"})} | {o["cur"] for o in ld if o["cur"]}
        codes.discard(""); currency = codes.pop() if len(codes) == 1 else None

    def chrome(e): return any(p.name in CHROME for p in [e, *e.parents])
    def skip_price(t, why): issues.append(issue("PRICE_NOT_A_MENU_ITEM", url, f"{why}: {t!r}", "info", raw=t))

    def build(cs, loc, section):
        it = Item(section, loc, url); prev_price = False; box = loc_el[0].parent if loc_el[0].name == "li" else loc_el[0]; it.note = notes_before(box, note_ids) if box is not body else None; noted.extend([it.note] if it.note else []); it.addon_item = id(loc_el[0]) in addon_boxes
        # name first: a name-like element wins over reading order
        nm = next((c for c in cs if not c[2] and any(name_like(x) or x.name in ("strong", "b") for x in [c[1], *c[1].parents][:3]) and not find(c[0]) and not is_size(c[0])), None)
        if nm: it.feed(nm[0], "name")
        bare = lambda c: not c[2] and find(c[0]) and split_line(c[0])[1] and not split_line(c[0])[0]
        short = lambda c: not c[2] and not find(c[0]) and c is not nm and len(c[0].strip(SEP).split()) <= 3 and re.search(r"\w", c[0])
        if nm and sum(1 for c in cs if bare(c)) >= 2 and all(i and short(cs[i - 1]) for i, c in enumerate(cs) if bare(c)):      # option, price, option, price
            out = []
            for c in cs:
                if bare(c): c = (f"{out.pop()[0].strip(SEP)} {c[0]}", c[1], False)
                out.append(c)
            cs = out
        for c in cs:
            if c is nm: continue
            if c[2]: it.text.append(c[0]); it.flags.append("OLD_PRICE_STRUCK_OUT") if find(c[0]) else it.flags.append("STRUCK_OUT_TEXT"); continue
            t = c[0]; n = len(it.prices)
            if prev_price and re.fullmatch(r"\.?\d{2}", t):
                it.text.append(t); p = it.prices[-1]; p["amount"] = None; p["flags"].append("PRICE_UNREADABLE"); prev_price = False; continue
            if re.search(r"price|cost|rate", cls(c[1]), re.I) and re.fullmatch(r"\d{1,4}", t):
                it.text.append(t); it.prices.append(dict(size=None, amount=amount(t), raw=t, symbol=None, code=None, flags=[])); it.attach(n); prev_price = True; continue
            bad = it.feed(t); it.attach(n); prev_price = len(it.prices) > n and bool(re.fullmatch(r"\D{0,4}\d+", t))
            if bad: issues.append(issue("AMBIGUOUS_TEXT", url, f"{loc}: {bad}", raw=t)); return
        if it.name and (it.name.endswith("?") or (section or "").endswith("?")):                    # a question with an answer that mentions money
            if it.prices or any(find(t) for t in it.text): issues.append(issue("PRICE_IN_EXPLANATION", url, f"{loc}: a price is mentioned in an answer, not listed: {' | '.join(it.text)[:300]!r}", raw=" | ".join(it.text)))
            return
        if not it.name:
            if it.prices: issues.append(issue("PRICE_WITHOUT_NAME", url, f"{loc}: {' | '.join(it.text)!r}", raw=" | ".join(it.text)))
            return
        items.append((order(loc_el[0]), it.done(currency)))

    pos = {id(e): i for i, e in enumerate(body.find_all(True))}
    order = lambda e: pos.get(id(e), 0)
    loc_el = [body]

    # 1. tables
    text_of = lambda r: [" | ".join(x[0] for x in chunks(c) if not x[2]) for c in r.find_all(["td", "th"], recursive=False)]
    bold = lambda c: c.name == "th" or c.find(["strong", "b"]) is not None and clean("".join(x.get_text(" ") for x in c.find_all(["strong", "b"]) if not x.find_parent(["strong", "b"]))).replace(" ", "") == clean(c.get_text(" ")).replace(" ", "")
    def one(r):                                              # a row with words in one cell only
        t = [(c, x) for c, x in zip(r.find_all(["td", "th"], recursive=False), text_of(r)) if x]; return t[0] if len(t) == 1 else None
    OPTION = re.compile(r"(?i)(?:extra |x-?)?(?:small|medium|large|regular|mini|personal)\b")
    def kids_by_group(scope):                                # which row names come back under several titles, such as "Flatbread"
        seen = {}
        for t in scope.find_all("table"):
            g = None
            for r in t.find_all("tr"):
                o = one(r); tx = text_of(r)
                if o and bold(o[0]): g = id(r)
                elif g and tx and tx[0]: seen.setdefault(tx[0].casefold(), set()).add(g)
        return {k for k, v in seen.items() if len(v) > 1}

    for tb in body.find_all("table"):
        if tb.find("table") or chrome(tb) or hidden(tb): continue
        rows = [r for r in tb.find_all("tr") if not hidden(r)]
        if tb.find(["h1", "h2", "h3"]) and len(rows) <= 3: continue                      # a page laid out with a table, not a table of prices
        if not price_chunks(tb) and not any(re.search("price|amount|fee|cost|charge", clean(c.get_text(" ")), re.I) for r in rows[:1] for c in r.find_all(["td", "th"])): continue
        head, section = [], None; note = notes_before(tb, note_ids)
        if note: noted.append(note)
        first = next((r for r in rows if r.get_text(strip=True)), None); fc = [clean(c.get_text(" ")) for c in first.find_all(["td", "th"], recursive=False)] if first else []
        def header(r):
            cs = r.find_all(["td", "th"], recursive=False); f = [clean(c.get_text(" ")) for c in cs]
            return len(f) > 1 and all(c.name == "th" for c in cs) and bool(PRICE_HEAD.fullmatch(f[-1]))
        title_row = len(fc) > 1 and (header(first) or not any(find(t) for t in fc) and bool(PRICE_HEAD.fullmatch(fc[-1]) or NAME_HEAD.fullmatch(fc[0]) and all(c.find(["strong", "b"]) for c in first.find_all("td", recursive=False))))
        default = fc[0] if title_row and not re.fullmatch(r"(?i)(?:menu )?(?:items?|names?|descriptions?|products?|dish(?:es)?|categor(?:y|ies)|types?)\W*", fc[0]) else None
        if default:
            noted.append(default); m = re.match(r"(.{3,60}?)\s*(\(.+\))\W*$", default)      # "Fixed-Fee Orders (these replace the usual prices)"
            if m: default = m[1].strip(); note = " | ".join(x for x in (note, m[2]) if x)
            if find(noted[-1]): skip_price(noted[-1], "in a table heading")
        priced_cols = {i for r in rows for i, c in enumerate(r.find_all(["td", "th"], recursive=False)) if i and find(c.get_text(" ")) and not c.get("colspan", "1") != "1"}
        base_section = clean(tb.caption.get_text(" ")) if tb.caption else section_of(tb, set(), default)
        rep = kids_by_group(tb.find_parent(["dd", "section", "article"]) or tb.parent); entries = []; group = None; parent_note = []
        star = next((clean(e.get_text(" ")) for e in tb.find_all_next(["p", "small", "div"], limit=8) if clean(e.get_text(" ")).startswith("*") and not e.find("table")), None)
        for r in rows:
            used.add(id(r)); cells = [c for c in r.find_all(["td", "th"], recursive=False)]
            tx = text_of(r)
            if not any(tx): continue
            has = any(find(t) for t in tx); solo = one(r)
            if header(r): head = tx; group = None; continue
            if r is first and title_row: head = tx; continue
            if not has and (all(c.name == "th" for c in cells) or r.find_parent("thead")) and len(cells) > 1: head = tx; continue
            if not has and len(tx) > 2 and sum(is_size(t) for t in tx[1:]) >= 2: head = tx; continue
            if not has and solo and (len(cells) == 1 and cells[0].name == "th"): section = solo[1]; group = None; continue
            if not has and solo and len(chunks(solo[0])) == 1 and bold(solo[0]): group = dict(name=solo[1], row=r, notes=[]); noted.append(solo[1]); continue
            if has and solo and bold(solo[0]) and (m := re.match(r"(?:(.{3,40}?)\s+)?((?:make|add|upgrade|sub)\b.*)$", solo[1], re.I)) and is_addon(m[2], find(m[2])[0]):
                if m[1]: group = dict(name=m[1], row=r, notes=[])
                loc_el[0] = r; it = Item(None, path(r), url); k = find(m[2])[0]     # "Salads Make any salad a wrap for $2 more"
                it.name = re.sub(r"(?i)\s+(?:for|is|only)\W*$", "", m[2][:k["start"]].strip()); it.text = [solo[1]]; tl = re.sub(r"(?i)^\W*(?:more|extra)?\W*", "", m[2][k["end"]:]); it.desc = [tl] if tl else []
                it.prices = [dict(size=None, amount=k["amount"], raw=k["raw"], symbol=k["symbol"], code=k["code"], flags=["ADDON_PRICE"])]; entries.append(dict(it=it, r=r, group=group, cont=False, solo=True)); continue
            if not has and solo and (group or entries) and (len(chunks(solo[0])) > 1 or solo[0].find(["em", "i", "sup", "sub", "small"]) or re.search(r"(?i)\bavailable\b|:", solo[1])):
                (group["notes"] if group else parent_note).append(solo[1]); noted.append(solo[1])        # "Sauces available: ..." belongs to what is above it
                if not group: entries[-1]["it"].desc.append(solo[1]); entries[-1]["it"].text.append(solo[1])
                continue
            if not has and len([t for t in tx if t]) == 1 and len(cells) == 1: section = tx[0]; group = None; continue
            loc_el[0] = r
            it = Item(section, path(r), url); fail = None; it.in_cell, it.note = True, note
            colspan = any(int(c.get("colspan") or 1) != 1 if (c.get("colspan") or "1").isdigit() else True for c in cells)
            # several names above each other in one cell, with as many prices above each other in the next
            c0 = [x[0] for x in chunks(cells[0]) if not x[2]]; pc = [[x[0] for x in chunks(c) if find(x[0])] for c in cells[1:]]; pc = [p for p in pc if p]
            if len(pc) == 1 and len(pc[0]) > 1 and len(c0) == len(pc[0]) + 1 and not any(find(x) for x in c0) and all(len(find(x)) == 1 for x in pc[0]) and not any(is_size(h) for h in head):
                it.name, it.text = c0[0].strip(SEP), [*c0, *pc[0]]
                for o, t in zip(c0[1:], pc[0]):
                    _, ps, tail = split_line(t); ps[0]["size"] = o.strip(" *•"); it.prices += ps
                    if "*" in tail and star: it.note = " | ".join(x for x in (note, star) if x); noted.append(star)
                entries.append(dict(it=it, r=r, group=group, cont=False, solo=False)); continue
            for i, c in enumerate(cells):
                h = head[i] if i < len(head) and not colspan else ""
                if i and (is_size(h) or i in priced_cols and len(priced_cols) > 1 and h) and any(find(x) or re.fullmatch(r"\d{1,4}", x) for x in tx) and re.fullmatch(r"[-–—\s]*|n/?a", tx[i], re.I):
                    if tx[i]: it.text.append(tx[i])
                    it.prices.append(no_price(h.strip(SEP + "()"), tx[i])); continue
                for t, el, struck in chunks(c):
                    if struck: it.text.append(t); it.flags.append("OLD_PRICE_STRUCK_OUT"); continue
                    n = len(it.prices)
                    if i and re.fullmatch(r"\d{1,4}", t) and (is_size(h) or re.search("price|cost|rate|fee|amount", h, re.I)):
                        it.text.append(t); it.prices.append(dict(size=None, amount=amount(t), raw=t, symbol=None, code=None, flags=[]))
                    elif i and re.fullmatch(r"[-–—\s]+|n/?a", t, re.I): it.text.append(t); continue
                    elif i == 0 and it.name is None and len(cells) > 1 and tx[-1] and find(tx[-1]) and find(t): it.text.append(t); it.name = t      # a price quoted inside the name; the real one has its own cell
                    else: fail = it.feed(t, "name" if i == 0 and it.name is None else None) or fail
                    it.attach(n)
                    for p in it.prices[n:]:
                        if p["size"] is None and h and (is_size(h) or sum(bool(find(x)) for x in tx) > 1 and i) and not tx[0] == t: p["size"] = h.strip(SEP + "()") if not (find(tx[0]) and i == len(cells) - 1 and len(priced_cols) == 1) else None
            if "*" in " ".join(tx) and star and not it.note: it.note = star; noted.append(star)
            if fail: issues.append(issue("AMBIGUOUS_TEXT", url, f"{path(r)}: {fail}", raw=" | ".join(tx)))
            elif it.name: entries.append(dict(it=it, r=r, group=group, cont=len(cells) > 2 and not tx[0], solo=False))
            elif it.prices: issues.append(issue("PRICE_WITHOUT_NAME", url, f"{path(r)}: {tx}", raw=" | ".join(tx)))
        # put options under the thing they belong to
        out, i = [], 0
        def own(e): return e["it"].section or base_section
        extra = lambda e: bool(re.match(r"(?i)(additional|extra|add|make)\b", e["it"].name)) or any("ADDON_PRICE" in p["flags"] for p in e["it"].prices)
        for g in {id(e["group"]): e["group"] for e in entries if e["group"]}.values():
            ks = [e for e in entries if e["group"] is g and not extra(e)]; g["kids"] = ks
            g["variant"] = bool(ks) and all(is_size(e["it"].name) or OPTION.match(e["it"].name) or e["it"].name.casefold() in rep for e in ks)
        done_groups = set()
        for e in entries:
            it, g = e["it"], e["group"]
            if g and g["variant"] and e in g["kids"]:
                if id(g) in done_groups: continue
                noted.append(own(e) or "")
                done_groups.add(id(g)); b = Item(own(e), path(g["row"]), url); b.name = g["name"]; b.text = [g["name"]]; b.note = it.note
                join_options(b, [k["it"] for k in g["kids"]]); b.desc += g["notes"]; b.text += g["notes"]; out.append((order(g["row"]), b)); continue
            if g and not g["variant"]:
                it.outer = own(e); it.section = g["name"]; noted.append(it.outer or '')
                if g["notes"]: it.note = " | ".join(x for x in [it.note, *g["notes"]] if x)
            else: it.section = own(e)
            if g and extra(e):
                for p in it.prices:
                    if "ADDON_PRICE" not in p["flags"]: p["flags"].append("ADDON_PRICE")
            prev = out[-1][1] if out else None
            dash = re.match(r"\s*(?:-{2,}|–\s|—\s)\s*(.+)", it.name)
            same = prev is not None and prev.section == it.section and it.name.casefold() == prev.name.casefold() and it.desc and it.desc != prev.desc and [p["size"] for p in prev.prices][-1:] != [" ".join(it.desc)] and len(it.prices) == 1 and it.prices[0]["size"] is None and prev.prices and (getattr(prev, "opts", False) or bool(prev.desc))
            if prev is not None and prev.section == it.section and (e["cont"] or dash or same):
                if not getattr(prev, "opts", False) and len(prev.prices) == 1 and prev.prices[0]["size"] is None and not dash and prev.desc: prev.prices[0]["size"] = " ".join(prev.desc); prev.desc = []
                prev.opts = True
                if dash: it.name = dash[1]
                elif same: it.name, it.desc = " ".join(it.desc), []
                if dash and len(prev.prices) == 1: prev.flags.append("BASE_PRICE_FIRST")
                join_options(prev, [it]); continue
            out.append((order(e["r"]), it))
        items += [(o, it.done(currency)) for o, it in out]
        for x in tb.find_all(True): used.add(id(x))

    # 2. everything else, starting from each price
    def is_text_name(t): return not find(t) and not is_size(t) and not AVAIL.fullmatch(t) and not MARKET_I.fullmatch(t) and bool(re.search(r"\w", t.strip(SEP)))
    boxes, box_ids, addons, size_names = [], set(), [], set()
    for t, el, struck in chunks(body):
        toks = find(t); cls_bare = re.search(r"price", cls(el), re.I) and re.fullmatch(r"\d{1,4}", t)
        if struck or not (toks or cls_bare or MARKET_I.search(t) and len(t) < 40) or id(el) in used: continue
        if chrome(el): skip_price(t, "in page header, footer or side area"); continue
        if toks and all(is_addon(t, k) for k in toks): el_add = True
        else: el_add = False
        m = el
        while m is not body:
            if m.name in ("dd", "dt"): m = m.parent; continue
            cs = [c for c in chunks(m) if not c[2]]
            named = any(is_text_name(c[0]) for c in cs) or any(split_line(c[0])[0] and not is_size(split_line(c[0])[0]) for c in cs if find(c[0]))
            if named and not (m.name in INLINE | {"span", "b", "strong"} and m.parent is not body and m is el and m.name not in HARD): break
            m = m.parent
        p = m.parent                                         # a price inside a sentence, in a card whose own price stands alone
        if m is not body and m.name not in HARD and p is not body and not any(name_like(x) for x in [m, *m.find_all(True)]) and len([x for x in p.find_all(True) if name_like(x)]) == 1 \
                and not p.find(["h1", "h2"]) and any(not split_line(c[0])[0] for c in price_chunks(p)): m = p
        while m is not body and m.name not in HARD and not any(name_like(x) or x.name in ("strong", "b") for x in [m, *m.find_all(True)]):
            p = m.parent
            if p is body or len(price_chunks(p)) != len(price_chunks(m)): break
            if any(name_like(x) or x.name in ("strong", "b") for x in p.find_all(True)) and not p.find(["h1", "h2"]): m = p; break
            m2 = p
            if m2.find(["h1", "h2"]): break
            m = m2
        m = next((a for a in [m, *m.parents] if id(a) in folds), m)
        li = next((a for a in [el, *el.parents] if a.name == "li"), None)
        if li is not None and li.parent.find_parent("li") is None and li is not m and any(p is m for p in li.parents):      # "Bottle - £2.60" next to "Water - £1.95"
            sib = [x for x in li.parent.find_all("li", recursive=False) if x is not li]
            nm = split_line(clean(li.get_text(" ")))
            if nm[1] and len(nm[1]) == 1 and nm[1][0]["size"] and any(split_line(clean(x.get_text(" ")))[1] and split_line(clean(x.get_text(" ")))[0] and not x.find("li") for x in sib): m = li; size_names.add(id(li))
        if id(m) in box_ids: continue
        if el_add: addons.append((t, el)); continue
        box_ids.add(id(m)); boxes.append(m)

    # a box that sits inside another box, where the outer one is a repeated card, is markup left open: keep own text only
    sigs = {}
    for b in boxes: sigs.setdefault(sig(b), []).append(b)
    all_boxes = list(boxes)
    for (tag, classes), bs in sigs.items():
        for b in bs:                                         # siblings that look the same but carry no price
            if b is body: continue
            cand = b.parent.find_all(tag, recursive=False) if not classes else body.find_all(lambda e: sig(e) == (tag, classes))
            for c in cand:
                if id(c) in box_ids or id(c) in used or hidden(c) or chrome(c) or sig(c) != (tag, classes): continue
                if any(id(x) in box_ids for x in c.find_all(True)) or any(id(x) in box_ids for x in c.parents): continue
                if not classes and tag not in ("li", "article", "tr") and id(c) not in folds:
                    st = c.find(["strong", "b"])             # plain paragraphs: only one that opens with a bold name is an item
                    if not (st and b.find(["strong", "b"]) and clean(c.get_text(" ")).startswith(clean(st.get_text(" ")))): continue
                box_ids.add(id(c)); all_boxes.append(c)
    # a list inside a list: "Jacket Potatoes" holds its own priced fillings, so those are options of it
    nested_lists, inner_section = {}, {}
    for b in list(all_boxes):
        up = b.parent.find_parent("li") if b.name == "li" else None
        if up is None or id(up) in box_ids: continue
        t = [c[0] for c in chunks(up, stop=lambda e: e.name in ("ul", "ol")) if not c[2]]
        if not t or find(" ".join(t)): continue
        sib = [x for x in up.parent.find_all("li", recursive=False) if x is not up]
        if any(find(" ".join(c[0] for c in chunks(x, stop=lambda e: e.name in ("ul", "ol")))) for x in sib): nested_lists.setdefault(id(up), (up, t, []))[2].append(b)
        else: inner_section[id(b)] = t[0]; noted.append(t[0])
    addon_boxes = set()
    for t, el in addons:
        if any(id(a) in box_ids for a in [el, *el.parents]): continue
        own = next((a for a in [el, *el.parents] if a.name in ("li", "tr", "article")), None)
        if own is None:                                      # "Oat milk | +$0.80" in a plain row: the smallest box holding a name and only this price
            own = next((a for a in [el, *el.parents] if a is not body and any(is_text_name(c[0]) or find(c[0]) and split_line(c[0])[0].strip(" +") for c in chunks(a) if not c[2])), None)
            if own is not None and (own.find(HEAD) or own.name in ("body", "main", "section")): own = None
        if own is not None and len(price_chunks(own)) == 1: box_ids.add(id(own)); all_boxes.append(own); addon_boxes.add(id(own))
        else: issues.append(issue("PRICE_WITHOUT_NAME", url, f"add-on price outside an item: {t!r}", raw=t))
    all_boxes.sort(key=order)
    # headings that name an item must never be taken for a section title
    item_heads = set()
    for b in all_boxes:
        hs = [h for h in b.find_all(HEAD[1:] + ["dt"]) if not hidden(h)] + ([b] if b.name in HEAD else [])
        if hs:
            d = max(9 if h.name == "dt" else int(h.name[1]) for h in hs)
            item_heads |= {id(h) for h in hs if (9 if h.name == "dt" else int(h.name[1])) == d}

    inside0 = lambda b: {id(x) for x in b.find_all(True)} | {id(b)} | item_heads
    follow = {}                                              # plain text right after an item paragraph belongs to it
    ids = {id(b) for b in all_boxes}
    for b in all_boxes:
        if b.name in ("p", "div") and b.find(["strong", "b"]) and not b.get("class"):
            n = b.find_next_sibling()
            if n is not None and n.name == b.name and id(n) not in ids and not n.find(["strong", "b"] + HEAD) and not hidden(n) and not find(n.get_text(" ")): follow[id(b)] = chunks(n)

    for up, t, bs in nested_lists.values():
        for b in bs: all_boxes.remove(b)
        loc_el[0] = up; it = Item(section_of(up, {id(x) for x in up.find_all(True)} | item_heads), path(up), url); it.note = notes_before(up.parent, note_ids); it.name = t[0].strip(SEP); it.text = [t[0]]; it.desc = t[1:]; it.text += t[1:]; kids = []
        for b in bs:
            k = Item(None, path(b), url); bad = None
            for c in chunks(b):
                if not c[2]: n = len(k.prices); bad = k.feed(c[0]) or bad; k.attach(n)
            if bad or not k.name: issues.append(issue("AMBIGUOUS_TEXT", url, f"{path(b)}: {bad or 'no name'}", raw=clean(b.get_text(" "))))
            else: kids.append(k)
        if kids: join_options(it, kids); items.append((order(up), it.done(currency)))
    for b in all_boxes:
        nested = {id(x) for x in all_boxes if x is not b and any(p is b for p in x.parents)}
        cs = chunks(b, stop=lambda e: id(e) in nested)
        cs = [c for c in cs if id(c[1]) not in used]
        cs += follow.get(id(b), [])
        loc_el[0] = b
        priced = [c for c in cs if not c[2] and find(c[0]) and not all(is_addon(c[0], k) for k in find(c[0]))]
        if len(cs) == 1 and priced and not any(name_like(x) for x in [b, *b.find_all(True)]) and is_non_item(cs[0][0], find(cs[0][0])[0]):
            if NOT_ITEM.search(cs[0][0]) or len(cs[0][0].split()) < 8: skip_price(cs[0][0], "reads like a fee, offer or minimum")
            else: issues.append(issue("PRICE_IN_EXPLANATION", url, f"a price is mentioned in a sentence, not listed: {cs[0][0]!r}", raw=cs[0][0]))
            continue
        heads = [c for c in cs if any(x.name in HEAD[1:] + ["dt"] for x in [c[1], *c[1].parents][:3])]
        lv = {}
        for c in heads:
            h = next(x for x in [c[1], *c[1].parents][:3] if x.name in HEAD[1:] + ["dt"]); lv.setdefault(h.name, []).append(c)
        deep = max((k for k, v in lv.items()), key=lambda k: 9 if k == "dt" else int(k[1]), default=None)
        if id(b) in size_names:
            nm = split_line(cs[0][0]); it = Item(section_of(b, inside0(b)), path(b), url); it.name = nm[1][0]["size"]; nm[1][0]["size"] = None; it.prices = nm[1]; it.text = [c[0] for c in cs]; items.append((order(b), it.done(currency))); continue
        if b.name == "li" and len(cs) == 1 and not priced and re.search(r"[a-z]\.$", cs[0][0]) and not any(re.search(r"[a-z]\.$", clean(x.get_text(" "))) for x in b.parent.find_all("li", recursive=False) if x is not b and find(x.get_text(" "))):
            issues.append(issue("NOTE_NOT_USED", url, f"{path(b)}: reads like a remark, not an item: {cs[0][0]!r}", "warning", raw=cs[0][0])); continue
        lines = [c for c in priced if split_line(c[0])[0] and not is_size(split_line(c[0])[0])]
        inside = {id(x) for x in b.find_all(True)} | {id(b)} | item_heads
        if deep and len(lv[deep]) >= 2 and id(b) not in folds:                       # flat list: heading, text, price, heading, text, price
            section, cur, groups = section_of(b, inside), None, []
            for c in cs:
                hn = next((k for k, v in lv.items() if any(c is x for x in v)), None)
                if hn == deep: cur = [c]; groups.append((section, cur))
                elif hn: section, cur = c[0], None
                elif cur is not None: cur.append(c)
                elif find(c[0]): issues.append(issue("PRICE_WITHOUT_NAME", url, f"{path(c[1])}: {c[0]!r}", raw=c[0]))
            for sec, g in groups:
                loc_el[0] = g[0][1]; build(g, path(g[0][1]), sec)
        elif len(lines) >= 2 and not heads and id(b) not in folds:                   # one block of text with an item per line
            section, cur = section_of(b, inside), None
            for c in cs:
                if c in lines: cur = [c]; loc_el[0] = c[1]; build(cur, path(c[1]) + f" (line {cs.index(c) + 1})", section)
                elif c[2]: continue
                elif find(c[0]): issues.append(issue("PRICE_WITHOUT_NAME", url, f"{path(c[1])}: {c[0]!r}", raw=c[0]))
                else: issues.append(issue("UNCLEAR_LINE", url, f"could be a heading, a description or an item with no price: {c[0]!r}", raw=c[0]))
        else:
            if b is body or len([c for c in cs if is_text_name(c[0])]) > 6 and len(priced) > 2 or (len(heads) == 1 and lv.get("h2") and len(priced) > 2 and not all(is_size(split_line(c[0])[0] or "x") or c for c in priced)):
                for c in priced: issues.append(issue("LAYOUT_NOT_UNDERSTOOD", url, f"could not tell which name this price belongs to: {c[0]!r}", raw=c[0]))
                if not priced: issues.append(issue("LAYOUT_NOT_UNDERSTOOD", url, path(b)))
                continue
            loose = [c for c in priced if not split_line(c[0])[0]]
            names = [c for c in cs if not c[2] and is_text_name(c[0])]
            if len(loose) > 1 and not any(is_size(c[0]) for c in cs) and len(names) > 2 and not heads and not b.find(["strong", "b"]) and not any(name_like(x) for x in b.find_all(True)):
                for c in priced: issues.append(issue("LAYOUT_NOT_UNDERSTOOD", url, f"could not tell which name this price belongs to: {c[0]!r}", raw=c[0]))
                continue
            build(cs, path(b), inner_section.get(id(b)) or section_of(b, inside))
    items.sort(key=lambda x: x[0]); at = [o for o, _ in items]; items = [i for _, i in items]

    # nothing between the first and last item may be dropped without a word
    if items:
        sq = lambda t: re.sub(r"\W+", "", t).casefold()
        known = sq(" ".join([i["evidence"]["text"] for i in items] + [i["section"] or "" for i in items] + [x.get("raw") or "" for x in issues] + noted))
        for t, el, struck in chunks(body):
            if not at[0] <= order(el) or chrome(el) or el.name == "th" or el.find_parent("thead") or not sq(t) or id(el) in note_ids or sq(t) in known and not (NOTE.search(t) and re.search(r"\d\s?[ap]\.?m\b", t) and sq(t) in sq(" ".join(i["section_note"] or "" for i in items))): continue
            short = len(t.split()) <= 6 and not re.search(r"[.!?]$", t) and any(p.name not in ("h1", "h2") for p in [el]) and order(el) <= at[-1]
            if find(t): issues.append(issue("PRICE_NOT_USED", url, f"{path(el)}: a price in text that no item uses: {t!r}", raw=t)); continue
            issues.append(issue("UNCLEAR_LINE" if short else "NOTE_NOT_USED", url, f"{path(el)}: text not used in any item: {t!r}", "error" if short else "warning", raw=t))

    # 3. structured data is a cross-check, and the fallback when the page shows nothing
    if ld and not items:
        for o in ld:
            it = Item(o["section"], o["loc"], url); it.name = o["name"]; it.text = [o["text"]]; it.desc = [o["desc"]] if o["desc"] else []
            if o["price"] is not None: it.prices = [dict(size=None, amount=amount(o["price"]) or (amount(o["price"] + "0") if re.fullmatch(r"\d+\.\d", o["price"]) else None), raw=o["price"], symbol=None, code=o["cur"], flags=[])]
            it.flags.append("FROM_STRUCTURED_DATA"); items.append(it.done(currency))
        issues.append(issue("NOT_VISIBLE_ON_PAGE", url, "items came from the page's structured data, not from visible text"))
    elif ld:
        by = {}
        for i in items: by.setdefault(i["name"].casefold(), []).append(i)
        for o in ld:
            got = by.get(o["name"].casefold())
            if not got: issues.append(issue("ITEM_ONLY_IN_STRUCTURED_DATA", url, f"{o['name']!r} is in the page's structured data but not in the visible items"))
            elif o["price"] is not None and re.fullmatch(r"\d+(\.\d+)?", o["price"]) and not any(p["amount"] and float(p["amount"]) == float(o["price"]) for g in got for p in g["prices"]):
                got[0]["flags"].append("PRICE_CONFLICT"); issues.append(issue("PRICE_CONFLICT", url, f"{o['name']!r}: page shows {[p['raw'] for p in got[0]['prices']]}, structured data says {o['price']}"))
    if not items and body.find_all("script") + soup.find_all("script") and len(page_text) < 200:
        issues.append(issue("NEEDS_BROWSER", url, "the page builds its content with JavaScript; no menu text in the HTML"))
    return items, issues


def jsonld(soup, url, issues):
    out = []
    def walk(n, sec, loc):
        if isinstance(n, list): [walk(x, sec, f"{loc}[{i}]") for i, x in enumerate(n)]
        elif isinstance(n, dict):
            ty = n.get("@type"); ty = ty if isinstance(ty, list) else [ty]
            if "MenuSection" in ty: sec = n.get("name")
            if "MenuItem" in ty and n.get("name"):
                of = n.get("offers"); of = of[0] if isinstance(of, list) and len(of) == 1 else of
                pr = str(of["price"]) if isinstance(of, dict) and of.get("price") not in (None, "") else None
                out.append(dict(section=sec, name=clean(str(n["name"])), desc=n.get("description"), price=pr, cur=of.get("priceCurrency") if isinstance(of, dict) else None, loc=loc, text=json.dumps(n, ensure_ascii=False)))
            for k, v in n.items():
                if isinstance(v, (dict, list)) and k != "offers": walk(v, sec, f"{loc}.{k}")
    for i, s in enumerate(soup.find_all("script", type="application/ld+json")):
        try: walk(json.loads(s.string or ""), None, f"json-ld[{i}]")
        except ValueError: issues.append(issue("BAD_STRUCTURED_DATA", url, "structured data on the page is not valid JSON", "warning"))
    return out
