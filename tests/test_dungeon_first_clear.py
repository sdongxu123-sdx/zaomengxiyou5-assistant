# -*- coding: utf-8 -*-
"""副本首通离线回归：精英/噩梦/上古蛮荒/神兽森林/天树王/万象古树/万兽秘境。

全部使用本地模拟 flow / 假进程；不登录、不读取账号文件、不访问网络。
"""

from __future__ import annotations

import copy
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "tests", ROOT / "engine" / "core", ROOT / ".deps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import lanyue_dungeon_first_clear as dfc  # noqa: E402
from lanyue.farm import MainFarmRunner  # noqa: E402
from lanyue.service import ValidationError  # noqa: E402
from test_first_clear_flow import FakeFlow, info_of, make_entry  # noqa: E402
from test_main_farm import _Workbench  # noqa: E402

CREATE = "scene.copyHandler.createSinglePlayerCopy"
FINISH = "scene.copyHandler.finishSingleCopy"
ENTRY = "connector.entryHandler.entry"
PET_INFO = dfc.PET_INFO_ROUTE
PET_WAIT = dfc.PET_WAIT_ROUTE
PET_START = dfc.PET_START_ROUTE
PET_END = dfc.PET_END_ROUTE


def base_info(dungeon=None, *, level=10, treasures=None, save_id="save-A", p_mode=1):
    info = info_of(dungeon or {}, save_id=save_id, level=level)
    inner = info["info"]
    inner["pMode"] = p_mode
    if treasures is not None:
        inner["dungeonTreasure"] = {str(k): {"remainCnt": v} for k, v in treasures.items()}
    return info


def run_case(flow, kind, mid, **kwargs):
    events, sleeps = [], []

    def _sleep(sec):
        sleeps.append(sec)

    out = dfc.run_dungeon_first_clear(
        flow, kind, mid, entry=make_entry(flow),
        notify=lambda state, text: events.append((state, text)),
        sleep=_sleep, sync_interval=0, **kwargs)
    return out, events, sleeps


def pet_reply(copy_map=None, count=0, code=200, **extra):
    body = {"code": code, "petPve": {"copy": copy_map or {}, "count": count}}
    body.update(extra)
    return body


class CatalogTests(unittest.TestCase):
    def test_catalog_lists_all_integrated_dungeons_and_counts(self):
        kinds = {k["key"]: k for k in dfc.catalog_kinds()}
        self.assertEqual(set(kinds), {"elite", "advanced", "nightmare", "manhuang", "forest", "sky", "wanxiang", "pet_pve"})
        self.assertEqual(len(kinds["elite"]["stages"]), 80)
        self.assertEqual(len(kinds["nightmare"]["stages"]), 27)
        self.assertEqual(len(kinds["manhuang"]["stages"]), 13)
        self.assertEqual(len(kinds["forest"]["stages"]), 12)
        self.assertEqual([s["mid"] for s in kinds["sky"]["stages"]], [700101, 700201, 700301])
        self.assertEqual([s["mid"] for s in kinds["wanxiang"]["stages"]], [300113])
        self.assertEqual([s["mid"] for s in kinds["pet_pve"]["stages"]],
                         [2200101, 2200102, 2200103, 2200104, 2200105, 2200106])
        elite = next(s for s in kinds["elite"]["stages"] if s["mid"] == 30020)
        self.assertEqual(elite["prev"], [[30010, "碧玉径"], [2, "邀月廊"]])
        self.assertEqual(next(s for s in kinds["manhuang"]["stages"] if s["mid"] == 1400101)["create_mid"], 1410101)
        self.assertEqual(next(s for s in kinds["sky"]["stages"] if s["mid"] == 700301)["boss_mid"], 700302)

    def test_advanced_first_clear_checks_both_predecessors_wallet_and_shared_quota(self):
        f=FakeFlow()
        before=base_info({"81":{"passNum":1},"30800":{"passNum":1}},treasures={1400700:6})
        after=base_info({"81":{"passNum":1},"30800":{"passNum":1},"30810":{"passNum":1}},treasures={1400700:5})
        before["info"]["power"]=2500000;after["info"]["power"]=2500000
        f.queue(ENTRY,before,after)
        w={"code":200,"user":{"ticket":50,"yuanbao":20}}
        f.queue("connector.roleHandler.getUserInfo",w,w,w,w)
        f.queue(CREATE,{"code":200,"rnd":777});f.queue(FINISH,{"code":200})
        result,_,_=run_case(f,"advanced",30810)
        self.assertEqual(result["state"],"confirmed",result)
        self.assertEqual(f.calls(CREATE)[0]["mid"],30810)
        self.assertNotIn("scene.copyHandler.getCard",f.routes())
        self.assertNotIn("scene.copyHandler.getDungeonTreasureReward",f.routes())

    def test_advanced_locked_or_zero_quota_do_not_write(self):
        for dungeon,remain in [
            ({"81":{"passNum":1}},6),
            ({"81":{"passNum":1},"30800":{"passNum":1}},0)]:
            f=FakeFlow();b=base_info(dungeon,treasures={1400700:remain});b["info"]["power"]=2500000;f.queue(ENTRY,b)
            out,_,_=run_case(f,"advanced",30810)
            self.assertEqual(out["state"],"failed")
            self.assertNotIn(CREATE,f.routes())

    def test_advanced_low_or_unknown_power_is_not_a_local_gate(self):
        # Dungeon.powerMin is only the official recommendation. Whether a role
        # may enter is decided by the server, not by our local comparison.
        for power in (1, None):
            with self.subTest(power=power):
                f=FakeFlow()
                before=base_info({"81":{"passNum":1},"30800":{"passNum":1}},treasures={1400700:6})
                after=base_info({"81":{"passNum":1},"30800":{"passNum":1},"30810":{"passNum":1}},treasures={1400700:5})
                before["info"]["power"]=after["info"]["power"]=power
                f.queue(ENTRY,before,after)
                w={"code":200,"user":{"ticket":50,"yuanbao":20}}
                f.queue("connector.roleHandler.getUserInfo",w,w,w,w)
                f.queue(CREATE,{"code":200,"rnd":777});f.queue(FINISH,{"code":200})
                out,_,_=run_case(f,"advanced",30810)
                self.assertEqual(out["state"],"confirmed",out)
                self.assertEqual(len(f.calls(CREATE)),1)
                self.assertEqual(len(f.calls(FINISH)),1)

    def test_advanced_status_is_read_separately_from_ordinary_elite(self):
        from lanyue_main_stage_status import _first_group_rows
        groups,states=_first_group_rows({"dungeon":{"30800":{"passNum":3},"30810":{"passNum":1}}})
        self.assertEqual(dict(groups)["绝煞"],[["麒麟崖",1]])
        self.assertEqual(dict(states)["绝煞"],["cleared"])
        self.assertEqual(len(dict(groups)["精英"]),80)

    def test_unknown_kind_or_stage_fails_closed(self):
        flow = FakeFlow()
        out, events, _ = run_case(flow, "nope", 1)
        self.assertEqual(out["state"], "failed")
        self.assertEqual(flow.routes(), [])
        out, _, _ = run_case(flow, "elite", 99999)
        self.assertEqual(out["state"], "failed")
        self.assertEqual(flow.routes(), [])


class EliteFirstClearTests(unittest.TestCase):
    def test_unlocked_missing_elite_is_confirmed_only_after_readback(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"1": {"passNum": 2}, "30010": {}}),
                   base_info({"1": {"passNum": 2}, "30010": {"passNum": 1, "dailyCount": 1}}))
        flow.queue(CREATE, {"code": 200, "rnd": 777, "drops": [{"type": "item", "subType": "1"}]})
        flow.queue(FINISH, {"code": 200})
        out, events, sleeps = run_case(flow, "elite", 30010)
        self.assertEqual((out["state"], out["before"], out["after"], out["readbacks"]), ("confirmed", 0, 1, 1))
        self.assertEqual(out["name"], "精英副本·碧玉径")
        self.assertEqual([e[0] for e in events], ["challenging", "awaiting_sync", "confirmed"])
        self.assertEqual(flow.routes(), [ENTRY, CREATE, FINISH, ENTRY])
        create = flow.calls(CREATE)[0]
        self.assertEqual(create["mid"], 30010)
        finish = flow.calls(FINISH)[0]
        self.assertEqual((finish["win"], finish["star"], finish["starInfo"]), (1, 3, 7))
        self.assertEqual(finish["rnd"], 777 ^ create["rnd"])
        self.assertNotIn("scene.copyHandler.syncDropInfo", flow.routes())
        self.assertNotIn("scene.copyHandler.getCard", flow.routes())
        self.assertEqual(sleeps, [20.0])

    def test_elite_requires_all_previous_stages(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"1": {"passNum": 2}}))
        out, _, _ = run_case(flow, "elite", 30020)  # needs 30010 and main 2
        self.assertEqual(out["state"], "failed")
        self.assertIn("前置关卡 碧玉径（30010）尚无通关记录", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY])

    def test_elite_daily_limit_and_cleared_and_corrupt_records(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"1": {"passNum": 1}, "30010": {"passNum": 0, "dailyCount": 2}}))
        out, _, _ = run_case(flow, "elite", 30010)
        self.assertEqual(out["state"], "failed")
        self.assertIn("本关今日免费次数已用完（2/2）", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY])
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"1": {"passNum": 1}, "30010": {"passNum": 3}}))
        out, events, _ = run_case(flow, "elite", 30010)
        self.assertEqual((out["state"], out["before"], out["after"]), ("skipped", 3, 3))
        self.assertEqual(flow.routes(), [ENTRY])
        self.assertEqual([e[0] for e in events], ["skipped"])
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"1": {"passNum": 1}, "30010": {"passNum": "bad"}}))
        out, _, _ = run_case(flow, "elite", 30010)
        self.assertEqual(out["state"], "failed")
        self.assertIn("格式异常", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY])

    def test_elite_create_rejected_never_settles(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"1": {"passNum": 1}, "30010": {}}))
        flow.queue(CREATE, {"code": 400, "error": "次数不足"})
        out, _, _ = run_case(flow, "elite", 30010)
        self.assertEqual((out["state"], out["created"], out["settled"]), ("failed", False, False))
        self.assertIn("次数不足", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY, CREATE])


class NightmareFirstClearTests(unittest.TestCase):
    def test_nightmare_requires_shared_treasure_then_confirms(self):
        dungeon = {"30090": {"passNum": 1}, "40010": {}}
        flow = FakeFlow()
        flow.queue(ENTRY, base_info(dungeon, treasures={1400200: 1}),
                   base_info({"30090": {"passNum": 1}, "40010": {"passNum": 1}}, treasures={1400200: 0}))
        flow.queue(CREATE, {"code": 200, "rnd": 31})
        flow.queue(FINISH, {"code": 200})
        out, events, sleeps = run_case(flow, "nightmare", 40010)
        self.assertEqual((out["state"], out["after"]), ("confirmed", 1))
        self.assertEqual(flow.routes(), [ENTRY, CREATE, FINISH, ENTRY])
        self.assertEqual(flow.calls(CREATE)[0]["mid"], 40010)
        self.assertEqual(sleeps, [20.0])

    def test_nightmare_zero_or_missing_treasure_and_unmet_prev(self):
        cases = [
            (base_info({"30090": {"passNum": 1}}, treasures={1400200: 0}), "共享宝箱次数已用完"),
            (base_info({"30090": {"passNum": 1}}, treasures={}), "无法确认噩梦副本共享宝箱次数"),
            (base_info({"30090": {}}, treasures={1400200: 2}), "前置关卡 玉英宫（30090）尚无通关记录"),
        ]
        for info, text in cases:
            with self.subTest(text=text):
                flow = FakeFlow()
                flow.queue(ENTRY, info)
                out, _, _ = run_case(flow, "nightmare", 40010)
                self.assertEqual(out["state"], "failed")
                self.assertIn(text, out["reason"])
                self.assertEqual(flow.routes(), [ENTRY])


class ManhuangFirstClearTests(unittest.TestCase):
    def test_manhuang_creates_solo_stage_and_reads_multi_record(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"48": {"passNum": 1}, "1400101": {}}, treasures={1400100: 2}),
                   base_info({"48": {"passNum": 1}, "1400101": {"passNum": 1}}, treasures={1400100: 1}))
        flow.queue(CREATE, {"code": 200, "rnd": 55})
        flow.queue(FINISH, {"code": 200})
        out, _, _ = run_case(flow, "manhuang", 1400101)
        self.assertEqual((out["state"], out["after"]), ("confirmed", 1))
        self.assertEqual(flow.calls(CREATE)[0]["mid"], 1410101)  # 入口 + 10000 的单人关卡号
        self.assertEqual(flow.calls(FINISH)[0]["win"], 1)

    def test_manhuang_unlock_chain_and_zero_shared_left(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"48": {"passNum": 1}}, treasures={1400100: 2}))
        out, _, _ = run_case(flow, "manhuang", 1400102)
        self.assertEqual(out["state"], "failed")
        self.assertIn("前置关卡 九江穴（1400101）尚无通关记录", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY])
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"48": {"passNum": 1}}, treasures={1400100: 0}))
        out, _, _ = run_case(flow, "manhuang", 1400101)
        self.assertEqual(out["state"], "failed")
        self.assertIn("上古蛮荒共享宝箱次数已用完", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY])
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"48": {}}, treasures={1400100: 2}))
        out, _, _ = run_case(flow, "manhuang", 1400101)
        self.assertIn("前置关卡 东极妙严宫（48）尚无通关记录", out["reason"])


class ForestFirstClearTests(unittest.TestCase):
    def test_forest_creation_payload_and_confirmation(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"300105": {}}, level=60),
                   base_info({"300105": {"passNum": 1, "dailyCount": 1}}, level=60))
        flow.queue(CREATE, {"code": 200, "rnd": 91, "drops": [{"monsterId": 1}]})
        flow.queue(FINISH, {"code": 200})
        out, _, _ = run_case(flow, "forest", 300105)
        self.assertEqual((out["state"], out["after"]), ("confirmed", 1))
        create = flow.calls(CREATE)[0]
        self.assertEqual((create["mid"], create["costGem"]), (300105, 0))
        self.assertNotIn("scene.copyHandler.syncDropInfo", flow.routes())
        self.assertNotIn("scene.copyHandler.getSelectMonster", flow.routes())

    def test_forest_level_and_shared_daily_limit(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"300105": {}}, level=59))
        out, _, _ = run_case(flow, "forest", 300105)
        self.assertEqual(out["state"], "failed")
        self.assertIn("角色等级未达到 神兽森林·无皋山 要求（需要 60 级，当前 59 级）", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY])
        flow = FakeFlow()
        used = {"300101": {"dailyCount": 4}}
        flow.queue(ENTRY, base_info(used, level=200))
        out, _, _ = run_case(flow, "forest", 300105)
        self.assertEqual(out["state"], "failed")
        self.assertIn("神兽森林今日共享免费次数已用完（4/4）", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY])

    def test_forest_shared_daily_count_sums_across_stages(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"300101": {"dailyCount": 2}, "300102": {"dailyCount": 2}}, level=200))
        out, _, _ = run_case(flow, "forest", 300101)
        self.assertEqual(out["state"], "failed")
        self.assertIn("4/4", out["reason"])

    def test_forest_uses_max_of_p1_p2_when_not_mode_1(self):
        flow = FakeFlow()
        info = base_info({"300105": {}}, level=40, p_mode=2)
        info["info"]["p2"] = {"level": 70}
        info2 = base_info({"300105": {"passNum": 1}}, level=40, p_mode=2)
        info2["info"]["p2"] = {"level": 70}
        flow.queue(ENTRY, info, info2)
        flow.queue(CREATE, {"code": 200, "rnd": 95})
        flow.queue(FINISH, {"code": 200})
        out, _, _ = run_case(flow, "forest", 300105)
        self.assertEqual(out["state"], "confirmed")


class SkyFirstClearTests(unittest.TestCase):
    def test_sky_creates_entry_then_boss_room_and_settles_on_boss(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"700101": {}, "700102": {}}),
                   base_info({"700101": {"passNum": 1, "dailyCount": 1}, "700102": {}}))
        flow.queue(CREATE, {"code": 200, "rnd": 501}, {"code": 200, "rnd": 601})
        flow.queue(FINISH, {"code": 200})
        out, _, sleeps = run_case(flow, "sky", 700101)
        self.assertEqual((out["state"], out["after"]), ("confirmed", 1))
        self.assertEqual([p["mid"] for p in flow.calls(CREATE)], [700101, 700102])
        finish = flow.calls(FINISH)[0]
        self.assertEqual(finish["rnd"], 601 ^ flow.calls(CREATE)[1]["rnd"])
        self.assertEqual(finish["win"], 1)
        self.assertEqual(flow.routes(), [ENTRY, CREATE, CREATE, FINISH, ENTRY])
        self.assertEqual(sleeps, [20.0])

    def test_sky_previous_level_and_daily_limits_before_create(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"700201": {}}))
        out, _, _ = run_case(flow, "sky", 700201)
        self.assertIn("前置关卡 天树王·青鸾（700101）尚无通关记录", out["reason"])
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"700101": {"passNum": 1}}, level=47))
        out, _, _ = run_case(flow, "sky", 700201)
        self.assertIn("需要 48 级，当前 47 级", out["reason"])
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"700101": {"passNum": 1}, "700201": {"passNum": 1, "dailyCount": 2}}, level=66))
        out, _, _ = run_case(flow, "sky", 700301)
        self.assertIn("天树王今日共享免费次数已用完（2/2）", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY])

    def test_sky_boss_create_failure_counts_as_not_cleared(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"700101": {}}))
        flow.queue(CREATE, {"code": 200, "rnd": 501}, {"code": 400, "error": "首领房未开放"})
        out, _, _ = run_case(flow, "sky", 700101)
        self.assertEqual((out["state"], out["created"], out["settled"]), ("failed", True, False))
        self.assertIn("创建首领房被服务器拒绝", out["reason"])
        self.assertEqual(flow.routes().count(FINISH), 0)


class WanxiangFirstClearTests(unittest.TestCase):
    def test_wanxiang_requires_level_130_and_shared_count(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"300113": {}}, level=129, treasures={1400600: 2}))
        out, _, _ = run_case(flow, "wanxiang", 300113)
        self.assertIn("需要 130 级，当前 129 级", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY])
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"300113": {}}, level=130, treasures={1400600: 0}))
        out, _, _ = run_case(flow, "wanxiang", 300113)
        self.assertIn("万象古树共享宝箱次数已用完", out["reason"])
        self.assertEqual(flow.routes(), [ENTRY])

    def test_wanxiang_confirms_with_readback(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"300113": {}}, level=130, treasures={1400600: 2}),
                   base_info({"300113": {"passNum": 1}}, level=130, treasures={1400600: 1}))
        flow.queue(CREATE, {"code": 200, "rnd": 71})
        flow.queue(FINISH, {"code": 200})
        out, _, _ = run_case(flow, "wanxiang", 300113)
        self.assertEqual((out["state"], out["after"]), ("confirmed", 1))
        self.assertEqual(flow.calls(CREATE)[0]["mid"], 300113)


class PetPveFirstClearTests(unittest.TestCase):
    def test_pet_pve_confirms_after_enter_start_end_and_readback(self):
        flow = FakeFlow()
        flow.queue(PET_INFO, pet_reply({}, 0), pet_reply({"2200101": 1}, 0))
        flow.queue(PET_WAIT, {"code": 200})
        flow.queue(PET_START, {"code": 200, "session": 11})
        flow.queue(PET_END, {"code": 200, "finish": True, "winType": 1, "give": []})
        out, events, sleeps = run_case(flow, "pet_pve", 2200101)
        self.assertEqual((out["state"], out["before"], out["after"], out["readbacks"]),
                         ("confirmed", 0, 1, 1))
        self.assertEqual(out["name"], "万兽秘境·灵兽初鸣")
        self.assertEqual([e[0] for e in events], ["challenging", "awaiting_sync", "confirmed"])
        self.assertEqual(flow.routes(), [PET_INFO, PET_WAIT, PET_START, PET_END, PET_INFO])
        self.assertEqual(flow.calls(PET_WAIT)[0], {"copyId": 2200101})
        end = flow.calls(PET_END)[0]
        self.assertEqual((end["roomId"], end["btlResult"], end["hps"]), (None, 5, [1, 0]))
        self.assertEqual(sleeps, [3.0])

    def test_pet_pve_prev_layer_and_skipped(self):
        flow = FakeFlow()
        flow.queue(PET_INFO, pet_reply({}, 0))
        out, _, _ = run_case(flow, "pet_pve", 2200102)
        self.assertEqual(out["state"], "failed")
        self.assertIn("前置第 2200101 层 灵兽初鸣 尚未通关", out["reason"])
        self.assertEqual(flow.routes(), [PET_INFO])
        flow = FakeFlow()
        flow.queue(PET_INFO, pet_reply({"2200101": 2}, 1))
        out, events, _ = run_case(flow, "pet_pve", 2200101)
        self.assertEqual(out["state"], "skipped")
        self.assertEqual(flow.routes(), [PET_INFO])
        self.assertEqual([e[0] for e in events], ["skipped"])

    def test_pet_pve_corrupt_progress_fails_closed(self):
        for bad in ({"code": 200, "petPve": {"copy": [], "count": 0}}, {"code": 200},
                    {"code": 200, "petPve": {"copy": {"2200101": "x"}, "count": 0}}):
            with self.subTest(bad=bad):
                flow = FakeFlow()
                flow.queue(PET_INFO, bad)
                out, _, _ = run_case(flow, "pet_pve", 2200101)
                self.assertEqual(out["state"], "failed")
                self.assertEqual(flow.routes(), [PET_INFO])

    def test_pet_pve_multi_round_finishes_on_third_win(self):
        flow = FakeFlow()
        flow.queue(PET_INFO, pet_reply({}, 0), pet_reply({"2200101": 1}, 0))
        flow.queue(PET_WAIT, {"code": 200})
        flow.queue(PET_START, {"code": 200, "session": 4}, {"code": 200, "session": 5})
        flow.queue(PET_END, {"finish": False}, {"finish": True, "winType": 3})
        out, _, _ = run_case(flow, "pet_pve", 2200101)
        self.assertEqual(out["state"], "confirmed")
        self.assertEqual([p["hps"] for p in flow.calls(PET_END)], [[0, 1], [1, 0]])
        self.assertEqual(flow.routes().count(PET_START), 2)

    def test_pet_pve_loss_and_rejected_start_and_unknown_end(self):
        flow = FakeFlow()
        flow.queue(PET_INFO, pet_reply({}, 0))
        flow.queue(PET_WAIT, {"code": 200})
        flow.queue(PET_START, {"code": 200, "session": 2})
        flow.queue(PET_END, {"finish": True, "winType": 2})
        out, _, _ = run_case(flow, "pet_pve", 2200101)
        self.assertEqual(out["state"], "failed")
        self.assertIn("本场未获胜", out["reason"])
        flow = FakeFlow()
        flow.queue(PET_INFO, pet_reply({}, 0))
        flow.queue(PET_WAIT, {"code": 400, "error": "次数不足"})
        out, _, _ = run_case(flow, "pet_pve", 2200101)
        self.assertEqual(out["state"], "failed")
        self.assertIn("次数不足", out["reason"])
        self.assertEqual(flow.routes().count(PET_START), 0)
        flow = FakeFlow()
        flow.queue(PET_INFO, pet_reply({}, 0))
        flow.queue(PET_WAIT, {"code": 200})
        flow.queue(PET_START, {"code": 200, "session": 2})
        flow.queue(PET_END, ConnectionResetError("reset"))
        out, _, _ = run_case(flow, "pet_pve", 2200101)
        self.assertEqual(out["state"], "unverified")
        self.assertEqual(flow.routes().count(PET_END), 1)

    def test_pet_pve_record_never_syncs_is_unverified_after_limited_reads(self):
        flow = FakeFlow()
        flow.queue(PET_INFO, pet_reply({}, 0), pet_reply({}, 0), pet_reply({}, 0), pet_reply({}, 0))
        flow.queue(PET_WAIT, {"code": 200})
        flow.queue(PET_START, {"code": 200, "session": 3})
        flow.queue(PET_END, {"finish": True, "winType": 1})
        out, events, _ = run_case(flow, "pet_pve", 2200101, sync_attempts=3)
        self.assertEqual((out["state"], out["settled"], out["readbacks"]), ("unverified", True, 3))
        self.assertIn("记录未同步", out["reason"])
        self.assertEqual(flow.routes().count(PET_WAIT), 1)
        self.assertEqual(flow.routes().count(PET_START), 1)
        self.assertEqual(flow.routes().count(PET_END), 1)
        self.assertEqual([e[0] for e in events], ["challenging", "awaiting_sync", "unverified"])


class DungeonSharedReadbackTests(unittest.TestCase):
    def test_delayed_sync_and_unchanged_and_identity_mismatch(self):
        # delayed sync: first readback unchanged, second shows clear
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"1": {"passNum": 1}, "30010": {}}),
                   base_info({"1": {"passNum": 1}, "30010": {}}),
                   base_info({"1": {"passNum": 1}, "30010": {"passNum": 1}}))
        flow.queue(CREATE, {"code": 200, "rnd": 11})
        flow.queue(FINISH, {"code": 200})
        out, _, sleeps = run_case(flow, "elite", 30010, sync_attempts=3)
        self.assertEqual((out["state"], out["readbacks"]), ("confirmed", 2))
        self.assertEqual(flow.routes().count(FINISH), 1)
        self.assertEqual(sleeps, [20.0, 0])  # wait + one retry gap (gap=0 in helper)
        # never changes
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"1": {"passNum": 1}, "30010": {}}),
                   base_info({"1": {"passNum": 1}, "30010": {}}),
                   base_info({"1": {"passNum": 1}, "30010": {}}),
                   base_info({"1": {"passNum": 1}, "30010": {}}))
        flow.queue(CREATE, {"code": 200, "rnd": 11})
        flow.queue(FINISH, {"code": 200})
        out, _, _ = run_case(flow, "elite", 30010, sync_attempts=3)
        self.assertEqual((out["state"], out["settled"], out["readbacks"]), ("unverified", True, 3))
        self.assertIn("记录未同步", out["reason"])
        self.assertEqual(flow.routes().count(FINISH), 1)
        # identity mismatch stops reading
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"1": {"passNum": 1}, "30010": {}}),
                   base_info({"1": {"passNum": 1}, "30010": {"passNum": 1}}, save_id="save-B"))
        flow.queue(CREATE, {"code": 200, "rnd": 11})
        flow.queue(FINISH, {"code": 200})
        out, _, _ = run_case(flow, "elite", 30010, sync_attempts=3)
        self.assertEqual((out["state"], out["readbacks"]), ("unverified", 1))
        self.assertIn("存档身份", out["reason"])

    def test_finish_rejected_and_transport_error(self):
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"1": {"passNum": 1}, "30010": {}}),
                   base_info({"1": {"passNum": 1}, "30010": {}}))
        flow.queue(CREATE, {"code": 200, "rnd": 11})
        flow.queue(FINISH, {"code": 400, "error": "结算校验失败"})
        out, events, _ = run_case(flow, "elite", 30010)
        self.assertEqual((out["state"], out["settled"], out["readbacks"]), ("failed", False, 1))
        self.assertIn("被服务器拒绝", out["reason"])
        self.assertEqual(flow.routes().count(FINISH), 1)
        self.assertEqual([e[0] for e in events], ["challenging", "failed"])
        flow = FakeFlow()
        flow.queue(ENTRY, base_info({"1": {"passNum": 1}, "30010": {}}),
                   base_info({"1": {"passNum": 1}, "30010": {}}))
        flow.queue(CREATE, {"code": 200, "rnd": 11})
        flow.queue(FINISH, TimeoutError("timeout"))
        out, _, _ = run_case(flow, "elite", 30010, sync_attempts=2)
        self.assertEqual((out["state"], out["settled"], out["readbacks"]), ("unverified", False, 2))
        self.assertIn("结果待核实", out["reason"])
        self.assertEqual(flow.routes().count(FINISH), 1)


# ---------- 父进程（MainFarmRunner）副本首通分支 ----------

class _DungeonProcess:
    commands = []
    scenario = "confirmed"
    blocking = threading.Event()
    SCRIPTS = {
        "confirmed": (0, [
            "[首通] 挑战中：精英副本·碧玉径（30010）正在挑战：已开始创建副本",
            "[首通] 已获胜，等待记录同步：胜利结算已提交，正在回读同一存档的通关记录",
            "[首通] 首通已确认：passNum 0→1，首通已确认",
            "[一键刷图] 本批完成",
        ]),
        "skipped": (0, [
            "[首通] 已跳过首通：精英副本·碧玉径 已有通关记录（passNum=2），跳过首次挑战",
            "[一键刷图] 本批完成",
        ]),
        "unverified": (1, [
            "[首通] 挑战中：精英副本·碧玉径（30010）正在挑战：已开始创建副本",
            "[首通] 已获胜，等待记录同步：胜利结算已提交，正在回读同一存档的通关记录",
            "[首通] 结果待核实：结算回包成功但记录未同步（passNum 仍为 0，已只读复查 3 次）；结果待核实，未继续重复挑战",
            "[一键刷图] 已停止：首次挑战未确认（结果待核实）：记录未同步；未继续重复挑战",
        ]),
        "blocked": (None, [
            "[首通] 挑战中：精英副本·碧玉径（30010）正在挑战：已开始创建副本",
        ]),
    }

    def __init__(self, command, **kwargs):
        self.__class__.commands.append(list(command))
        self.returncode = None
        self.terminated = threading.Event()
        self.code, lines = self.SCRIPTS[self.scenario]
        self.stdout = self._lines(lines)

    def _lines(self, lines):
        for line in lines:
            yield line + "\n"
        if self.code is None:
            self.terminated.wait(5)
            self.returncode = -15
        else:
            self.returncode = self.code

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        for _ in self.stdout:
            pass
        if self.returncode is None:
            self.returncode = self.code if self.code is not None else -15
        return self.returncode

    def terminate(self):
        self.terminated.set()
        self.returncode = -15


class DungeonFarmRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core = ROOT / "engine" / "core"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wb = _Workbench(Path(self.tmp.name), self.core)
        self.wb.farm = MainFarmRunner(self.wb)
        self.runner = self.wb.farm
        _DungeonProcess.commands = []
        _DungeonProcess.scenario = "confirmed"
        patcher = patch("lanyue.farm.subprocess.Popen", _DungeonProcess)
        patcher.start()
        self.addCleanup(patcher.stop)

    def payload(self, **changes):
        value = {"confirm": True, "dungeon_kind": "elite", "mid": 30010, "first_clear": True}
        value.update(changes)
        return value

    def settle(self):
        deadline = time.time() + 3
        while time.time() < deadline:
            snap = self.runner.snapshot()
            if snap["status"] != "running":
                return snap
            time.sleep(0.01)
        self.fail("fake dungeon process did not settle")

    def test_catalog_exposes_dungeon_kinds(self):
        cat = self.runner.catalog()
        kinds = {k["key"]: k for k in cat["dungeon_kinds"]}
        self.assertEqual(set(kinds), {"elite", "advanced", "nightmare", "manhuang", "forest", "sky", "wanxiang", "pet_pve"})
        self.assertTrue(cat["dungeon_first_clear"]["supported"])
        self.assertFalse(any(s["first_clear_blocked"] for s in cat["stages"]))  # 64 已开放

    def test_validate_dungeon_payload(self):
        cfg = self.runner.validate(self.payload())
        self.assertEqual((cfg["dungeon_kind"], cfg["mid"], cfg["first_clear"], cfg["times"], cfg["loot"]),
                         ("elite", 30010, True, 0, "none"))
        self.assertEqual(cfg["base_seconds"], 20.0)
        repeat = self.runner.validate(self.payload(times=2))
        self.assertEqual((repeat["first_clear"],repeat["times"],repeat["progress"]), (True,2,"increase"))
        only_repeat = self.runner.validate(self.payload(first_clear=False,times=2))
        self.assertEqual((only_repeat["first_clear"],only_repeat["times"]), (False,2))
        for bad in (self.payload(dungeon_kind="nope"), self.payload(mid=1), self.payload(mid="30010"),
                    self.payload(first_clear=False), self.payload(times=-1), self.payload(times=True),
                    self.payload(first_clear="yes"), self.payload(progress="keep"),
                    self.payload(base_seconds=-1), self.payload(confirm=False),
                    self.payload(mid=True)):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    self.runner.validate(bad)

    def test_dungeon_command_and_confirmed_state(self):
        self.wb.farm.start(self.payload(base_seconds=0.5))
        state = self.settle()
        cmd = _DungeonProcess.commands[0]
        self.assertEqual(Path(cmd[2]).name, "lanyue_dungeon_first_clear.py")
        self.assertEqual(cmd[3:], ["--kind", "elite", "--mid", "30010", "--wait-seconds", "0.5"])
        self.assertEqual((state["status"], state["first_clear"]["state"], state["completed"], state["total"]),
                         ("done", "confirmed", 0, 0))
        self.assertEqual(state["dungeon"], {"kind": "elite", "label": "精英副本", "stage_name": "碧玉径"})
        self.assertEqual(state["plan"]["text"], "仅首通 1 场（不重复）")
        self.assertIn("首通已确认：精英副本·碧玉径；本次仅首通 1 场，未额外重复挑战", state["summary"])

    def test_dungeon_skipped_and_unverified_states(self):
        _DungeonProcess.scenario = "skipped"
        self.wb.farm.start(self.payload())
        state = self.settle()
        self.assertEqual((state["status"], state["first_clear"]["state"]), ("done", "skipped"))
        self.assertIn("已有通关记录，已跳过首通", state["summary"])
        _DungeonProcess.scenario = "unverified"
        self.wb.farm.start(self.payload(mid=30020))
        state = self.settle()
        self.assertEqual((state["status"], state["first_clear"]["state"], state["partial"]),
                         ("failed", "unverified", True))
        self.assertIn("结果待核实", state["summary"])

    def test_dungeon_conflict_double_click_and_stop(self):
        _DungeonProcess.scenario = "blocked"
        self.wb.farm.start(self.payload())
        deadline = time.time() + 3
        while time.time() < deadline and not _DungeonProcess.commands:
            time.sleep(0.01)
        with self.assertRaisesRegex(Exception, "已有一批"):
            self.wb.farm.start(self.payload())
        self.assertEqual(1, len(_DungeonProcess.commands))
        self.wb.farm.stop()
        state = self.settle()
        self.assertEqual((state["status"], state["first_clear"]["state"]), ("stopped", "stopped"))

    def test_dungeon_payload_rejects_keep_settlement(self):
        with self.assertRaisesRegex(ValidationError, "通关结算"):
            self.runner.validate({"confirm": True, "dungeon_kind": "elite", "mid": 30010,
                                  "first_clear": True, "progress": "keep"})


if __name__ == "__main__":
    unittest.main()
