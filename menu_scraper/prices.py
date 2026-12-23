"""Price and size reading. Anything not clearly readable stays null; it is never repaired."""
import re

SYM = r"[$€£]"
# A run that starts or ends with a currency mark, plus whatever is glued to it, so "$1O.50" is seen as malformed
CODES = r"(?:USD|CAD|AUD|EUR|GBP|MXN|NZD)"
TOKEN = re.compile(
    rf"(?P<pre>{CODES}\s?{SYM}?\s?|{SYM}\s?)(?P<num>\d[\dA-Za-z.,]*(?<![.,]))"
    rf"|(?P<num2>(?<![\w.,/])\d[\d.,]*(?<![.,]))\s?(?P<post>{SYM}(?!\s?\d)|{CODES}\b)"
    rf"|(?P<bad>{SYM}(?:\s?[-–—?.]+(?=\s|$)|(?=\s*$)|\s?[A-Za-z][\w.]*\d[\w.]*))"
    rf"|(?P<sub>(?<![\w.,/])\d{{1,2}}\s?(?:p(?![\w.])|pence\b|¢|cents\b))"
    rf"|(?P<bare>(?<![\w.,/$€£:-])\d{{1,4}}\.\d{{2}}(?![\w%.,/:]))")
MARKET = re.compile(r"\b(market price|mkt\.? price|MP|M/P|mkt|ask (?:your |our |the |a )?(?:server|staff|barista|bartender|waiter|waitress|attendant|technician|mechanic|stylist)(?: for (?:today'?s? )?(?:the )?price)?|price on request|call for (?:price|quote)|priced daily|seasonal price)\b")
MARKET_I = re.compile(r"\[?\b(market price|mkt\.? price|ask (?:us )?for (?:the |a )?prices?|quote (?:after|on|upon|by|required)(?: (?:a |your )?(?:consultation|request|inspection))?|(?:by|free) quote|quotes? only|by quotation|prices? (?:not (?:shown|listed)|varies|vary|upon request)|price tbd|ask (?:your |our |the |a )?(?:server|staff|barista|bartender|waiter|waitress|attendant|technician|mechanic|stylist)(?: for (?:today'?s? )?(?:the )?price)?|price on request|call for (?:price|quote)|priced daily|seasonal price)\b\]?", re.I)
_strong = r"(?:extra[ -]?small|small|medium|large|extra[ -]?large|x-?large|xl|xs|sm|med|lg|s|m|l|regular|reg|mini|kids?|junior|personal|family(?: size)?|party)"
_weak = (r"(?:cup|bowl|glass|bottle|carafe|pitcher|pint|quart|gallon|(?:1/2|½|half) dozen|half(?: (?:rack|order|dozen|tray|pan|pint))?|full(?: (?:rack|order|tray|pan))?"
         r"|whole|slice|single|double|triple|dozen|each|short|tall|lunch|dinner|draft|can|basic|standard|premium|deluxe"
         r"|\d+(?:\.\d+)?\s?-?(?:oz|ml|cl|l|lb|lbs|g|kg|in|inch|inches|\"|”|″|pc|pcs|piece|pieces|ct|min|mins|minutes|hr|hour|hours|people|guests))\.?")
SIZE = re.compile(rf"\(?\s*(?:{_strong}|{_weak})(?:\s*\(?\d+(?:\.\d+)?\s?-?(?:oz|ml|l|in|inch|\"|”|″|pc|pcs|pieces|min)\.?\)?)?\s*\)?\s*:?", re.I)
SEP = " \t\u00a0.,:;|/·•–—-…_"


def is_size(t):
    t = t.strip(SEP + "()")
    return bool(t) and bool(SIZE.fullmatch(t))


def clean(t):
    t = re.sub(r"\s+", " ", (t or "").replace("\u00a0", " ")).strip()
    return re.sub(r"\s+([,;:.!?)])", r"\1", t)


def amount(num):
    """'1,250.00' -> '1250.00'; unreadable -> None."""
    n = num.strip()
    if re.fullmatch(r"\d{1,5}", n): return f"{int(n)}.00"
    if re.fullmatch(r"\d{1,5}\.\d{2}", n): return f"{int(n[:-3])}{n[-3:]}"
    if re.fullmatch(r"\d{1,5},\d{2}", n): return f"{int(n[:-3])}.{n[-2:]}"
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d{2})?", n):
        n = n.replace(",", ""); return n if "." in n else n + ".00"
    if re.fullmatch(r"\d{1,3}(\.\d{3})+,\d{2}", n): return n.replace(".", "").replace(",", ".")
    return None


def find(text):
    """All price tokens in a text: dicts with start, end, raw, amount, symbol, code, flags."""
    out = []
    for m in TOKEN.finditer(text):
        num = m["num"] or m["num2"] or m["bare"]
        raw, s, e, flags = m[0], m.start(), m.end(), []
        mark = (m["pre"] or "") + (m["post"] or "") + (m["bad"] or "")
        val = amount(num) if num else None
        if m["sub"]: val = f"0.{int(re.match(r'[0-9]+', m['sub'])[0]):02d}"
        if val is None: flags.append("PRICE_UNREADABLE")
        after, before = text[e:e + 14], text[max(0, s - 14):s]
        if val and re.match(r"\s\d\d(?!\d|\s?(?:oz|ml|pc|in|min))", after) and "." not in num:
            val, flags, e = None, ["PRICE_UNREADABLE"], e + 3; raw = text[s:e]          # split cents: "$12 50"
        if re.match(r"\s?(\+|and up|& up)", after): flags.append("PRICE_STARTING_AT")
        if re.search(r"\b(from|starting at|starts at)\s*$", before, re.I): flags.append("PRICE_STARTING_AT")
        sym = re.search(SYM, mark); code = re.search(CODES, mark)
        out.append(dict(start=s, end=e, raw=raw.strip(), amount=val, symbol=sym[0] if sym else None,
                        code=code[0] if code else None, flags=flags))
    # ranges: "$10-$14", "$10 to $14", "$10-14"
    i = 0
    while i < len(out):
        a = out[i]; gap_end = out[i + 1]["start"] if i + 1 < len(out) else None
        if gap_end is not None and re.fullmatch(r"\s*(?:-|–|—|to)\s*", text[a["end"]:gap_end]):
            b = out.pop(i + 1)
            a.update(low=a["amount"], high=b["amount"], end=b["end"], raw=text[a["start"]:b["end"]].strip(), amount=None, flags=["PRICE_RANGE"])
        else:
            m = re.match(r"\s?[-–—]\s?\d+(?:\.\d{2})?(?!\w)", text[a["end"]:])
            if m: a.update(low=a["amount"], high=amount(re.sub(r"[^\d.]", "", m[0]).lstrip(".")), end=a["end"] + m.end(), raw=text[a["start"]:a["end"] + m.end()].strip(), amount=None, flags=["PRICE_RANGE"])
        i += 1
    return out


ADDON = re.compile(r"^\W*(add|extra|sub|substitute|upgrade|make it)\b", re.I)
NOT_ITEM = re.compile(r"\b(fees?|surcharges?|deposit|vouchers?|not (?:a|an) (?:menu )?item|parking|packaging|delivery|minimum|min\. order|gratuity|service charge|tax|coupon|gift cards?|orders? (?:over|of|above)|purchase|corkage|split plate|discount|\$?\d+ off|save|spend|reservation deposit)\b", re.I)


def is_addon(text, tok):
    return bool(re.search(r"\+\s*$", text[:tok["start"]])) or bool(re.match(r"\s*(?:more|extra)\b", text[tok["end"]:], re.I)) or bool(ADDON.match(text))


def is_non_item(text, tok):
    pre = text[:tok["start"]]
    if len(re.findall(r"[a-z)]{2}[.!?]\s+[A-Z]", pre)) >= 1 and not tok.get("named"): return True      # prose with a price in it, not a menu line
    return bool(NOT_ITEM.search(text)) or bool(re.search(r"\b(over|above|under|than|of|only|just)\s*$", pre, re.I)) \
        or bool(re.match(r"\s*(off|discount|fee|surcharge|per person minimum)\b", text[tok["end"]:], re.I))


UNIT_PER = re.compile(r"^\s*per\s+([a-z]+(?:\s[a-z]+){0,2})\s*(?=\*?\s*$)", re.I)
UNIT = re.compile(r"^\s*(?:/|per\b|an?\b(?=\s+(?:hour|day|week|month|night|person)))\s*(each|ea|hour|hr|day|week|month|year|night|mile|person|guest|vehicle|axle|tire|wheel|lb|pound|kg|sq\.? ?ft|item)\b\.?", re.I)
PRICE_HEAD = re.compile(r"(?i)(?:our )?(?:prices?|fees?|costs?|rates?|amounts?|charges?|pricing)\W*")
NAME_HEAD = re.compile(r"(?i)(?:menu )?(?:items?|dish(?:es)?|names?|services?|products?|descriptions?|treatments?|drinks?|size)\W*")


def split_line(text, toks=None, named=False):
    """A stated rate, as in "$85/hour" or "$2 per day", is kept as the price's unit."""
    toks = find(text) if toks is None else toks
    m = (UNIT_PER.match(text[toks[-1]["end"]:]) or UNIT.match(text[toks[-1]["end"]:])) if toks else None
    if not m: return _split_line(text, toks, named)
    e = toks[-1]["end"]; name, prices, tail = _split_line(text[:e] + text[e + m.end():], toks, named)
    for p in prices or []: p["unit"] = m[1].rstrip(".").lower()
    return name, prices, tail


def _split_line(text, toks=None, named=False):
    """'Soup cup $4 / bowl $6' -> ('Soup', [prices with sizes], leftover_after)."""
    toks = find(text) if toks is None else toks
    if not toks: return clean(text), [], ""
    segs, last = [], 0
    for t in toks: segs.append(text[last:t["start"]]); last = t["end"]
    tail = re.sub(r"^\s?(\+|and up|& up)", "", text[last:])
    name, labels, multi = segs[0], [None] * len(toks), len(toks) > 1
    name = re.sub(r"\b(from|starting at|starts at)\s*$", "", name, flags=re.I)
    m = re.match(r"(?s)^(.*?)(?:\(\s*([^()]+)\s*\)|[,:–—-]\s*([^,:–—()-]+))[\s.:…_-]*$", name)
    lab = clean((m[2] or m[3]) if m else "").strip(SEP)
    par = [re.search(r"\(\s*([^()]{1,24})\s*\)[\s:–—-]*$", s) for s in segs] if multi else []
    if multi and all(par) and not re.search(r"\w", re.sub(r"\([^()]*\)", "", "".join(segs[1:]))):          # "Knots (4) $5 / (8) $9"
        return clean(segs[0][:par[0].start()]).strip(SEP), [dict(size=q[1].strip(), amount=t["amount"], raw=t["raw"], symbol=t["symbol"], code=t["code"], low=t.get("low"), high=t.get("high"), flags=list(t["flags"])) for q, t in zip(par, toks)], clean(tail)
    if m and lab and is_size(lab) and (m[1].strip(SEP) or multi): name, labels[0] = m[1], lab
    elif is_size(name): name, labels[0] = "", clean(name).strip(SEP + "()")
    elif multi:
        w = name.rstrip(SEP).split()
        for k in (3, 2, 1):
            if len(w) > k and is_size(" ".join(w[-k:])): name, labels[0] = " ".join(w[:-k]), " ".join(w[-k:]); break
    if multi:
        mids = [clean(s).strip(SEP + "()") for s in segs[1:]]; tl = clean(tail).strip(SEP + "()")
        if labels[0] is not None:
            for i, s in enumerate(mids): labels[i + 1] = s if is_size(s) else None
            bad = [s for s in mids if s and not is_size(s)]
        elif is_size(tl) or (mids and all(is_size(s) for s in mids)):
            for i, s in enumerate(mids + [tl]): labels[i] = s if is_size(s) else None
            bad = [s for s in mids if s and not is_size(s)]; tail = "" if is_size(tl) else tail
        else: bad = [s for s in mids if s]
        if named and (bad or not all(labels)):               # the item already has its name, so short texts before each price are its options
            opts = [clean(s).strip(SEP + "()") for s in segs]; last = opts[0]
            m = re.match(r"(?s)(.*[.!?])\s+(.+)$", clean(segs[0])); lead = m[1] if m else ""
            if m: opts[0] = m[2].strip(SEP)
            if all(o and len(o.split()) <= 3 for o in opts) and not clean(tail).strip(SEP): labels, bad, name, tail = opts, [], lead, ""
        if bad: return clean(name).strip(SEP), None, clean(tail)      # several names on one line: caller must report it
    elif is_size(clean(tail).strip(SEP + "()")) and labels[0] is None:
        labels[0], tail = clean(tail).strip(SEP + "()"), ""
    prices = [dict(size=l or None, amount=t["amount"], raw=t["raw"], symbol=t["symbol"], code=t["code"], low=t.get("low"), high=t.get("high"), flags=list(t["flags"])) for l, t in zip(labels, toks)]
    if multi and not all(labels):
        for p in prices: p["flags"].append("SIZE_NOT_LABELED")
    return clean(name).strip(SEP), prices, clean(tail)
