// Tests the page's filter logic (web/app.js) with Node's built-in assert. Run: node tests/app.test.js
const assert = require("assert");
const { filterItems, listDate, newsUrl } = require("../web/app.js");

const today = "2026-12-15";
const items = [
  { id: "1", title: "Fed note on inflation", publisher: "Federal Reserve Board", series: "FEDS Notes", category: "us", date: "2026-12-14", first_seen: "2026-12-15" },
  { id: "2", title: "Market Review December", publisher: "HDFC Mutual Fund", series: "Market Review", category: "india_mf", date: "2026-12-10", first_seen: "2026-12-11" },
  { id: "3", title: "Ecowrap: GST", publisher: "SBI Research", category: "india", date: null, first_seen: "2026-12-12" },
  { id: "4", title: "Old undated report", publisher: "SBI Research", category: "india", date: null, first_seen: "2026-12-01", backfill: true },
  { id: "5", title: "Autumn outlook", publisher: "Vanguard", category: "us", date: "2026-09-01", first_seen: "2026-12-01" },
];
const ids = (list) => list.map((i) => i.id).join(",");

assert.strictEqual(listDate(items[2]), "2026-12-12");
assert.strictEqual(listDate(items[3]), null);

// Newest first; the 30-day default hides old and undated-before-tracking items.
assert.strictEqual(ids(filterItems(items, { period: "30" }, today)), "1,3,2");
assert.strictEqual(ids(filterItems(items, { period: "7" }, today)), "1,3,2");
assert.strictEqual(ids(filterItems(items, { period: "all" }, today)), "1,3,2,5,4");
// Category, publisher, search.
assert.strictEqual(ids(filterItems(items, { period: "all", category: "india" }, today)), "3,4");
assert.strictEqual(ids(filterItems(items, { period: "all", publisher: "Vanguard" }, today)), "5");
assert.strictEqual(ids(filterItems(items, { period: "all", q: "market december" }, today)), "2");
assert.strictEqual(ids(filterItems(items, { period: "all", q: "feds notes" }, today)), "1");
// Custom range is inclusive.
assert.strictEqual(ids(filterItems(items, { period: "custom", from: "2026-12-10", to: "2026-12-12" }, today)), "3,2");
assert.strictEqual(ids(filterItems(items, { period: "custom", from: "2026-09-01", to: "2026-09-01" }, today)), "5");

// News search: publisher plus the first key words of the title, in Google News' India edition for Indian publishers.
const news = (it) => new URL(newsUrl(it)).searchParams;
const icra = { publisher: "ICRA", category: "india" };
assert.strictEqual(news({ ...icra, title: "GCCs to drive 45-50% of office absorption in FY2028" }).get("q"), "ICRA GCCs drive office absorption");
assert.strictEqual(news({ ...icra, title: "Yields eased; spread narrowed" }).get("q"), "ICRA Yields eased");
assert.strictEqual(news({ ...icra, title: "Policy impetus accelerating i..." }).get("q"), "ICRA Policy impetus accelerating");
assert.strictEqual(news({ ...icra, title: "India’s R&D #1" }).get("q"), "ICRA India’s R&D #1");
assert.strictEqual(news({ ...icra, title: "T" }).get("ceid"), "IN:en");
assert.strictEqual(news({ publisher: "Vanguard", category: "us", title: "T" }).get("ceid"), null);
console.log("app.js filter tests passed");
