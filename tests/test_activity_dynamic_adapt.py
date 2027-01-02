"""限时活动动态轮换适配与新增执行器的纯离线测试（零游戏网络、零真实账号）。"""
from __future__ import annotations

import copy
import io
import json
import sys
import time
import types
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "engine" / "core", ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import activity_availability as avail
import lanyue_mirror_boss_runner as mirror
import my_daily_catalog as mdc
import my_daily_policy as policy
import rebirth_trial as rt
import teacher_trial as tt
import thanksgiving_login as login_mod
import lanyue_rebirth_runner as rebirth_runner

from lanyue import activity_intel as intel
from lanyue.catalog import TASKS, default_options
from lanyue.engine import REAL_TASK_KEYS, LegacyEngine
from lanyue.release_monitor import BEIJING

NEW_REAL_KEYS = (
    "RUN_ACT_XWUKONG", "RUN_ACT_XYAOYAO", "RUN_ACT_XYANGJIAN", "RUN_ACT_XSHASENG",
    "RUN_ACT_DRAGON", "RUN_ACT_FIGHT_GM", "RUN_ACT_CHRISTMAS",
    "RUN_THANKSGIVING_LOGIN", "RUN_REBIRTH_TRIAL",
)
WIN_START = "2026/12/20-00:00:00"
WIN_END = "2026/12/27-23:59:59"


def _activity(aid, name, *, dungeons=None, pos="-1", kind=1, start=WIN_START, end=WIN_END):
    row = {"id": aid, "name": name, "posName": pos, "type": kind,
           "shelfTime": start, "underTime": end, "weekDay": "0;1;2;3;4;5;6"}
    if dungeons is not None:
        row["dungeonId"] = ";".join(str(m) for m in dungeons)
    return row


class DynamicRotationTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-dynamic-rot-")
        self.addCleanup(self.tmp.cleanup)
        self.core = Path(self.tmp.name)
        self.folder = self.core / "cg_config_out_cg1_20261220_1"
        self.folder.mkdir()
        self.now = datetime(2026, 12, 22, 12, 0, tzinfo=BEIJING)

    def write(self, name, value):
        (self.folder / (name + ".json")).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def _write_fixture(self):
        # 全部为「下一周新编号/新名称」的活动，活动字典键也故意使用行号而非活动ID。
        rows = [
            _activity(88001, "新春三日签到礼"),
            _activity(88002, "魔神幻境·悟空", dungeons=(500114, 500115)),
            _activity(88003, "圣诞魔人新春返场", dungeons=(500101, 500130)),
            _activity(88004, "挑战GM跨年场", dungeons=(500112, 500113)),
            _activity(88005, "轮回试炼-斗战胜佛"),
            _activity(88006, "2027新禧盛典"),
            _activity(88007, "2027新禧盛典每日任务"),
            _activity(88008, "2027新禧盛典提前预告", start="2026/12/28-00:00:00", end="2026/12/30-00:00:00"),
            _activity(88009, "元旦超值礼包", kind=0),
            _activity(88010, "累计充值回馈", pos="0;0;rechargeThank"),
            _activity(88011, "快速养成总活动时间", pos="0;0;speedDevelop"),
            _activity(88012, "幻兽大作战"),
            _activity(88013, "GM切磋"),  # 同名诱饵：没有官方 dungeonId 关联
            _activity(88099, "往期已结束辅助活动", start="2026/11/01-00:00:00", end="2026/11/10-23:59:59"),
        ]
        # 用行号作字典键，验证不依赖 JSON key == activityId。
        self.write("Activity", {str(i + 1): row for i, row in enumerate(rows)})
        for name in ("Pet", "Shop", "Prop"):
            self.write(name, {})
        self.write("Dungeon", {})
        self.write("CyclicTrial", {"1":{"activityId":88005}})
        # 与本测试无关的官方关联字段统一指向已过期辅助活动 88099，避免干扰当期分类且 failed 为空。
        self.write("StoveHelper", {"1": {"activityId": 88099}})
        self.write("ActivityCommon", {"1": {"xiongShouId": "88099"}})
        self.write("HolidayWelfareHelper", {"1": {"activityId": "88006"}})
        self.write("CloudLadderHelp", {"1": {"activityId": "88099"}})
        self.write("Common", {"1": {"relicTreasureActivityId": "88099", "landingRewardOther": "88001"}})

    def test_new_activity_ids_and_names_bind_to_real_tasks_without_hardcoded_ids(self):
        self._write_fixture()
        from lanyue.release_monitor import activity_radar
        radar = activity_radar(now=lambda: self.now, core_dir=self.core)
        self.assertEqual(radar["error"], "")
        self.assertEqual(radar["coverage_errors"], [])
        rows = {row["id"]: row for row in radar["activities"]}

        linked_expected = {
            "88001": ["RUN_THANKSGIVING_LOGIN"],
            "88002": ["RUN_ACT_XWUKONG"],
            "88003": ["RUN_ACT_CHRISTMAS"],
            "88004": ["RUN_ACT_FIGHT_GM"],
            "88005": ["RUN_REBIRTH_TRIAL"],
            "88006": ["RUN_CELEBRATION"],
            "88007": ["RUN_CELEBRATION"],  # 同窗口子日程继承主活动任务
        }
        for aid, keys in linked_expected.items():
            with self.subTest(aid=aid):
                cap = rows[aid]["capability"]
                self.assertEqual(cap["state"], "linked")
                self.assertEqual(cap["badge"], "可执行")
                self.assertEqual(cap["task_keys"], keys)
                for key in cap["task_keys"]:
                    self.assertIn(key, REAL_TASK_KEYS)
                    self.assertIn(key, TASKS)

        # 提前预告窗口不在父活动窗口内 -> 不继承链接。
        self.assertNotEqual(rows["88008"]["capability"]["state"], "linked")
        for aid in ("88009", "88010"):
            self.assertEqual(rows[aid]["capability"]["category"], "benefit")
            self.assertEqual(rows[aid]["capability"]["badge"], "礼包/充值")
            self.assertEqual(rows[aid]["capability"]["task_keys"], [])
        self.assertEqual(rows["88011"]["capability"]["category"], "overview")
        self.assertEqual(rows["88011"]["capability"]["badge"], "活动总览")
        for aid in ("88012", "88013"):
            self.assertEqual(rows[aid]["capability"]["category"], "unreviewed")
            self.assertEqual(rows[aid]["capability"]["badge"], "未接入自动执行")
            self.assertEqual(rows[aid]["capability"]["task_keys"], [])

    def test_rotation_over_time_same_code_picks_new_activity_after_config_update(self):
        """模拟周二热更：同名前缀/同副本规则自动从旧期活动切到新期活动。"""
        old_rows = [_activity(1175, "挑战镜像_邪二郎神", dungeons=(500121, 500122),
                              start="2026/12/01-00:00:00", end="2026/12/27-23:59:59")]
        self.write("Activity", {str(r["id"]): r for r in old_rows})
        links_old, _ = intel.product_activity_links(self.folder)
        self.assertEqual(links_old.get("1175"), ["RUN_ACT_XYANGJIAN"])

        # 更新配置：旧活动下架移除，换成全新活动ID的新一期邪悟空/邪瑶瑶/轮回/登录
        new_rows = [
            _activity(99101, "挑战镜像_邪悟空·新春", dungeons=(500114, 500115)),
            _activity(99102, "挑战镜像_邪瑶瑶·新春", dungeons=(500137, 500138)),
            _activity(99103, "轮回试炼-混世魔王", start="2026/12/22-00:00:00", end="2027/01/04-23:59:59"),
            _activity(99104, "春节七日登录", start="2026/12/22-00:00:00", end="2027/01/28-23:59:59"),
        ]
        self.write("Activity", {str(r["id"]): r for r in new_rows})
        self.write("Common", {"1": {"relicTreasureActivityId": "99104", "landingRewardOther": "99104"}})
        self.write("CyclicTrial", {"1":{"activityId":99103}})
        links_new, failed = intel.product_activity_links(self.folder)
        self.assertNotIn("1175", links_new)
        self.assertEqual(links_new.get("99101"), ["RUN_ACT_XWUKONG"])
        self.assertEqual(links_new.get("99102"), ["RUN_ACT_XYAOYAO"])
        self.assertEqual(links_new.get("99103"), ["RUN_REBIRTH_TRIAL"])
        self.assertIn("RUN_THANKSGIVING_LOGIN", links_new.get("99104", []))


def _synthetic_mirror_tables():
    common = {"1": {}}
    activities, dungeons, drops, props = {}, {}, {}, {}
    props["90001"] = {"id": 90001, "type": "item", "isConsume": 0}
    drops["1"] = {"id": 1, "type": 1, "itemId": "90001;-1"}
    for idx, (code, spec) in enumerate(mirror.BOSSES.items()):
        aid = 77000 + idx
        m0, m1 = spec["mids"]
        activities[str(aid)] = {"id": aid, "name": spec["title"] + "新一期", "dungeonId": f"{m0};{m1}"}
        for mid, name in ((m0, spec["title"] + "(普通)"), (m1, spec["title"] + "(噩梦)")):
            dungeons[str(mid)] = {"id": mid, "name": name, "activityId": aid,
                                  "dailyCountMax": 2, "dropId": "1"}
    return common, activities, dungeons, drops, props


class MirrorPolicyRotationTests(unittest.TestCase):
    def test_policy_derives_activity_id_from_current_tables_for_all_11_bosses(self):
        policy = mirror._policy_from_tables(*_synthetic_mirror_tables())
        self.assertEqual(set(policy), set(mirror.BOSSES))
        for idx, (code, spec) in enumerate(mirror.BOSSES.items()):
            with self.subTest(code=code):
                self.assertEqual(policy[code]["activity_id"], 77000 + idx)
                self.assertEqual(policy[code]["daily_max"], 2)
                self.assertEqual(policy[code]["key"], spec["key"])
                self.assertEqual(policy[code]["stages"]["normal"]["rewards"], frozenset({"90001"}))

    def test_policy_rejects_drop_or_quota_or_stage_mismatch(self):
        # 掉落 type 非 1
        tables = list(_synthetic_mirror_tables())
        bad_drops = copy.deepcopy(tables[3])
        bad_drops["1"]["type"] = 2
        with self.assertRaisesRegex(RuntimeError, "掉落"):
            mirror._policy_from_tables(tables[0], tables[1], tables[2], bad_drops, tables[4])
        # 道具 type 非 item
        bad_props = copy.deepcopy(tables[4])
        bad_props["90001"]["type"] = "exp"
        with self.assertRaises(RuntimeError):
            mirror._policy_from_tables(tables[0], tables[1], tables[2], tables[3], bad_props)
        # 普通/噩梦每日上限不一致
        bad_dun = copy.deepcopy(tables[2])
        bad_dun["500108"]["dailyCountMax"] = 3
        with self.assertRaises(RuntimeError):
            mirror._policy_from_tables(tables[0], tables[1], bad_dun, tables[3], tables[4])
        # 两个副本指向不同 activityId（跨期拼接）
        bad_dun2 = copy.deepcopy(tables[2])
        bad_dun2["500108"]["activityId"] = 999999
        with self.assertRaises(RuntimeError):
            mirror._policy_from_tables(tables[0], tables[1], bad_dun2, tables[3], tables[4])


class _FakeLoginFlow:
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def request(self, route, params):
        self.calls.append((route, copy.deepcopy(params)))
        if isinstance(self.reply, Exception):
            raise self.reply
        return copy.deepcopy(self.reply)


class HolidayLoginTests(unittest.TestCase):
    def setUp(self):
        self.activity_row = {"status": "open", "id": 88001, "name": "新春三日签到礼"}
        self.days = [{"day": i, "items": ["101"], "counts": [1]} for i in (1, 2, 3)]
        self.now = datetime(2026, 12, 23, 10, 0, tzinfo=BEIJING)
        self.today_ms = int(self.now.timestamp() * 1000)
        self.yesterday_ms = int(datetime(2026, 12, 22, 10, 0, tzinfo=BEIJING).timestamp() * 1000)

    def _info(self, day, last_ms):
        return {"uid": "1", "landingRewardOther": {"day": day, "lastGetTime": last_ms},
                "ticket": 50, "yuanbao": 60}

    def _run_claim(self, info_seq, reply, gate=(True, ""), *, preview=False):
        flow = _FakeLoginFlow(reply)
        with mock.patch.object(login_mod, "availability_snapshot", return_value={login_mod.TASK: self.activity_row}), \
             mock.patch.object(login_mod, "load_days", return_value=self.days), \
             mock.patch.object(login_mod, "enter", side_effect=list(info_seq)), \
             mock.patch.object(login_mod, "_gate_allows", return_value=gate):
            with redirect_stdout(io.StringIO()):
                return login_mod.claim(flow, 0, now=self.now, preview=preview), flow

    def test_preview_never_sends_claim(self):
        result,flow=self._run_claim([self._info(0,self.yesterday_ms)],None,preview=True)
        self.assertTrue(result["can_claim"])
        self.assertFalse(flow.calls)

    def test_claims_one_tier_once_and_verifies_refresh(self):
        reply = {"code": 200, "landingReward": {"day": 1, "lastGetTime": self.today_ms}, "give": []}
        result, flow = self._run_claim(
            [self._info(0, self.yesterday_ms), self._info(1, self.today_ms)], reply)
        self.assertIsNotNone(result)
        self.assertEqual(result["after"]["day"], 1)
        route_calls = [c for c in flow.calls if c[0] == login_mod.ROUTE]
        self.assertEqual(route_calls, [(login_mod.ROUTE, {})])

    def test_already_claimed_today_or_gate_blocked_sends_no_claim(self):
        result, flow = self._run_claim([self._info(1, self.today_ms)], None)
        self.assertIsNone(result)
        self.assertEqual(flow.calls, [])
        result, flow = self._run_claim([self._info(0, self.yesterday_ms)], None, gate=(False, "等级不足"))
        self.assertIsNone(result)
        self.assertEqual(flow.calls, [])

    def test_anomalous_reply_or_consume_never_retries(self):
        for bad_reply in (
            {"code": 200, "consume": [{"subType": "ticket", "count": 5}], "landingReward": {"day": 1}},
            {"code": 200, "landingReward": {"day": 2}},
            {"code": 200},
        ):
            with self.subTest(bad_reply=bad_reply):
                with self.assertRaises(RuntimeError):
                    self._run_claim([self._info(0, self.yesterday_ms)], bad_reply)


class RebirthRunnerTests(unittest.TestCase):
    def _info(self, cur, rewards):
        return {"uid": "1", "rebirthTower": {"cur": cur, "actId": 88005, "score": cur * 10000, "reward": rewards}, "bag":{"item":{},"rune":{},"itemBagMax":10,"consumablesBagMax":10}}

    def test_claims_only_reached_unclaimed_stages_once(self):
        box = {"info": self._info(3, {"1800103": 1}), "writes": []}
        initial = self._info(3, {"1800103": 1})

        def fake_rt_run(flow, init, refresh, request, wait=10, sleep=None, log=None, max_layer=None,policy=None):
            self.assertEqual(max_layer,13)
            # 模拟挑战推进到第6层
            box["info"] = self._info(6, {"1800103": 1, "1800106": 1, "1800109": 1})
            return {"cur": 6, "actId": 88005, "score": 60000, "reward": {}}

        class Flow:
            def request(self, route, params):
                self.route_calls.append((route, params)) if hasattr(self, "route_calls") else None
                box["writes"].append((route, params))
                if route.endswith("getReward"):
                    layer = int(params["id"]) - 1800100
                    if layer == 6:
                        # 第6层领取后标记故意不变化 -> 应当立即停止
                        pass
                    else:
                        box["info"]["rebirthTower"]["reward"][str(params["id"])] = 0
                        box["info"]["bag"]["item"]["101"]={"id":101,"count":1,"isConsume":0}
                return {"code": 200, "give": []}

        flow = Flow()
        flow.route_calls = []

        def enter(_flow, _slot):
            return copy.deepcopy(box["info"])

        fake_policy={"activity_id":88005,"official_max":30,"challenge_max":20,"rewards":{x:{"id":1800100+x,"pid":"101","count":1,"kind":0} for x in (3,6,9)}}
        with mock.patch("lanyue_rebirth_policy.load_policy",return_value=fake_policy), \
             mock.patch.object(avail,"rebirth_task_window",return_value={"status":"open","id":88005}), \
             mock.patch.object(avail, "require_open", return_value=None), \
             mock.patch.object(rt, "run", side_effect=fake_rt_run), \
             mock.patch.object(rt, "wallet", return_value={"ticket": 1, "yuanbao": 2}), \
             mock.patch.object(tt, "enter", side_effect=enter):
            with redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(RuntimeError, "标记未按预期变化"):
                    rebirth_runner.run(flow, initial, 0, sleep=lambda s: None, wait=10, max_layer=13)

        reward_routes = [p for r, p in flow.route_calls if r.endswith("getReward")]
        self.assertEqual(reward_routes, [{"id": 1800103}, {"id": 1800106}], "第3层领1次，第6层失败只发1次且不重试，未达标的第9层不领")


class BridgeAndPolicyWiringTests(unittest.TestCase):
    def test_new_keys_registered_in_bridge_catalog_and_policy_flags(self):
        self.assertEqual(REAL_TASK_KEYS[-9:], NEW_REAL_KEYS)
        catalog_rows = json.loads((ROOT / "lanyue" / "catalog.json").read_text(encoding="utf-8"))["tasks"]
        base_tasks = [(str(r["name"]), str(r["key"]), False, False, str(r.get("note") or "")) for r in catalog_rows]
        bridge_catalog = mdc.catalog(base_tasks)
        allowed = {row[1] for row in bridge_catalog if not row[3] and str(row[1]).startswith("RUN_")}
        for key in NEW_REAL_KEYS:
            self.assertIn(key, allowed)
            self.assertFalse(TASKS[key]["paid"])
            self.assertEqual(TASKS[key]["group_id"], "limited-events")
        # 两个新任务键显式在 PURE_TASKS 中，保证桥接目录必然包含它们。
        self.assertIn("RUN_ACT_CHRISTMAS", {r[0] for r in mdc.PURE_TASKS})
        self.assertIn("RUN_REBIRTH_TRIAL", {r[0] for r in mdc.PURE_TASKS})

        adapter_map = {
            "RUN_ACT_XWUKONG": "XWUKONG_ADAPTER", "RUN_ACT_XYAOYAO": "XYAOYAO_ADAPTER",
            "RUN_ACT_XYANGJIAN": "XYANGJIAN_ADAPTER", "RUN_ACT_XSHASENG": "XSHASENG_ADAPTER",
            "RUN_ACT_DRAGON": "DRAGON_ADAPTER", "RUN_ACT_FIGHT_GM": "FIGHT_GM_ADAPTER",
            "RUN_ACT_CHRISTMAS": "CHRISTMAS_ADAPTER", "RUN_REBIRTH_TRIAL": "REBIRTH_TRIAL_ADAPTER",
        }
        for key, adapter in adapter_map.items():
            module = types.SimpleNamespace(**{key: True, "RUN_ACTIVITY": False})
            policy.configure(module, [key], bridge_catalog)
            self.assertTrue(getattr(module, adapter))
            self.assertFalse(getattr(module, key, False))
            self.assertFalse(module.RUN_ACT_XINGTIAN)
            self.assertFalse(module.RUN_ACT_MONKIAN)
        module = types.SimpleNamespace(RUN_THANKSGIVING_LOGIN=False)
        policy.configure(module, ["RUN_THANKSGIVING_LOGIN"], bridge_catalog)
        self.assertTrue(module.RUN_THANKSGIVING_LOGIN)

    def test_engine_maps_all_dual_difficulty_modes_and_rejects_invalid(self):
        engine = object.__new__(LegacyEngine)
        expected_fields = {
            "RUN_ACT_XTANG": "XTANG_MODE", "RUN_ACT_XLONG": "XLONG_MODE",
            "RUN_ACT_XBAJIE": "XBAJIE_MODE", "RUN_ACT_XBAILONG": "XBAILONG_MODE",
            "RUN_ACT_XWUKONG": "XWUKONG_MODE", "RUN_ACT_XYAOYAO": "XYAOYAO_MODE",
            "RUN_ACT_XYANGJIAN": "XYANGJIAN_MODE", "RUN_ACT_XSHASENG": "XSHASENG_MODE",
            "RUN_ACT_DRAGON": "DRAGON_MODE", "RUN_ACT_FIGHT_GM": "FIGHT_GM_MODE",
            "RUN_ACT_CHRISTMAS": "CHRISTMAS_MODE",
        }
        for key, field in expected_fields.items():
            with self.subTest(key=key):
                self.assertEqual(default_options(key), {
                    "difficulty": "normal", "pickup_ms": 1200, "round_ms": 1200, "rounds": "1",
                })
                self.assertEqual(engine.validate([key], {key: {"difficulty": "hard"}})[field], "hard")
                self.assertEqual(engine.validate([key], {})[field], "normal")
                with self.assertRaisesRegex(ValueError, "难度只能选普通或噩梦"):
                    engine.validate([key], {key: {"difficulty": "nightmare"}})


if __name__ == "__main__":
    unittest.main()
