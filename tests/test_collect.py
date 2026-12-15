import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from tests.helpers import FakeFetcher
from tracker.collect import load_sources, make_title, normalize_url, run
from tracker.parsers import Entry
from tracker.fetch import FetchError

NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)

FEED = """<rss><channel>
<item><title>New note</title><link>https://f.org/a?utm_source=rss</link><pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Old note</title><link>https://f.org/old</link><pubDate>Mon, 14 Dec 2020 10:00:00 GMT</pubDate></item>
<item><title>Auction result</title><link>https://f.org/auction</link><pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate></item>
</channel></rss>"""

SITEMAP = """<urlset>
<url><loc>https://s.com/insights/alpha</loc><lastmod>2026-12-10</lastmod></url>
<url><loc>https://s.com/insights/beta</loc><lastmod>2026-12-09</lastmod></url>
<url><loc>https://s.com/about</loc><lastmod>2026-12-09</lastmod></url>
</urlset>"""

LISTING = """<ul><li><a href="/r/one.pdf">Report one</a></li><li><a href="/r/two.pdf">Report two</a></li></ul>"""


def sources():
    return [
        {"id": "f", "publisher": "Fed", "series": "Notes", "category": "us", "type": "feed", "url": "https://f.org/feed", "title_exclude": "auction"},
        {"id": "s", "publisher": "Bank", "series": "Insights", "category": "us", "type": "sitemap", "url": "https://s.com/sitemap.xml",
         "pattern": r"/insights/[a-z]+$", "max_page_fetches": 1, "title_strip": r"\s*\|\s*Bank$"},
        {"id": "l", "publisher": "Fund", "series": "Outlook", "category": "india_mf", "type": "links", "url": "https://l.in/list", "pattern": r"/r/.+\.pdf$"},
        {"id": "broken", "publisher": "Broken", "category": "india", "type": "feed", "url": "https://broken.in/feed"},
        {"id": "blocked", "publisher": "Blocked", "category": "india", "type": "feed", "url": "https://blocked.in/feed"},
        {"id": "off", "publisher": "Off", "category": "india", "type": "feed", "url": "https://off.in/feed", "enabled": False},
    ]


def pages():
    return {
        "https://f.org/feed": FEED,
        "https://s.com/sitemap.xml": SITEMAP,
        "https://s.com/insights/alpha": '<head><meta property="og:title" content="Alpha outlook | Bank"><meta property="article:published_time" content="2026-12-08"></head>',
        "https://s.com/insights/beta": '<head><title>Beta view | Bank</title></head>',
        "https://l.in/list": LISTING,
        "https://broken.in/feed": FetchError("connection reset"),
        "https://blocked.in/feed": "<rss/>",
        "https://blocked.in/robots.txt": "User-agent: *\nDisallow: /\n",
    }


class Run(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def items(self):
        return json.loads((self.dir / "items.json").read_text())

    def status(self):
        return json.loads((self.dir / "status.json").read_text())

    def test_first_and_second_run(self):
        f = FakeFetcher(pages())
        summary = run(sources(), self.dir, f, now=NOW)
        self.assertEqual(summary, {"ok": 3, "failed": 1, "blocked": 1, "new": 5})
        items = {it["title"]: it for it in self.items()}
        self.assertEqual(set(items), {"New note", "Alpha outlook", "Beta", "Report one", "Report two"})
        # Feed: tracking parameter kept in the link but not in identity; old and excluded items dropped.
        self.assertEqual(items["New note"]["date"], "2026-12-14")
        # Sitemap: page title and published date read for the first item only (budget of 1 page).
        self.assertEqual(items["Alpha outlook"]["date"], "2026-12-08")
        self.assertTrue(items["Beta"].get("needs_title"))
        self.assertEqual(items["Beta"]["date"], "2026-12-09")
        # Listing without dates: marked as found before tracking began.
        self.assertTrue(items["Report one"]["backfill"])
        self.assertIsNone(items["Report one"]["date"])
        st = self.status()
        self.assertEqual(st["broken"]["state"], "error")
        self.assertEqual(st["blocked"]["state"], "blocked")
        self.assertEqual(st["off"]["state"], "disabled")
        self.assertEqual(st["s"]["new"], 2)
        # Newest first.
        self.assertEqual(self.items()[0]["title"], "New note")

        # Second run: nothing new, and the missing title is filled in.
        f2 = FakeFetcher(pages())
        summary2 = run(sources(), self.dir, f2, now=NOW)
        self.assertEqual(summary2["new"], 0)
        titles = {it["title"] for it in self.items()}
        self.assertIn("Beta view", titles)
        self.assertNotIn("Beta", titles)
        self.assertEqual(len(self.items()), 5)

    def test_new_undated_item_after_first_run_gets_first_seen_date(self):
        run(sources(), self.dir, FakeFetcher(pages()), now=NOW)
        p = pages()
        p["https://l.in/list"] = LISTING.replace("</ul>", '<li><a href="/r/three.pdf">Report three</a></li></ul>')
        later = NOW.replace(day=16)
        run(sources(), self.dir, FakeFetcher(p), now=later)
        three = next(it for it in self.items() if it["title"] == "Report three")
        self.assertNotIn("backfill", three)
        self.assertEqual(three["first_seen"], "2026-12-16")

    def test_same_title_from_two_sources_is_listed_once(self):
        srcs = sources()[:1] + [{"id": "f2", "publisher": "Fed", "category": "us", "type": "feed", "url": "https://mirror.org/feed"}]
        p = pages()
        p["https://mirror.org/feed"] = FEED.replace("https://f.org/a?utm_source=rss", "https://mirror.org/item/9")
        run(srcs, self.dir, FakeFetcher(p), now=NOW)
        self.assertEqual(sum(1 for it in self.items() if it["title"] == "New note"), 1)

    def test_ignored_old_pages_are_not_read_again(self):
        srcs = [dict(sources()[1], max_page_fetches=5)]
        p = pages()
        p["https://s.com/insights/beta"] = '<head><title>Beta</title><meta property="article:published_time" content="2019-01-01"></head>'
        run(srcs, self.dir, FakeFetcher(p), now=NOW)
        self.assertEqual([it["title"] for it in self.items()], ["Alpha outlook"])
        f2 = FakeFetcher(p)
        run(srcs, self.dir, f2, now=NOW)
        self.assertNotIn("https://s.com/insights/beta", f2.calls)


class Helpers(unittest.TestCase):
    def test_normalize_url(self):
        self.assertEqual(normalize_url("HTTPS://X.com/a/?utm_source=x&id=3#frag"), "https://x.com/a?id=3")

    def test_make_title_options(self):
        self.assertEqual(make_title({"title_prefix": "DSP Netra: "}, Entry(url="https://x/n.pdf", title="Nov 2026")), "DSP Netra: Nov 2026")
        from datetime import date
        self.assertEqual(make_title({"title_template": "Beige Book, {date:%B %Y}", "title_template_always": True},
                                    Entry(url="https://x/beigebook202611-summary.htm", title="Summary", date=date(2026, 11, 1))), "Beige Book, November 2026")

    def test_bad_source_config_is_rejected(self):
        bad = Path(tempfile.mkdtemp()) / "s.json"
        bad.write_text(json.dumps({"sources": [{"id": "x", "publisher": "X", "category": "us", "type": "links", "url": "https://x"}]}))
        with self.assertRaises(ValueError):
            load_sources(bad)
