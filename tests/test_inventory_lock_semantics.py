# -*- coding: utf-8 -*-
"""库存读取的锁定语义：缺字段是未知，不能冒充“未锁定”。全部为离线内存样例。"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for entry in (ROOT / "engine" / "core", ROOT / ".deps", ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import bag_warehouse
from lanyue.query_engine import ReadOnlyQueryRunner


class InventoryLockSemanticsTests(unittest.TestCase):
    def test_raw_state_preserves_unknown_lock_and_recognises_explicit_values(self):
        cases = [
            ("missing", {}, None),
            ("null", {"lock": None}, None),
            ("unrecognised", {"lock": "server-says-maybe"}, None),
            ("explicit_zero", {"lock": 0}, False),
            ("explicit_false_text", {"lock": "false"}, False),
            ("explicit_one", {"lock": 1}, True),
            ("explicit_true_text", {"lock": " TRUE "}, True),
        ]
        items = {}
        config = {}
        for index, (name, extra, _) in enumerate(cases, start=30001):
            items[str(index)] = dict({"id": index, "count": index - 30000}, **extra)
            config[str(index)] = {"name": name, "isConsume": 0}
        info = {"bag": {
            "item": items, "warehouseItem": {}, "superWareHouseItem": {}, "rune": {},
            "itemBagMax": 84, "consumablesBagMax": 25,
            "itemWarehouseMax": 53, "consumablesWarehouseMax": 27,
            "superWareHouseItemBagMax": 25, "superWareHouseConsumablesBagMax": 25,
            "runeBagMax": 24,
        }}
        view = bag_warehouse.state(info, {"ticket": 123}, config)
        by_name = {row["name"]: row for row in view["rows"]}
        self.assertEqual(set(by_name), {name for name, _, _ in cases})
        for name, _, expected in cases:
            with self.subTest(name=name):
                self.assertIs(by_name[name]["locked"], expected)
        self.assertEqual(view["capacity"]["bag"]["材料"], {"used": 7, "max": 84})
        self.assertEqual(view["ticket"], 123)

    def test_ordinary_material_and_consumable_without_lock_are_operable(self):
        from lanyue.inventory_sale import quote, pack_quotes, potion_quotes
        from unittest.mock import patch
        cfg=bag_warehouse.props()
        # Both use the installed game configuration, but the inventory is entirely synthetic.
        material="101002002"
        pack="101097183"
        potion="101012001"
        locked="101002003"
        invalid="101002008"
        info={"bag":{"item":{material:{"count":132},pack:{"count":12},potion:{"count":3},
           locked:{"count":2,"lock":1},invalid:{"count":3,"lock":"unknown"}},
           "equip":{"e1":{"id":123},"e2":{"id":124,"lock":1}},
           "itemBagMax":103,"consumablesBagMax":25,"equipBagMax":50}}
        with patch.object(bag_warehouse,"rune_entries",return_value=[]):
            view=bag_warehouse.state(info,{"ticket":100},cfg)
        rows={row["id"]:row for row in view["rows"]}
        for pid in (material,pack,potion):self.assertIs(rows[pid]["locked"],False)
        self.assertIs(rows[locked]["locked"],True)
        self.assertIsNone(rows[invalid]["locked"])
        self.assertIsNone(view["equipment"][0]["locked"])
        self.assertIs(view["equipment"][1]["locked"],True)
        self.assertIs(bag_warehouse.stock_lock_state({"lock":None},cfg[material],material),False)
        self.assertIsNone(bag_warehouse.stock_lock_state({}, {"type":"equipment","id":material}, material))
        self.assertIsNone(bag_warehouse.stock_lock_state({}, {}, material))
        runner=ReadOnlyQueryRunner.__new__(ReadOnlyQueryRunner)
        normalized=runner._normalize("bag_warehouse",view)["inventory_sale"]
        data=normalized["rows"]
        sales=quote(data,normalized["props"],100,"fake:0")[1]
        sale_ids={offer["id"] for offer in sales}
        self.assertIn(material,sale_ids)
        self.assertNotIn(locked,sale_ids)
        self.assertNotIn(invalid,sale_ids)
        self.assertEqual(next(offer for offer in pack_quotes(data,100,"fake:0") if offer["id"]==pack)["limit"],12)
        self.assertEqual(next(offer for offer in potion_quotes(data,100,"fake:0") if offer["id"]==potion)["limit"],3)

    def test_reader_never_turns_missing_or_unrecognised_lock_into_unlocked(self):
        runner = ReadOnlyQueryRunner.__new__(ReadOnlyQueryRunner)
        rows = [
            {"location": "bag", "name": "缺字段", "kind": "材料", "count": 1},
            {"location": "bag", "name": "字段为空", "kind": "材料", "count": 1, "locked": None},
            {"location": "bag", "name": "明确未锁", "kind": "材料", "count": 1, "locked": False},
            {"location": "bag", "name": "明确锁定", "kind": "材料", "count": 1, "locked": True},
        ]
        result = runner._normalize("bag_warehouse", {
            "rows": rows,
            "capacity": {"bag": {"材料": {"used": 4, "max": 84}}},
        })
        details = {row["title"].split(" · ")[1].split(" ×")[0]: row["detail"] for row in result["rows"]}
        self.assertIn("锁定状态未知", details["缺字段"])
        self.assertIn("锁定状态未知", details["字段为空"])
        self.assertEqual(details["明确未锁"], "材料 · 持有 1")
        self.assertEqual(details["明确锁定"], "材料 · 持有 1 · 已锁定")
        self.assertIn("不代表未加锁", result["note"])
        self.assertTrue(all("未锁定" not in detail for detail in details.values()))

    def test_inventory_ui_filter_and_description_do_not_claim_all_unknown_items_are_unlocked(self):
        script = (ROOT / "lanyue" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("仅明确已锁定", script)
        self.assertIn("r.detail.endsWith(' · 已锁定')", script)
        meta = next(item for item in __import__("lanyue.query_engine", fromlist=["DEFINITIONS"]).DEFINITIONS if item["id"] == "bag_warehouse")
        self.assertIn("存档未返回的锁定状态显示未知", meta["boundary"])
        self.assertNotIn("按位置、物品名称和锁定状态筛选", meta["description"])


if __name__ == "__main__":
    unittest.main()
