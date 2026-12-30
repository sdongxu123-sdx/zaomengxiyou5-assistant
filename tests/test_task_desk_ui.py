"""Regression contracts for the unified game-module task desk (static UI)."""
from pathlib import Path
import unittest


STATIC = Path(__file__).resolve().parents[1] / "lanyue" / "static"


class TaskDeskUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = (STATIC / "app.js").read_text(encoding="utf-8")
        cls.css = (STATIC / "styles.css").read_text(encoding="utf-8")

    def test_one_desk_replaces_legacy_navigation(self):
        self.assertIn("function renderTaskDesk()", self.app)
        self.assertIn("function renderToday() { return renderTaskDesk(); }", self.app)
        self.assertIn("label:'今日任务', icon:'today', count:plan.length", self.app)
        self.assertNotIn("label:'一键日常'", self.app)

    def test_game_modules_have_explicit_membership_and_order(self):
        for section in ("gift", "growth", "dungeons", "weekly", "events", "arena", "draw"):
            self.assertIn(f"id: '{section}'", self.app)
        for key in ("RUN_MANHUANG", "RUN_HALO_SOLO", "RUN_STAR_MAZE", "RUN_DEMON_TOWER2"):
            self.assertIn(key, self.app)
        # Membership is explicit by task key, not indirectly by historical group.
        block = self.app.split("const TASK_DESK_SECTIONS", 1)[1].split("]);", 1)[0]
        self.assertIn("keys: ['RUN_MANHUANG', 'RUN_HALO_SOLO'", block)

    def test_desk_controls_reuse_saved_plan_actions(self):
        for action in ("tc-scope", "tc-category", "tc-show-all"):
            self.assertIn(f"action === '{action}'", self.app)
        self.assertIn("await applyPreset(preset)", self.app)
        self.assertIn("list.innerHTML = taskDeskListHTML()", self.app)
        self.assertIn("policyButton(task, true)", self.app)
        self.assertIn("switchButton(key, on, locked ? 'is-locked' : '')", self.app)

    def test_rows_are_grouped_and_scoped_styles_are_present(self):
        self.assertIn("class=\"tc-group tc-tone-", self.app)
        for selector in (".tc-hero", ".tc-board", ".tc-group-head", ".tc-row", ".tc-search", ".tc-empty"):
            self.assertIn(selector, self.css)
        self.assertIn(".tc-group:last-child .tc-row:last-child { border-bottom: 0; }", self.css)

    def test_each_enabled_row_has_a_single_run_action_with_saved_result(self):
        self.assertIn("function taskDeskLastResult(key)", self.app)
        self.assertIn("data-action=\"run-single\" data-key=\"${esc(key)}\"", self.app)
        self.assertIn("<span>单项执行</span>", self.app)
        self.assertIn("${taskDeskLastResult(key)}", self.app)
        for tone in ("is-active", "is-done", "is-failed", "is-stopped"):
            self.assertIn(tone, self.css)
        self.assertIn("grid-template-columns: 34px minmax(0, 1fr) minmax(174px, 222px) 92px 54px", self.css)

    def test_single_run_confirmation_names_only_this_task_and_carries_no_other_keys(self):
        # The native shell loads studio.js, not the retired app.js. The HTTP
        # single-run contract is also exercised against a fixture service.
        index = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn('src="/studio.js"', index)
        app = (STATIC / "studio.js").read_text(encoding="utf-8")
        self.assertIn("standalone:!desk.plan.has(m.single)", app)
        self.assertIn("if(single&&!findTask(single))return true;",app)
        self.assertIn("const keys=single?[single]:activePlanKeys()", app)
        self.assertIn("state.modal={single,keys,revision:runtime.boot.daily_revision,options:JSON.parse(JSON.stringify(options))}", app)
        self.assertIn("m.keys.map(key=>", app)
        self.assertIn("confirmed:m.keys,task_options:m.options", app)
        self.assertIn("m.single?{task_keys:m.keys}", app)


if __name__ == "__main__":
    unittest.main()
