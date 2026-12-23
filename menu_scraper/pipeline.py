"""One run: permission -> fetch -> extract -> independent check -> status."""
import copy, hashlib, json
from datetime import datetime, timezone
from .fetch import fetch
from .model import issue, merge_duplicates
from .validate import validate
from . import html_menu, lines_menu

NEEDS_REVIEW = {"PRICE_UNREADABLE", "PRICE_CONFLICT", "DUPLICATE_CONFLICT", "PRICE_MISSING", "PRICE_NOT_LISTED", "PRICE_RANGE", "SIZE_NOT_LABELED", "SIZE_LABEL_UNUSUAL"}


def fingerprint(result):
    r = copy.deepcopy(result)
    for i in r["items"]: i.pop("verified_at", None)
    for k in ("run", "fingerprint"): r.pop(k, None)
    return hashlib.sha256(json.dumps(r, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _rename(r, names):
    from .model import item_id
    for i in r["items"]:
        u = i["evidence"]["source_url"]
        if u in names:
            for e in [i["evidence"], *[p["evidence"] for p in i["prices"]]]: e["source_url"] = names[u]
            i["id"] = item_id(names[u], i["section"], i["name"])
    for x in r["issues"] + r["sources"]: x["source_url"] = names.get(x["source_url"], x["source_url"])


def run(sources, rules=None, baseline=None, expected_min=None, names=None, **kw):
    """names: {local file: address it stands for}, for saved copies."""
    pages, issues = fetch(sources, rules, **kw); items, counts = [], []
    for s in dict.fromkeys(map(str, sources)):
        p = pages.get(s)
        if not p: continue
        try:
            if p["kind"] == "html": it, iss = html_menu.extract(p["body"], s, p["encoding"])
            elif p["kind"] == "pdf": it, iss = lines_menu.extract_pdf(p["body"], s)
            else: it, iss = lines_menu.extract_image(p["body"], s)
        except Exception as e:                                       # a crash is reported, not hidden
            it, iss = [], [issue("EXTRACTOR_CRASHED", s, f"{type(e).__name__}: {e}")]
        found = len(it); it = merge_duplicates(it); items += it; issues += iss
        counts.append(dict(source_url=s, read=True, items_found=found, items_after_merging=len(it), prices=sum(p["amount"] is not None for i in it for p in i["prices"])))
    counts += [dict(source_url=s, read=False, items_found=0, items_after_merging=0, prices=0) for s in dict.fromkeys(map(str, sources)) if s not in pages]
    result = dict(status=None, items=items, issues=issues, sources=counts)
    for i in items:
        if "PRICE_UNREADABLE" in i["flags"]: issues.append(issue("PRICE_UNREADABLE", i["evidence"]["source_url"], f"{i['name']!r}: {[p['raw'] for p in i['prices'] if p['amount'] is None]} could not be read safely", raw=None))
        if "SIZE_NOT_LABELED" in i["flags"]: issues.append(issue("SIZE_NOT_LABELED", i["evidence"]["source_url"], f"{i['name']!r} has several prices and no size names were found for them"))
    issues += validate(result, pages)
    if baseline:
        for s in pages:
            was = sum(i["evidence"]["source_url"] == s for i in baseline["items"]); now = sum(i["evidence"]["source_url"] == s for i in items)
            if was >= 4 and now < was * .7: issues.append(issue("LAYOUT_MAY_HAVE_CHANGED", s, f"{now} items now, {was} last time; check before trusting removals"))
    if expected_min and len(items) < expected_min: issues.append(issue("FEWER_ITEMS_THAN_EXPECTED", str(sources[0]), f"{len(items)} found, at least {expected_min} expected"))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for i in items: i["verified_at"] = now
    errors = [x for x in issues if x["severity"] == "error"]
    result["status"] = "failed" if not items else "partial" if errors else "complete"
    if names: _rename(result, {str(k): v for k, v in names.items()})
    result["fingerprint"] = fingerprint(result)
    result["run"] = dict(at=now, needs_review=sum(bool(NEEDS_REVIEW & set(i["flags"])) for i in items),
                         sources=[dict(url=p["url"], final_url=p["final_url"], kind=p["kind"], sha256=p["sha256"]) for p in pages.values()])
    return result, pages
