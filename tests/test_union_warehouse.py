"""Offline league warehouse tests; all calls use a fake connection."""
import copy,sys,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"engine"/"core"))
import union_warehouse as u
import union_warehouse_auto as auto
ITEM=10001
DONOR=10002
CONFIG={ITEM:dict(id=ITEM,name="虚拟材料",itemId=u.STONE,buy_count=40,sell_count=20,unionMoney="40",buyMaxDayNum="20",sellMaxDayNum="9999",unionMoneyBuyMaxDayNum="5",dayBuy="2;0.5"),
        DONOR:dict(id=DONOR,name="虚拟捐献材料",itemId=u.STONE,buy_count=40,sell_count=20,unionMoney="40",buyMaxDayNum="20",sellMaxDayNum="9999",unionMoneyBuyMaxDayNum="5",dayBuy="2;0.5")}
def fixture():
    return {"uid":"virtual","_id":"virtual-role","league":{"leagueId":42,"leagueJob":3,"unionMoney":"1000"},
            "bag":{"item":{"entity1":{"id":u.STONE,"count":"200"},"entity2":{"id":ITEM,"count":2},"entity3":{"id":ITEM,"count":"3"},"entity4":{"id":DONOR,"count":20}}},
            "everyDaySetting":{"leagueBuyItemCnt":"1","unionMoneyBuyMaxDayNum":"0","leagueSellItemCnt":"0","resetTime":100}}
class Flow:
    def __init__(self):
        self.info=fixture();self.calls=[];self.stock={str(ITEM):"10",str(DONOR):"3"};self.limit=4;self.mode="ok"
    def refresh(self):return copy.deepcopy(self.info)
    def request(self,route,args):
        self.calls.append((route,copy.deepcopy(args)))
        if route=="league.leagueHandler.getLeagueWarehouse":
            return {"code":"200","warehouse":copy.deepcopy(self.stock)}
        if route=="league.leagueHandler.getLeagueInfo":
            if self.limit is None:return {"code":500}
            return {"code":200,"league":{"id":"42","jobSetting":{"buyItemLimit":[20,20,20,self.limit,2]}}}
        if route=="connector.roleHandler.getUserInfo":return {"code":200,"user":{"ticket":1,"yuanbao":2}}
        if route not in ("scene.leagueHandler.sellItem","scene.leagueHandler.buyItem","scene.leagueHandler.buyItemByUnionMoney"):raise AssertionError(route)
        if self.mode=="lost":raise OSError("lost")
        if self.mode=="password":return {"code":"502"}
        if self.mode=="unknown":return {"code":200}
        items=self.info["bag"]["item"];daily=self.info["everyDaySetting"]
        count=args["count"];pid=args["itemId"]
        if route.endswith("sellItem"):
            row=next(v for v in items.values() if v["id"]==pid)
            row["count"]=int(row["count"])-count
            items["entity1"]["count"]=int(items["entity1"]["count"])+count*20
            daily["leagueSellItemCnt"]=int(daily["leagueSellItemCnt"])+count
        elif route.endswith("buyItemByUnionMoney"):
            self.info["league"]["unionMoney"]=int(self.info["league"]["unionMoney"])-count*40
            items["entity2"]["count"]+=count
            daily["unionMoneyBuyMaxDayNum"]=int(daily["unionMoneyBuyMaxDayNum"])+count
        else:
            cost=u.buy_cost(CONFIG[pid],count,int(daily["leagueBuyItemCnt"]))
            items["entity1"]["count"]=int(items["entity1"]["count"])-cost
            items["entity2"]["count"]+=count
            daily["leagueBuyItemCnt"]=int(daily["leagueBuyItemCnt"])+count
        return {"code":200}
    def writes(self):return [x for x in self.calls if x[0].startswith("scene.")]

class WarehouseTests(unittest.TestCase):
    def test_read_official_shape_and_entity_inventory(self):
        f=Flow();d=u.warehouse_status(f,f.info,CONFIG)
        self.assertEqual((d["stone"],d["jade"],d["contribution"],d["materialBuyMax"]),(200,0,1000,4))
        self.assertEqual(d["rows"][0]["buyMax"],4)
        self.assertEqual(d["rows"][0]["contributionBuyMax"],5)
        self.assertEqual(d["rows"][0]["currentCost"],20)
        self.assertEqual(d["bag"][0]["count"],5)
        self.assertEqual(d["bag"][1]["currency"],u.STONE)
        self.assertFalse(f.writes())
    def test_empty_stock_and_invalid_shapes_not_guessed(self):
        f=Flow();f.stock={};d=u.warehouse_status(f,f.info,CONFIG)
        self.assertEqual(d["rows"],[])
        f.stock={str(ITEM):{"id":ITEM,"count":"3"}}
        self.assertEqual(u.warehouse_status(f,f.info,CONFIG)["rows"][0]["stock"],3)
        for raw in (None,{str(ITEM):True},{str(ITEM):"nan"},{str(ITEM):{"id":DONOR,"count":3}}):
            f.stock=raw
            with self.assertRaises(u.WarehouseError):u.warehouse_status(f,f.info,CONFIG)
        self.assertFalse(f.writes())
    def test_role_limit_failure_no_material_purchase_or_autofund(self):
        f=Flow();f.limit=None
        d=u.warehouse_status(f,f.info,CONFIG)
        self.assertIsNone(d["materialBuyMax"])
        with self.assertRaises(u.WarehouseError):u.transact(f,f.info,"buy",ITEM,1,config=CONFIG)
        with self.assertRaises(ValueError):auto.funding_plan(CONFIG,d,f.info,ITEM,1,[DONOR])
        self.assertFalse(f.writes())
    def test_verified_single_buy_and_donate_and_contribution(self):
        for action,pay,pid,count in (("buy","material",ITEM,2),("donate","material",DONOR,2),("buy","contribution",ITEM,2)):
            with self.subTest(action=action,pay=pay):
                f=Flow()
                with patch.object(u,"catalog",return_value=CONFIG):
                    fresh,d=u.verified_transact(f,f.refresh(),f.refresh,action,pid,count,pay)
                self.assertEqual(len(f.writes()),1)
                route,payload=f.writes()[0]
                self.assertEqual(payload["count"],2)
                self.assertEqual(payload["itemId"],pid)
                self.assertEqual(payload["password"],"")
                if action=="donate":self.assertEqual((d["stone"],d["sellUsed"],u.quantity(fresh,pid)),(240,2,18))
                elif pay=="material":self.assertEqual((d["stone"],d["buyUsed"],u.quantity(fresh,pid)),(140,3,7))
                else:self.assertEqual((d["contribution"],d["contributionBuyUsed"],u.quantity(fresh,pid)),(920,2,7))
    def test_unknown_password_and_limit_no_retry(self):
        for mode in ("lost","password","unknown"):
            f=Flow();f.mode=mode
            with patch.object(u,"catalog",return_value=CONFIG),self.assertRaises(u.WarehouseError):
                u.verified_transact(f,f.refresh(),f.refresh,"buy",ITEM,1)
            self.assertEqual(len(f.writes()),1)
        f=Flow()
        with self.assertRaises(u.WarehouseError):u.transact(f,f.info,"buy",ITEM,4,config=CONFIG)
        self.assertFalse(f.writes())
    def test_real_config_and_discount(self):
        rows=u.catalog();self.assertGreater(len(rows),0)
        self.assertEqual(u.buy_cost(CONFIG[ITEM],3,1),100)
        self.assertEqual(u.buy_cost(CONFIG[ITEM],1,2),40)


class EntryTests(unittest.TestCase):
    def test_original_actual_entry_read_and_confirmed_buy(self):
        from lanyue import original
        import types
        f=Flow();scope="virtual:0";profile=types.SimpleNamespace(profile=lambda:({"uid":"virtual"},0,scope))
        teacher=types.SimpleNamespace(connect=lambda *_:(f,f.refresh()),enter=lambda *_:f.refresh(),checked=u.checked)
        guard=types.SimpleNamespace(ENV="DUMMY_TEST_ENV",matched=lambda *_:False,ROOT=None)
        with patch.dict(sys.modules,{"lanyue_game_status":profile,"teacher_trial":teacher,"category_spend_guard":guard}),patch.object(original,"emit"),patch.object(f,"disconnect",lambda:None,create=True),patch.object(u,"catalog",return_value=CONFIG):
            data=original.run({"scope":scope,"page":"union","cmd":"read","params":{}})["data"]
            self.assertEqual(data["wallet"],{"stone":200,"jade":0,"contribution":1000})
            self.assertEqual(data["materialBuyMax"],4)
            self.assertEqual(data["rows"][0]["contributionBuyMax"],5)
            self.assertFalse(f.writes())
            result=original.run({"scope":scope,"page":"union","cmd":"buy","params":{"id":ITEM,"count":2,"pay":"material"},"snapshot":data})
            self.assertTrue(result["ready"]);self.assertIn("已核实",result["message"])
            self.assertEqual(result["data"]["wallet"]["stone"],140)
            self.assertEqual(len(f.writes()),1)
            self.assertEqual(sum(r.endswith("getLeagueWarehouse") for r,_ in f.calls),3)  # one explicit read, one pre/post pair

    def test_readonly_query_safe_error_and_valid_status(self):
        from lanyue.query_engine import ReadOnlyQueryRunner,ReadOnlyQueryError
        runner=object.__new__(ReadOnlyQueryRunner)
        with self.assertRaisesRegex(ReadOnlyQueryError,"库存格式异常"):
            runner._normalize("union_warehouse",{"error_kind":"stock"})
        f=Flow();data=u.warehouse_status(f,f.info,CONFIG)
        result=runner._normalize("union_warehouse",data)
        self.assertTrue(any(x["label"]=="职务材料购买额度" and x["value"]=="4" for x in result["facts"]))
