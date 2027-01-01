"""All standalone logger prefixes come from the visible desktop/mobile NAV_TREE."""
from pathlib import Path
import tempfile
import unittest
import re
from lanyue import growth, original, petlab, pvp, station
from lanyue.action_engine import ACTIONS,VOTE_ACTION
from lanyue.query_engine import DEFINITIONS
from lanyue.operation_logs import (
    GROWTH_PATHS,ORIGINAL_PATHS,PVP_PATHS,PET_PATHS,STATION_PATHS,
    QUERY_PATHS,ACTION_PATHS,FARM_PATH,BOAT_PATH,BAG_PATH,MARKET_PATH,MANHUANG_PATH,
    growth_log_label, display_log_rows, log_operation, inventory_log_label,
)
from lanyue.service import Workbench
from lanyue.storage import Storage

ROOT=Path(__file__).resolve().parents[1]
A="0123456789abcdef:0"


class OperationLogLabelTests(unittest.TestCase):
    def test_mapping_covers_all_live_adapter_keys_and_visible_nav_names(self):
        self.assertEqual(set(GROWTH_PATHS),set(growth.FEATURES))
        self.assertEqual(set(ORIGINAL_PATHS),set(original.PAGES))
        self.assertEqual(set(PVP_PATHS),set(pvp.LABELS))
        self.assertEqual(set(PET_PATHS),set(petlab.LABELS))
        self.assertEqual(set(STATION_PATHS),set(station.TOOLS))
        self.assertEqual(set(QUERY_PATHS),{x["id"] for x in DEFINITIONS})
        self.assertTrue({x["id"] for x in ACTIONS+(VOTE_ACTION,)}<=set(ACTION_PATHS))
        js=(ROOT/"lanyue/static/studio.js").read_text(encoding="utf-8")
        nav=js[js.index("const NAV_TREE="):js.index("const NAV_LEAVES=")]
        groups={parent:set(re.findall(r"label:'([^']+)'",children))
                for parent,children in re.findall(r"label:'([^']+)',icon:'[^']+',group:'玩法',children:\[(.*?)\]\},",nav,re.S)}
        self.assertIn("黑市",groups["每日必做"])
        self.assertNotIn("黑市",groups["角色养成"])
        for label in list(GROWTH_PATHS.values())+list(ORIGINAL_PATHS.values())+list(PVP_PATHS.values())+list(PET_PATHS.values())+list(STATION_PATHS.values())+list(QUERY_PATHS.values())+list(ACTION_PATHS.values())+[FARM_PATH,BOAT_PATH,BAG_PATH,MARKET_PATH,MANHUANG_PATH]:
            parts=label.split(" · ")
            self.assertIn("label:'"+parts[0]+"'",nav,label)
            if len(parts)>1:
                self.assertIn(parts[1],groups[parts[0]],label)
        self.assertEqual(growth_log_label("gearAdvance"),"角色养成 · 一键打造")
        self.assertEqual(growth_log_label("petOverview"),"其他养成 · 宠物一览")
        self.assertEqual(growth_log_label("heartOverview"),"角色养成 · 心法")
        self.assertEqual(growth_log_label("monthlyCard"),"每日必做 · 月卡 / 善法堂")
        self.assertEqual(STATION_PATHS["material_exchange"],"角色养成 · 一键打造 · 材料置换")
        self.assertEqual(inventory_log_label("use_time_crystal"),"资源玩法 · 时光之舟 · 补充能量")
        self.assertEqual(inventory_log_label("sell_material"),"背包整理 · 背包 / 仓库")

    def test_legacy_prefix_normalizes_only_display_copy_and_preserves_operation_detail(self):
        old="成长助手 · 一键打造 · 装备进阶 · 玄铁 × 2，材料名：成长助手"
        with tempfile.TemporaryDirectory() as temp:
            bench=Workbench(temp)
            bench.storage.switch_scope(A)
            bench.storage.append_log("info",old,"growth-old")
            bench.storage.append_log("warn","[受控黑市] 结果未确认：玄铁 × 4","market-old")
            bench.storage.append_log("success","[真实] 已完成：每日闯关","daily")
            bench.storage.append_log("info","普通说明包含 成长助手 · 一键打造 · 玄铁","other")
            bench.storage.save_action({"id":"station-old","action_id":"material_exchange","scope":A,
                "status":"done","label":"熔石 → 阳灼石 ×2"})
            bench.storage.append_log("info","熔石 → 阳灼石 ×2 · 已核对原料扣除","station-old")
            disk=bench.storage.path.read_bytes()
            rows=bench.current_logs()["logs"]
            self.assertEqual(rows[0]["message"],"角色养成 · 一键打造 · 装备进阶 · 玄铁 × 2，材料名：成长助手")
            self.assertEqual(rows[1]["message"],"每日必做 · 黑市 · 结果未确认：玄铁 × 4")
            self.assertEqual(rows[1]["task_kind"],"failed")
            self.assertEqual(rows[2]["message"],"[真实] 已完成：每日闯关")
            self.assertEqual(rows[3]["message"],"普通说明包含 成长助手 · 一键打造 · 玄铁")
            self.assertEqual(rows[4]["message"],"角色养成 · 一键打造 · 材料置换 · 熔石 → 阳灼石 ×2 · 已核对原料扣除")
            self.assertEqual(bench.storage.path.read_bytes(),disk)
            self.assertEqual(Storage(temp).snapshot()["logs"][0]["message"],old)

    def test_producers_use_same_canonical_prefix_for_start_progress_and_result(self):
        with tempfile.TemporaryDirectory() as temp:
            store=Storage(temp);store.switch_scope(A)
            for old,path in (("快捷抓宠","其他养成 · 宠物捕捉"),("世界BOSS","挂机对战 · 世界BOSS"),
                  ("背包和仓库","背包整理 · 背包 / 仓库"),("[真实·刷图]","日常刷取 · 一键刷图"),
                  ("联盟仓库","联盟 · 联盟仓库"),("许愿池","每日必做 · 许愿池")):
                record={"scope":A,"id":old}
                for i,text in enumerate(("开始处理","已核对阳灼石 × 2","结果未确认")):
                    log_operation(store,record,old,text,task_kind="failed" if i==2 else "other")
                    self.assertEqual(store.snapshot()["logs"][-1]["message"],path+" · "+text)

    def test_legacy_generic_receipt_must_match_same_save_and_conflicts_not_guessed(self):
        entries=[{"scope":A,"run_id":"id","message":"[受控] 结果未知：回包不明"},
                 {"scope":A,"run_id":"inv","message":"[库存材料] 结果未确认：数量不明"}]
        b="0123456789abcdef:1"
        context={"actions":[{"id":"id","scope":A,"action_id":"wish_prev_reward"},
                            {"id":"id","scope":b,"action_id":"rebirth_vote"}],
                 "inventory_executions":[{"id":"inv","scope":A,"kind":"use_time_crystal"}]}
        result=display_log_rows(entries,context)
        self.assertEqual(result[0]["message"],"每日必做 · 许愿池 · 结果未知：回包不明")
        self.assertEqual(result[0]["task_kind"],"failed")
        self.assertEqual(result[1]["message"],"资源玩法 · 时光之舟 · 补充能量 · 结果未确认：数量不明")
        context["actions"].append({"id":"id","scope":A,"action_id":"rebirth_vote"})
        self.assertEqual(display_log_rows(entries,context)[0]["message"],entries[0]["message"])

    def test_legacy_unbound_generic_not_guessed_and_real_query_relabelled(self):
        rows=[{"message":"[受控] 正在核对领取前状态。","run_id":"unknown"},
              {"message":"[实查] 已完成：免费洗练额度｜剩余 2 次","run_id":"query"}]
        result=display_log_rows(rows,queries={"免费洗练额度":QUERY_PATHS["wash_free"]})
        self.assertEqual(result[0]["message"],rows[0]["message"])
        self.assertEqual(result[1]["message"],"每日必做 · 免费洗练 · 已完成：免费洗练额度｜剩余 2 次")


if __name__=="__main__":
    unittest.main()
