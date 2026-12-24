import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tracker.build import build

ROOT = Path(__file__).resolve().parent.parent


class Build(unittest.TestCase):
    def test_site_output(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "data").mkdir()
        sources = {"sources": [
            {"id": "a", "publisher": "A", "series": "S", "category": "us", "type": "feed", "url": "https://a/feed", "note": "n", "region_block": True},
            {"id": "b", "publisher": "B", "category": "india", "type": "feed", "url": "https://b/feed", "enabled": False},
        ]}
        (tmp / "sources.json").write_text(json.dumps(sources))
        items = [
            {"id": "1", "title": "T1", "publisher": "A", "series": "S", "category": "us", "source": "a", "url": "https://a/1",
             "date": "2026-12-14", "date_precision": "day", "first_seen": "2026-12-15", "needs_title": True},
            {"id": "2", "title": "T2", "publisher": "B", "category": "india", "source": "b", "url": "https://b/2",
             "date": None, "date_precision": "", "first_seen": "2026-12-15"},
        ]
        (tmp / "data" / "items.json").write_text(json.dumps(items))
        (tmp / "data" / "status.json").write_text(json.dumps({"a": {"state": "ok", "last_ok": "2026-12-15T06:00:00+00:00", "ignored": ["x"]}}))
        out = tmp / "site"
        result = build(tmp / "sources.json", tmp / "data", ROOT / "web", out)
        self.assertEqual(result, {"items": 1, "sources": 2})
        for name in ("index.html", "app.js", "style.css", "items.json", "sources.json"):
            self.assertTrue((out / name).exists(), name)
        pub = json.loads((out / "items.json").read_text())
        self.assertEqual([it["id"] for it in pub["items"]], ["1"])
        self.assertNotIn("needs_title", pub["items"][0])  # internal fields stay out of the public files
        srcs = {s["id"]: s for s in json.loads((out / "sources.json").read_text())["sources"]}
        self.assertEqual(srcs["a"]["state"], "ok")
        self.assertEqual(srcs["a"]["items"], 1)
        self.assertEqual(srcs["b"]["state"], "disabled")
        self.assertIs(srcs["a"]["region_block"], True)
        self.assertIs(srcs["b"]["region_block"], False)
        self.assertNotIn("ignored", json.dumps(srcs))
        shutil.rmtree(tmp)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PageFilters(unittest.TestCase):
    def test_node_filter_tests(self):
        r = subprocess.run(["node", str(ROOT / "tests" / "app.test.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
