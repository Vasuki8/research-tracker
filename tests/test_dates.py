import unittest
from datetime import date

from tracker.dates import date_from_url, find_date, parse_date


class ParseDate(unittest.TestCase):
    def test_formats(self):
        cases = {
            "Mon, 14 Dec 2026 10:00:00 GMT": date(2026, 12, 14),
            "Mon, 14 Dec 2026 10:00:00": date(2026, 12, 14),  # RBI: no time zone
            "2026-12-11T09:30:00-05:00": date(2026, 12, 11),
            "2026-11-01": date(2026, 11, 1),
            "10 December, 2026": date(2026, 12, 10),
            "Dec 14, 2026": date(2026, 12, 14),
            "December 7 2026": date(2026, 12, 7),
            "24.07.2026": date(2026, 7, 24),
            "26 Oct, 2026 +0530": date(2026, 10, 26),
            "30 Sep 26, 09:00 AM": date(2026, 9, 30),
            "1st October 2026": date(2026, 10, 1),
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_date(text), want)

    def test_rejects_nonsense(self):
        self.assertIsNone(parse_date("no date here"))
        self.assertIsNone(parse_date(""))
        self.assertIsNone(parse_date("31 Feb 2026"))

    def test_find_date_in_text(self):
        self.assertEqual(find_date("Published on 3 Nov 2026 by the desk"), date(2026, 11, 3))


class DateFromUrl(unittest.TestCase):
    def test_patterns(self):
        cases = {
            "https://x/weekly-investment-commentary-en-us-20261214-ai.pdf": (date(2026, 12, 14), "day"),
            "https://x/uploads/Stock_Reco_00172_10_12_2026_7e30bddd46.pdf": (date(2026, 12, 10), "day"),
            "https://x/capital-market-outlook-dec-7-2026.html": (date(2026, 12, 7), "day"),
            "https://x/2026/12/03/post": (date(2026, 12, 3), "day"),
            "https://x/market-review-december-2026": (date(2026, 12, 1), "month"),
            "https://x/MarketOutlook/Sep-2026/Equity-Market-Outlook.html": (date(2026, 9, 1), "month"),
            "https://x/beigebook202611-summary.htm": (date(2026, 11, 1), "month"),
            "https://x/Equity%20Market%20Outlook%20for%20Oct%202026.pdf": (date(2026, 10, 1), "month"),
        }
        for url, want in cases.items():
            with self.subTest(url=url):
                self.assertEqual(date_from_url(url), want)

    def test_no_date(self):
        self.assertEqual(date_from_url("https://x/insights/articles/ai-buildout"), (None, ""))
        # Long ids must not be read as dates.
        self.assertEqual(date_from_url("https://x/Research/ViewResearchReport/7169"), (None, ""))
