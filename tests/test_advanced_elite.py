import copy,json,sys,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
for p in (ROOT,ROOT/"engine/core",ROOT/".deps"):
    if str(p) not in sys.path:sys.path.insert(0,str(p))
import lanyue_advanced_elite_runner as a
from lanyue.catalog import TASKS,normalize_options
from lanyue.engine import LegacyEngine,REAL_TASK_KEYS
from my_daily_policy import configure
import types

class Flow:
    def __init__(self):
        self.info={"uid":"fixture","_id":"fixture_r1","power":2500000,"sweepEnergy":60,
          "everyDaySetting":{"resetTime":123},"dungeonTreasure":{str(a.SHARE):{"remainCnt":6},"1400200":{"remainCnt":2}},
          "dungeon":{str(k):{"id":k,"passNum":1,"star":3} for k in (81,30060,30800,a.MID)},
          "bag":{"item":{"101005301":{"id":"101005301","count":2}}}}
        self.wallet={"ticket":50,"yuanbao":20};self.writes=[];self.halted=False;self.fault=""
    def enter(self,idx):return copy.deepcopy(self.info)
    def deny(self,message):self.halted=True
    def gain(self):
        self.info["bag"]["item"]["101005301"]["count"]+=1
        return {"type":"item","subType":"101005301","count":1}
    def request(self,route,params):
        if route=="connector.roleHandler.getUserInfo":return {"code":200,"user":dict(self.wallet)}
        self.writes.append((route,copy.deepcopy(params)))
        r={"code":200}
        if route==a.ROUTE:
            self.info["sweepEnergy"]-=10;self.info["dungeonTreasure"][str(a.SHARE)]["remainCnt"]-=1
            r["consume"]=[{"subType":"sweepEnergy","count":10}];r["give"]=[self.gain()]
            if self.fault=="remain":self.info["dungeonTreasure"][str(a.SHARE)]["remainCnt"]+=1
            if self.fault=="wallet":self.wallet["ticket"]-=100
            if self.fault=="energy":self.info["sweepEnergy"]-=1
            if self.fault=="reply":r={"code":502}
        elif route.endswith("createSinglePlayerCopy"):
            r.update(rnd=123,drops=[{"type":"item","subType":"101005301","count":1},{"type":"coin","subType":"exp","count":10}])
        elif route.endswith("syncDropInfo"):r["give"]=[self.gain()]
        elif route.endswith("getDungeonTreasureDrop"):r["drop"]=[{"type":"item","subType":"101005301","count":1}]
        elif route.endswith("getDungeonTreasureReward"):r["give"]=[self.gain()]
        elif route.endswith("finishSingleCopy"):
            self.info["dungeonTreasure"][str(a.SHARE)]["remainCnt"]-=1
            self.info["dungeon"][str(a.MID)]["passNum"]+=1
        elif route.endswith("getCard"):r["items"]=[1,2,3,4]
        elif route.endswith("turnCard"):
            r["give"]=[self.gain()]
            if self.fault=="paid_card":r["consume"]=[{"subType":"ticket","count":30}]
        else:raise AssertionError(route)
        return r

class AdvancedEliteTests(unittest.TestCase):
    def go(self,f,mode="sweep",times=1):
        with patch("teacher_trial.enter",lambda flow,idx:flow.enter(idx)):
            return a.run_rounds(f,copy.deepcopy(f.info),0,a.MID,mode,times,sleep=lambda _:None)
    def test_official_policy(self):
        self.assertEqual(a._policy()["predecessors"],(81,30800))
        self.assertEqual(a._policy()["sweep_power"],2212000)
    def test_catalog_config_and_independence(self):
        key="RUN_ADVANCED_ELITE";self.assertIn(key,REAL_TASK_KEYS)
        self.assertEqual(len(REAL_TASK_KEYS),78)
        e=object.__new__(LegacyEngine)
        ordinary=e.validate(["RUN_ELITE_FREE"],{"RUN_ELITE_FREE":normalize_options("RUN_ELITE_FREE",{})})
        self.assertNotIn("ADVANCED_ELITE_MODE",ordinary)
        for mode in a.MODES:
            o=normalize_options(key,{"mode":mode,"times":"all"});cfg=e.validate([key],{key:o})
            self.assertEqual(cfg["ADVANCED_ELITE_MODE"],mode);self.assertEqual(cfg["ADVANCED_ELITE_TIMES"],6)
            mod=types.SimpleNamespace(_gc=types.SimpleNamespace(_settings=cfg))
            configure(mod,[key],[(key,key,False,False,"")])
            self.assertTrue(mod.ADVANCED_ELITE_ADAPTER)
            self.assertFalse(mod.ELITE_FREE_ADAPTER)
            self.assertEqual(mod.ADVANCED_ELITE_MODE,mode)
        for invalid in ({"stage":"30800"},{"times":"7"},{"mode":"paid"}):
            with self.assertRaises(ValueError):e.validate([key],{key:invalid})
    def test_all_six_sweeps_separate_shared_count(self):
        f=Flow();self.assertEqual(self.go(f,times=6),6)
        self.assertEqual(f.info["dungeonTreasure"][str(a.SHARE)]["remainCnt"],0)
        self.assertEqual(f.info["dungeonTreasure"]["1400200"]["remainCnt"],2)
        self.assertEqual(f.info["sweepEnergy"],0)
        self.assertEqual([r for r,_ in f.writes],[a.ROUTE]*6)
        self.assertTrue(all(p["mid"]==a.MID and p["type"]==0 for _,p in f.writes))
    def test_round_interval_setting_keeps_readback_buffer(self):
        from lanyue.task_timing import apply_timings
        f=Flow()
        sleeps=[]
        with patch.object(a,"ROUND_DELAY",1.2), patch("teacher_trial.enter",lambda flow,idx:flow.enter(idx)):
            apply_timings(["RUN_ADVANCED_ELITE"],{"RUN_ADVANCED_ELITE":{"round_ms":3500}})
            self.assertEqual(a.run_rounds(f,copy.deepcopy(f.info),0,a.MID,"sweep",1,sleep=sleeps.append),1)
        self.assertEqual(sleeps,[1.2,3.5])
    def test_each_manual_mode_and_first_card_only(self):
        for mode in ("card","stone","manual"):
            with self.subTest(mode=mode):
                f=Flow();self.assertEqual(self.go(f,mode),1)
                routes=[r for r,_ in f.writes]
                self.assertEqual(routes.count("scene.copyHandler.getDungeonTreasureReward"),1)
                self.assertEqual(routes.count("scene.copyHandler.turnCard"),0 if mode=="manual" else 1)
                self.assertEqual(routes.count("scene.copyHandler.syncDropInfo"),0 if mode=="manual" else 1)
                self.assertEqual(f.info["sweepEnergy"],60)
                self.assertEqual(f.info["dungeonTreasure"][str(a.SHARE)]["remainCnt"],5)
    def test_preconditions_zero_write(self):
        for reason in ("no_share","zero","unpassed","no_predecessor","star","energy","unlocked"):
            with self.subTest(reason=reason):
                f=Flow()
                if reason=="no_share":del f.info["dungeonTreasure"][str(a.SHARE)]
                elif reason=="zero":f.info["dungeonTreasure"][str(a.SHARE)]["remainCnt"]=0
                elif reason=="unpassed":f.info["dungeon"][str(a.MID)]["passNum"]=0
                elif reason=="no_predecessor":del f.info["dungeon"]["81"]
                elif reason=="star":f.info["dungeon"][str(a.MID)]["star"]=2
                elif reason=="energy":f.info["sweepEnergy"]=9
                elif reason=="unlocked":del f.info["dungeon"]["30060"]
                self.assertEqual(self.go(f),0);self.assertEqual(f.writes,[])
    def test_recommended_power_is_not_an_execution_gate(self):
        for power in (1,None):
            with self.subTest(power=power),patch("lanyue_advanced_elite_runner._policy",
                    return_value={"battle_power":2433000,"sweep_power":2212000,
                                  "sweep_star":3,"sweep_unlock":30060,"predecessors":(81,30800)}):
                f=Flow();f.info["power"]=power
                self.assertEqual(self.go(f,times=1),1)
                self.assertEqual(len(f.writes),1)
                self.assertFalse(f.halted)
    def test_bad_record_does_not_report_verified_no_first_clear(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from my_daily_execution import classify_task_output
        for bad in (None, [], {"id":a.MID,"passNum":"bad"}, {"id":999,"passNum":1}):
            f=Flow();f.info["dungeon"][str(a.MID)]=bad
            out=StringIO()
            with redirect_stdout(out):self.assertEqual(self.go(f),0)
            self.assertEqual(f.writes,[])
            self.assertEqual(classify_task_output(out.getvalue(),0)["status"],"failed")
        f=Flow();del f.info["dungeon"][str(a.MID)]
        out=StringIO()
        with redirect_stdout(out):self.assertEqual(self.go(f),0)
        self.assertEqual(f.writes,[])
        self.assertEqual(classify_task_output(out.getvalue(),0)["status"],"skipped")

    def test_anomalies_stop_without_retry(self):
        for fault in ("remain","wallet","energy","reply"):
            with self.subTest(fault=fault):
                f=Flow();f.fault=fault
                with self.assertRaises(RuntimeError):self.go(f,times=6)
                self.assertTrue(f.halted);self.assertEqual(len(f.writes),1)
        f=Flow();f.fault="paid_card"
        with self.assertRaises(RuntimeError):self.go(f,"card",6)
        self.assertTrue(f.halted)
        self.assertEqual([r for r,_ in f.writes].count("scene.copyHandler.turnCard"),1)

if __name__=="__main__":unittest.main()
