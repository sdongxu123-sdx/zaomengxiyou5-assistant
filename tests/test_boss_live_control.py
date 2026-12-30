"""Live local control: no account access, no real game requests."""
import contextlib,io,importlib.util,json,os,sys,tempfile,time,types,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"engine"/"core"))
import lanyue_boss_live_control as lc
import union_boss as union

def world_module():
    spec=importlib.util.spec_from_file_location("world_boss_live_offline",ROOT/"engine"/"core"/"world_boss.py")
    w=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{"main_farm":types.SimpleNamespace(_connect=lambda:None,_entry=lambda _:None),"daily_auto":types.SimpleNamespace()}):spec.loader.exec_module(w)
    return w

class LiveTests(unittest.TestCase):
    def test_invalid_tokens_no_enlargement_and_irreversible_idle(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{lc.FILE_ENV:str(Path(d)/"ctl.json"),lc.TOKEN_ENV:"test"}):
            p=Path(d)/"ctl.json";seen=[];lc.set_sink(seen.append)
            try:
                c=lc.LiveControl(100,5,mode="expected",target_enabled=True)
                def write(token,rev,params):
                    p.write_text(json.dumps(dict(token=token,revision=rev,params=params)),encoding="utf8");c.last_poll=0;return c.update(100,5)
                self.assertEqual(write("wrong",1,{"expected_dps":10}),(100,5))
                self.assertEqual(write("test",1,{"expected_dps":101}),(100,5))
                self.assertEqual(seen[-1]["status"],"rejected")
                self.assertEqual(write("test",2,{"expected_dps":20,"target_percent":2}),(20,2))
                self.assertEqual(seen[-1]["status"],"applied")
                c.lock_idle()
                self.assertEqual(write("test",3,{"expected_dps":100,"target_percent":5}),(20,2))
                self.assertEqual(seen[-1]["status"],"rejected")
                self.assertEqual(seen[-1]["mode"],"idle")
                self.assertEqual(seen[-1]["available"],{"expected_dps":None,"target_percent":None})
                m=lc.LiveControl(100,5,mode="model",target_enabled=False)
                self.assertEqual(seen[-1]["available"],{"expected_dps":None,"target_percent":None})
            finally:lc.set_sink(None)

    def test_actual_world_and_union_loops_adjust_existing_expected_parameter(self):
        for kind in ("world","union"):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{lc.FILE_ENV:str(Path(d)/"ctl.json"),lc.TOKEN_ENV:"test"}):
                path=Path(d)/"ctl.json";seen=[];rates=[]
                def sink(state):
                    seen.append(state)
                    if state["revision"]==0 and state["status"]=="ready":
                        path.write_text(json.dumps({"token":"test","revision":1,"params":{"expected_dps":10}}),encoding="utf8")
                lc.set_sink(sink)
                class Flow:
                    def __init__(self):
                        self.events={};self.calls=[];self.game=types.SimpleNamespace(_running=True,set_kicked_callback=lambda _:None)
                    def on(self,r,f):self.events[r]=f
                    def disconnect(self):pass
                    def request(self,r,args):
                        self.calls.append((r,args))
                        if r.endswith("getWorldBossRoomList"):
                            return {"code":200,"rooms":[{"roomId":1,"boss":{"hp":1000,"hpMax":1000}}]}
                        if r.endswith("joinWorldBossCopy"):return {"code":200,"roomId":1,"endTime":(time.time()+10)*1000}
                        if r.endswith("challengeBoss"):
                            return {"code":200,"dungeonId":800101,"Boss":{"hpMax":union.LEVELS[1]["hpMax"]},"endTime":(time.time()+10)*1000}
                        if r.endswith(("attack","attackBossCopy")):
                            self.events["onFinishWorldBossCopy" if kind=="world" else "onFinishLeagueBossCopy"]({"success":True})
                            return {"code":200}
                        if r.endswith(("exitWorldBossCopy","exitLeagueCopy")):return {"code":200}
                        raise AssertionError(r)
                f=Flow()
                def sample(rate):rates.append(rate);return 10
                try:
                    with contextlib.redirect_stdout(io.StringIO()):
                        if kind=="world":
                            w=world_module()
                            with patch.object(w,"_connect",return_value=f),patch.object(w,"_entry",return_value={"uid":1,"worldBoss":{"count":1}}),patch.object(w,"sample_expected_hurt",side_effect=sample):
                                self.assertTrue(w.run(expected_dps=100,real_damage=False))
                            self.assertEqual([r.rsplit(".",1)[1] for r,_ in f.calls],["getWorldBossRoomList","joinWorldBossCopy","attack","exitWorldBossCopy"])
                        else:
                            with patch.object(union,"sample_expected_hurt",side_effect=sample):
                                self.assertTrue(union.run(1,expected_dps=100,connector=lambda:f,entry=lambda _:{"uid":1,"league":{"leagueId":1}},real_damage=False))
                            self.assertEqual([r.rsplit(".",1)[1] for r,_ in f.calls],["challengeBoss","attackBossCopy","exitLeagueCopy"])
                    self.assertEqual(rates,[10])
                    self.assertTrue(any(s["revision"]==1 and s["status"]=="applied" for s in seen))
                finally:lc.set_sink(None)


    def test_actual_target_reduction_enters_existing_idle_without_resume(self):
        for kind in ("world","union"):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{lc.FILE_ENV:str(Path(d)/"ctl.json"),lc.TOKEN_ENV:"test"}):
                path=Path(d)/"ctl.json";seen=[];expected=[]
                mx=1000 if kind=="world" else union.LEVELS[1]["hpMax"]
                def write(rev,params):path.write_text(json.dumps({"token":"test","revision":rev,"params":params}),encoding="utf8")
                def sink(state):
                    seen.append(state)
                    if state["revision"]==0 and state["status"]=="ready":write(1,{"target_percent":3})
                lc.set_sink(sink)
                class Flow:
                    def __init__(self):
                        self.events={};self.calls=[];self.hurts=[]
                        self.game=types.SimpleNamespace(_running=True,set_kicked_callback=lambda _:None)
                    def on(self,r,f):self.events[r]=f
                    def disconnect(self):pass
                    def request(self,r,args):
                        self.calls.append(r)
                        if r.endswith("getWorldBossRoomList"):return {"code":200,"rooms":[{"roomId":1,"boss":{"hp":mx,"hpMax":mx}}]}
                        if r.endswith(("joinWorldBossCopy","challengeBoss")):
                            self.events["onWorldBossSelfHit" if kind=="world" else "onBossCopySelfHit"]({"hit":mx*0.04})
                            return {"code":200,"roomId":1,"dungeonId":800101,"Boss":{"hpMax":mx},"endTime":(time.time()+10)*1000}
                        if r.endswith(("attack","attackBossCopy")):
                            self.hurts.append(args["hurt"])
                            if len(self.hurts)==1:write(2,{"target_percent":5,"expected_dps":100})
                            else:self.events["onFinishWorldBossCopy" if kind=="world" else "onFinishLeagueBossCopy"]({"success":True})
                            return {"code":200}
                        if r.endswith(("exitWorldBossCopy","exitLeagueCopy")):return {"code":200}
                        raise AssertionError(r)
                f=Flow()
                def sample(rate):expected.append(rate);return 99
                try:
                    with contextlib.redirect_stdout(io.StringIO()):
                        if kind=="world":
                            w=world_module()
                            with patch.object(w,"_connect",return_value=f),patch.object(w,"_entry",return_value={"uid":1,"worldBoss":{"count":1}}),patch.object(w,"sample_expected_hurt",side_effect=sample),patch.object(w,"sample_hurt",return_value=1):
                                self.assertTrue(w.run(expected_dps=100,real_damage=False,idle_mode=True,target_percent=5))
                        else:
                            with patch.object(union,"sample_expected_hurt",side_effect=sample),patch.object(union.random,"uniform",return_value=1):
                                self.assertTrue(union.run(1,expected_dps=100,connector=lambda:f,entry=lambda _:{"uid":1,"league":{"leagueId":1}},real_damage=False,idle_mode=True,target_percent=5))
                    self.assertEqual(f.hurts,[1,1]);self.assertEqual(expected,[])
                    self.assertTrue(any(x["revision"]==1 and x["status"]=="applied" for x in seen))
                    self.assertTrue(any(x["revision"]==2 and x["status"]=="rejected" and x["mode"]=="idle" for x in seen))
                finally:lc.set_sink(None)
