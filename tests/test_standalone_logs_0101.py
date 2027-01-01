"""Offline regression for the actual cross-platform scoped execution log."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.request import urlopen

from lanyue.operation_logs import log_operation
from lanyue.service import Workbench
from lanyue.storage import Storage
import lanyue.server as desktop_server

ROOT = Path(__file__).resolve().parents[1]
A = "0123456789abcdef:0"
B = "0123456789abcdef:1"


class TestStandaloneLogs(unittest.TestCase):
    def test_independent_operations_are_scoped_and_clear_preserves_other_save(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Storage(temp)
            store.switch_scope(A)
            store.save_run({"id":"daily-a","routine_scope":A,"status":"completed"})
            store.append_log("success","[真实] 已完成：日常", "daily-a")
            # No daily receipt exists for these separate operation workers.
            for label in ("一键打造","一键洗练","法宝","炼丹炉","灵宠","幻兽喂养","背包","世界BOSS","联盟BOSS","时光之舟"):
                log_operation(store,{"scope":A,"id":"operation-"+label},label,
                              "已核对物品×2；token=private-sample",task_kind="other")
            store.append_log("warn","资源不足，未提交","operation-failed",scope=A,task_kind="failed")
            store.append_log("info","无可领取","operation-skipped",scope=A,task_kind="skipped")
            store.append_log("warn","未启动","operation-pending",scope=A,task_kind="pending")
            store.append_log("info","未归属的通用服务消息")
            store.switch_scope(B)
            store.append_log("info","另一存档的日志","b")
            # Async completion must use the job's own scope even if a switch occurred.
            log_operation(store,{"scope":A,"id":"finished-a"},"独立操作","已核对玄铁×6")
            restored = Storage(temp)
            a = restored.logs_for_scope(A)
            self.assertEqual(len(a),15)
            self.assertTrue(all(x["scope"]==A for x in a))
            self.assertIn("玄铁×6",a[-1]["message"])
            self.assertFalse(any("private-sample" in x["message"] for x in a))
            self.assertEqual([x["message"] for x in restored.logs_for_scope(B)],["另一存档的日志"])
            restored.clear_logs(scope=A)
            self.assertEqual(restored.logs_for_scope(A),[])
            self.assertEqual(restored.logs_for_scope(B)[0]["message"],"另一存档的日志")
            self.assertTrue(any(x["message"]=="未归属的通用服务消息" for x in restored.snapshot()["logs"]))
            self.assertEqual(restored.snapshot()["runs"][0]["id"],"daily-a")

    def test_legacy_scope_migration_and_old_receipt_eviction(self):
        with tempfile.TemporaryDirectory() as temp:
            store=Storage(temp)
            store.switch_scope(A)
            store.save_action({"id":"known","scope":B,"status":"done"})
            store.append_log("info","verified prior record","known")
            store.append_log("info","unbound prior history")
            raw=json.loads(store.path.read_text(encoding="utf-8"))
            for entry in raw["logs"]:
                entry.pop("scope",None);entry.pop("task_kind",None)
            store.path.write_text(json.dumps(raw,ensure_ascii=False),encoding="utf-8")
            restored=Storage(temp)
            self.assertEqual(restored.logs_for_scope(A),[])
            self.assertEqual(restored.logs_for_scope(B)[0]["message"],"verified prior record")
            # Ownership must survive a subsequent receipt aging out of its own cap.
            for i in range(55):
                restored.save_action({"id":f"new-{i}","scope":A,"status":"done"})
            self.assertEqual(Storage(temp).logs_for_scope(B)[0]["scope"],B)

    def test_large_detail_not_truncated_at_old_500_character_limit(self):
        with tempfile.TemporaryDirectory() as temp:
            store=Storage(temp);store.switch_scope(A)
            detail="、".join(f"已核对材料{i} × 20" for i in range(80))
            store.append_log("success",detail,"detail")
            self.assertGreater(len(detail),500)
            self.assertEqual(Storage(temp).logs_for_scope(A)[0]["message"],detail)

    def test_both_http_entry_points_return_only_current_scope_without_game_call(self):
        name="lanyue.mobile_server_log_test"
        spec=importlib.util.spec_from_file_location(name,ROOT/"android/overlay/lanyue/server.py")
        mobile=importlib.util.module_from_spec(spec);sys.modules[name]=mobile
        spec.loader.exec_module(mobile)
        for mod in (desktop_server,mobile):
            with self.subTest(mod=mod.__name__),tempfile.TemporaryDirectory() as temp:
                bench=Workbench(temp)
                bench.storage.switch_scope(A)
                bench.storage.append_log("info","角色养成日志","growth")
                bench.storage.append_log("warn","其他存档日志","hidden",scope=B,task_kind="failed")
                bench.storage.append_log("info","unbound")
                srv=mod.WorkbenchHTTPServer(("127.0.0.1",0),mod.WorkbenchHandler,bench)
                t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
                try:
                    prefix="http://127.0.0.1:%s"%srv.server_port
                    result=json.loads(urlopen(prefix+"/api/logs/current",timeout=3).read())
                    self.assertEqual(result["scope"],A)
                    self.assertEqual([x["message"] for x in result["logs"]],["角色养成日志"])
                    self.assertFalse(result["busy"])
                    self.assertIsNone(result["farm"])
                    bench.storage.switch_scope(B)
                    result=json.loads(urlopen(prefix+"/api/logs/current",timeout=3).read())
                    self.assertEqual(result["scope"],B)
                    self.assertEqual(result["logs"][0]["task_kind"],"failed")
                    self.assertEqual([x["message"] for x in result["logs"]],["其他存档日志"])
                finally:
                    srv.shutdown();srv.server_close();t.join(timeout=3)

    def test_original_worker_still_starts_as_direct_script(self):
        proc=subprocess.run([sys.executable,str(ROOT/"lanyue/original.py")],input="not valid json\n",
                             text=True,capture_output=True,encoding="utf-8",timeout=10)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertTrue(proc.stdout.startswith("@@LYTOOL@@"),proc.stdout)

    @unittest.skipUnless(shutil.which("node"),"Node.js unavailable")
    def test_actual_js_log_scope_and_filter_contract(self):
        s=(ROOT/"lanyue/static/studio.js").read_text(encoding="utf-8")
        classify=s[s.index("  function logTaskKind("):s.index("  function logBusy(")]
        rows=s[s.index("  function currentLogRows("):s.index("  // Standalone growth/arena/pet pages")]
        poll=s[s.index("  let logPolling=false;"):s.index("  function renderLogDock()")]
        script=r"""
const assert=require('node:assert/strict');
const a='0123456789abcdef:0',b='0123456789abcdef:1';
const ts='2027-01-01T10:32:00Z';
const entry=(message,scope,run_id,task_kind)=>({message,scope,ts,run_id,task_kind,level:'info'});
const runtime={boot:{scope:a,runs:[{id:'old-a',routine_scope:a},{id:'old-b',routine_scope:b}],
  logs:[entry('日常历史',null,'old-a'),entry('其他存档历史',null,'old-b'),
        entry('一键打造进阶',a,'forge'),entry('另一个存档',b,'other'),
        entry('未绑定的旧记录',null,null),entry('养成失败',a,'growth','failed')]},
  logStatus:null,logEpoch:0};
const scopeId=boot=>boot?.scope||'';
const state={logs:[]};
const logFloat={open:true};
const document={hidden:false};
let pending=null;
const apiJson=()=>new Promise(resolve=>pending=resolve);
const $=()=>null;
"""
        script+=classify+rows+poll+r"""
assert.deepEqual(currentLogRows().map(l=>l.text),['日常历史','一键打造进阶','养成失败']);
assert.equal(logTaskKind(currentLogRows().at(-1)),'failed');
assert.equal(logTaskKind({text:'[真实] 已跳过：星斗幻境'}),'skipped');
assert.equal(logTaskKind({text:'[真实] - 灵宠采集（未执行）：停止'}),'pending');
assert.equal(logTaskKind({text:'[真实] 运行进度，出现失败尝试'}),'other');
assert.equal(logTaskKind({text:'[受控] 本次无需领取：礼包'}),'skipped');
assert.equal(logTaskKind({text:'[受控黑市] 结果未确认：回包异常'}),'failed');
(async()=>{
    let p=pullCurrentLogs();
    runtime.boot.scope=b;runtime.logEpoch++;
    pending({scope:a,logs:[entry('旧存档响应',a,'stale')],busy:false});
    await p;assert.equal(runtime.logStatus,null);
    p=pullCurrentLogs();
    pending({scope:b,logs:[entry('新存档实时日志',b,'fresh')],busy:false});
    await p;assert.deepEqual(currentLogRows().map(l=>l.text),['新存档实时日志']);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        proc=subprocess.run([shutil.which("node"),"-"],input=script,text=True,encoding="utf-8",
                            capture_output=True,timeout=15)
        self.assertEqual(proc.returncode,0,proc.stderr)

if __name__=="__main__":
    unittest.main()
