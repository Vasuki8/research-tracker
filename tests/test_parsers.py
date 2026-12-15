import unittest
from datetime import date

from tracker.parsers import parse_feed, parse_links, parse_page_meta, parse_sitemap, parse_text_urls, title_from_url

RSS = """﻿<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>Feed</title>
<item><title>Slipping Through the Cracks &amp; Inflation</title><link>https://www.federalreserve.gov/econres/notes/feds-notes/slipping.html</link>
<pubDate>Fri, 11 Dec 2026 10:00:00 GMT</pubDate><description><![CDATA[<table><tr><td>big</td></tr></table>]]></description></item>
<item><title>No link item</title></item>
<item><title>Relative</title><link>/scripts/x.aspx?prid=1</link><pubDate>Mon, 14 Dec 2026 18:30:00</pubDate></item>
</channel></rss>"""

ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title type="html">Post &lt;b&gt;one&lt;/b&gt;</title><link rel="replies" href="https://x/comments"/><link rel="alternate" href="https://x/post-one"/>
<published>2026-12-01T00:00:00Z</published><updated>2026-12-09T00:00:00Z</updated></entry></feed>"""

RDF = """<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
<item rdf:about="https://fedinprint.org/item/fednsr/99"><title>Leverage Beyond Risk</title><link>https://fedinprint.org/item/fednsr/99</link><dc:date>2026-12-01</dc:date></item>
</rdf:RDF>"""

SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://institute.bankofamerica.com/economic-insights/consumer-checkpoint-december-2026.html</loc><lastmod>2026-12-10T08:00:00Z</lastmod></url>
<url><loc>https://institute.bankofamerica.com/about.html</loc></url>
<url><loc>https://x/a?b=1&amp;c=2</loc></url>
</urlset>"""

INDEX = """<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<sitemap><loc>https://x/sitemap-1.xml</loc></sitemap><sitemap><loc>/sitemap-2.xml</loc></sitemap></sitemapindex>"""

LISTING = """<html><body>
<div class="card"><span class="date">Dec 14, 2026</span>
  <a href="/insights/articles/ai-buildout">The AI buildout, explained</a></div>
<div class="card"><span class="date">Oct 15, 2026</span>
  <a class="x" href='/insights/articles/german-exports'>
     <span>German Exports Rebound</span></a>
  <a href="/insights/articles/german-exports">Read more</a></div>
<a href="/insights/articles/plain" title="Plain title from attribute">Read more</a>
<a href="/about-us">About us</a>
<a href="javascript:void(0)">Menu</a>
<a href="https://other.example.com/insights/articles/foreign">Other site</a>
</body></html>"""


class Feeds(unittest.TestCase):
    def test_rss(self):
        items = parse_feed(RSS, "https://rbi.org.in/feed.xml")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].title, "Slipping Through the Cracks & Inflation")
        self.assertEqual(items[0].date, date(2026, 12, 11))
        self.assertEqual(items[1].url, "https://rbi.org.in/scripts/x.aspx?prid=1")
        self.assertEqual(items[1].date, date(2026, 12, 14))

    def test_atom_prefers_alternate_link_and_published_date(self):
        [item] = parse_feed(ATOM, "https://x/")
        self.assertEqual(item.url, "https://x/post-one")
        self.assertEqual(item.title, "Post one")
        self.assertEqual(item.date, date(2026, 12, 1))

    def test_rdf_with_dc_date(self):
        [item] = parse_feed(RDF, "https://fedinprint.org/rss/newyork.rss")
        self.assertEqual(item.title, "Leverage Beyond Risk")
        self.assertEqual(item.date, date(2026, 12, 1))

    def test_rejects_entity_declarations(self):
        evil = '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss><channel><item><title>&a;</title></item></channel></rss>'
        with self.assertRaises(ValueError):
            parse_feed(evil, "https://x/")


class Sitemaps(unittest.TestCase):
    def test_urlset(self):
        entries, children = parse_sitemap(SITEMAP, "https://institute.bankofamerica.com/s.xml")
        self.assertEqual(children, [])
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0].date, date(2026, 12, 10))
        self.assertIsNone(entries[1].date)
        self.assertEqual(entries[2].url, "https://x/a?b=1&c=2")

    def test_index(self):
        entries, children = parse_sitemap(INDEX, "https://x/sitemap.xml")
        self.assertEqual(entries, [])
        self.assertEqual(children, ["https://x/sitemap-1.xml", "https://x/sitemap-2.xml"])


class Links(unittest.TestCase):
    def test_listing(self):
        items = parse_links(LISTING, "https://www.goldmansachs.com/insights", r"goldmansachs\.com/insights/articles/[a-z0-9-]+$")
        by_url = {e.url.rsplit("/", 1)[-1]: e for e in items}
        self.assertEqual(set(by_url), {"ai-buildout", "german-exports", "plain"})
        self.assertEqual(by_url["ai-buildout"].title, "The AI buildout, explained")
        self.assertEqual(by_url["ai-buildout"].date, date(2026, 12, 14))
        # The duplicate "Read more" link doesn't replace the real title, and the nearest date wins.
        self.assertEqual(by_url["german-exports"].title, "German Exports Rebound")
        self.assertEqual(by_url["german-exports"].date, date(2026, 10, 15))
        self.assertEqual(by_url["plain"].title, "Plain title from attribute")

    def test_date_in_url_beats_context(self):
        page = '<p>Updated 1 Jan 2026</p><a href="/x/Stock_Reco_00172_10_12_2026_7e30bddd46.pdf">Download</a>'
        [e] = parse_links(page, "https://www.kotakneo.com/r/", r"\.pdf$")
        self.assertEqual(e.date, date(2026, 12, 10))
        self.assertEqual(e.title, "")

    def test_text_scan_finds_urls_in_json(self):
        page = """<script>var data=[{"title":"Monthly Update: Fiscal deficit widened","datetime":"30 Sep 26, 09:00 AM",
        "pdfLink":"/content/dam/icicibank/india/erg/monthly-reports/Monthly_Economic_Update_2026.pdf"},
        {"pdfLink":"https:\\/\\/www.icici.bank.in\\/content\\/dam\\/icicibank\\/india\\/erg\\/weekly\\/FI_weekly.pdf"}]</script>"""
        items = parse_text_urls(page, "https://www.icici.bank.in/corporate/r", r"/content/dam/icicibank/india/erg/.+\.pdf$")
        urls = [e.url for e in items]
        self.assertIn("https://www.icici.bank.in/content/dam/icicibank/india/erg/monthly-reports/Monthly_Economic_Update_2026.pdf", urls)
        self.assertIn("https://www.icici.bank.in/content/dam/icicibank/india/erg/weekly/FI_weekly.pdf", urls)
        self.assertEqual(items[0].date, date(2026, 9, 30))


class Misc(unittest.TestCase):
    def test_title_from_url(self):
        self.assertEqual(title_from_url("https://x/economic-insights/consumer-checkpoint-december-2026.html"), "Consumer checkpoint december 2026")
        self.assertEqual(title_from_url("https://x/m/Equity%20Market%20Outlook%20for%20Oct%202026.pdf"), "Equity Market Outlook for Oct 2026")
        self.assertEqual(title_from_url("https://x/Research/ViewResearchReport/7169"), "ViewResearchReport")

    def test_page_meta(self):
        page = """<head><title>Fallback | Site</title><meta content="The Real Title" property="og:title">
        <meta property="article:published_time" content="2026-12-01T05:00:00+05:30"></head>"""
        self.assertEqual(parse_page_meta(page), ("The Real Title", date(2026, 12, 1)))
        self.assertEqual(parse_page_meta("<title> Only &amp; title </title>"), ("Only & title", None))


if __name__ == "__main__":
    unittest.main()
