"""Runs every source in sources.json, adds new items to data/items.json and records each source's health in
data/status.json. Stores metadata only (title, publisher, date, link); report text is never downloaded or kept.

Usage: python -m tracker.collect [--only SOURCE_ID ...] [--data DIR] [--sources FILE]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .dates import date_from_url
from .fetch import BlockedByRobots, FetchError, Fetcher
from .parsers import Entry, parse_feed, parse_links, parse_page_meta, parse_sitemap, parse_text_urls, title_from_url

ROOT = Path(__file__).resolve().parent.parent
CATEGORIES = {"us": "US banks & institutions", "india": "India institutions", "india_mf": "India mutual funds", "india_pms": "India PMS managers"}
TYPES = {"feed", "sitemap", "links"}
DEFAULTS = {"max_items": 25, "max_age_days": 120, "max_page_fetches": 25, "max_child_sitemaps": 6}
TRACKING_PARAMS = re.compile(r"^(utm_|gclid|fbclid|mc_|cmp|cid$|sc_|ref$)", re.I)


# ---- helpers --------------------------------------------------------------------------------------------------
def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING_PARAMS.match(k)]
    path = parts.path if parts.path == "/" else parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def item_id(url: str, issue: date | None = None) -> str:
    """A stable id from the link; an issue date tells apart the issues of a page that keeps one address."""
    key = normalize_url(url) + (f" {issue.isoformat()}" if issue else "")
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def load_sources(path: Path) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    sources = raw["sources"] if isinstance(raw, dict) else raw
    seen: set[str] = set()
    for s in sources:
        for key in ("id", "publisher", "category", "type", "url"):
            if not s.get(key):
                raise ValueError(f"source {s.get('id', '?')} is missing {key}")
        if s["id"] in seen:
            raise ValueError(f"duplicate source id {s['id']}")
        seen.add(s["id"])
        if s["category"] not in CATEGORIES:
            raise ValueError(f"source {s['id']} has unknown category {s['category']}")
        if s["type"] not in TYPES:
            raise ValueError(f"source {s['id']} has unknown type {s['type']}")
        if s["type"] in ("sitemap", "links") and not s.get("pattern"):
            raise ValueError(f"source {s['id']} ({s['type']}) needs a pattern")
        for key in ("pattern", "title_include", "title_exclude", "url_exclude", "title_strip", "title_regex", "evergreen_pattern"):
            if s.get(key):
                re.compile(s[key])
    return sources


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=False) + "\n", encoding="utf-8")
    tmp.replace(path)


# ---- one source ------------------------------------------------------------------------------------------------
def gather(source: dict, fetcher: Fetcher) -> list[Entry]:
    """Fetch and parse one source into entries (before filtering), applying its URL options."""
    entries = _gather(source, fetcher)
    if source.get("url_exclude"):
        rx = re.compile(source["url_exclude"])
        entries = [e for e in entries if not rx.search(e.url)]
    if source.get("drop_query"):
        for e in entries:
            e.url = urlunsplit(urlsplit(e.url)._replace(query="", fragment=""))
    for e in entries:
        if e.date is None:
            e.date, e.date_precision = date_from_url(e.url)
    return entries


def _gather(source: dict, fetcher: Fetcher) -> list[Entry]:
    kind, url = source["type"], source["url"]
    if kind == "feed":
        entries = parse_feed(fetcher.get(url), url)
        if source.get("pattern"):
            rx = re.compile(source["pattern"])
            entries = [e for e in entries if rx.search(e.url)]
        return entries
    if kind == "links":
        page = fetcher.get(url)
        if source.get("scan") == "text":
            return parse_text_urls(page, url, source["pattern"])
        return parse_links(page, url, source["pattern"])
    # sitemap: follow child sitemaps of an index, choosing those whose URL matches child_pattern if given.
    entries, children = parse_sitemap(fetcher.get(url), url)
    if children:
        crx = re.compile(source["child_pattern"]) if source.get("child_pattern") else None
        chosen = [c for c in children if crx is None or crx.search(c)]
        for child in chosen[: source.get("max_child_sitemaps", DEFAULTS["max_child_sitemaps"])]:
            more, _ = parse_sitemap(fetcher.get(child), child)
            entries.extend(more)
    rx = re.compile(source["pattern"])
    entries = [e for e in entries if rx.search(e.url)]
    if source.get("ignore_lastmod"):
        for e in entries:
            e.date, e.date_precision = None, ""
    return entries


def make_title(source: dict, entry: Entry) -> str:
    """The title shown for an entry, applying the source's title options."""
    title = entry.title
    if source.get("title_regex"):
        m = re.search(source["title_regex"], entry.url)
        if m and (not title or source.get("title_regex_always")):
            parts = [g for g in m.groups() if g] if m.groups() else [m.group(0)]
            title = title_from_url("/" + " ".join(parts).replace("/", " "))
    if source.get("title_template") and entry.date and (not title or source.get("title_template_always")):
        title = source["title_template"].format(date=entry.date)
    if not title:
        title = title_from_url(entry.url)
    if source.get("title_strip"):
        title = re.sub(source["title_strip"], "", title).strip() or title
    prefix = source.get("title_prefix")
    if prefix and not title.lower().startswith(prefix.lower()):
        title = f"{prefix}{title}"
    return re.sub(r"\s+", " ", title).strip()[:300]


def title_key(publisher: str, title: str) -> str:
    return publisher.lower() + "|" + re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def passes_title_filters(source: dict, title: str) -> bool:
    if source.get("title_include") and not re.search(source["title_include"], title, re.I):
        return False
    if source.get("title_exclude") and re.search(source["title_exclude"], title, re.I):
        return False
    return True


def select(source: dict, entries: list[Entry], today: date) -> list[Entry]:
    """Apply title filters and the age limit, then keep the newest max_items."""
    inc = re.compile(source["title_include"], re.I) if source.get("title_include") else None
    exc = re.compile(source["title_exclude"], re.I) if source.get("title_exclude") else None
    cutoff = today - timedelta(days=source.get("max_age_days", DEFAULTS["max_age_days"]))
    out = []
    for e in entries:
        name = make_title(source, e)
        if inc and not inc.search(name):
            continue
        if exc and exc.search(name):
            continue
        if e.date and e.date < cutoff:
            continue
        if e.date and e.date > today + timedelta(days=2):
            # A date in the future is a parsing mistake (or an event date), not a publication date.
            e.date, e.date_precision = None, ""
        out.append(e)
    dated = sorted((e for e in out if e.date), key=lambda e: e.date, reverse=True)
    undated = [e for e in out if not e.date]
    return (dated + undated)[: source.get("max_items", DEFAULTS["max_items"])]


DOCUMENT_SUFFIXES = (".pdf", ".ppt", ".pptx", ".xls", ".xlsx", ".doc", ".docx")


def _is_document(url: str) -> bool:
    return urlsplit(url).path.lower().endswith(DOCUMENT_SUFFIXES)


def items_needing_title(items, source_id: str) -> list[dict]:
    return [it for it in items if it.get("source") == source_id and it.get("needs_title")]


def enrich(source: dict, entry: Entry, fetcher: Fetcher) -> None:
    """For sitemap items (and others with fetch_titles): read the article page's <head> for a real title and published date."""
    if _is_document(entry.url):
        return
    try:
        page = fetcher.get(entry.url)
    except FetchError:
        return
    title, published = parse_page_meta(page)
    if title and source.get("title_strip"):
        title = re.sub(source["title_strip"], "", title).strip()
    if title:
        entry.title = title
    if published and not source.get("ignore_page_date"):
        entry.date, entry.date_precision = published, "day"


# ---- run ---------------------------------------------------------------------------------------------------------
def run(sources: list[dict], data_dir: Path, fetcher: Fetcher, now: datetime | None = None, only=None) -> dict:
    now = now or datetime.now(timezone.utc)
    today = now.date()
    stamp = now.isoformat(timespec="seconds")
    items: list[dict] = load_json(data_dir / "items.json", [])
    status: dict = load_json(data_dir / "status.json", {})
    by_id = {it["id"]: it for it in items}
    titles_seen = {title_key(it["publisher"], it["title"]) for it in items}
    summary = {"ok": 0, "failed": 0, "blocked": 0, "new": 0}

    for source in sources:
        sid = source["id"]
        if only and sid not in only:
            continue
        st = status.setdefault(sid, {})
        if not source.get("enabled", True):
            st.update({"state": "disabled", "checked": stamp})
            continue
        first_run = not any(it["source"] == sid for it in items) and not st.get("last_ok")
        started = time.monotonic()
        try:
            entries = select(source, gather(source, fetcher), today)
        except BlockedByRobots as e:
            st.update({"state": "blocked", "error": str(e), "checked": stamp})
            summary["blocked"] += 1
            continue
        except Exception as e:  # one broken source must not stop the others
            st.update({"state": "error", "error": f"{type(e).__name__}: {e}"[:300], "checked": stamp})
            summary["failed"] += 1
            continue

        fetches = 0
        new_count = 0
        budget = source.get("max_page_fetches", DEFAULTS["max_page_fetches"])
        ignored: list[str] = st.get("ignored", [])
        wants_pages = source.get("fetch_titles", source["type"] == "sitemap")
        evergreen = re.compile(source["evergreen_pattern"]) if source.get("evergreen_pattern") else None
        for e in entries:
            # A page that keeps one address and is replaced each issue (e.g. a weekly recap): each issue, told
            # apart by the sitemap's date, is its own item.
            issue_date = e.date if (evergreen and e.date and evergreen.search(e.url)) else None
            iid = item_id(e.url, issue_date)
            if iid in by_id or iid in ignored:
                continue
            enriched = False
            if wants_pages and fetches < budget:
                fetches += 1
                enriched = True
                enrich(source, e, fetcher)
                if issue_date:
                    e.date, e.date_precision = issue_date, "day"
                # The page's own title can fail a title filter that the link's words passed.
                if not passes_title_filters(source, make_title(source, e)):
                    ignored.append(iid)
                    continue
                # The page's own date may be older than the age limit.
                cutoff = today - timedelta(days=source.get("max_age_days", DEFAULTS["max_age_days"]))
                if e.date and e.date < cutoff:
                    ignored.append(iid)  # don't read this page again on later runs
                    continue
            title = make_title(source, e)
            if issue_date:
                title = f"{title}, {issue_date.day} {issue_date:%b %Y}"
            key = title_key(source["publisher"], title)
            if key in titles_seen:
                # The same report reached through two of the publisher's sources (e.g. a feed and Fed in Print).
                continue
            titles_seen.add(key)
            item = {
                "id": iid,
                "title": title,
                "publisher": source["publisher"],
                "series": source.get("series", ""),
                "category": source["category"],
                "source": sid,
                "url": e.url,
                "date": e.date.isoformat() if e.date else None,
                "date_precision": e.date_precision if e.date else "",
                "first_seen": today.isoformat(),
            }
            if wants_pages and not enriched and not _is_document(e.url):
                item["needs_title"] = True
            # Undated items found on a source's first run were published at some unknown earlier time.
            if first_run and not e.date:
                item["backfill"] = True
            by_id[iid] = item
            new_count += 1

        # Items added earlier with a title made from their link get their page read when budget is left.
        if wants_pages:
            for it in items_needing_title(by_id.values(), sid):
                if fetches >= budget:
                    break
                fetches += 1
                e = Entry(url=it["url"], title="")
                enrich(source, e, fetcher)
                if e.title:
                    it["title"] = make_title(source, e)
                    it.pop("needs_title", None)
                    if e.date and not it.get("date"):
                        it["date"], it["date_precision"] = e.date.isoformat(), "day"

        for iid_, it in list(by_id.items()):
            if it.get("source") == sid and not passes_title_filters(source, it["title"]):
                del by_id[iid_]
                ignored.append(iid_)
        if ignored:
            st["ignored"] = ignored[-500:]
        st.update({
            "state": "ok",
            "error": "",
            "checked": stamp,
            "last_ok": stamp,
            "found": len(entries),
            "new": new_count,
            "seconds": round(time.monotonic() - started, 1),
        })
        if new_count:
            st["last_new"] = stamp
        summary["ok"] += 1
        summary["new"] += new_count

    known = {s["id"] for s in sources}
    status = {k: v for k, v in status.items() if k in known}
    all_items = sorted(by_id.values(), key=_sort_key, reverse=True)
    write_json(data_dir / "items.json", all_items)
    write_json(data_dir / "status.json", status)
    return summary


def _sort_key(it: dict):
    """Newest first by listing date; items from before tracking began (no date) go last."""
    listed = it["date"] or ("" if it.get("backfill") else it["first_seen"])
    return (listed, it["first_seen"], it["title"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sources", type=Path, default=ROOT / "sources.json")
    ap.add_argument("--data", type=Path, default=ROOT / "data")
    ap.add_argument("--only", nargs="*", help="run only these source ids")
    args = ap.parse_args(argv)
    sources = load_sources(args.sources)
    summary = run(sources, args.data, Fetcher(), only=set(args.only) if args.only else None)
    print(json.dumps(summary))
    # Fail the run only when nothing at all worked, which points to a network problem rather than one source.
    return 1 if summary["ok"] == 0 and (summary["failed"] or summary["blocked"]) else 0


if __name__ == "__main__":
    sys.exit(main())
