"""Score runs against an answer key written by someone else. Usage: python -m menu_scraper.score source key.json [source key.json ...]"""
import json, re, sys
from . import pipeline
n = lambda t: re.sub(r"[\s.:]+", " ", (t or "").casefold()).strip()
def av(t):
    t = n(t).replace("_", " "); return "sold out" if re.search("sold|out of stock|unavailable", t) else "available" if "available" in t or "in stock" in t else t
pr = lambda i: sorted(((n(p.get("size")), p["amount"]) for p in i["prices"]), key=str)


def score(result, key):
    crit, minor = [], []; left = list(result["items"]); reported = " ".join(n(x["detail"]) for x in result["issues"])
    for k in key["items"]:
        c = [i for i in left if n(i["name"]) == n(k["name"])]
        if not c: (minor if n(k["name"]) in reported else crit).append(f"missed item{' (reported)' if n(k['name']) in reported else ''}: {k['name']}"); continue
        i = min(c, key=lambda i: (pr(i) != pr(k), n(i["section"]) != n(k["section"]), n(i["description"]) != n(k.get("description", i["description"])))); left.remove(i)
        gaps = {x for x in pr(i) if x[0] and x[1] is None}      # a size shown with no price: leaving it out or listing it empty are both allowed by the key
        if pr(i) != pr(k) and not (gaps and "SIZE_WITHOUT_PRICE" in i["flags"] and [x for x in pr(i) if x not in gaps] == pr(k)):
            safe = "PRICE_UNREADABLE" in i["flags"] and {a for _, a in pr(i)} - {None} <= {a for _, a in pr(k)}
            (minor if safe else crit).append(f"price{' left empty and flagged' if safe else ''}: {k['name']}: got {pr(i)}, key {pr(k)}")
        for f in ("section", "description", "currency", "currency_symbol", "availability"):
            if f == "currency_symbol" and not any(p["amount"] for p in k["prices"]): continue      # no price, so no symbol of its own
            if f in k and (av if f == "availability" else n)(i[f]) != (av if f == "availability" else n)(k[f]): (crit if f == "currency" and i[f] else minor).append(f"{f}: {k['name']}: got {i[f]!r}, key {k[f]!r}")
    crit += [f"invented or extra item: {i['name']} {pr(i)}" for i in left]
    if key.get("status") and key["status"] != result["status"]: (crit if result["status"] == "complete" else minor).append(f"status: got {result['status']}, key {key['status']}")
    ev = [x for x in result["issues"] if x["code"].startswith(("EVIDENCE", "PRICE_NOT_IN", "PRICE_VALUE", "PRICE_WITHOUT_EV", "NAME_NOT", "SIZE_NOT_IN"))]
    crit += [f"evidence: {x['detail']}" for x in ev if x["severity"] == "error"]
    return crit, minor


if __name__ == "__main__":
    a, bad = sys.argv[1:], 0
    for src, key in zip(a[::2], a[1::2]):
        key = json.load(open(key)); runs = [pipeline.run([src])[0] for _ in range(3)]; same = len({r["fingerprint"] for r in runs}) == 1
        crit, minor = score(runs[0], key); bad += bool(crit) or not same
        print(f"{src}: {runs[0]['status']}, {len(runs[0]['items'])}/{len(key['items'])} items, 3 runs identical: {same}, critical {len(crit)}, minor {len(minor)}")
        for c in crit: print("   CRITICAL", c)
        for m in minor: print("   minor", m)
    sys.exit(bool(bad))
