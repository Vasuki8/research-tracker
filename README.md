# Research Tracker

A website that lists new market reports, outlooks and insights published by US banks and institutions, Indian
banks and institutions, and Indian mutual fund houses. Each entry has a title, publisher, date and a link to the
publisher's own page. Only metadata is stored: no report text, nothing behind a login or paywall.

## How it works

- `sources.json` lists every source: an RSS/Atom feed, an XML sitemap filtered by a URL pattern, or a public
  listing page whose report links match a pattern.
- `python -m tracker.collect` checks each source, respects `robots.txt` and crawl delays, and adds new items to
  `data/items.json`. Each source's health goes to `data/status.json`. One failing source never stops the others.
- `python -m tracker.build` writes the static site to `site/` (the page from `web/` plus `items.json` and
  `sources.json`). Filters by category, publisher, date range and text run in the browser; filter choices are kept
  in the page address so a filtered view can be bookmarked.
- `.github/workflows/update.yml` runs the tests and the collector twice a day and commits new data.

Dates: a report's own published date when the source gives one. When a page gives no date, the item shows the day
the tracker first found it ("first seen"). Items already on an undated page when its source was first checked have
no date and sort last.

## Run locally

    python -m unittest discover -s tests -t .
    python -m tracker.collect            # or: --only rbi-publications goldman-insights
    python -m tracker.build && python -m http.server -d site 8000

No third-party Python packages are needed (Python 3.11+). Node is only used for the page's filter tests.

## Adding a source

Add an entry to `sources.json` with `id`, `publisher`, `series`, `category` (`us`, `india`, `india_mf`), `type`
(`feed`, `sitemap`, `links`), `url` and, for sitemaps and listings, a `pattern` regex. Add a sample link to
`tests/test_sources.py`. Options: `title_include`/`title_exclude`, `max_items`, `max_age_days`, `ignore_lastmod`,
`title_strip`, `title_regex`, `title_template`, `title_prefix`, `scan: "text"` (links kept in page scripts),
`region_block: true` (the publisher's site refuses visitors from some regions: its reports get a label and a
news search link), `enabled: false`.

## Hosting

GitHub Pages, published by the Update workflow after each run: https://vasuki8.github.io/research-tracker/
