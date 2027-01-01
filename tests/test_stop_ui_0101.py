"""Execute the actual shared studio cancellation functions with deferred fetches."""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

class StopUiTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node.js unavailable")
    def test_stop_during_poll_prevents_stale_response_for_both_run_types(self):
        studio=(ROOT/"lanyue/static/studio.js").read_text(encoding="utf-8")
        def section(start,end):return studio[studio.index(start):studio.index(end,studio.index(start))]
        actual="\n".join(line for line in studio.splitlines() if line.startswith(("  const stoppingDaily=","  const stoppingFarm=")))
        actual+="\n"+section("  async function syncDaily(","  // Detect version/hotfix")+section("  const stopDailyRun=","  async function dailyClick(")
        self.assertLess(studio.index("if(hit.hasAttribute('data-farm-stop')&&farmRunning())"), studio.index("if(desk.busy)return true;",studio.index("function brushClick")))
        script=r"""
const assert=require('assert');
const desk={busy:false,warning:'',stopPending:'',stopEpoch:0};
const auth={},runtime={boot:null},state={route:'daily'},extra={},document={activeElement:null};
const queryBusy=()=>false,farmRunning=()=>runtime.boot?.farm?.status==='running';
const adoptBootstrap=b=>{runtime.boot=b};const renderApp=()=>{};const showToast=()=>{};const pollRun=()=>{};const shortError=e=>e.message;
let queue=[];function apiJson(path,opt){return new Promise((resolve,reject)=>queue.push({path,opt,resolve,reject}))}
"""+actual+r"""
(async()=>{
for(const farm of [false,true]){
 const id=farm?'farm-fixture':'daily-fixture';
 const valid={daily_revision:'r1',catalog:{tasks:[]}};
 const original={...valid,active_run:farm?null:{id},farm:farm?{id,status:'running'}:null};
 runtime.boot=original;queue=[];
 const poll=syncDaily();assert(desk.busy,'GET must be in flight');
 const stop=farm?stopFarmRun():stopDailyRun();
 assert.equal(queue.length,2,'stop must issue POST despite the pending GET');
 assert.equal(queue[1].path,farm?'/api/farm/stop':'/api/runs/stop');
 assert.deepStrictEqual(queue[1].opt.body,farm?{id}:{run_id:id});
 assert(farm?stoppingFarm():stoppingDaily());
 const final={...valid,active_run:null,farm:farm?{id,status:'stopped'}:null};
 queue[1].resolve(final);await stop;
 queue[0].resolve(original);await poll;
 assert.strictEqual(runtime.boot,final,'late GET must not resurrect a stopped execution');
 assert(!desk.busy&&!desk.stopPending);
}
})().catch(e=>{console.error(e);process.exit(1)})
"""
        result=subprocess.run([shutil.which("node"),"-"],input=script,text=True,encoding="utf-8",capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
