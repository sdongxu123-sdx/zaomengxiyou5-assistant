"""Exercise the actual shared refine-target renderer and confirmation logic offline."""
from pathlib import Path
import json
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "lanyue/static/growth.js"


class RefineGoalUiTests(unittest.TestCase):
    def test_shared_mobile_assets_and_target_copy(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("勾选仅锁定目标，不会锁住游戏词条", source)
        self.assertIn("未勾选或填 0 不限", source)
        self.assertIn("未设置目标时按估算战力提升保留", source)
        self.assertIn(".fg-target-lock", (ROOT/"lanyue/static/growth.css").read_text(encoding="utf-8"))
        bundle = (ROOT/"android/bundle-files.txt").read_text(encoding="utf-8").splitlines()
        self.assertIn("lanyue/static/growth.js", bundle)
        self.assertIn("lanyue/static/growth.css", bundle)
        self.assertFalse((ROOT/"android/overlay/lanyue/static/growth.js").exists())

    @unittest.skipUnless(shutil.which("node"), "Node.js unavailable")
    def test_selected_only_confirmation_and_draft_isolation(self):
        source = SOURCE.read_text(encoding="utf-8")
        script = "const source=" + json.dumps(source) + ";\n" + r"""
const assert=require('node:assert/strict'),vm=require('node:vm');
const listeners={},windowListeners={};
const layer={hidden:true,innerHTML:''};
const document={
  readyState:'loading',
  querySelector:s=>s==='#growthConfirm'?layer:null,
  addEventListener:(type,fn)=>(listeners[type]??=[]).push(fn)
};
const window={addEventListener:(type,fn)=>windowListeners[type]=fn};
const ending=/\}\)\(\);\s*$/;
assert(ending.test(source));
const instrumented=source.replace(ending,'window.__test={S,forgeBox,selectedGoals,rememberGoals,prepareOperation,forgeDraft,washPlan};})();');
vm.runInNewContext(instrumented,{window,document,location:{hash:'#/gearAdvance'},fetch:()=>{throw Error('Offline test cannot send a request')}});
const {S,forgeBox,selectedGoals,rememberGoals,prepareOperation,forgeDraft,washPlan}=window.__test;
const hp={name:'生命',key:'hpMax',value:8215,low:7651,high:8321,weight:1};
const defense={name:'防御',key:'phyDef',value:134,low:131,high:142,weight:6};
const fields=[hp,defense];
const equipment=(id,part='armor')=>({entityId:id,part,label:'测试装',name:'测试装备',level:1,forge:{stamp:'fixture',fields,wash:[{name:'材料',need:1,own:10}],washLimit:10,steps:[]}});
const x=equipment('test-a'),other=equipment('test-b','weapon'),r={index:0,name:'模拟角色',parts:[x,other]};
const immortal={...equipment('immortal-a','weapon_1'),series:'immortal',name:'玄虚灵刃',label:'武器',level:2,exp:34};
r.immortalParts=[immortal];
const fixture={roles:[r]};
S.active='gearAdvance';S.scope='fixture:1';S.cache={gearAdvance:{state:fixture}};
const num=(key,value,max)=>({dataset:{fgGoal:key},value:String(value),checkValidity(){const n=Number(this.value);return Number.isInteger(n)&&n>=0&&n<=max;}});
const row=(input,checked)=>{const lock={checked};return {dataset:{},input,lock,querySelector:s=>s==='[data-fg-goal]'?input:lock}};
const hpRow=row(num('hpMax',8321,8321),true),defRow=row(num('phyDef',142,142),false);
const power={checked:true},count={value:'1',max:'10',checkValidity:()=>true},error={textContent:''};
const role={value:'0'},part={value:'armor'};
const box={querySelectorAll:s=>s==='.fg-attr-row'?[hpRow,defRow]:[],
querySelector:s=>({'[data-fg-power]':power,'[data-fg-count]':count,'[data-fg-error]':error,'[data-fg-role]':role,'[data-fg-part]':part}[s]||null)};
const hasOnlyHp=result=>assert.equal(JSON.stringify(result.goals),'{"hpMax":8321}');
let result=selectedGoals(fields,box);
hasOnlyHp(result);assert.equal(result.bad,null);assert.equal(result.names.join('、'),'生命 ≥ 8321');
defRow.input.value='999';assert(!selectedGoals(fields,box).bad,'unchecked numeric invalid value is irrelevant');
defRow.lock.checked=true;assert.equal(selectedGoals(fields,box).bad.key,'phyDef','checked invalid value must block');
defRow.lock.checked=false;defRow.input.value='142';
rememberGoals(box,r,x);
const html=forgeBox(fixture);
assert(html.includes('data-fg-lock="hpMax" aria-label="锁定生命目标" checked'));
assert(html.includes('data-fg-lock="phyDef" aria-label="锁定防御目标" '));
assert(html.includes('data-fg-goal="phyDef" aria-label="防御目标" type="number" min="0" max="142" value="142"'));
assert.equal(Object.keys(forgeDraft(r,other).goals).length,0,'another item must not inherit target locks');
const immortalHtml=forgeBox(fixture,0,'weapon_1');
assert(immortalHtml.includes('<optgroup label="普通装备">')&&immortalHtml.includes('<optgroup label="仙装">'));
assert(immortalHtml.includes('玄虚灵刃')&&immortalHtml.includes('部位强化 2')&&!immortalHtml.includes('装备进阶'));
assert.equal(Object.keys(forgeDraft(r,immortal).goals).length,0);
forgeBox(fixture,0,'armor');
const btn={dataset:{forge:'wash'},closest:s=>box,hasAttribute:()=>false};
prepareOperation(btn);hasOnlyHp(S.confirm.params);assert.equal(S.confirm.params.power,true);
assert(S.confirm.detail.includes('停止目标：生命 ≥ 8321'));assert(!S.confirm.detail.includes('防御 ≥ 142'));
assert(S.confirm.detail.includes('目标优先')&&S.confirm.detail.includes('估算总战力提升'));
assert(layer.innerHTML.includes('停止目标：生命 ≥ 8321'));
hpRow.input.value='8215';
assert(washPlan(x.forge,1,box).includes('当前已达标，无需洗练'));
hpRow.lock.checked=false;
assert(!washPlan(x.forge,1,box).includes('data-blocked'),'no selected targets, default battle-power mode');
power.checked=false;assert(washPlan(x.forge,1,box).includes('请设置目标或勾选按战力保留'));
windowListeners['ly-scope-reset']();
assert.equal(Object.keys(forgeDraft(r,x).goals).length,0,'account/slot switches clear draft settings');
"""
        result = subprocess.run([shutil.which("node"), "-"], input=script, text=True,
                                encoding="utf-8", capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
