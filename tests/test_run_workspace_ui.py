"""Regression contracts for the mainline and quick-clear workspaces (static UI)."""
from pathlib import Path
import unittest


STATIC = Path(__file__).resolve().parents[1] / "lanyue" / "static"


class RunWorkspaceUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = (STATIC / "app.js").read_text(encoding="utf-8")
        cls.css = (STATIC / "styles.css").read_text(encoding="utf-8")

    def test_both_pages_use_the_shared_calm_workspace_language(self):
        for marker in (
            "page tc-page rw-page rw-clear-page",
            "page tc-page rw-page rw-farm-page",
            "rw-farm-layout",
            "rw-clear-body",
            "rw-side",
            "rw-launch",
        ):
            self.assertIn(marker, self.app)
        self.assertIn("function runLootName(cat, id)", self.app)
        self.assertIn("runLootName(cat, cfg.loot)", self.app)

    def test_legacy_controls_and_confirmation_actions_are_retained(self):
        for control in (
            'id="farmMid" data-farm-field="mid"',
            'id="farmTimes" data-farm-field="times"',
            'data-farm-field="base_seconds"',
            'data-farm-field="boss_seconds"',
            'data-farm-field="round_seconds"',
            'id="farmSupplies"',
            'id="rwClearMid" data-clear-main-field="mid"',
            'id="rwClearTimes" data-clear-main-field="times"',
            'data-action="farm-open"',
            'data-action="farm-stop"',
            'data-action="clear-main-open"',
            'data-action="clear-elite-open"',
            'data-ep="open"',
        ):
            self.assertIn(control, self.app)

    def test_mainline_uses_its_number_field_without_preset_buttons(self):
        farm_block = self.app[self.app.index("function renderFarmPage()"):]
        farm_block = farm_block[:farm_block.index("\n  function ", 10)]
        self.assertNotIn("快捷次数", farm_block)
        self.assertNotIn("data-rw-farm-times", farm_block)
        self.assertNotIn("data-rw-farm-times", self.app)
        self.assertIn('id="farmTimes" data-farm-field="times"', farm_block)
        self.assertIn("input.dispatchEvent(new Event('input',{bubbles:true}));", self.app)

    def test_quick_main_clear_controls_update_the_same_saved_form_draft(self):
        self.assertIn("ui.clearTab = runTab.dataset.rwTab === 'elite' ? 'elite' : 'main';", self.app)
        self.assertIn("ui.clearMainDraft=readFarmForm();", self.app)
        self.assertIn("if (field === 'mid' || field === 'times') ui.clearMainDraft", self.app)
        self.assertIn("title.textContent = `${stage?.name || '等待选择关卡'} · ${Number.isFinite(times) && times > 0 ? times : '…'} 次`;", self.app)

    def test_safety_copy_and_mode_specific_policy_stay_visible(self):
        self.assertIn("会真实进入副本、战斗并改变背包或进度，不是预览。", self.app)
        self.assertIn("仅处理已通关关卡，不购买次数。", self.app)
        self.assertIn("消耗速通能量，不翻牌，不购买次数。", self.app)
        self.assertIn("主线与精英各自独立执行，不会自动修改今日安排。", self.app)
        self.assertIn("失败不会自动重发。", self.app)

    def test_both_views_choose_a_map_then_a_stage_with_a_boss_route(self):
        self.assertIn("function runMapPickerHTML(cat, cfg, kind)", self.app)
        self.assertIn("runMapPickerHTML(cat, cfg, 'farm')", self.app)
        self.assertIn("runMapPickerHTML(cat, cfg, 'clear')", self.app)
        for marker in (
            'id="farmMap" data-farm-map',
            'id="rwClearMap" data-clear-main-map',
            "el.matches('[data-farm-map]')",
            "el.matches('[data-clear-main-map]')",
            "ui.clearMainDraft = { ...readFarmForm(), mid: first.mid };",
            "ui.clearMainDraft = { ...clearMainConfig(), mid: first.mid };",
        ):
            self.assertIn(marker, self.app)
        self.assertIn("普通 + 隐藏 Boss 路线", self.app)
        self.assertIn("所属地图", self.app)
        self.assertIn(".rw-picker-grid", self.css)

    def test_new_styles_are_scoped_and_have_compact_layouts(self):
        for selector in (".rw-hero", ".rw-chip", ".rw-panel", ".rw-status", ".rw-tab", ".rw-policy-card"):
            self.assertIn(selector, self.css)
        self.assertIn("@media (max-width: 980px)", self.css)
        self.assertIn(".rw-farm-layout, .rw-clear-body { grid-template-columns: minmax(0,1fr); }", self.css)


if __name__ == "__main__":
    unittest.main()
