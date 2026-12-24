"""Builds the static website into site/: the page from web/ plus items.json and sources.json.

Usage: python -m tracker.build [--out site]
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from .collect import CATEGORIES, ROOT, load_json, load_sources

PUBLIC_ITEM_FIELDS = ("id", "title", "publisher", "series", "category", "source", "url", "date", "date_precision", "first_seen", "backfill")


def build(sources_path: Path, data_dir: Path, web_dir: Path, out: Path, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    sources = load_sources(sources_path)
    items = load_json(data_dir / "items.json", [])
    status = load_json(data_dir / "status.json", {})
    enabled = {s["id"] for s in sources if s.get("enabled", True)}

    public_items = [
        {k: it[k] for k in PUBLIC_ITEM_FIELDS if k in it and it[k] not in (None, "", False)}
        for it in items
        if it.get("source") in enabled
    ]
    public_sources = []
    for s in sources:
        st = status.get(s["id"], {})
        public_sources.append({
            "id": s["id"],
            "publisher": s["publisher"],
            "series": s.get("series", ""),
            "category": s["category"],
            "method": s["type"],
            "page": s.get("home") or s["url"],
            "enabled": s.get("enabled", True),
            "state": st.get("state", "pending") if s.get("enabled", True) else "disabled",
            "last_ok": st.get("last_ok"),
            "last_new": st.get("last_new"),
            "items": sum(1 for it in public_items if it.get("source") == s["id"]),
            "note": s.get("note", ""),
            "region_block": bool(s.get("region_block")),
        })

    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(web_dir, out)
    meta = {"built": now.isoformat(timespec="seconds"), "categories": CATEGORIES}
    (out / "items.json").write_text(json.dumps({"meta": meta, "items": public_items}, ensure_ascii=False), encoding="utf-8")
    (out / "sources.json").write_text(json.dumps({"meta": meta, "sources": public_sources}, ensure_ascii=False), encoding="utf-8")
    return {"items": len(public_items), "sources": len(public_sources)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sources", type=Path, default=ROOT / "sources.json")
    ap.add_argument("--data", type=Path, default=ROOT / "data")
    ap.add_argument("--web", type=Path, default=ROOT / "web")
    ap.add_argument("--out", type=Path, default=ROOT / "site")
    args = ap.parse_args(argv)
    print(json.dumps(build(args.sources, args.data, args.web, args.out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
