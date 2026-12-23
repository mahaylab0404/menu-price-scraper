"""Compare two runs. A removal is only certain when the new run is complete."""
def _k(i): return (i["section"] or "").casefold(), i["name"].casefold()


def compare(old, new):
    out = []; sure = new["status"] == "complete" and old["status"] == "complete"
    def index(r):
        d = {}
        for i in r["items"]: d.setdefault(_k(i), []).append(i)
        return d
    a, b = index(old), index(new); gone = {k for k in a if k not in b}; came = {k for k in b if k not in a}
    for k in sorted(gone):                                       # same name under a renamed section is a move, not remove + add
        m = [c for c in came if c[1] == k[1]]
        if len(m) == 1:
            came.discard(m[0]); out.append(dict(change="section_changed", name=a[k][0]["name"], old=a[k][0]["section"], new=b[m[0]][0]["section"])); _cmp(a[k], b[m[0]], out, sure)
        else: out.append(dict(change="removed" if sure else "not_seen_unconfirmed", name=a[k][0]["name"], section=a[k][0]["section"], old=[p["raw"] for i in a[k] for p in i["prices"]]))
    for k in sorted(came): out.append(dict(change="added", name=b[k][0]["name"], section=b[k][0]["section"], new=[p["raw"] for i in b[k] for p in i["prices"]], evidence=b[k][0]["evidence"]))
    for k in sorted(set(a) & set(b)): _cmp(a[k], b[k], out, sure)
    return dict(certain=sure, changes=out)


def _cmp(x, y, out, sure):
    if len(x) != 1 or len(y) != 1:
        if [i["prices"] for i in x] != [i["prices"] for i in y]: out.append(dict(change="needs_review", name=x[0]["name"], detail="the same name is listed more than once"))
        return
    x, y = x[0], y[0]; po, pn = ({(p["size"] or "").casefold(): p for p in i["prices"]} for i in (x, y))
    for s in sorted(set(po) | set(pn)):
        o, n = po.get(s), pn.get(s); ov, nv = o and o["amount"], n and n["amount"]
        if ov != nv or bool(o) != bool(n):
            kind = "price_changed" if ov and nv else "price_now_missing" if ov and n else "size_removed" if not n and sure else "size_not_seen" if not n else "size_added" if not o else "price_now_listed"
            out.append(dict(change=kind, name=y["name"], section=y["section"], size=(n or o)["size"], old=ov, new=nv, evidence=y["evidence"]))
    for f in ("description", "availability", "currency"):
        if x[f] != y[f]: out.append(dict(change=f + "_changed", name=y["name"], section=y["section"], old=x[f], new=y[f], evidence=y["evidence"]))
