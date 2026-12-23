"""Shared item assembly. Every item is built from chunks of source text; nothing else can add a value."""
import hashlib, re
from .prices import (clean, find, split_line, is_size, is_addon, is_non_item, SEP, MARKET, MARKET_I)

AVAIL = re.compile(r"\(?\b(sold[ -]?out(?: today)?|out of stock|currently unavailable|temporarily unavailable|not available(?: today)?|unavailable|back soon|coming soon|in stock|available today|available now)\b\)?", re.I)
CURRENCY = [("CAD", r"\bCAD\b|canadian dollars?"), ("USD", r"\bUSD\b|\bU\.?S\.? dollars?"), ("AUD", r"\bAUD\b|australian dollars?"),
            ("EUR", r"\bEUR\b|\beuros?\b"), ("GBP", r"\bGBP\b|pounds? sterling"), ("MXN", r"\bMXN\b|mexican pesos?")]


def issue(code, url, detail, severity="error", raw=None):
    d = dict(code=code, severity=severity, source_url=url, detail=detail)
    if raw: d["raw"] = raw
    return d


def stated_currency(text):
    hits = {c for c, p in CURRENCY if re.search(rf"(?:prices?|currency|all amounts|menu)[^.\n]{{0,40}}(?:{p})|(?:{p})[^.\n]{{0,20}}prices?", text, re.I)}
    if not hits: hits = set(re.findall(r"(?<![\w$])(?:USD|CAD|AUD|EUR|GBP|MXN|NZD)(?!\w)", text))      # a code standing on its own, as in "Dinner | CAD"
    return hits.pop() if len(hits) == 1 else None


def split_dash(name):
    """'Fish Basket - cod, slaw' -> name and description, only at a dash with spaces around it."""
    m = re.match(r"(.{2,}?)\s+[-–—]\s+(.{3,})$", name)
    return (m[1].strip(SEP), m[2].strip(SEP)) if m else (name, None)


def stands_alone(t, a):
    """'Smoked mushroom. Sold out. $14' states availability; 'never sold out of flavor' does not."""
    b, c = t[:a.start()].rstrip(), t[a.end():].lstrip()
    return a[0].startswith("(") or (not b or b[-1] in ".!?;:,-–—|·…*(") and (not c or c[0] in ".!?;:,-–—|·$€£*)" or bool(find(c)) and find(c)[0]["start"] == 0) or not c.strip(".!*") and bool(find(b)) and find(b)[-1]["end"] == len(b)


def cut(t, a):
    b, c = t[:a.start()].rstrip(), t[a.end():].lstrip()
    if a[0].startswith("(") is False: c = c.lstrip(".!; ,|·-–—") if not b or b[-1] in ".!?;,-–—|·" else c
    return clean(b.rstrip("-–—|·*,; ") + " " + c)


GENERIC_SIZE = re.compile(r"(?i)each|prices?|cost|rate|amount|fee|total|usd|cad|eur|gbp|aud|nzd|[$€£]")


def no_price(size, raw):
    """A size the source names but gives no price for: kept as an explicit gap, never dropped."""
    return dict(size=size, amount=None, raw=raw or None, symbol=None, code=None, flags=["SIZE_WITHOUT_PRICE"])


FREE = re.compile(r"(?i)\W*(free(?: of charge)?|no charge|complimentary)\W*")
PER = re.compile(r"(?i)per\s+[a-z]+(?:\s[a-z]+){0,2}")
INNER = re.compile(r"\(([^()]*)\)")


def join_options(base, kids, section=None):
    """Rows that only make sense under a parent ("Dozen" under "Boneless Wings") become its options, never items of their own."""
    for k in kids:
        for p in k.prices or [dict(no_price(None, None))]:
            p["size"] = " ".join(x for x in (k.name, p["size"]) if x); p["unit"] = p.get("unit") or k.unit; base.prices.append(p)
        base.desc += k.desc; base.text += k.text; base.flags += k.flags; base.avail = base.avail or k.avail
    return base


class Item:
    def __init__(s, section, loc, url):
        s.section, s.loc, s.url = section, loc, url
        s.extra = []; s.name, s.desc, s.prices, s.avail, s.flags, s.text, s.held = None, [], [], None, [], [], []

    def feed(s, text, role=None):
        """Add one chunk of source text. Returns a problem string, or None."""
        text = clean(text)
        if not re.search(r"[\w$€£]", text):
            if text: s.text.append(text)
            return
        s.text.append(text)
        if s.in_cell and s.name:
            if PER.fullmatch(text): s.unit = text[3:].strip().lower(); return
            if FREE.fullmatch(text) and not s.prices:
                s.prices.append(dict(size=None, amount="0.00", raw=text, symbol=None, code=None, flags=["FREE"])); return
            k = find(text)
            if len(k) == 1 and re.fullmatch(r"(?i)\W*(?:min(?:imum)?\W*)?", text[:k[0]["start"]]) and re.search(r"(?i)\bmin(?:imum)?\b", text) and re.fullmatch(r"(?i)\W*(?:min(?:imum)?\W*)?", text[k[0]["end"]:]):
                s.prices.append(dict(size=None, amount=k[0]["amount"], raw=k[0]["raw"], symbol=k[0]["symbol"], code=k[0]["code"], flags=["PRICE_MINIMUM"])); return
        for m in INNER.finditer(text):                           # "Nachos: £5.40 (add bacon: 50 pence)"
            k = find(m[1])
            if len(k) == 1 and is_addon(m[1], k[0]) and find(text[:m.start()]):
                s.extra.append(dict(size=clean(m[1][:k[0]["start"]]).strip(SEP + "+"), amount=k[0]["amount"], raw=k[0]["raw"], symbol=k[0]["symbol"], code=k[0]["code"], flags=["ADDON_PRICE"])); text = clean(text[:m.start()] + text[m.end():]); break
        a = AVAIL.search(text)
        if a and stands_alone(text, a):
            if not s.avail: s.avail = a[0].strip("()")
            text = cut(text, a)
            if not text.strip(SEP + "()!"): return
        if s.name and not s.prices and len(find(text)) == 1:     # "99 sites. $35 per night. Water and tables." under its own heading
            parts = re.split(r"(?<=[.!?])\s+(?=[A-Z$€£\d])", text)
            if len(parts) > 1:
                i = next(i for i, x in enumerate(parts) if find(x)); k = find(parts[i]); nm, pr, tl = split_line(parts[i], k)
                if pr and not re.search(r"\w", nm + tl): s.prices += pr; s.desc.append(" ".join(parts[:i] + parts[i + 1:])); return
        toks = find(text)
        if toks and s.addon_item and all(is_addon(text, t) for t in toks):
            name, prices, tail = split_line(text, toks)
            bare = name.strip(" +")
            if len(prices or []) == 1 and (bare and s.name is None or not bare and s.name and not s.prices):
                s.name = s.name or bare; prices[0]["flags"].append("ADDON_PRICE"); s.prices += prices
                if re.search(r"\w", tail): s.desc.append(tail)
                return
        if toks and s.in_cell and s.name and not s.prices and len(toks) == 1 and re.fullmatch(r"(?i)\W*(?:add|extra|plus|additional)?\W*", text[:toks[0]["start"]]) and is_addon(text, toks[0]):
            _, prices, tail = split_line(text, toks)             # a price cell that says "add $16.25"
            prices[0]["flags"].append("ADDON_PRICE"); s.prices += prices
            if re.search(r"\w", tail): s.desc.append(tail)
            return
        if toks and all(is_addon(text, t) for t in toks):
            s.desc.append(text); s.flags.append("ADDON_IN_DESCRIPTION"); return
        if toks and is_non_item(text, dict(toks[0], named=s.name)):
            s.desc.append(text); s.flags.append("OTHER_PRICE_IN_DESCRIPTION"); return
        if toks:
            name, prices, tail = split_line(text, toks, bool(s.name))
            if s.name and name and len(name.split()) >= 5 and len(prices) == 1:      # a sentence with a price in it: only trusted if nothing better turns up
                s.held.append((text, name, prices)); return
            stop = name and re.match(r"\s*[.!?]", text[text.find(name) + len(name):] if name in text else "")
            if prices is None: return f"several names and prices in one line: {text!r}"
            if name and s._pending(name) is None:
                if s.name is None:
                    s.name, d = split_dash(name)
                    if d: s.desc.append(d)
                elif len(prices) == 1 and prices[0]["size"] is None and len(name.split()) <= 3 and not stop: prices[0]["size"] = name; prices[0]["flags"].append("SIZE_LABEL_UNUSUAL")
                elif not s.prices: s.desc.append(name + ("." if stop else ""))
                else: return f"text next to a second price does not look like a size: {text!r}"
            if tail:
                if not re.search(r"\w", tail): pass
                elif s.name is None: s.name = tail
                else: s.desc.append(tail)
            s.prices += prices; return
        m = MARKET.search(text) or MARKET_I.search(text)
        if m and len(text) < 60:
            rest = clean(text[:m.start()] + " " + text[m.end():]).strip(SEP + "()")
            s.prices.append(dict(size=None, amount=None, raw=m[0], symbol=None, code=None, flags=["PRICE_NOT_LISTED"]))
            if rest: (s.desc.append(rest) if s.name else setattr(s, "name", rest))
            return
        if role != "name" and is_size(text) and s.name:
            un = [p for p in s.prices if p["size"] is None]
            if s.prices and un and un[-1] is s.prices[-1] and not s.size_first: s.prices[-1]["size"] = text.strip(SEP + "()")
            else: s.pend = text.strip(SEP + "()"); s.size_first = True
            return
        if s.name is None: s.name = text.strip(" .…_|")
        else: s.desc.append(text)

    outer = None
    unit, size_first, pend, addon_item, in_cell, note = None, False, None, False, False, None

    def _pending(s, name): return None if not (is_size(name) and s.name) else name

    def attach(s, before):
        """After a price chunk, give it the size label that came just before it."""
        if s.pend and len(s.prices) > before:
            if s.prices[before]["size"] is None: s.prices[before]["size"] = s.pend
            s.pend = None

    def done(s, currency=None):
        if s.pend: s.desc.append(s.pend); s.pend = None
        if s.prices or s.extra: s.prices += s.extra
        for p in s.prices: p["unit"] = p.get("unit") or s.unit
        for text, name, prices in s.held:
            if not s.prices and len(s.held) == 1: s.prices += prices; s.desc.append(name)
            else: s.desc.append(text); s.flags.append("OTHER_PRICE_IN_DESCRIPTION")
        odd = [p for p in s.prices if "SIZE_LABEL_UNUSUAL" in p["flags"]]
        if len(s.prices) == 1 and odd: s.desc.append(odd[0]["size"]); odd[0]["size"] = None; odd[0]["flags"].remove("SIZE_LABEL_UNUSUAL")   # one price: that text describes the item
        flags = list(dict.fromkeys(s.flags + [f for p in s.prices for f in p["flags"] if f != "SIZE_NOT_LABELED"]))
        if "BASE_PRICE_FIRST" not in s.flags and sum("ADDON_PRICE" not in p["flags"] for p in s.prices) > 1 and any(p["size"] is None for p in s.prices): flags.append("SIZE_NOT_LABELED")
        if not s.prices: flags.append("PRICE_MISSING"); s.prices = [dict(size=None, amount=None, raw=None, symbol=None, code=None)]
        syms = {p["symbol"] for p in s.prices if p["symbol"]}; codes = {p["code"] for p in s.prices if p["code"]}
        cur = codes.pop() if len(codes) == 1 else currency
        return dict(id=item_id(s.url, s.section, s.name), section=s.section, parent_section=s.outer, name=s.name, description=clean(" ".join(s.desc)) or None,
                    section_note=s.note, prices=[dict(size=p["size"], amount=p["amount"], unit=p.get("unit"), low=p.get("low") if "PRICE_RANGE" in p.get("flags", []) else None, high=p.get("high") if "PRICE_RANGE" in p.get("flags", []) else None, raw=p["raw"], qualifier="from" if "PRICE_STARTING_AT" in p.get("flags", []) else "add-on" if "ADDON_PRICE" in p.get("flags", []) else "free" if "FREE" in p.get("flags", []) else "minimum" if "PRICE_MINIMUM" in p.get("flags", []) else "range" if "PRICE_RANGE" in p.get("flags", []) else None, evidence=dict(source_url=s.url, location=s.loc, text=p["raw"])) for p in s.prices],
                    currency=cur, currency_symbol=syms.pop() if len(syms) == 1 else None, availability=s.avail,
                    flags=flags, evidence=dict(source_url=s.url, location=s.loc, text=" | ".join(s.text)))


def item_id(url, section, name):
    """Stays the same when price, wording, order or layout change."""
    n = lambda t: re.sub(r"\W+", " ", (t or "").casefold()).strip()
    return hashlib.sha256("|".join([url, n(section), n(name)]).encode()).hexdigest()[:16]


def merge_duplicates(items):
    out, seen, names = [], {}, {}
    for it in items:
        low = lambda v: (v or "").casefold()
        where = low(it["section"]) or it["evidence"]["location"].split(" > tbody")[0] * (" > tbody" in it["evidence"]["location"])     # two lists with no title are still two lists
        k = (where, low(it["name"]), low(it["description"]), it["availability"], tuple((low(p["size"]), p["amount"], p["raw"]) for p in it["prices"]))
        if k in seen:
            o = seen[k]
            if "DUPLICATE_MERGED" not in o["flags"]: o["flags"].append("DUPLICATE_MERGED")
            o["evidence"].setdefault("also_at", []).append(it["evidence"]["location"]); continue
        nk = k[:2]
        if nk in names:
            for x in (names[nk], it):
                if "DUPLICATE_CONFLICT" not in x["flags"]: x["flags"].append("DUPLICATE_CONFLICT")
        names[nk] = seen[k] = it; out.append(it)
    return out
