"""Isolate vendor imports and exercise real growth handlers with scripted game replies."""
import copy
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    item = dict(id=110508032, entityId="eq1", part="helmet", level=8,
                mpMax=2330, critical=340, guardian=340, phyDef=70)
    supplies = {str(k):dict(id=k, count=300) for k in
                [101003014,101004014,101006041,101003015,101004015,101006044,101003016,101004016,101006047]}
    return dict(p1=dict(name="悟空", level=90, equipments={"helmet":item}),
                p2=dict(name="唐僧", level=87, equipments={}), ticket=10, yuanbao=2,
                bag=dict(item=supplies, pet={"pet1":dict(entityId="pet1", id=170931201, name="灵狐", level=40),
                                           "pet2":dict(entityId="pet2", id=170761201, name="金毛吼", level=51)}))


class Replies:
    def __init__(self, info):
        self.info = copy.deepcopy(info)
        self.sent = []
        self.fail = False
        self.trade_reply = {"code": 200}
        self.trade_reject = False
        self.advance_reply = None
        self.advance_reject = False
        self.expected_password = ""
        self.reset_reject = False

    def request(self, route, body):
        self.sent.append((route, body.copy()))
        if self.fail:
            raise TimeoutError()
        bag = self.info["bag"]
        eq = self.info["p1"]["equipments"]
        node = eq["helmet"]
        if route == "connector.roleHandler.getUserInfo":
            return dict(code=200,user=dict(ticket=self.info["ticket"]))
        if route == "scene.itemHandler.propExchange":
            assert (body["sId"],body["tId"]) in [(101003016,101003015),(101003015,101003014),(101006047,101006044)]
            if not self.trade_reject:
                bag["item"][str(body["sId"])]["count"]-=body["num"]
                bag["item"][str(body["tId"])]["count"]+=body["num"]
            return self.trade_reply
        if route == "scene.characterHandler.putOnEquip":
            assert body == dict(type="pet", entityId="pet1", index=0)
            eq["pet"] = bag["pet"].pop("pet1")
        elif route == "scene.characterHandler.takeOffEquip":
            assert body == dict(type="pet", part="pet", index=0)
            bag["pet"]["pet1"] = eq.pop("pet")
        elif route == "scene.equipHandler.advance":
            assert body == dict(entityId="eq1", index=1, password=self.expected_password)
            if self.advance_reject:
                return {"code": 502, "error": "reject"}
            first = node["id"] == 110508032
            node["id"] = 110608002 if first else 110608012
            supplies = (["101003015","101004015","101006044"],[145,145,15]) if first else (
                        ["101003016","101004016","101006047"],[157,157,17])
            for k,n in zip(*supplies):
                bag["item"][k]["count"] -= n
            return self.advance_reply if self.advance_reply is not None else {"equip":node.copy()}
        elif route == "scene.equipHandler.reset":
            assert body == dict(entityId="eq1", index=1, type=0, **({"password":self.expected_password} if self.expected_password else {}))
            if self.reset_reject:
                return {"code":"502"}
            for k,n in zip(["101003014","101004014","101006041"],[26,26,5]):
                bag["item"][k]["count"] -= n
            self.candidate = dict(mpMax=2320 if sum(r.endswith(".reset") for r,_ in self.sent)==1 else 2600,
                                  critical=340, guardian=340, phyDef=70)
            return {"attr":self.candidate}
        elif route == "scene.equipHandler.confirmReset":
            assert body["index"] == 1 and body["entityId"] == "eq1" and "password" not in body
            if body["sure"]:
                node.update(self.candidate)
        else:
            raise AssertionError(route)
        return {"code":200}


class ForgeTests(unittest.TestCase):
    def launch(self, case):
        subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), case],
                       cwd=ROOT, env=dict(os.environ, PYTHONUTF8="1"),check=True)

    def test_feather_discard_and_guard(self): self.launch("feather")
    def test_immortal_independent_slots_wash_and_inventory(self): self.launch("immortal")
    def test_advance_exchange(self): self.launch("trade")
    def test_wash_rejects_exchange_and_missing_stock(self): self.launch("tradeWash")
    def test_reject_unapproved_exchange(self): self.launch("noConsent")
    def test_trade_unconfirmed(self): self.launch("tradeMismatch")
    def test_exchange_sparse_or_nonconfirming_reply_reconciles_actual_stock(self): self.launch("tradeSparse")
    def test_exchange_actual_rejection_keeps_verified_state(self): self.launch("tradeReject")
    def test_partial_exchange_then_advance_rejected_keeps_new_verified_stock(self): self.launch("advanceReject")
    def test_advance_sparse_reply_uses_exact_readback(self): self.launch("advanceSparse")
    def test_progressive_goals_and_power_decision(self): self.launch("progressive")
    def test_protected_advance_sends_password_only_to_advance(self): self.launch("advancePin")
    def test_protected_wash_password_and_confirmation(self): self.launch("washPin")
    def test_wash_password_rejected_no_confirmation_or_retry(self): self.launch("washReject")
    def test_later_stage_reserve(self): self.launch("reserve")
    def test_equipped_pet_array(self): self.launch("petList")
    def test_two_upgrades(self): self.launch("chain")
    def test_fight_and_rest(self): self.launch("fight")
    def test_advance_materials(self): self.launch("advance")
    def test_wash_keep_replace_and_stop(self): self.launch("wash")
    def test_unknown_never_retries(self): self.launch("unknown")
    def test_changed_target_refused(self): self.launch("changed")
    def test_materials_and_goals(self): self.launch("limits")
    def test_readback_mismatch_stops(self): self.launch("mismatch")
    def test_no_forced_replacement(self): self.launch("occupied")


if __name__ == "__main__":
    sys.path.insert(0,str(ROOT))
    from lanyue.bigfish_grow_worker import _activate_vendor
    from lanyue import forge
    _activate_vendor()
    import gear_advance_data as g
    import pet_overview_data as pet
    mode=sys.argv[1]
    info=fixture()
    if mode in ("trade","tradeWash","noConsent","tradeMismatch","reserve","tradeSparse","tradeReject","advanceReject"):
        items=info["bag"]["item"]
        info["spirit"]=600
        info["bag"]["itemBagMax"]=100
        items["101003015"]["count"]=140
        items["101006044"]["count"]=14
        if mode=="tradeWash":
            items["101003014"]["count"]=0
        if mode=="reserve":
            items["101003016"]["count"]=157
    if mode=="occupied":
        info["p1"]["equipments"]["pet"]=info["bag"]["pet"].pop("pet2")
    ispet=mode in ("fight","occupied")
    feature, mod=("petOverview",pet) if ispet else ("gearAdvance",g)
    flow=Replies(info)
    def action(name):
        x=forge.pets(info,pet)["pet1"] if ispet else forge.forge(info,g,0,"helmet")
        p=dict(action=name,entityId="pet1" if ispet else "eq1",role=0,stamp=x["stamp"])
        if not ispet:
            p.update(part="helmet",count=1)
            if name=="advance":
                p.update(password="")
            else:
                p.update(goals={"mpMax":2500},power=True,count=4)
        return p
    gate={"sent":False}
    def execute(p):
        with patch("time.sleep"):
            return forge.run(feature, mod, info, 0, p, flow, gate,
                lambda *_: copy.deepcopy(info if mode in ("mismatch","tradeMismatch") else flow.info), lambda _:None)
    if mode=="immortal":
        cfg=forge.immortal_table("Equipment")["113003003"]
        assert cfg["name"]=="玄虚灵刃" and cfg["part"]=="weapon_1" and cfg["isAdvance"]==0
        eq=info["p1"]["equipments"]
        eq["weapon_1"]=dict(id=113003003, entityId="immortal1", atk=97, dodge=49, lucky=49, reHP=2)
        eq["strengthPart"]={"weapon_1":dict(lv=2,exp=34)}
        eq["ornament_1"]=dict(id=113100001,entityId="testing")
        eq["armor_1"]=dict(id=999999999,entityId="unknown")
        for k in (101003028,101002028,101006084):
            info["bag"]["item"][str(k)]=dict(id=k,count=100)
        state=forge.state(feature,g,info,0)
        role=state["roles"][0]
        assert len(role["parts"])==3 and any(x["entityId"]=="eq1" for x in role["parts"])
        rows={x["part"]:x for x in role["immortalParts"]}
        sword=rows["weapon_1"]
        assert sword["name"]=="玄虚灵刃" and sword["level"]==2 and sword["exp"]==34
        assert rows["armor_1"]["name"].startswith("未知仙装") and not rows["armor_1"].get("forge")
        assert not rows["ornament_1"].get("forge") and rows["helmet_1"]["empty"]
        f=sword["forge"]
        assert f["steps"]==[] and {m["id"]:m["need"] for m in f["wash"]}=={"101003028":39,"101002028":39,"101006084":5}
        assert {x["key"]:x["high"] for x in f["fields"]}=={"atk":168,"dodge":84,"lucky":84,"reHP":2}
        class ImmortalFlow:
            def __init__(self): self.info=copy.deepcopy(info); self.sent=[]
            def request(self,route,body):
                self.sent.append((route,body.copy()))
                assert body["entityId"]=="immortal1" and body["index"]==1
                if route.endswith(".reset"):
                    assert body["type"]==0
                    for m in f["wash"]:self.info["bag"]["item"][m["id"]]["count"]-=m["need"]
                    return {"attr":dict(atk=168,dodge=70,lucky=70,reHP=2)}
                assert route.endswith(".confirmReset") and body["sure"]==1
                self.info["p1"]["equipments"]["weapon_1"].update(atk=168,dodge=70,lucky=70,reHP=2)
                return {"code":200}
        flow=ImmortalFlow()
        p=dict(action="wash",role=0,entityId="immortal1",stamp=f["stamp"],part="weapon_1",count=1,power=True,goals={"atk":168})
        res=forge.run(feature,g,info,0,p,flow,{},lambda *_:copy.deepcopy(flow.info),lambda _:None)
        assert res["ok"] and len(flow.sent)==2 and flow.info["p1"]["equipments"]["helmet"]==eq["helmet"]
        try:forge.validate(feature,dict(p,action="advance"))
        except ValueError:pass
        else:raise AssertionError("unsupported immortal advance")
        from engine.core import bag_warehouse
        with patch.object(bag_warehouse,"_config_table",return_value=forge.immortal_table("Equipment")):
            inv=bag_warehouse.equipment_rows({"equip":{"i":dict(id=113003003,lock=1),"n":eq["helmet"]}})
        assert inv[0]=={"name":"玄虚灵刃","locked":True,"kind":"仙装"} and "kind" not in inv[1]
        sys.exit(0)
    if mode=="progressive":
        fields=[dict(key="hp",low=0,high=100,weight=1),dict(key="def",low=0,high=100,weight=2),
                dict(key="atk",low=0,high=100,weight=2)]
        goals={"hp":100,"def":100}
        val=lambda hp,d,a: {"hp":hp,"def":d,"atk":a}
        choose=lambda old,new:forge.wash_should_replace(fields,goals,old,new)
        assert choose(val(90,70,100),val(100,70,0))     # first achieved target may cost base power
        assert not choose(val(100,90,100),val(90,100,0)) # lose reached goal + lower power
        assert choose(val(100,90,0),val(90,100,0))       # lose reached goal + higher power
        assert choose(val(100,70,100),val(100,75,0))     # closer second goal, preserve first
        assert choose(val(100,75,100),val(100,100,0))    # all selected targets -> replace
        assert not choose(val(100,75,100),val(100,75,100)) # equality
        assert forge.wash_should_replace(fields,{},val(90,90,0),val(90,90,1))
        assert not forge.wash_should_replace(fields,{},val(90,90,0),val(90,90,0))
        for weight in (None,0,float("nan"),float("inf"),True):
            bad=[dict(fields[0],weight=weight),*fields[1:]]
            with unittest.TestCase().assertRaisesRegex(ValueError,"缺少有效战力权重"):
                forge.wash_should_replace(bad,goals,val(90,90,0),val(100,100,0))
    elif mode in ("tradeSparse","tradeReject","advanceReject","advanceSparse"):
        p=action("advance")
        if mode!="advanceSparse":
            p["exchange"]=True
        if mode=="tradeSparse":
            flow.trade_reply={"code": "503", "error": "reply marker not accepted"}
            assert execute(p)["ok"]
            assert sum(r.endswith("propExchange") for r,_ in flow.sent)==2
            assert not gate["pending"]
        elif mode=="tradeReject":
            flow.trade_reply={"code":"400","error":"not exchanged"};flow.trade_reject=True
            with unittest.TestCase().assertRaisesRegex(ValueError,"已读取实际库存"):
                execute(p)
            assert not gate["pending"] and gate["verified_info"]==flow.info
            assert sum(r.endswith("propExchange") for r,_ in flow.sent)==1
            assert not any(r.endswith(".advance") for r,_ in flow.sent)
        elif mode=="advanceReject":
            flow.advance_reject=True
            with unittest.TestCase().assertRaisesRegex(ValueError,"已自动读取实际装备和库存"):
                execute(p)
            assert not gate["pending"] and gate["verified_info"]==flow.info
            assert sum(r.endswith("propExchange") for r,_ in flow.sent)==2
            assert sum(r.endswith(".advance") for r,_ in flow.sent)==1
            assert flow.info["bag"]["item"]["101003015"]["count"]==145
        else:
            flow.advance_reply={"code":"200"}
            assert execute(p)["ok"] and len(flow.sent)==1 and not gate["pending"]
    elif mode in ("advancePin","washPin","washReject"):
        flow.expected_password="fixture-pin"
        p=action("advance" if mode=="advancePin" else "wash")
        p["password"]=flow.expected_password
        if mode=="washReject":
            flow.reset_reject=True
            with unittest.TestCase().assertRaisesRegex(ValueError,"二级密码校验失败（502）"):
                execute(p)
            assert len(flow.sent)==1 and not gate["pending"]
            assert gate["verified_info"]==flow.info and flow.sent[0][0].endswith(".reset")
        else:
            result=execute(p)
            assert result["ok"]
            protected_routes=[(r,b) for r,b in flow.sent if r.endswith(".advance") or r.endswith(".reset")]
            assert protected_routes and all(b.get("password")==flow.expected_password for r,b in protected_routes)
            assert all("password" not in b for r,b in flow.sent if r.endswith(".confirmReset"))
            assert flow.expected_password not in str(result)
    elif mode=="petList":
        x=info["bag"]["pet"].pop("pet1")
        x["_id"]=x.pop("entityId")
        info["p1"]["equipments"]["pet"]=[x]
        st=forge.state("petOverview",pet,info,0)
        assert st["roles"][0]["pet"]=="pet1"
        assert next(x for x in st["plan"]["pets"] if x["entityId"]=="pet1")["carried"]=="p1"
    elif mode in ("trade","noConsent","tradeMismatch","reserve","tradeWash"):
        p=action("wash" if mode=="tradeWash" else "advance")
        if mode!="noConsent":
            p["exchange"]=True
        if mode=="tradeWash":
            assert forge.forge(info,g,0,"helmet")["washLimit"]==0
            with unittest.TestCase().assertRaisesRegex(ValueError,"操作参数不匹配"):
                execute(p)
            del p["exchange"]
            with unittest.TestCase().assertRaisesRegex(ValueError,"洗练指定材料不足"):
                execute(p)
            assert not flow.sent
        elif mode=="trade":
            assert execute(p)["ok"]
            moves=[b for r,b in flow.sent if r.endswith("propExchange")]
            assert sorted(x["num"] for x in moves)==[1,5]
        else:
            if mode=="reserve":
                p["count"]=2
            with unittest.TestCase().assertRaises(ValueError):
                execute(p)
            if mode=="tradeMismatch":
                assert sum(r.endswith("propExchange") for r,_ in flow.sent)==1
                assert not any(r.endswith(".advance") for r,_ in flow.sent)
            else:
                assert not flow.sent
    elif mode=="feather":
        import bag_warehouse_run as bag
        info["bag"]["feather"]={k:dict(entityId=k,id=v,lock=k=="f2")
                               for k,v in (("f1",160000001),("f2",160000002),("f3",160000006))}
        rows=forge.feathers(bag,info)["rows"]
        assert [x["entityId"] for x in rows if x.get("stamp")]==["f1"]
        r=next(x for x in rows if x["entityId"]=="f1")
        p=dict(action="discard",entityId="f1",stamp=r["stamp"])
        class Server:
            def request(self,route,body,timeout):
                assert route=="scene.wingHandler.discard" and body=={"entityId":"f1"}
                fresh["bag"]["feather"].pop("f1")
                fresh["bag"]["item"]["101026002"]=dict(id=101026002,count=1)
                return dict(code=200,featherEntityId="f1",give=[dict(type="item",subType=101026002,count=1)])
        fresh=copy.deepcopy(info)
        with unittest.TestCase().assertRaises(ValueError):
            forge.run("featherBag",bag,info,0,dict(p,entityId="f3"),Server(),gate,None,None)
        assert not gate["sent"]
        assert forge.run("featherBag",bag,info,0,p,Server(),gate,lambda *_:fresh,None)["ok"]
    elif mode=="fight":
        assert execute(action("fight"))["state"]["roles"][0]["pet"]=="pet1"
        info=copy.deepcopy(flow.info)
        assert execute(action("rest"))["state"]["roles"][0]["pet"]==""
        assert len(flow.sent)==2
    elif mode=="chain":
        assert execute(dict(action("advance"),count=2))["ok"]
        assert len(flow.sent)==2 and flow.info["p1"]["equipments"]["helmet"]["id"]==110608012
    elif mode=="advance":
        assert execute(action("advance"))["ok"] and len(flow.sent)==1
    elif mode=="wash":
        result=execute(action("wash"))
        assert [b["sure"] for _,b in flow.sent if "sure" in b]==[0,1]
        assert len(flow.sent)==4 and "已达标" in result["message"]
    elif mode=="limits":
        for extra in [dict(count=51),dict(count=12),dict(goals={"atk":1}),dict(goals={"mpMax":9999}),
                      dict(ticket=True),dict(count=True),dict(power=False,goals={})]:
            with unittest.TestCase().assertRaises(ValueError):
                execute(dict(action("wash"),**extra))
        assert not flow.sent
    else:
        p=action("fight" if ispet else "wash")
        if mode=="changed": info["p1"]["equipments"]["helmet"]["mpMax"]=2350
        flow.fail=mode=="unknown"
        with unittest.TestCase().assertRaises((ValueError,TimeoutError)):
            execute(p)
        assert len(flow.sent)=={"unknown":1,"changed":0,"occupied":0,"mismatch":2}[mode]
        assert gate["sent"]==bool(flow.sent)

