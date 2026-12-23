"""JSON and CSV, one CSV row per price. The run status goes on every row so partial data cannot pass as complete."""
import csv, json
from pathlib import Path
COLS = ["run_status", "parent_section", "section", "name", "description", "size", "amount", "unit", "price_type", "lowest", "highest", "price_as_written", "currency", "currency_symbol", "availability", "applies_to_section", "flags", "source_url", "source_location", "source_text", "verified_at"]


def safe(v):   # a menu line starting with = + - @ must not run as a spreadsheet formula
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t") else v


def save(result, pages, folder):
    d = Path(folder); (d / "sources").mkdir(parents=True, exist_ok=True)
    (d / "menu.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))
    with open(d / "menu.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(COLS)
        for i in result["items"]:
            for p in i["prices"]:
                e = i["evidence"]; w.writerow(map(safe, [result["status"], i.get("parent_section"), i["section"], i["name"], i["description"], p["size"], p["amount"], p["unit"], p["qualifier"], p["low"], p["high"], p["raw"], i["currency"], i["currency_symbol"], i["availability"], i["section_note"], " ".join(i["flags"]), e["source_url"], e["location"], e["text"], i["verified_at"]]))
    for p in pages.values(): (d / "sources" / f"{p['sha256'][:16]}.{dict(html='html', pdf='pdf', image='img')[p['kind']]}").write_bytes(p["body"])
