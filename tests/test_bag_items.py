import unittest
from unittest.mock import patch,Mock
from lanyue import updater
from lanyue.inventory_execution_runner import _Boundary
from lanyue.inventory_sale import potion_quotes,quote,verify_sale
from lanyue.query_engine import ReadOnlyQueryRunner

class BagActions(unittest.TestCase):
    def setUp(self):
        updater._modules()
        import bag_warehouse as bag
        self.bag=bag
        self.pid="101012001"
        self.info={"spirit":20,"bag":{"item":{self.pid:{"count":1,"lock":0}},
                    "equip":{"uid":{"id":123,"lock":1}},"equipBagMax":30}}

    def snapshot(self):
        cfg=self.bag.props()
        with patch.object(self.bag,"rune_entries",return_value=[]):
            raw=self.bag.state(self.info,{"ticket":23},cfg)
        reader=object.__new__(ReadOnlyQueryRunner)
        return reader._normalize("bag_warehouse",raw)["inventory_sale"]

    def test_normalized_items(self):
        data=self.snapshot()
        self.assertEqual(data["equip_max"],30)
        self.assertEqual(data["equipment"],[dict(name="装备 123",locked=True)])
        rows=data["rows"]
        self.assertEqual(rows[0]["price"],2000)
        offers=potion_quotes(rows,23,"fixture:0")
        self.assertEqual(offers[0]["price"],2000)
        self.assertNotEqual(offers[0]["fingerprint"],quote(rows,data["props"],23,"fixture:0")[1][0]["fingerprint"])
        wb=dict(ticket=23,spirit=20,yuanbao=5)
        self.assertTrue(verify_sale(rows,[],offers[0]["expected"],wb,dict(wb,spirit=2020),2000))
        self.assertFalse(verify_sale(rows,[],offers[0]["expected"],wb,dict(wb,spirit=2020,ticket=22),2000))

    def test_no_unknown_or_locked(self):
        for change in ({"lock":1},{"lock":"unknown"},{"extract":{"level":1}},{"bound":True}):
            self.info["bag"]["item"][self.pid]=dict({"lock":0,"count":1},**change)
            data=self.snapshot()
            self.assertFalse(potion_quotes(data["rows"],23,"fixture:0"))
            self.assertFalse(data["eligible"])

    def test_one_use_only(self):
        flow=Mock(halted=False)
        flow.request.return_value={"code":200}
        guard=_Boundary(flow,0,dict(item_id=self.pid),Mock(),action="use_potion",item_id=self.pid)
        args=("scene.itemHandler.useItem",dict(id=self.pid,count=1,index=0))
        guard.request(*args)
        with self.assertRaises(RuntimeError):
            guard.request(*args)
        flow.request.assert_called_once_with(*args)
