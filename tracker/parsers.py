"""Turns a fetched page (RSS/Atom feed, XML sitemap or HTML listing) into candidate items.

Each parser returns a list of Entry. Parsers never fetch anything themselves, so they can be tested on saved text.
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from dataclasses import dataclass
from datetime import date
from urllib.parse import unquote, urljoin, urlsplit

from .dates import date_from_url, find_dates, parse_date

GENERIC_TITLES = {
    "", "read more", "read", "more", "download", "pdf", "view", "view more", "click here", "here", "learn more",
    "know more", "listen", "watch", "details", "open", "view pdf", "download pdf", "read the report", "read report",
}


@dataclass
class Entry:
    url: str
    title: str = ""
    date: date | None = None
    date_precision: str = ""  # "day", "month" or "" (unknown)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _strip_bom(text: str) -> str:
    return text.lstrip("﻿").lstrip()


def _clean_text(s: str | None) -> str:
    if not s:
        return ""
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def _parse_xml(text: str) -> ET.Element:
    text = _strip_bom(text)
    # Feeds and sitemaps never need entity declarations; refusing them rules out entity-expansion attacks.
    if re.search(r"<!ENTITY", text, re.I):
        raise ValueError("XML with entity declarations is not accepted")
    # Drop the XML declaration (ElementTree refuses a str that declares an encoding) and a DOCTYPE.
    text = re.sub(r"^<\?xml[^>]*\?>", "", text).lstrip()
    text = re.sub(r"<!DOCTYPE[^>]*>", "", text, count=1)
    return ET.fromstring(text)


def parse_feed(text: str, base_url: str) -> list[Entry]:
    """RSS 2.0, RSS 1.0 (RDF) and Atom."""
    root = _parse_xml(text)
    out: list[Entry] = []
    for el in root.iter():
        name = _local(el.tag)
        if name not in ("item", "entry"):
            continue
        title, link, when = "", "", None
        for child in el:
            cname = _local(child.tag)
            if cname == "title":
                title = _clean_text(child.text)
            elif cname == "link":
                href = child.get("href")
                rel = child.get("rel", "alternate")
                if href and rel == "alternate":
                    link = href.strip()
                elif not href and child.text and not link:
                    link = child.text.strip()
            elif cname == "guid" and not link and (child.get("isPermaLink", "true") != "false"):
                if child.text and child.text.strip().startswith("http"):
                    link = child.text.strip()
            elif cname in ("pubdate", "published", "updated", "date", "issued", "created") and child.text:
                d = parse_date(child.text)
                # Prefer the publish date over a later "updated" date.
                if d and (when is None or cname in ("pubdate", "published", "issued")):
                    when = d
        if not link and el.get("{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about"):
            link = el.get("{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about", "")
        if not link:
            continue
        out.append(Entry(url=urljoin(base_url, link), title=title, date=when, date_precision="day" if when else ""))
    return out


def parse_sitemap(text: str, base_url: str) -> tuple[list[Entry], list[str]]:
    """Returns (url entries, child sitemap urls). Titles are left empty; the collector fills them in."""
    root = _parse_xml(text)
    entries: list[Entry] = []
    children: list[str] = []
    is_index = _local(root.tag) == "sitemapindex"
    for el in root:
        if _local(el.tag) not in ("url", "sitemap"):
            continue
        loc, lastmod = "", None
        for child in el:
            cname = _local(child.tag)
            if cname == "loc" and child.text:
                loc = html.unescape(child.text.strip())
            elif cname == "lastmod" and child.text:
                lastmod = parse_date(child.text)
        if not loc:
            continue
        if is_index or _local(el.tag) == "sitemap":
            children.append(urljoin(base_url, loc))
        else:
            entries.append(Entry(url=urljoin(base_url, loc), date=lastmod, date_precision="day" if lastmod else ""))
    return entries, children


class _Node:
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.children, self.parent = tag, attrs, [], parent

    def text(self) -> str:
        out = []
        stack = [self]
        while stack:
            n = stack.pop()
            if isinstance(n, str):
                out.append(n)
            elif n.tag not in ("script", "style"):
                stack.extend(reversed(n.children))
        return re.sub(r"\s+", " ", " ".join(out)).strip()

    def iter(self, tag):
        stack = [self]
        while stack:
            n = stack.pop()
            if isinstance(n, str):
                continue
            if n.tag == tag:
                yield n
            stack.extend(reversed(n.children))


VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _TreeBuilder(HTMLParser):
    """A forgiving DOM builder: unclosed tags are closed when an ancestor closes, stray end tags are ignored."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", {}, None)
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, {k: (v or "") for k, v in attrs}, self.cur)
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(_Node(tag, {k: (v or "") for k, v in attrs}, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def parse_html(page: str) -> _Node:
    b = _TreeBuilder()
    b.feed(page)
    b.close()
    return b.root

def title_from_url(url: str) -> str:
    """A readable title from a link's last path segment, used when the page gives no better one."""
    path = urlsplit(url).path.rstrip("/")
    seg = unquote(path.rsplit("/", 1)[-1]) if path else ""
    if re.fullmatch(r"\d+|index\.\w+|[0-9a-f-]{20,}", seg or "") and "/" in path:
        seg = unquote(path.rsplit("/", 2)[-2])
    seg = re.sub(r"\.(pdf|html?|aspx|php|pptx?)$", "", seg, flags=re.I)
    seg = re.sub(r"[_+\-]+", " ", seg).strip()
    seg = re.sub(r"\s+", " ", seg)
    if not seg:
        return url
    return seg[0].upper() + seg[1:]


def _good_title(t: str) -> bool:
    return t.strip().lower() not in GENERIC_TITLES and len(t.strip()) >= 4


def parse_links(page: str, base_url: str, pattern: str, max_levels: int = 5) -> list[Entry]:
    """Links on an HTML listing page whose absolute URL matches `pattern` (a regex, searched).

    The title is the link text (or its title attribute). The date comes from the link text, else a full date in
    the URL, else a date written in the item's own block: the nearest enclosing element that holds no other item.
    """
    rx = re.compile(pattern)
    root = parse_html(page)
    matches = []
    for a in root.iter("a"):
        href = a.attrs.get("href", "").strip()
        if not href or href.startswith(("javascript:", "mailto:", "tel:", "#")):
            continue
        url = urljoin(base_url, html.unescape(href))
        if rx.search(url):
            matches.append((a, url))
    links_by_node = {id(a): url for a, url in matches}

    found: dict[str, Entry] = {}
    for a, url in matches:
        text = a.text()
        attr_title = (a.attrs.get("title") or a.attrs.get("aria-label") or "").strip()
        title = text if _good_title(text) else (attr_title if _good_title(attr_title) else "")
        when, precision = None, ""
        in_text = find_dates(text)
        if in_text:
            when, precision = in_text[0][1], "day"
        if when is None:
            when, precision = date_from_url(url)
        if when is None or precision == "month":
            block = _item_block(a, url, links_by_node, max_levels)
            if block is not None:
                dates = find_dates(block.text())
                if dates:
                    when, precision = dates[0][1], "day"
                if not title:
                    heading = next((h for t in ("h1", "h2", "h3", "h4", "h5") for h in block.iter(t)), None)
                    if heading is not None and _good_title(heading.text()):
                        title = heading.text()
        prev = found.get(url)
        if prev is None:
            found[url] = Entry(url=url, title=title, date=when, date_precision=precision if when else "")
        else:
            if len(title) > len(prev.title):
                prev.title = title
            if prev.date is None and when is not None:
                prev.date, prev.date_precision = when, precision
    return list(found.values())


def _item_block(a: "_Node", url: str, links_by_node: dict, max_levels: int):
    """The largest ancestor (up to max_levels up) whose matching links all point to this same item."""
    best, node = None, a.parent
    for _ in range(max_levels):
        if node is None or node.tag == "#root":
            break
        others = {u for n in node.iter("a") if (u := links_by_node.get(id(n))) is not None and u != url}
        if others:
            break
        best, node = node, node.parent
    return best

def parse_page_meta(page: str) -> tuple[str, date | None]:
    """Title and published date from an article page's <head> (Open Graph / article meta / <title>)."""
    def meta(*names: str) -> str:
        for n in names:
            for rx in (
                rf"""<meta[^>]+(?:property|name|itemprop)\s*=\s*["']{re.escape(n)}["'][^>]*content\s*=\s*["']([^"']*)["']""",
                rf"""<meta[^>]+content\s*=\s*["']([^"']*)["'][^>]*(?:property|name|itemprop)\s*=\s*["']{re.escape(n)}["']""",
            ):
                m = re.search(rx, page, re.I)
                if m and m.group(1).strip():
                    return html.unescape(m.group(1)).strip()
        return ""

    title = meta("og:title", "twitter:title", "dc.title")
    if not title:
        m = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
        title = _clean_text(m.group(1)) if m else ""
    published = meta("article:published_time", "datePublished", "publish_date", "date", "dc.date", "dcterms.created")
    return title, parse_date(published) if published else None



_ABS_URL = re.compile(r"""https?://[^\s"'<>()\\]+""")
_REL_URL = re.compile(r"""(?<=["'])/[^\s"'<>()\\]+(?=["'])""")


def parse_text_urls(page: str, base_url: str, pattern: str, context_chars: int = 300) -> list[Entry]:
    """URLs matching `pattern` anywhere in the page text, for listings kept in JSON or scripts rather than in <a> tags.
    Dates come from the URL or the nearest date written beside it. Titles are left empty for the collector to fill."""
    rx = re.compile(pattern)
    text = page.replace("\\/", "/")
    hits = sorted(list(_ABS_URL.finditer(text)) + list(_REL_URL.finditer(text)), key=lambda m: m.start())
    found: dict[str, Entry] = {}
    for m in hits:
        url = urljoin(base_url, html.unescape(m.group(0)))
        if not rx.search(url) or url in found:
            continue
        when, precision = date_from_url(url)
        if precision != "day":
            near = _nearest_date(text, m.start(), m.end(), context_chars)
            if near:
                when, precision = near, "day"
        found[url] = Entry(url=url, date=when, date_precision=precision if when else "")
    return list(found.values())


def _nearest_date(page: str, start: int, end: int, window: int):
    """The date whose text sits closest to position start..end, looking `window` characters either side."""
    lo, hi = max(0, start - window), min(len(page), end + window)
    before, after = page[lo:start], page[end:hi]
    best, best_dist = None, None
    for pos, d in find_dates(before):
        dist = len(before) - pos
        if best_dist is None or dist < best_dist:
            best, best_dist = d, dist
    for pos, d in find_dates(after):
        if best_dist is None or pos < best_dist:
            best, best_dist = d, pos
    return best
