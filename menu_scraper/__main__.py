import argparse, json, sys
from pathlib import Path
from . import pipeline, export, changes
a = argparse.ArgumentParser(prog="menu_scraper"); a.add_argument("sources", nargs="+", help="files or web addresses")
a.add_argument("--permissions", help="JSON list of {prefix, basis}; needed for every web address")
a.add_argument("--out", default="out"); a.add_argument("--previous", help="menu.json from the last run, to report changes"); a.add_argument("--expect", type=int, help="fewest items you expect")
o = a.parse_args(); rules = json.loads(Path(o.permissions).read_text()) if o.permissions else []
old = json.loads(Path(o.previous).read_text()) if o.previous else None
r, pages = pipeline.run(o.sources, rules, baseline=old, expected_min=o.expect); export.save(r, pages, o.out)
print(f"{r['status'].upper()}: {len(r['items'])} items, {r['run']['needs_review']} to review")
for x in r["issues"]: print(f"  [{x['severity']}] {x['code']}: {x['detail']}")
if old:
    d = changes.compare(old, r); Path(o.out, "changes.json").write_text(json.dumps(d, indent=2, ensure_ascii=False)); print(f"{len(d['changes'])} changes" + ("" if d["certain"] else " (removals not confirmed: a run was not complete)"))
    for c in d["changes"]: print("  ", c["change"], "|", c["name"], "|", c.get("size") or "", c.get("old"), "->", c.get("new"))
sys.exit({"complete": 0, "partial": 2, "failed": 3}[r["status"]])
