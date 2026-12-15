"""Checks the real source list: it loads, and each pattern matches a link of the shape the publisher used in
December 2026 (copied from the source survey) while rejecting an unrelated page on the same site."""

import re
import unittest
from pathlib import Path

from tracker.collect import load_sources

ROOT = Path(__file__).resolve().parent.parent

SAMPLES = {
    "fed-board-beige-book": ("https://www.federalreserve.gov/monetarypolicy/beigebook202611-summary.htm", "https://www.federalreserve.gov/monetarypolicy/beige-book-default.htm"),
    "goldman-insights": ("https://www.goldmansachs.com/insights/articles/german-exports-rebound-amid-demand-from-the-us-eu-and-ai-buildout", "https://www.goldmansachs.com/insights/top-of-mind"),
    "jpm-am-market-insights": ("https://am.jpmorgan.com/us/en/asset-management/adv/insights/market-insights/market-updates/weekly-market-recap/", "https://am.jpmorgan.com/us/en/asset-management/adv/products/"),
    "morgan-stanley-insights": ("https://www.morganstanley.com/insights/podcasts/thoughts-on-the-market/gold-prices-steady-rise-amy-gower", "https://www.morganstanley.com/insights"),
    "bofa-institute": ("https://institute.bankofamerica.com/economic-insights/consumer-checkpoint-december-2026.html", "https://institute.bankofamerica.com/about.html"),
    "merrill-cmo": ("https://www.ml.com/capital-market-outlook/capital-market-outlook-dec-7-2026.html", "https://www.ml.com/capital-market-outlook/capital-market-outlook-dec-7-2026.recent.html"),
    "citi-insights": ("https://www.citigroup.com/global/insights/markets-edition-crowded-out-where-positioning-is-driving-cross-asset-returns", "https://www.citigroup.com/global/about-us"),
    "wells-fargo-economics": ("https://wellsfargo.bluematrix.com/links2/doc/html/0b7e1c2a-3d4f-4a5b-8c9d-0e1f2a3b4c5d", "https://www.wellsfargo.com/cib/insights/"),
    "blackrock-weekly": ("https://www.blackrock.com/gls-download/literature/market-commentary/weekly-investment-commentary-en-us-20261214-the-next-phase-of-the-ai-revolution.pdf", "https://www.blackrock.com/corporate/literature/fact-sheet/x.pdf"),
    "vanguard-insights": ("https://corporate.vanguard.com/content/corporatesite/us/en/corp/articles/focus-long-term-market-results.html", "https://corporate.vanguard.com/content/corporatesite/us/en/corp/who-we-are.html"),
    "schwab-commentary": ("https://www.schwab.com/learn/story/market-outlook", "https://www.schwab.com/learn/topic/stocks"),
    "pimco-insights": ("https://www.pimco.com/us/en/insights/the-ai-driven-productivity-tide-may-not-lift-all-boats", "https://www.pimco.com/us/en/about-us"),
    "sbi-research": ("https://sbi.bank.in/documents/13958/14472/03102026_Pre_Monetary_Policy_Oct26_SBI+Research.pdf/26e9ae73-1234", "https://sbi.bank.in/web/personal-banking"),
    "bob-thematic": ("https://bankofbaroda.bank.in/-/media/project/bob/countrywebsites/india/economic-scenario/thematic-reports/2026/26-12/rbi-general-purpose-bonds-for-banks-10-08.pdf", "https://bankofbaroda.bank.in/-/media/project/bob/forms/account-opening.pdf"),
    "bob-monthly": ("https://bankofbaroda.bank.in/-/media/project/bob/countrywebsites/india/economic-scenario/monthly/2026/nov-26/monthly-economic-review.pdf", "https://bankofbaroda.bank.in/-/media/project/bob/countrywebsites/india/economic-scenario/thematic-reports/2026/x.pdf"),
    "icici-bank-erg": ("https://www.icici.bank.in/content/dam/icicibank/india/erg/monthly-reports/Monthly_Economic_Update_2026.pdf", "https://www.icici.bank.in/content/dam/icicibank/india/forms/x.pdf"),
    "kotak-securities": ("https://www.kotakneo.com/uploads/Stock_Reco_00172_10_12_2026_7e30bddd46.pdf", "https://www.kotakneo.com/uploads/brochure.pdf"),
    "crisil-insights": ("https://www.crisil.com/content/intelligence/en/homepage/what-we-think/all-our-thinking/reports/2026/12/wired-for-growth.html", "https://www.crisil.com/content/crisilcom/en/home/what-we-think/all-our-thinking.html"),
    "icra-research": ("https://www.icra.in/Research/ViewResearchReport/7169", "https://www.icra.in/Research/AllResearchReports"),
    "sebi-working-papers": ("https://www.sebi.gov.in/reports-and-statistics/research/sep-2024/study-on-x_86459.html", "https://www.sebi.gov.in/legal/circulars/sep-2024/x_86459.html"),
    "union-bank-research": ("https://www.unionbankofindia.bank.in/pdf/india-sept26-wpi-surprised-at-4yr-highs-on-broad-based-pickup-led-by-core-sub-segment.pdf", "https://www.unionbankofindia.bank.in/en/pdf/x.pdf"),
    "axis-bank-research": ("https://www.axis.bank.in/burgundy-private/economic-research-monsoon-passes-2009-level-crop-risks-remain", "https://www.axis.bank.in/burgundy-private/our-insights"),
    "dea-monthly-review": ("https://dea.gov.in/files/monthly_economic_report_documents/Monthly%20Economic%20Review%20February%202026.pdf", "https://dea.gov.in/files/budget.pdf"),
    "icicipru-mf-month-gone-by": ("https://www.icicipruamc.com/blob/knowledgecentre/story-mania/month-gone-by/September%202026.pdf", "https://www.icicipruamc.com/blob/knowledgecentre/general-material/market-outlook/monthly/x.pdf"),
    "icicipru-mf-insights": ("https://www.icicipruamc.com/blob/knowledgecentre/ipru-insights/IPRU%20INSIGHTS_Issue%2005,%202026.pdf", "https://www.icicipruamc.com/blob/knowledgecentre/story-mania/month-gone-by/September%202026.pdf"),
    "carnelian-letters": ("https://carneliancapital.co.in/letters-to-investors/state-of-indian-markets-jambavan-moment", "https://carneliancapital.co.in/blog/the-role-of-liquidity-in-portfolio-construction"),
    "sageone-memo": ("https://sageoneinvestments.com/sageone-investor-memo-jan-2026/", "https://sageoneinvestments.com/slmp-investor-memo-october-2026/"),
    "sageone-slmp-memo": ("https://sageoneinvestments.com/slmp-investor-memo-october-2026/", "https://sageoneinvestments.com/sageone-investor-memo-jan-2026/"),
    "renaissance-newsletter": ("https://www.renaissanceinvest.in/assets/pdf/newsletter/Renaissance Monthly Newsletter - April 2025.pdf", "https://www.renaissanceinvest.in/assets/pdf/newsletter/ET - Lee Kuan Yew.pdf"),
    "capitalmind-letters": ("https://wealthub.capitalmind.in/blog/three-signs-the-tide-is-turning-our-way", "https://wealthub.capitalmind.in/blog/tag/investor-letters"),
    "wright-pms-letter": ("https://www.wrightresearch.in/blog/pms-newsletter-december-2026-market-rising-funds-not/", "https://www.wrightresearch.in/blog/tag/pms-monthly-letter/"),
    "marcellus-newsletter": ("https://marcellus.in/newsletter/marcellus-erudite/portfolio-snapshot-for-oct-26/", "https://marcellus.in/newsletter/"),
    "ask-im-monthly": ("https://content.askfinancials.com/uploads/Monthly_Outlook_October_2026_6d492b32f7.pdf", "https://content.askfinancials.com/uploads/Factsheet_October_2026_6d492b32f7.pdf"),
    "abakkus-insights": ("https://insights.abakkusinvest.com/what-we-are-seeing-wwas-1-215/", "https://insights.abakkusinvest.com/abakkus-press-release-launch/"),
    "ambit-newsletter": ("https://www.ambit.co/newsletter/newsletter-december-2026/", "https://www.ambit.co/newsletter/?page=2"),
    "hdfc-mf-market-review": ("https://www.hdfcfund.com/learn/macros-markets-more/market-review/market-review-december-2026", "https://www.hdfcfund.com/learn/macros-markets-more/hdfc-mf-yearbook/hdfc-mf-yearbook-2026"),
    "icicipru-mf-outlook": ("https://www.icicipruamc.com/blob/knowledgecentre/general-material/market-outlook/monthly/Equity%20Market%20Outlook%20for%20Oct%202026.pdf", "https://www.icicipruamc.com/blob/knowledgecentre/factsheet/x.pdf"),
    "nippon-mf-outlook": ("https://mf.nipponindiaim.com/LearnAndInvest/MarketOutlook/September-2026/Equity-Market-Outlook.html", "https://mf.nipponindiaim.com/LearnAndInvest/Other/x.html"),
    "kotak-mf-outlook": ("https://www.kotakmf.com/Information/blogs/monthly-market-outlook-by-mr-nilesh-shah-india-an-oasis-in-global-desert", "https://www.kotakmf.com/Information/blogs/what-is-sip"),
    "uti-mf-blogs": ("https://www.utimf.com/blogs/are-markets-underpricing-risks-ai-capex-boom", "https://www.utimf.com/mutual-funds/x"),
    "dsp-mf-netra": ("https://www.dspim.com/latest-literature/dspnetra-5thnov26.pdf", "https://www.dspim.com/latest-literature/factsheet.pdf"),
    "ppfas-outreach": ("https://amc.ppfas.com/newsletter/2026/outreach-october-2026/", "https://amc.ppfas.com/newsletter/index.php"),
    "motilal-mf-outlook": ("https://www.motilaloswalmf.com/motilal-oswal-edge/articles/monthly-market-outlook-november-2026-by-prateek-agrawal", "https://www.motilaloswalmf.com/motilal-oswal-edge/articles/what-is-nav"),
    "tata-mf-house-view": ("https://www.tatamutualfund.com/expert-speak/equity-house-view/equity-house-view-october-2026-01-10-2026", "https://www.tatamutualfund.com/expert-speak/equity-house-view"),
}


class SourceList(unittest.TestCase):
    def setUp(self):
        self.sources = {s["id"]: s for s in load_sources(ROOT / "sources.json")}

    def test_every_category_is_covered(self):
        cats = {s["category"] for s in self.sources.values()}
        self.assertEqual(cats, {"us", "india", "india_mf", "india_pms"})

    def test_urls_are_https(self):
        for s in self.sources.values():
            self.assertTrue(s["url"].startswith("https://"), s["id"])

    def test_every_pattern_source_has_a_sample(self):
        with_pattern = {sid for sid, s in self.sources.items() if s["type"] in ("sitemap", "links")}
        self.assertEqual(with_pattern - set(SAMPLES), set())

    def test_patterns_match_real_link_shapes(self):
        for sid, (good, bad) in SAMPLES.items():
            with self.subTest(source=sid):
                rx = re.compile(self.sources[sid]["pattern"])
                self.assertTrue(rx.search(good), f"{sid} should match {good}")
                self.assertFalse(rx.search(bad), f"{sid} should not match {bad}")
