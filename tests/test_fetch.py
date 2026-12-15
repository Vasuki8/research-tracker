import unittest

from tests.helpers import FakeFetcher
from tracker.fetch import BlockedByRobots, FetchError


class Robots(unittest.TestCase):
    def test_disallowed_path_is_not_fetched(self):
        f = FakeFetcher({"https://a.com/private/x": "secret", "https://a.com/public/x": "ok"},
                        robots={"https://a.com": "User-agent: *\nDisallow: /private/\n"})
        self.assertEqual(f.get("https://a.com/public/x"), "ok")
        with self.assertRaises(BlockedByRobots):
            f.get("https://a.com/private/x")
        self.assertNotIn("https://a.com/private/x", f.calls)

    def test_missing_robots_allows_everything(self):
        f = FakeFetcher({"https://b.com/x": "ok"})
        self.assertEqual(f.get("https://b.com/x"), "ok")

    def test_robots_403_blocks_host(self):
        f = FakeFetcher({"https://c.com/x": "ok", "https://c.com/robots.txt": 403})
        with self.assertRaises(BlockedByRobots):
            f.get("https://c.com/x")

    def test_html_robots_page_is_ignored(self):
        f = FakeFetcher({"https://d.com/x": "ok"}, robots={"https://d.com": "<!doctype html><html>app shell</html>"})
        self.assertEqual(f.get("https://d.com/x"), "ok")

    def test_crawl_delay_is_respected(self):
        f = FakeFetcher({"https://e.com/1": "a", "https://e.com/2": "b"}, robots={"https://e.com": "User-agent: *\nCrawl-delay: 10\n"})
        f.get("https://e.com/1")
        f.get("https://e.com/2")
        self.assertTrue(any(s > 9 for s in f.sleeps), f.sleeps)

    def test_http_error(self):
        f = FakeFetcher({"https://g.com/x": 500})
        with self.assertRaises(FetchError):
            f.get("https://g.com/x")


class Retry(unittest.TestCase):
    def test_timeout_is_retried_once(self):
        f = FakeFetcher({"https://g.com/big.xml": [FetchError("timed out"), "<urlset/>"]})
        self.assertEqual(f.get("https://g.com/big.xml"), "<urlset/>")
        self.assertEqual(f.calls.count("https://g.com/big.xml"), 2)

    def test_other_errors_are_not_retried(self):
        f = FakeFetcher({"https://g.com/x": [FetchError("connection reset"), "ok"]})
        with self.assertRaises(FetchError):
            f.get("https://g.com/x")
        self.assertEqual(f.calls.count("https://g.com/x"), 1)
