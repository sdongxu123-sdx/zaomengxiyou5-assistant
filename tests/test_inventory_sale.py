import unittest
from lanyue.inventory_sale import quote, verify_sale


class SalePolicyTests(unittest.TestCase):
    def setUp(self):
        self.props = {"101": {"name": "止血草", "isSell": "1", "price": 5}}
        self.rows = [
            {"location": "bag", "id": "101", "name": "止血草", "kind": "材料", "count": 11, "locked": False},
            {"location": "bag", "id": "102", "name": "火晶石", "kind": "材料", "count": 1, "locked": False},
            {"location": "warehouse", "id": "101", "name": "止血草", "kind": "材料", "count": 20, "locked": True},
        ]

    def test_missing_or_unknown_lock_never_eligible(self):
        self.rows[0].pop("locked")
        candidates, eligible = quote(self.rows, self.props, 100, "acct:0")
        self.assertEqual([], eligible)
        self.assertFalse(candidates[0]["sellable"])
        self.assertIn("锁定", candidates[0]["reason"])
        self.rows[0]["locked"] = None
        self.assertEqual([], quote(self.rows, self.props, 100, "acct:0")[1])

    def test_explicit_unlocked_and_official_sale_price_are_bound(self):
        candidates, eligible = quote(self.rows, self.props, 100, "acct:0")
        self.assertEqual(["101"], [r["id"] for r in eligible])
        a = eligible[0]
        self.assertEqual({"item_id": "101", "count": 1, "bag_before": 11, "ticket_before": 100}, a["expected"])
        self.assertEqual("acct:0", a["scope"])
        self.assertNotEqual(a["fingerprint"], quote(self.rows, self.props, 100, "acct:1")[1][0]["fingerprint"])
        # A warehouse stack does not change bag eligibility or count.
        self.assertEqual(11, candidates[0]["count"])

    def test_locked_non_selling_bad_price_or_bad_wallet_block(self):
        for changes in ({"locked": True}, {"locked": "0"},):
            r = [dict(x) for x in self.rows]; r[0].update(changes)
            self.assertEqual([], quote(r, self.props, 100, "s")[1])
        for props in ({}, {"101": {"isSell": "0", "price": 5}}, {"101": {"isSell": "1", "price": 0}}, {"101": {"isSell": "1", "price": True}}):
            self.assertEqual([], quote(self.rows, props, 100, "s")[1])
        self.assertEqual([], quote(self.rows, self.props, None, "s")[1])

    def test_batch_sale_exact_quantity_and_wallet(self):
        from lanyue.inventory_sale import with_quantity
        offer=quote(self.rows,self.props,100,"s")[1][0]
        self.assertEqual(offer["limit"],11)
        for bad in (0,12,True,1.5,"3"):
            with self.assertRaises(ValueError):with_quantity(offer,bad)
        approved=with_quantity(offer,3)
        self.assertIn("出售 3 个",approved["label"])
        self.assertIn("15 灵魂",approved["summary"])
        self.assertEqual(approved["expected"]["count"],3)
        after=[dict(x) for x in self.rows];after[0]["count"]=8
        wb={"ticket":100,"yuanbao":50,"spirit":7,"sweepEnergy":3}
        wa=dict(wb,spirit=22)
        self.assertTrue(verify_sale(self.rows,after,approved["expected"],wb,wa,5))
        self.assertFalse(verify_sale(self.rows,after,approved["expected"],wb,dict(wa,spirit=12),5))
        after[0]["count"]=9
        self.assertFalse(verify_sale(self.rows,after,approved["expected"],wb,wa,5))

    def test_verify_exact_sale_and_wallet(self):
        after = [dict(x) for x in self.rows]; after[0]["count"] = 10
        wb = {"ticket": 100, "yuanbao": 50, "spirit": 7, "sweepEnergy": 3}
        wa = dict(wb, spirit=12)
        expected = {"item_id": "101", "count": 1, "bag_before": 11, "ticket_before": 100}
        self.assertTrue(verify_sale(self.rows, after, expected, wb, wa, 5))
        self.assertFalse(verify_sale(self.rows,after,expected,wb,dict(wb,ticket=105),5))
        self.assertFalse(verify_sale(self.rows, after, expected, wb, dict(wa, ticket=106), 5))
        bad = [dict(x) for x in after]; bad[1]["count"] = 0
        self.assertFalse(verify_sale(self.rows, bad, expected, wb, wa, 5))
        bad = [dict(x) for x in after]; bad[2]["count"] = 19
        self.assertFalse(verify_sale(self.rows, bad, expected, wb, wa, 5))
        self.assertFalse(verify_sale(self.rows, after, expected, wb, dict(wa, yuanbao=51), 5))
        self.assertFalse(verify_sale(self.rows, after, expected, wb, dict(wa, spirit=None), 5))


if __name__ == "__main__":
    unittest.main()
