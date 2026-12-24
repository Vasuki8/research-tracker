/* Research Tracker page: loads items.json and sources.json, filters in the browser, keeps filters in the URL. */
(function () {
  "use strict";

  const CATEGORY_LABELS = { us: "US banks & institutions", india: "India institutions", india_mf: "India mutual funds", india_pms: "India PMS managers" };
  const SHORT = { us: "US", india: "India", india_mf: "India MF", india_pms: "India PMS" };

  // The date an item is listed under: its published date, else the day it was first found.
  // Items found on a source's first check with no date have no listing date.
  function listDate(it) {
    if (it.date) return it.date;
    return it.backfill ? null : it.first_seen;
  }

  function isoDaysAgo(today, days) {
    const d = new Date(today + "T00:00:00Z");
    d.setUTCDate(d.getUTCDate() - days);
    return d.toISOString().slice(0, 10);
  }

  // Pure filter, also used by the tests.
  function filterItems(items, f, today) {
    const q = (f.q || "").trim().toLowerCase();
    let from = "", to = "";
    if (f.period === "custom") { from = f.from || ""; to = f.to || ""; }
    else if (f.period && f.period !== "all") { from = isoDaysAgo(today, Number(f.period)); }
    const out = items.filter((it) => {
      if (f.category && it.category !== f.category) return false;
      if (f.publisher && it.publisher !== f.publisher) return false;
      if (q) {
        const hay = (it.title + " " + it.publisher + " " + (it.series || "")).toLowerCase();
        if (!q.split(/\s+/).every((w) => hay.includes(w))) return false;
      }
      if (from || to) {
        const d = listDate(it);
        if (!d) return false;
        if (from && d < from) return false;
        if (to && d > to) return false;
      }
      return true;
    });
    out.sort((a, b) => {
      const da = listDate(a) || "", db = listDate(b) || "";
      if (da !== db) return da < db ? 1 : -1;
      return a.title.localeCompare(b.title);
    });
    return out;
  }

  function fmtDate(iso, precision) {
    if (!iso) return "";
    const d = new Date(iso + "T00:00:00Z");
    const opts = precision === "month" ? { month: "short", year: "numeric", timeZone: "UTC" } : { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" };
    return d.toLocaleDateString("en-GB", opts);
  }

  function safeUrl(u) {
    try { const p = new URL(u); return p.protocol === "https:" || p.protocol === "http:" ? p.href : null; } catch (e) { return null; }
  }

  // A Google News search for coverage of a report, for sites that refuse visitors from some regions. A whole title
  // tends to find nothing, so this uses the publisher and the first five key words of the title's first finding,
  // leaving out filler words, figures, financial years and a word cut off by "...".
  const FILLER = new Set(("a an the and or of in on at to by for from with amid as is are be its it than into likely expected projected " +
    "could may will remain remains continue continued").split(" "));
  function newsUrl(it) {
    const words = it.title.split(";")[0].replace(/\S*(\.{3}|…)\s*$/, "").split(/[\s,:()]+/)
      .filter((w) => w && !FILLER.has(w.toLowerCase()) && !/^([~\d]|FY\d|[HQ]\d$)/i.test(w));
    const p = new URLSearchParams({ q: [it.publisher, ...words.slice(0, 5)].join(" ") });
    if (it.category !== "us") { p.set("hl", "en-IN"); p.set("gl", "IN"); p.set("ceid", "IN:en"); }
    return "https://news.google.com/search?" + p;
  }

  function el(tag, attrs, children) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === "text") n.textContent = v; else if (v !== null && v !== undefined) n.setAttribute(k, v);
    }
    for (const c of children || []) if (c) n.append(c);
    return n;
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { filterItems, listDate, isoDaysAgo, fmtDate, newsUrl };
    return;
  }

  // ---- page ---------------------------------------------------------------------------------------------------
  const state = { items: [], sources: [], meta: {} };
  const $ = (id) => document.getElementById(id);
  const today = new Date().toISOString().slice(0, 10);
  const filters = { category: "", publisher: "", q: "", period: "30", from: "", to: "" };

  function readUrl() {
    const p = new URLSearchParams(location.search);
    for (const k of Object.keys(filters)) if (p.has(k)) filters[k] = p.get(k);
    if (!["7", "30", "90", "all", "custom"].includes(filters.period)) filters.period = "30";
    if (filters.category && !CATEGORY_LABELS[filters.category]) filters.category = "";
    if (p.get("view") === "sources") showView("sources");
  }
  function writeUrl() {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(filters)) if (v && !(k === "period" && v === "30")) p.set(k, v);
    if (!$("view-sources").hidden) p.set("view", "sources");
    const qs = p.toString();
    history.replaceState(null, "", qs ? "?" + qs : location.pathname);
  }

  function renderChips() {
    const box = $("cat-chips");
    box.textContent = "";
    const opts = [["", "All"]].concat(Object.entries(CATEGORY_LABELS));
    for (const [value, label] of opts) {
      const b = el("button", { type: "button", "aria-pressed": String(filters.category === value), text: label });
      b.addEventListener("click", () => { filters.category = value; filters.publisher = ""; update(); });
      box.append(b);
    }
  }

  function renderPublishers() {
    const sel = $("publisher");
    const names = [...new Set(state.items.filter((it) => !filters.category || it.category === filters.category).map((it) => it.publisher))].sort();
    if (filters.publisher && !names.includes(filters.publisher)) filters.publisher = "";
    sel.textContent = "";
    sel.append(el("option", { value: "", text: "All publishers" }));
    for (const n of names) sel.append(el("option", { value: n, text: n }));
    sel.value = filters.publisher;
  }

  function renderItems() {
    const list = filterItems(state.items, filters, today);
    const ol = $("items");
    ol.textContent = "";
    const frag = document.createDocumentFragment();
    const regionBlocked = new Set(state.sources.filter((s) => s.region_block).map((s) => s.id));
    for (const it of list.slice(0, 500)) {
      const href = safeUrl(it.url);
      const d = listDate(it);
      const when = el("div", { class: "when" }, [
        document.createTextNode(d ? fmtDate(d, it.date ? it.date_precision : "day") : "Date not given"),
        !it.date && d ? el("i", { text: "first seen" }) : null,
      ]);
      const title = href ? el("a", { class: "title", href, target: "_blank", rel: "noopener noreferrer", text: it.title }) : el("span", { class: "title", text: it.title });
      const by = el("div", { class: "by" }, [
        el("span", { class: "badge " + it.category, text: SHORT[it.category] || it.category }),
        document.createTextNode(it.publisher + (it.series ? " · " + it.series : "")),
      ]);
      const access = regionBlocked.has(it.source) ? el("div", { class: "access" }, [
        el("span", { class: "region", text: "May be blocked in your region" }),
        el("a", { href: newsUrl(it), target: "_blank", rel: "noopener noreferrer", "aria-label": "Search news coverage: " + it.title, text: "Search news coverage" }),
      ]) : null;
      frag.append(el("li", {}, [when, el("div", {}, [title, by, access])]));
    }
    ol.append(frag);
    const shown = Math.min(list.length, 500);
    $("count").textContent = list.length === 1 ? "1 report" : `${list.length} reports` + (list.length > shown ? `, showing the newest ${shown}` : "");
    $("empty").hidden = list.length > 0;
  }

  function renderSources() {
    const body = $("source-rows");
    body.textContent = "";
    const label = { ok: "Working", error: "Needs attention", blocked: "Needs attention", pending: "Not checked yet", disabled: "Paused" };
    const rows = [...state.sources].sort((a, b) => a.category.localeCompare(b.category) || a.publisher.localeCompare(b.publisher));
    for (const s of rows) {
      const page = safeUrl(s.page);
      body.append(el("tr", {}, [
        el("td", {}, [page ? el("a", { href: page, target: "_blank", rel: "noopener noreferrer", text: s.publisher }) : document.createTextNode(s.publisher)]),
        el("td", {}, [document.createTextNode(s.series || ""), s.note ? el("span", { class: "small", text: s.note }) : null]),
        el("td", { text: SHORT[s.category] || s.category }),
        el("td", { class: "state-" + s.state, text: label[s.state] || s.state }),
        el("td", { text: s.last_new ? fmtDate(s.last_new.slice(0, 10)) : "None yet" }),
        el("td", { class: "num", text: String(s.items) }),
      ]));
    }
  }

  function update() {
    $("filters").classList.toggle("show-custom", filters.period === "custom");
    for (const k of ["q", "period", "from", "to"]) if ($(k).value !== filters[k]) $(k).value = filters[k];
    renderChips();
    renderPublishers();
    renderItems();
    writeUrl();
  }

  function showView(view) {
    for (const v of ["reports", "sources"]) {
      $("view-" + v).hidden = v !== view;
      $("tab-" + v).setAttribute("aria-selected", String(v === view));
    }
  }

  function wire() {
    $("q").addEventListener("input", (e) => { filters.q = e.target.value; update(); });
    $("publisher").addEventListener("change", (e) => { filters.publisher = e.target.value; update(); });
    $("period").addEventListener("change", (e) => { filters.period = e.target.value; update(); });
    $("from").addEventListener("change", (e) => { filters.from = e.target.value; update(); });
    $("to").addEventListener("change", (e) => { filters.to = e.target.value; update(); });
    $("reset").addEventListener("click", () => { Object.assign(filters, { category: "", publisher: "", q: "", period: "30", from: "", to: "" }); update(); });
    for (const b of document.querySelectorAll(".tabs button")) b.addEventListener("click", () => { showView(b.dataset.view); writeUrl(); });
  }

  async function load() {
    const [items, sources] = await Promise.all([fetch("items.json").then((r) => r.json()), fetch("sources.json").then((r) => r.json())]);
    state.items = items.items || [];
    state.sources = sources.sources || [];
    state.meta = items.meta || {};
    if (state.meta.built) $("built").textContent = "Last updated " + new Date(state.meta.built).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) + ".";
  }

  wire();
  readUrl();
  load().then(() => { update(); renderSources(); }).catch(() => {
    $("count").textContent = "The list couldn't be loaded. Please refresh the page.";
  });
})();
