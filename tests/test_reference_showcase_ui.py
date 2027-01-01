"""Contracts for the account and daily task workspace."""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "lanyue" / "static"


class ReferenceShowcaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (STATIC / "index.html").read_text(encoding="utf-8")
        cls.js = (STATIC / "studio.js").read_text(encoding="utf-8")
        cls.css = (STATIC / "studio.css").read_text(encoding="utf-8")

    def test_entry_is_the_showcase_and_only_loads_local_assets(self):
        self.assertIn('href="/studio.css"', self.html)
        self.assertIn('src="/studio.js"', self.html)
        self.assertIn('id="lxApp"', self.html)
        self.assertNotIn("http://", self.html)
        self.assertNotIn("https://", self.html)
        self.assertIn(".lx-log-dock", self.css)

    def test_sidebar_groups_all_available_reports_once(self):
        from lanyue.query_engine import DEFINITIONS
        links = re.findall(r"reportLink\('[^']+',([^)]+)\)", self.js)
        ids = [key for link in links for key in re.findall(r"'([^']+)'", link)]
        self.assertCountEqual(ids+["time_crystal","cave_progress","material_exchange"], [item["id"] for item in DEFINITIONS])
        self.assertNotIn("label:'材料置换'",self.js)
        self.assertNotIn("label:'活动福利'",self.js)
        for group,expected in (("growthNav",["magicWeapon","heartOverview","stove","gearAdvance","rebirthTrial"]),
                               ("otherGrowthNav",["fairyDispatch","fairyFeed","petOverview","collect","quick"])):
            block=self.js.split("{id:'"+group+"',",1)[1].split("]},",1)[0]
            self.assertEqual(re.findall(r"{id:'([^']+)'",block),expected)
        self.assertNotIn("taskNav()", self.js)
        self.assertNotIn("进度与库存", self.js)
        for hook in ('data-nav-group=', 'aria-expanded=', 'aria-current=', 'taskGroup(t)'):
            self.assertIn(hook, self.js)

    def test_only_connected_routes(self):
        for name in ("renderAccount","renderToday","renderLogs"):
            self.assertIn("function "+name+"()", self.js)
        for marker in ("data-demo", "TASK_GROUPS", "previewOnly", "示例任务"):
            self.assertNotIn(marker, self.js)
        for marker in ('data-auth-form="password"', 'data-auth-form="cookie"', 'data-auth-read-saves',
                       'data-task-toggle', 'data-find-elite', 'data-category', 'data-apply',
                       'data-batch', 'data-one', 'task_keys:m.keys', 'daily_revision'):
            self.assertIn(marker, self.js)

    def test_only_same_origin_api_is_used_and_no_browser_secret_storage(self):
        for forbidden in ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "localStorage", "sessionStorage", "document.cookie"):
            if forbidden == "fetch(":
                self.assertEqual(1, self.js.count(forbidden))
            else:
                self.assertNotIn(forbidden, self.js)
        self.assertNotIn("http://", self.js)
        self.assertNotIn("https://", self.js)
        endpoints = set(re.findall(r"['\"`](/api/[a-z0-9_/\-]+)", self.js))
        self.assertEqual({
            "/api/inventory-execution/start", "/api/inventory-execution/stop", "/api/market-execution/start", "/api/market-execution/stop",
            "/api/original", "/api/secondary", "/api/boat-execution/start", "/api/boat-execution/stop", "/api/favorites", "/api/toolbox", "/api/queries", "/api/queries/stop", "/api/game-release/refresh", "/api/game-release/sync-config",
            "/api/farm/preference", "/api/farm/start", "/api/farm/stop", "/api/clear/elite/start",
            "/api/local/log-window", "/api/logs/clear", "/api/logs/current", "/api/local/theme", "/api/local/tickets", "/api/accounts/note",
            "/api/local/plan-lock","/api/software-update/check","/api/software-update/download","/api/software-update/ready","/api/actions",
            "/api/bootstrap", "/api/plan", "/api/plan-tabs", "/api/runs", "/api/game-choice", "/api/station", "/api/runs/favorites", "/api/runs/stop",
            "/api/accounts/password/start",
            "/api/accounts/password/captcha",
            "/api/accounts/password/cancel",
            "/api/accounts/cookie",
            "/api/accounts/switch",
            "/api/accounts/saves", "/api/accounts/session", "/api/accounts/session/load",
            "/api/accounts/saves/switch", "/api/accounts/saves/create",
        }, endpoints)
        self.assertEqual(self.js.count("/api/accounts/saves/create"),1)
        create=self.js.split("if('qpCreate' in d){",1)[1].split("adoptBootstrap(r.workbench)",1)[0]
        self.assertIn("if(!await window.lyAsk(",create)
        self.assertLess(create.index("if(!await window.lyAsk("),create.index("/api/accounts/saves/create"))
        self.assertIn("confirm_create:true",create)
        self.assertIn("r.saves.active_slot!==slot",create)
        vote=self.js.split('function rebirthVoteClick',1)[1].split('function rebirthVoteDialog',1)[0]
        self.assertIn('data-rebirth-vote-confirm',vote)
        self.assertIn('confirmed:true',vote)
        self.assertIn("'/api/actions'",vote)

    def test_advanced_first_clear_navigation_only(self):
        view=self.js.split('function dungeonPage(',1)[1].split('let rebirthVoteDraft',1)[0]
        self.assertIn('data-first-kind="advanced"',view)
        self.assertIn('首通设置',view)
        self.assertIn('Number(s.mid)===Number(v.stage)',view)
        handler=self.js.split("const refTab=target.closest('[data-ref-tab]');",1)[1].split("if(target.closest('[data-route]",1)[0]
        self.assertIn('refView.dungeonKind=kind.key;refView.dungeonMid=stage.mid;',handler)
        self.assertIn('renderApp(false)',handler)
        self.assertNotIn('/api/',handler)

    def test_separate_save_confirm_and_secret_fields(self):
        for control in ("自动保存", "确认执行", "data-stop", "data-log-find", "data-search"):
            self.assertIn(control, self.js)
        self.assertIn('id="lxLoginPassword" name="lx-4399-password" type="password"', self.js)
        self.assertIn('id="lxCookieInput" name="lx-session-cookie" type="password"', self.js)
        self.assertIn("auth.pending = null", self.js)
        self.assertIn("passwordInput.value = ''", self.js)
        self.assertIn("cookieInput.value = ''", self.js)
        self.assertIn("credentials: 'same-origin'", self.js)
        self.assertIn("cache: 'no-store'", self.js)


if __name__ == "__main__":
    unittest.main()
