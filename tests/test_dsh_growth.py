# -*- coding: utf-8 -*-
"""DSH 成长扩展：仅隔离状态机和协议测试，不连接真实游戏。"""
from __future__ import annotations
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from lanyue import growth
from lanyue.service import ConflictError, ValidationError, Workbench

FAKE_WORKER = r'''
import json, os, sys, time
job=json.loads(sys.stdin.read())
P="@@DSGROW@@"
def emit(x): print(P+json.dumps(x,ensure_ascii=False),flush=True)
mode=os.environ.get("LANYUE_TEST_DSH_GROW_MODE","done")
trace=os.environ.get("LANYUE_TEST_DSH_GROW_TRACE")
if trace:
    def mask(data):
        return {k:("<present>" if v else "<blank>") if k=="password" else mask(v) if isinstance(v,dict) else v for k,v in data.items()}
    with open(trace,"a",encoding="utf-8") as f: f.write(json.dumps(mask(job),ensure_ascii=False)+"\n")
emit({"progress":"隔离演练：读取或提交"})
if mode=="slow":
    time.sleep(12)
elif mode=="uncertain":
    emit({"error":{"message":"提交后连接中断，结果未确认","uncertain":True}}); sys.exit(1)
elif mode=="before_fail":
    emit({"error":{"message":"尚未连接，未提交","uncertain":False}}); sys.exit(1)
elif mode=="verified_failure":
    emit({"error":{"message":"高换低已核实，后续进阶遭拒","uncertain":False,"state":{"recordName":"fixture","roles":[{"index":0,"name":"最新角色"}]}}}); sys.exit(1)
elif mode=="accepted_no_readback":
    emit({"result":{"ok":True,"confirmed":True,"message":"游戏已接受，但回读失败"}});sys.exit(0)
elif mode=="rejected":
    emit({"result":{"ok":False,"confirmed":True,"message":"游戏拒绝：二级密码错误（502）。","feature":"magicWeapon","action":"upgrade"}}); sys.exit(0)
elif job.get("feature")=="stove" and job.get("action")=="craft":
    emit({"result":{"ok":True,"confirmed":True,"message":"游戏已接受本次炼制请求（一颗）；已重新读取存档，到账以最新状态和游戏记录为准。","feature":"stove","action":"craft","state":{"recordName":"fixture","tabs":[{"name":"基础丹药","groups":[{"name":"演练","recipes":[{"id":3001,"name":"演练丹","targetName":"演练丹·成品","mats":[],"single":{"count":1,"mats":[],"exchanges":[]},"locked":False}]}]}]}}}); sys.exit(0)
elif job.get("action"):
    emit({"result":{"ok":True,"confirmed":True,"message":"游戏已接受：隔离演练回执。","feature":"magicWeapon","action":job["action"],"state":{"recordName":"fixture","roles":[{"index":0,"name":"演练角色"}],"wallet":{"spirit":7,"ticket":0},"amulets":[{"entityId":"fx-1","name":"演练法宝","level":3,"quality":{"value":1,"name":"优秀","color":"#123456"},"equipped":0 if job["action"]=="equip" else None,"equippedText":"角色1" if job["action"]=="equip" else "","canEquip":job["action"]!="equip","attrs":[{"label":"攻击","text":"+12"}],"growth":{"value":12,"min":10,"max":20},"upgrade":{"maxed":False,"enough":job["action"]!="upgrade","paid":False,"costs":[{"name":"演练材料","have":1,"need":1}]}}],"summary":{"total":1,"equipped":[],"upgradable":[]}}}}); sys.exit(0)
else:
    emit({"result":{"ok":True,"feature":job["feature"],"state":{"recordName":"fixture","slot":job["slot"],"warn":[],"plan":{"pets":[],"materials":[],"advanceTargets":[],"recommend":[],"readyCount":0,"todayLeft":4,"dailyMax":4,"playerLevel":10},"roles":[],"schools":[],"amulets":[],"summary":{"total":0,"equipped":[],"upgradable":[]},"wallet":{"spirit":7,"ticket":0}}}}); sys.exit(0)
'''

class _Engine:
    def __init__(self, core):
        self.app_dir=Path(core); self.deps_dir=Path(core); self.python_exe=sys.executable
    def status(self):
        return {"id":"dsh-growth-test","ready":True,"issues":[],"real_tasks":[],"read_only_tools":[],"controlled_actions":[]}

class GrowthProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="dsh-growth-tests-"); root=Path(self.tmp.name); core=root/"core"; (core/"accounts").mkdir(parents=True)
        data={"uid":"1000000000001","username":"fixture-growth","record_index":0,"cookies":{k:"fixture-not-real" for k in ("USESSIONID","Uauth","Pauth","Xauth")}}
        (core/"account.local.json").write_text(json.dumps(data),encoding="utf-8")
        (core/"accounts"/"fixture.json").write_text(json.dumps(data),encoding="utf-8")
        other={"uid":"1000000000002","username":"fixture-growth-other","record_index":2,"cookies":{k:"fixture-not-real" for k in ("USESSIONID","Uauth","Pauth","Xauth")}}
        (core/"accounts"/"other.json").write_text(json.dumps(other),encoding="utf-8")
        self.trace=root/"trace.jsonl"
        self.old={k:os.environ.get(k) for k in ("LANYUE_REAL_ONLY","LANYUE_TEST_DSH_GROW_MODE","LANYUE_TEST_DSH_GROW_TRACE")}
        os.environ["LANYUE_REAL_ONLY"]="1"; os.environ["LANYUE_TEST_DSH_GROW_TRACE"]=str(self.trace); os.environ["LANYUE_TEST_DSH_GROW_MODE"]="done"
        self.bench=Workbench(root/"data",engine=_Engine(core)); self.scope=self.bench.accounts.active_scope()
        self.assertTrue(self.scope)
        self.production_worker=growth.WORKER
        self.fake=root/"fake_growth_worker.py"; self.fake.write_text(FAKE_WORKER,encoding="utf-8")
        self.patch=patch.object(growth,"WORKER",self.fake); self.patch.start()
    def tearDown(self):
        self.patch.stop()
        for k,v in self.old.items():
            if v is None: os.environ.pop(k,None)
            else: os.environ[k]=v
        self.tmp.cleanup()
    def mode(self,m): os.environ["LANYUE_TEST_DSH_GROW_MODE"]=m
    def call(self,**kw): return growth.dispatch(self.bench,kw)
    def wait(self,timeout=5):
        until=time.monotonic()+timeout
        while time.monotonic()<until:
            r=self.call(cmd="poll")["record"]
            if r is not None and not r["busy"]: return r
            time.sleep(.025)
        self.fail("fake growth worker did not finish")
    def start(self,**extra): return self.call(cmd="start",scope=self.scope,feature="magicWeapon",params={"action":"equip","entityId":"fx-1","role":0},confirm=True,**extra)
    def test_production_worker_exists_and_original_read_layers_are_real(self):
        self.assertEqual(self.production_worker.name,"bigfish_grow_worker.py"); self.assertTrue(self.production_worker.is_file())
        self.assertEqual(set(growth.FEATURES),{"petOverview","gearAdvance","heartOverview","magicWeapon","stove","monthlyCard","activityWelfare","featherBag","runeBag"})
    def test_production_worker_isolates_bundled_modules_from_product_cache(self):
        # 产品登录期会先缓存自己的 game_version / activity_availability；成长子进程必须
        # 改用随产品自带的数据层，不能被同名模块串入后抛出 ImportError。
        code = "\n".join([
            "import sys",
            "from pathlib import Path",
            "root=Path.cwd().resolve()",
            "sys.path.insert(0,str(root/'engine'/'core'))",
            "import game_version, activity_availability",
            "from lanyue import bigfish_grow_worker as w",
            "w._activate_vendor()",
            "import gear_advance_data",
            "p=Path(gear_advance_data.__file__).resolve()",
            "vendor=(root/'lanyue'/'vendor'/'bigfish').resolve()",
            "assert vendor in p.parents, p",
            "s=gear_advance_data.state({},0)",
            "assert all(k in s for k in ('roles','parts','warn')), s.keys()",
            "print('BUNDLED_OK')",
        ])
        env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        out = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1],
                             capture_output=True, text=True, encoding="utf-8", timeout=20, env=env)
        self.assertEqual(out.returncode, 0, out.stderr[-1200:])
        self.assertIn("BUNDLED_OK", out.stdout)
    def test_real_reads_cache_only_current_scope_and_restart_needs_fresh_read(self):
        for feature in growth.FEATURES:
            self.call(cmd="read",scope=self.scope,feature=feature); r=self.wait(); self.assertEqual(r["status"],"done"); self.assertEqual(r["kind"],"read")
        state=self.call(cmd="state"); self.assertEqual(set(state["cache"]),set(growth.FEATURES)); self.assertNotIn("scope",state["record"])
        trace=[json.loads(x) for x in self.trace.read_text(encoding="utf-8").splitlines()]; self.assertEqual(trace[0],{"slot":0,"feature":"petOverview"})
        fresh=growth._Controller(self.bench).state(); self.assertEqual(fresh["cache"],{}); self.assertEqual(fresh["record"],None)
    def test_switching_account_cancels_old_read_and_never_exposes_old_cache(self):
        self.mode("slow")
        self.call(cmd="read",scope=self.scope,feature="petOverview")
        controller=growth._CONTROLLERS[self.bench]
        self.assertTrue(controller.record["busy"])
        until=time.monotonic()+4
        while (not self.trace.exists() or not self.trace.read_text(encoding="utf-8").strip()) and time.monotonic()<until:
            time.sleep(.025)
        self.assertTrue(self.trace.exists())
        other=next(x["id"] for x in self.bench.accounts.public()["profiles"] if not x["active"])
        self.bench.accounts.activate(other)
        second=self.bench.accounts.active_scope(); self.assertNotEqual(second,self.scope)
        visible=self.call(cmd="state")
        self.assertEqual(visible["cache"],{}); self.assertIsNone(visible["record"])
        self.mode("done")
        with self.assertRaises(ConflictError) as stopped:
            self.call(cmd="read",scope=second,feature="petOverview")
        self.assertIn("正在取消上一存档的读取",str(stopped.exception))
        until=time.monotonic()+4
        while controller.record["busy"] and time.monotonic()<until: time.sleep(.025)
        self.assertFalse(controller.record["busy"])
        self.assertEqual(controller.record["status"],"stopped")
        self.assertEqual(controller.record["scope"],self.scope)
        self.assertEqual(self.call(cmd="state")["cache"],{})
        self.call(cmd="read",scope=second,feature="petOverview")
        final=self.wait(); self.assertEqual(final["status"],"done"); self.assertEqual(controller.record["scope"],second)
        cached=self.call(cmd="state")["cache"]["petOverview"]["state"]
        self.assertEqual(cached["slot"],2)
        trace=[json.loads(x) for x in self.trace.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(x["slot"],x["feature"]) for x in trace],[(0,"petOverview"),(2,"petOverview")])
    def test_wrong_fields_and_unconfirmed_actions_do_not_start_worker(self):
        bad=[dict(cmd="start",scope=self.scope,feature="magicWeapon",params={"action":"equip","entityId":"fx-1","role":0},confirm=False),dict(cmd="start",scope="wrong",feature="magicWeapon",params={"action":"equip","entityId":"fx-1","role":0},confirm=True),dict(cmd="start",scope=self.scope,feature="magicWeapon",params={"action":"equip","entityId":"../x","role":0},confirm=True),dict(cmd="start",scope=self.scope,feature="magicWeapon",params={"action":"equip","entityId":"fx-1","role":True},confirm=True),dict(cmd="start",scope=self.scope,feature="magicWeapon",params={"action":"upgrade","entityId":"fx-1","password":7},confirm=True),dict(cmd="start",scope=self.scope,feature="magicWeapon",params={"action":"upgrade","entityId":"fx-1"},confirm=True,acknowledge_unknown="yes")]
        self.mode("uncertain"); self.start(); self.wait()
        for req in bad:
            with self.assertRaises((ValidationError,ConflictError)): self.call(**req)
            self.assertIsNone(self.bench._action_ctx)
        self.assertEqual(len(self.trace.read_text(encoding="utf-8").splitlines()),1)
    def test_action_done_uses_fresh_state_and_password_never_surfaces(self):
        self.mode("done"); res=self.start(); self.assertTrue(res["record"]["busy"]); final=self.wait(); self.assertEqual(final["status"],"done"); self.assertIn("游戏已接受",final["message"])
        self.assertNotIn("scope",final); cached=self.call(cmd="state")["cache"]["magicWeapon"]["state"]; self.assertEqual(cached["amulets"][0]["equipped"],0)
        password="dummy-not-a-real-pass"; self.call(cmd="start",scope=self.scope,feature="magicWeapon",params={"action":"upgrade","entityId":"fx-1","password":password},confirm=True); final=self.wait(); self.assertEqual(final["status"],"done"); self.assertNotIn(password,json.dumps(self.call(cmd="state"),ensure_ascii=False)); self.assertNotIn(password,json.dumps(self.bench.bootstrap(),ensure_ascii=False)); trace=self.trace.read_text(encoding="utf-8"); self.assertEqual(json.loads(trace.splitlines()[1])["password"],"<present>")
    def test_rejected_is_failed_and_unknown_blocks_next_without_retry(self):
        self.mode("rejected"); self.start(); r=self.wait(); self.assertEqual(r["status"],"failed"); self.assertIn("502",r["message"]); self.assertEqual(len(self.trace.read_text(encoding="utf-8").splitlines()),1)
        self.mode("uncertain"); self.start(); r=self.wait(); self.assertEqual(r["status"],"incomplete"); self.assertIn("不会自动重试",r["message"]); self.assertEqual(len(self.trace.read_text(encoding="utf-8").splitlines()),2)
        with self.assertRaises(ConflictError): self.start()
        self.mode("done"); self.start(acknowledge_unknown=True); r=self.wait(); self.assertEqual(r["status"],"done"); self.assertEqual(len(self.trace.read_text(encoding="utf-8").splitlines()),3)
    def test_known_partial_failure_keeps_new_state_unknown_does_not(self):
        self.mode("verified_failure");self.start();r=self.wait()
        self.assertEqual(r["status"],"failed")
        self.assertEqual(self.call(cmd="state")["cache"]["magicWeapon"]["state"]["roles"][0]["name"],"最新角色")
        self.mode("accepted_no_readback");self.start();r=self.wait()
        self.assertEqual(r["status"],"incomplete")
        self.assertNotIn("magicWeapon",self.call(cmd="state")["cache"])
        with self.assertRaises(ConflictError):self.start()

    def test_stopped_action_is_conservative_and_read_stop_is_not(self):
        self.mode("slow"); self.start(); time.sleep(.12); r=self.call(cmd="poll")["record"]; self.call(cmd="stop",id=r["id"]); r=self.wait(); self.assertEqual(r["status"],"incomplete"); self.assertIn("不会自动重发",r["message"])
        self.mode("slow"); self.call(cmd="read",scope=self.scope,feature="heartOverview"); time.sleep(.12); r=self.call(cmd="poll")["record"]; self.call(cmd="stop",id=r["id"]); r=self.wait(); self.assertEqual(r["status"],"stopped"); self.assertIn("没有提交任何写操作",r["message"])
    def test_stove_batch_count(self):
        self.call(cmd="start",scope=self.scope,feature="stove",params={"action":"craft","composeId":3001,"count":3},confirm=True)
        self.wait()
        self.assertEqual(json.loads(self.trace.read_text(encoding="utf-8").splitlines()[-1])["count"],3)

    def test_stove_only_accepts_confirmed_single_recipe_and_caches_fresh_state(self):
        for bad in ({"action":"craft","composeId":3001,"count":100},{"action":"craft","composeId":3001,"count":0},{"action":"craft","composeId":3001,"count":True},
                    {"action":"craft","composeId":0,"count":1},{"action":"craft","composeId":3001},
                    {"action":"composeAll","composeId":3001,"count":1},{"action":"craft","composeId":3001,"count":1,"password":"x"}):
            with self.assertRaises(ValidationError): self.call(cmd="start",scope=self.scope,feature="stove",params=bad,confirm=True)
        with self.assertRaises((ConflictError, ValidationError)):
            self.call(cmd="start",scope=self.scope,feature="stove",params={"action":"craft","composeId":3001,"count":1},confirm=False)
        self.assertIsNone(self.bench._action_ctx)
        self.assertFalse(self.trace.exists())
        res=self.call(cmd="start",scope=self.scope,feature="stove",params={"action":"craft","composeId":3001,"count":1},confirm=True)
        self.assertTrue(res["record"]["busy"]); final=self.wait(); self.assertEqual(final["status"],"done")
        self.assertIn("一颗",final["message"]); cached=self.call(cmd="state")["cache"]["stove"]["state"]
        self.assertEqual(cached["tabs"][0]["groups"][0]["recipes"][0]["id"],3001)
        sent=json.loads(self.trace.read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual((sent["feature"],sent["action"],sent["composeId"],sent["count"]),( "stove","craft",3001,1))
    def test_enabled_vault_reused_only_after_confirmed_protected_action(self):
        from lanyue import secondary
        fake="fixture-secret-not-real"
        self.call(cmd="read",scope=self.scope,feature="gearAdvance");self.wait()
        ctl=growth._CONTROLLERS[self.bench]
        ctl.cache["gearAdvance"]={"state":{"roles":[{"parts":[{"forge":{"stamp":"a"*64}}]}]}}
        p={"action":"advance","entityId":"fx-1","part":"helmet","role":0,"stamp":"a"*64,"count":1,"password":""}
        req=dict(cmd="start",scope=self.scope,feature="gearAdvance",params=p,confirm=True)
        with patch.object(secondary,"for_action",return_value=fake) as vault:
            with self.assertRaises(ValidationError):self.call(**dict(req,confirm=False))
            vault.assert_not_called()
            self.call(**req);self.wait()
            vault.assert_called_once_with(self.bench,self.scope)
            lines=[json.loads(x) for x in self.trace.read_text(encoding="utf8").splitlines()]
            self.assertEqual(lines[-1]["verified"]["password"],"<present>")
            self.assertNotIn("password",lines[-1])
            self.assertNotIn(fake,json.dumps(self.call(cmd="state"),ensure_ascii=False))
            self.assertNotIn(fake,json.dumps(self.bench.bootstrap(),ensure_ascii=False))
            self.call(cmd="start",scope=self.scope,feature="magicWeapon",
                      params={"action":"upgrade","entityId":"fx-1","password":"manual-override"},confirm=True);self.wait()
            self.assertEqual(vault.call_count,1)

    def test_secondary_preflight_before_any_protected_write(self):
        from lanyue import bigfish_grow_worker as worker
        class Wallet:
            def __init__(self,have):
                self.have=have;self.calls=[]
            def request(self,route,body):
                self.calls.append(route)
                assert route=="connector.roleHandler.getUserInfo"
                return {"code":200,"user":{"secondPassword":{"havePwd":self.have}}}
        for (feature,action),route in worker.PROTECTED_GROWTH.items():
            f=Wallet(True);p={}
            with self.assertRaisesRegex(ValueError,"尚未兑换或消耗任何材料"):
                worker._secondary_preflight(f,feature,action,p)
            self.assertEqual(f.calls,["connector.roleHandler.getUserInfo"])
            p={"password":"fixture"}
            worker._secondary_preflight(f,feature,action,p)
            self.assertEqual(p["password"],"fixture")
            f=Wallet(False);worker._secondary_preflight(f,feature,action,p)
            self.assertEqual(p["password"],"")
        f=Wallet(True)
        worker._secondary_preflight(f,"stove","craft",{})
        self.assertEqual(f.calls,[])
        with self.assertRaisesRegex(ValueError,"状态格式异常"):
            worker._secondary_preflight(Wallet("garbled"),"gearAdvance","advance",{})

    def test_production_preflight_rejection_never_marks_request_as_possibly_sent(self):
        from types import SimpleNamespace
        from lanyue import bigfish_grow_worker as worker
        row={"entityId":"fx-1","name":"演练法宝","upgrade":{"enough":False,"paid":False,"maxed":False,"reason":"材料不足"}}
        mw=SimpleNamespace(state=lambda info,slot:{"amulets":[row]},find=lambda payload,eid:row)
        class NoNetwork:
            def request(self,*args):
                raise AssertionError("预检不通过时绝不能发游戏请求")
        gate={"sent":False}
        with self.assertRaises(ValueError):
            worker._magic_action(NoNetwork(),{},0,mw,{"action":"upgrade","entityId":"fx-1"},gate)
        self.assertFalse(gate["sent"])

if __name__=="__main__": unittest.main()
