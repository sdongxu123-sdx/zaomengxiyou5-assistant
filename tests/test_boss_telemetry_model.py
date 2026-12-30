"""Passive client-field and conservative math checks; no login or network."""
from pathlib import Path
import sys,math,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"engine"/"core"))
import lanyue_boss_telemetry as t
import world_boss_model as m
import world_boss_damage as dmg
import union_boss as u

class TelemetryTests(unittest.TestCase):
    def test_official_world_two_rank_groups_and_percent_units(self):
        raw={"high":[{"rank":"1","username":"虚拟甲","percent":"2.5","uid":"123","cookies":"secret"}],
             "low":[{"rank":1,"username":"虚拟乙","percent":0,"uid":456}],"type":1}
        result=t.rank_patch("world",raw,123)
        self.assertEqual(result["rankings"],[
            {"rank":1,"name":"虚拟甲","percent":2.5,"group":"high","hit":None,"is_self":True},
            {"rank":1,"name":"虚拟乙","percent":0,"group":"low","hit":None,"is_self":False}])
        self.assertFalse(result["rankings_complete"])
        self.assertEqual((result["self_percent"],result["self_percent_source"]),(2.5,"rank"))
    def test_official_union_randk_and_missing_identity(self):
        self.assertEqual(t.rank_patch("union",[{"randk":"2","username":"虚拟角色","percent":"1.00"}])["rankings"],
            [{"rank":2,"name":"虚拟角色","percent":1.0,"group":None,"hit":None,"is_self":None}])
        self.assertEqual(t.rank_patch("union",[]),{})
    def test_bad_records_ignored_without_raw_data(self):
        for kind,raw in [("world",{"high":"invalid"}),("world",{"high":[{"rank":0,"username":"a","percent":"2"}]}),
                         ("union",[{"randk":1,"rank":2,"username":"虚拟","percent":1}]),
                         ("union",[{"randk":1,"username":"虚拟","percent":float("nan")}]),
                         ("union",[{"randk":1,"username":"bad\nname","percent":1}])]:
            self.assertEqual(t.rank_patch(kind,raw),{})
        self.assertEqual(t.clean_patch({"hp":float('inf'),"hp_max":False,"self_hit":-1,"uid":"secret"}),{})
    def test_confirmed_roster_initialization_and_exact_zero_percent(self):
        seen=[];t.set_sink(seen.append)
        try:
            r=t.Roster("world",123)
            r.joined([{"uid":456},{"uid":789}])
            self.assertEqual(seen,[])
            r.joined({"type":"onJoinWorldBossCopy","message":[{"uid":"123"},{"uid":456}]})
            self.assertEqual(seen,[])
            r.confirm()
            self.assertEqual(seen[-1],{"player_count":3})
            r.exited({"type":"onExitWorldBossCopy","message":[{"uid":456}]})
            self.assertEqual(seen[-1],{"player_count":2})
            before=list(seen)
            r.joined([{"name":"missing id"}])
            self.assertEqual(seen,before)
            t.self_hit({"type":"onWorldBossSelfHit","message":{"percent":"0.00","hit":0,"uid":123}},"onWorldBossSelfHit")
            self.assertEqual(seen[-1],{"self_hit":0,"self_percent":0.0,"self_percent_source":"self"})
            t.self_hit({"hit":"2","percent":"21.44"},"onWorldBossSelfHit")
            self.assertEqual(seen[-1],{"self_hit":2.0,"self_percent":21.44,"self_percent_source":"self"})
        finally:t.set_sink(None)
    def test_wrapped_rank_and_health_events(self):
        seen=[];t.set_sink(seen.append)
        try:
            t.health({"type":"onWorldBossHpChange","message":{"hp":"80","hpMax":"100"}},"onWorldBossHpChange")
            t.rankings("world",{"type":"onWorldBossCopyKillRank","message":{"high":[{"rank":1,"username":"虚拟甲","percent":"8.73","uid":123}]}},123)
            self.assertEqual(seen[0],{"hp":80.0,"hp_max":100.0})
            self.assertEqual(seen[1]["self_percent"],8.73)
            self.assertNotIn("uid",str(seen))
        finally:t.set_sink(None)
    def test_passive_sink_only_whitelist_and_never_raises(self):
        found=[];t.set_sink(found.append)
        try:
            t.health({"Boss":{"hp":"50","hpMax":100,"uid":"secret"}})
            t.self_hit({"hit":5,"uid":"secret"})
            t.rankings("union",[{"randk":1,"username":"虚拟","percent":5,"uid":1}],1)
            self.assertEqual(found[0],{"hp":50.0,"hp_max":100})
            self.assertEqual(found[1],{"self_hit":5})
            self.assertTrue(found[2]["rankings"][0]["is_self"])
            t.set_sink(lambda _: (_ for _ in ()).throw(RuntimeError("sink down")))
            t.health({"hp":10})
        finally:t.set_sink(None)

class RealCallbackTests(unittest.TestCase):
    def test_actual_world_and_union_existing_routes_only(self):
        import contextlib,io,time
        import importlib.util,types
        fake_main=types.SimpleNamespace(_connect=lambda:None,_entry=lambda _:None)
        spec=importlib.util.spec_from_file_location("test_world_boss_offline",ROOT/"engine"/"core"/"world_boss.py")
        w=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{"main_farm":fake_main,"daily_auto":types.SimpleNamespace()}):spec.loader.exec_module(w)
        class Flow:
            def __init__(self,kind):
                self.kind=kind;self.events={};self.calls=[]
                self.game=type("Game",(),{"_running":True,"set_kicked_callback":lambda self,x:None})()
            def on(self,route,fn):self.events[route]=fn
            def disconnect(self):pass
            def request(self,route,args):
                self.calls.append(route)
                if route.endswith("getWorldBossRoomList"):
                    return {"code":200,"rooms":[{"roomId":1,"boss":{"hp":80,"hpMax":100}}]}
                if route.endswith("joinWorldBossCopy"):
                    self.events["onJoinWorldBossCopy"]([{"uid":111},{"uid":222}])
                    self.events["onWorldBossHpChange"]({"hp":42})
                    self.events["onWorldBossSelfHit"]({"hit":20})
                    self.events["onWorldBossCopyKillRank"]({"high":[{"rank":1,"username":"虚拟角色","percent":20,"uid":111}]})
                    self.events["onFinishWorldBossCopy"]({"success":True})
                    return {"code":200,"roomId":1,"Boss":{"hp":80,"hpMax":100},"endTime":time.time()*1000}
                if route.endswith("challengeBoss"):
                    mx=u.LEVELS[1]["hpMax"]
                    self.events["onJoinLeagueBossCopy"]([{"uid":111},{"uid":333}])
                    self.events["onLeagueBossHpChange"]({"hp":42})
                    self.events["onBossCopySelfHit"]({"hit":20})
                    self.events["onBossCopyKillRank"]([{"randk":1,"username":"虚拟角色","percent":20,"uid":111}])
                    self.events["onFinishLeagueBossCopy"]({"success":True})
                    return {"code":200,"dungeonId":800101,"Boss":{"hp":80,"hpMax":mx},"endTime":time.time()*1000}
                if route.endswith(("exitLeagueCopy","exitWorldBossCopy")):return {"code":200}
                raise AssertionError("unexpected request: "+route)
        found=[];t.set_sink(found.append)
        try:
            f=Flow("world")
            with patch.object(w,"_connect",return_value=f),patch.object(w,"_entry",return_value={"uid":111,"worldBoss":{"count":1}}),contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(w.run(real_damage=False))
            self.assertEqual(f.calls,["scene.worldBossHandler.getWorldBossRoomList","scene.worldBossHandler.joinWorldBossCopy","scene.worldBossHandler.exitWorldBossCopy"])
            self.assertIn({"hp":42},found)
            self.assertIn({"player_count":2},found)
            self.assertNotIn({"hp":80,"hp_max":100},found)
            self.assertTrue(any(x.get("rankings",[{}])[0].get("is_self") is True for x in found))
            found.clear();f=Flow("union")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(u.run(1,connector=lambda:f,entry=lambda _:{"uid":111,"league":{"leagueId":1}},real_damage=False))
            self.assertEqual(f.calls,["league.leagueHandler.challengeBoss","scene.leagueHandler.exitLeagueCopy"])
            self.assertIn({"hp":42},found)
            self.assertIn({"player_count":2},found)
            self.assertTrue(any(x.get("rankings",[{}])[0].get("is_self") is True for x in found))
        finally:t.set_sink(None)

    def test_read_only_room_list_at_zero_challenges_no_join(self):
        from lanyue import original
        import json,types
        stage=json.loads((ROOT/"engine"/"core"/"world_boss_stages.json").read_text(encoding="utf-8-sig"))[0]["id"]
        class Flow:
            def __init__(self):self.calls=[]
            def request(self,route,data):
                self.calls.append((route,data))
                if route!="scene.worldBossHandler.getWorldBossRoomList":raise AssertionError("unexpected route")
                return {"code":200,"rooms":[{"roomId":"r1","boss":{"hp":"80","hpMax":"100"},"userCnt":"9"},
                   {"roomId":"r2","boss":{"hp":50},"userCnt":2}]}
            def disconnect(self):pass
        f=Flow();scope="virtual:0"
        fake_w=types.SimpleNamespace(__file__=str(ROOT/"engine"/"core"/"world_boss.py"),
            pick_boss=lambda _:(stage,{},1),room_list=lambda flow,target:flow.request("scene.worldBossHandler.getWorldBossRoomList",{"bossId":target,"type":0}))
        prof=types.SimpleNamespace(profile=lambda:({"uid":"virtual"},0,scope),boss=lambda _:{"panel":1,"count":0})
        teacher=types.SimpleNamespace(connect=lambda *_:(f,{}),enter=lambda *_:{},checked=lambda q,*a:q)
        guard=types.SimpleNamespace(ENV="DUMMY_TEST_ENV",matched=lambda *_:False,ROOT=None)
        with patch.dict(sys.modules,{"world_boss":fake_w,"lanyue_game_status":prof,"teacher_trial":teacher,"category_spend_guard":guard}),patch.object(original,"emit"):
            data=original.run({"scope":scope,"page":"boss","cmd":"read","params":{"stage":stage}})["data"]
        self.assertEqual(data["stats"]["count"],0)
        self.assertTrue(data["snapshot_at"])
        self.assertEqual(data["rows"],[{"name":"r2","hp":50,"hp_max":None,"size":2},{"name":"r1","hp":80.0,"hp_max":100.0,"size":9}])
        self.assertEqual(f.calls,[("scene.worldBossHandler.getWorldBossRoomList",{"bossId":stage,"type":0})])

class ModelTests(unittest.TestCase):
    def test_percentage_units_and_expected_sampling(self):
        self.assertAlmostEqual(u.damage_per_second(3000000000,0.2),100000)
        with patch.object(dmg.random,"uniform",side_effect=lambda low,high:(low+high)/2):
            self.assertEqual(dmg.sample_expected_hurt(100000),100000)
            self.assertEqual(u.sample_expected_hurt(100000),100000)
        for n in (float("nan"),float("inf"),-1,True):
            with self.assertRaises(ValueError):dmg.sample_expected_hurt(n)
            with self.assertRaises(ValueError):u.damage_per_second(n)
    def test_explicit_no_damage_entities_not_invented(self):
        x=object.__new__(m.WorldBossModel)
        row={"param":{"s":[{"type":1,"atkMax":3,"hasDamage":False}, {"type":1,"atkMax":2,"hasDamage":True}]}}
        self.assertEqual(x._segments(row)[0],2)
        self.assertEqual(x._segments({"param":{"s":[{"type":1,"atkMax":3,"hasDamage":False}]}})[0],0)
        self.assertEqual(x._segments({"param":{"s":[{"type":2,"atkMax":2,"skillid":111}]}})[:2],(0,[(111,2)]))
        self.assertEqual(x._segments({})[0],1)
        self.assertEqual(m._numbers("1;nan;inf;2"),[1,0,0,2])
        self.assertEqual(m._num(float("nan")),0)
