import unittest

from lanyue.inventory_intel import inventory_facts, summarize_stacks


class InventoryIntelTests(unittest.TestCase):
    def test_unknown_lock_is_neither_unlocked_nor_authorised(self):
        rows = [
            {"location": "bag", "kind": "材料", "count": 4, "locked": None},
            {"location": "bag", "kind": "材料", "count": 2, "locked": True},
            {"location": "warehouse", "kind": "消耗品", "count": 3, "locked": False},
        ]
        result = summarize_stacks(rows)
        self.assertEqual(result["locks"], {"locked": 1, "unlocked": 1, "unknown": 1})
        self.assertEqual(result["kinds"]["材料"], {"stacks": 2, "pieces": 6})
        self.assertEqual(result["locations"]["warehouse"], {"stacks": 1, "pieces": 3})
        self.assertNotIn("sell_eligible", result)
        self.assertNotIn("authorised", result)

    def test_only_true_and_false_are_known_and_strings_or_numbers_stay_unknown(self):
        rows = [{"location": "bag", "kind": "材料", "count": 1, "locked": value}
                for value in (0, 1, "0", "1", "false", [], {}, None)]
        self.assertEqual(summarize_stacks(rows)["locks"], {"locked": 0, "unlocked": 0, "unknown": 8})

    def test_invalid_rows_are_not_counted_or_treated_as_inventory_evidence(self):
        rows = [
            None, "x", {"location": "other", "count": 9}, {"location": "bag", "count": 0},
            {"location": "bag", "count": -1}, {"location": "bag", "count": True},
            {"location": "bag", "count": 1.5}, {"location": "bag", "count": "3"},
            {"location": "bag", "count": 2, "kind": "未知类别", "locked": "missing"},
        ]
        result = summarize_stacks(rows)
        self.assertEqual((result["stacks"], result["pieces"]), (1, 2))
        self.assertEqual(result["kinds"]["道具"], {"stacks": 1, "pieces": 2})
        self.assertEqual(result["locks"]["unknown"], 1)
        empty = summarize_stacks([])
        self.assertEqual((empty["stacks"], empty["pieces"]), (0, 0))
        self.assertEqual(empty["locks"], {"locked": 0, "unlocked": 0, "unknown": 0})
        self.assertEqual(inventory_facts([]), [])

    def test_facts_disclose_unknown_and_never_call_them_sellable(self):
        facts = inventory_facts([
            {"location": "bag", "kind": "材料", "count": 4, "locked": None},
            {"location": "super", "kind": "消耗品", "count": 1, "locked": True},
        ])
        self.assertEqual(facts[0], {"label": "持有分类", "value": "材料 4 件 · 消耗品 1 件 · 类型未知 0 件"})
        self.assertEqual(facts[1], {"label": "锁定可核对堆叠", "value": "明确已锁 1 · 明确未锁 0 · 未知 1"})
        self.assertNotIn("可出售", str(facts))
        self.assertEqual(inventory_facts([]), [])

    def test_rejects_non_list_input(self):
        for value in (None, {}, "rows", 1):
            with self.assertRaises(ValueError):
                summarize_stacks(value)


if __name__ == "__main__":
    unittest.main()
