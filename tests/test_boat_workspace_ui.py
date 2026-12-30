"""Static UI contract for the standalone Time Boat workspace.

These tests do not load an account or send any game request. Browser evidence
for the real backend is recorded separately in docs/evidence.
"""
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class BoatWorkspaceUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (ROOT / "lanyue" / "static" / "app.js").read_text(encoding="utf-8")
        cls.css = (ROOT / "lanyue" / "static" / "styles.css").read_text(encoding="utf-8")

    def test_boat_is_first_class_next_to_one_click(self):
        self.assertIn("{ id: 'tool/clear', label: '一键通关', icon: 'swords' }, { id: 'tool/boat', label: '时光之舟', icon: 'sailboat' }", self.js)
        self.assertEqual(self.js.count("['inspect', 'farm', 'release', 'clear', 'boat', 'manhuang-team']"), 2)

    def test_generic_inspect_hides_boat_card_but_backend_branch_remains(self):
        self.assertIn("filter(item => item.id !== 'time_energy_exchange')", self.js)
        self.assertIn("query.id === 'time_energy_exchange' && query.boat?.items?.length === 11", self.js)

    def test_boat_page_has_explicit_readonly_check_and_renders_real_result(self):
        block = self.js[self.js.index("function renderBoatPage()"):self.js.index("// ───────────────────────────── One audited real write")]
        self.assertIn("独立工具 · 时光之舟", block)
        self.assertIn("data-query=\"time_energy_exchange\"", block)
        self.assertIn("query ? queryResultHTML(query) : idle", block)
        self.assertIn("默认关闭真实写入", block)
        self.assertNotIn("data-boat-direct-submit", block)

    def test_query_routes_boat_result_to_new_workspace(self):
        self.assertIn("id: id === 'time_energy_exchange' ? 'boat' : 'inspect'", self.js)
        self.assertIn("else if (viewId === 'boat') html = renderBoatPage();", self.js)
        self.assertIn(".boat-page-shell", self.css)


if __name__ == "__main__":
    unittest.main()
