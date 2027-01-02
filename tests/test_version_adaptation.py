"""Offline synthetic next-release verification of data-driven adaptation."""
from pathlib import Path
from tempfile import TemporaryDirectory
import copy,json,shutil,unittest,sys
from unittest.mock import patch
from datetime import datetime
ROOT=Path(__file__).resolve().parents[1]; CORE=ROOT/"engine/core"
if str(CORE) not in sys.path:sys.path.insert(0,str(CORE))
from engine.core import version_adaptation as va
import version_adaptation as worker
from lanyue import updater
from lanyue.catalog import public_catalog,normalize_options
from lanyue.engine import LegacyEngine
from test_advanced_elite import Flow
import lanyue_advanced_elite_runner as advanced
from lanyue_dungeon_first_clear import find_stage
from lanyue_main_stage_status import _first_group_rows
import lanyue_elite_runner as elite
import lanyue_nightmare_runner as nightmare
from elite_sweep_plan import parse_sweep_list
import elite_sweep_plan

def save(folder,name,data):
    (folder/(name+".json")).write_text(json.dumps(data,ensure_ascii=False),encoding="utf8")

def make_future(root):
    old=root/"cg_config_out_cg1_20261228_2";new=root/"cg_config_out_cg1_20261230_99"
    old.mkdir();new.mkdir()
    base=CORE/old.name
    for name in (*va.TABLES,"PetBattleDungeonPve","Pet","Shop","Activity","Prop","CloudLadderHelp"):
        for f in (old,new):shutil.copy2(base/(name+".json"),f/(name+".json"))
    t={n:json.loads((new/(n+".json")).read_text(encoding="utf-8-sig")) for n in va.TABLES}
    d,g,s,h,sw=(t[n] for n in ("Dungeon","DungeonGrade","DungeonTreasureShare","DungeonHelper","Sweep"))
    def clone(table,source,mid,**values):
        row=copy.deepcopy(table[str(source)]);row.update(id=mid,**values);table[str(mid)]=row
    clone(d,81,82,name="模拟玉虚宫新关",prevId="81",nextId=-1,mapURL="No_29-1_V1");d["81"]["nextId"]=82
    clone(d,30810,30820,name="模拟绝煞新关",prevId="30810;82",nextId=30830,powerMin=2450000)
    d["30810"]["nextId"]=30820
    clone(g,30810,30820);clone(h,30810,30820);clone(sw,30810,30820,name="模拟绝煞新关",powerMin=2220000)
    s["1400700"]["shareDailyDungeonId"]+=";30820"
    clone(d,30800,30830,name="模拟精英新关",prevId="30820;82",nextId=30840)
    clone(g,30800,30830);clone(sw,30800,30830)
    clone(d,40270,40280,name="模拟噩梦新关",prevId="40270;30830",nextId=-1)
    clone(g,40270,40280);s["1400200"]["shareDailyDungeonId"]+=";40280"
    clone(d,30810,30840,name="模拟浩劫新关",advancedChallenge=3,prevId="30830;82",nextId=-1)
    clone(h,30810,30840,name="浩劫")
    clone(g,30810,30840)
    clone(sw,30810,30840,name="模拟浩劫新关",powerMin=2220000)
    s["1400700"]["shareDailyDungeonId"]+=";30840"
    for n,v in t.items():save(new,n,v)
    return old,new

class FutureVersionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.old,self.new=make_future(self.root)
    def test_current_baseline_all_categories_unchanged(self):
        self.assertEqual({k:len(v) for k,v in va.scan(self.old).items()},{"elite":80,"advanced":1,"haojie":0,"nightmare":27})
    def test_known_classes_and_haojie_contract(self):
        groups=va.scan(self.new)
        self.assertEqual({k:len(v) for k,v in groups.items()},{"elite":81,"advanced":2,"haojie":1,"nightmare":28})
        report=va.report(self.new)
        self.assertEqual(report["candidate_count"],0,report)
        self.assertEqual(groups["haojie"][0]["mid"],30840)
        self.assertEqual(groups["haojie"][0]["battle_power"],2433000)
        self.assertEqual(groups["haojie"][0]["sweep_power"],2220000)
    def test_derived_update_and_same_name_hotfix_preserves_advanced(self):
        core=self.root/"core";core.mkdir()
        shutil.copy2(CORE/"main_custom_stages.json",core/"main_custom_stages.json")
        self.assertEqual(updater.extend_story(self.new,core),1)
        self.assertTrue(updater.refresh_dungeon_catalog(self.old,core))
        self.assertTrue(updater.refresh_dungeon_catalog(self.new,core))
        path=core/"lanyue_dungeon_catalog.json";cat=json.loads(path.read_text(encoding="utf8"))
        kinds={x["key"]:x for x in cat["kinds"]}
        self.assertEqual([r["mid"] for r in kinds["advanced"]["stages"]],[30810,30820])
        self.assertEqual(find_stage(kinds["advanced"],30820)["power_min"],2450000)
        self.assertFalse(updater.refresh_dungeon_catalog(self.new,core))
        # Same filename/content change must invalidate both derived catalog and classification.
        data=json.loads((self.new/"DungeonGrade.json").read_text(encoding="utf8"));data["30820"]["treasurePointTicket"]="30;50;70";save(self.new,"DungeonGrade",data)
        self.assertTrue(updater.refresh_dungeon_catalog(self.new,core))
        self.assertEqual(va.stage_ids("advanced",self.new),(30810,))
        self.assertEqual([s["mid"] for s in json.loads(path.read_text(encoding="utf8"))["kinds"][1]["stages"]],[30810])
        (self.new/"Sweep.json").unlink()
        before=path.read_bytes()
        self.assertFalse(updater.refresh_dungeon_catalog(self.new,core))
        self.assertEqual(path.read_bytes(),before)
    def test_new_options_validated_and_unknown_rejected(self):
        e=object.__new__(LegacyEngine)
        with patch.object(va,"latest_config_folder",return_value=self.new):
            options={t["key"]:t["options"] for t in public_catalog()["tasks"]}
            for key,mid,field in (("RUN_ELITE_FREE",30830,"ELITE_TARGET_MID"),("RUN_ADVANCED_ELITE",30820,"ADVANCED_ELITE_MID"),("RUN_NIGHTMARE_FREE",40280,"NIGHTMARE_FREE_MID")):
                choice=next(x for x in options[key] if x["key"]=="stage")
                self.assertIn(str(mid),[c["value"] for c in choice["choices"]])
                v=normalize_options(key,{"stage":str(mid)})
                self.assertEqual(e.validate([key],{key:v})[field],mid)
                with self.assertRaises(ValueError):normalize_options(key,{"stage":"30840"})
            self.assertIn("30820",e.validate(["RUN_ADVANCED_ELITE"],{"RUN_ADVANCED_ELITE":{"stage":"30820"}}).__str__())
    def test_new_advanced_sweep_reuses_verified_runner(self):
        f=Flow()
        f.info["dungeon"]["82"]={"id":82,"passNum":1,"star":3}
        f.info["dungeon"]["30820"]={"id":30820,"passNum":1,"star":3}
        with patch("teacher_trial.enter",lambda flow,idx:flow.enter(idx)):
            count=advanced.run_rounds(f,copy.deepcopy(f.info),0,30820,"sweep",2,sleep=lambda _:None,folder=self.new)
        self.assertEqual(count,2)
        self.assertEqual(f.info["dungeonTreasure"]["1400700"]["remainCnt"],4)
        self.assertEqual(f.info["sweepEnergy"],40)
        self.assertEqual([p["mid"] for _,p in f.writes],[30820,30820])
        f=Flow()
        count=advanced.run_rounds(f,copy.deepcopy(f.info),0,30840,"sweep",1,sleep=lambda _:None,folder=self.new)
        self.assertEqual(count,0);self.assertEqual(f.writes,[])
    def test_known_activity_rotation_and_unknown_event_are_separate(self):
        from activity_availability import availability_snapshot,activity_matches
        from lanyue.release_monitor import activity_radar
        from lanyue.service import Workbench
        activity=json.loads((self.new/"Activity.json").read_text(encoding="utf-8-sig"))
        helper=json.loads((self.new/"CloudLadderHelp.json").read_text(encoding="utf-8-sig"))
        old=activity[str(helper["1"]["activityId"])]
        for aid,name in ((987654,"模拟登云梯轮换活动"),(987655,"模拟未接入活动")):
            activity[str(aid)]={**old,"id":aid,"name":name,"shelfTime":"2026/12/30-00:00:00","underTime":"2026/12/31-23:59:59","weekDay":"0;1;2;3;4;5;6"}
        helper["1"]["activityId"]=987654
        save(self.new,"Activity",activity);save(self.new,"CloudLadderHelp",helper)
        now=datetime.fromisoformat("2026-12-30T14:00:00+08:00")
        states=availability_snapshot(now,root=self.root)
        self.assertEqual(states["RUN_CLOUD_LADDER"]["status"],"open")
        self.assertEqual(str(states["RUN_CLOUD_LADDER"]["id"]),"987654")
        links,_=activity_matches(self.new)
        self.assertIn("RUN_CLOUD_LADDER",links["987654"])
        self.assertNotIn("RUN_CLOUD_LADDER",links.get("987655",[]))
        wins={"RUN_CLOUD_LADDER":{"id":"987654","state":"open","start":"2026-12-30","end":"2026-12-31"}}
        p,_=Workbench._daily_events({"plan":[],"task_options":{},"plan_books":{}},wins,{"RUN_CLOUD_LADDER"})
        self.assertEqual(p,["RUN_CLOUD_LADDER"])
        p,_=Workbench._daily_events({"plan":p,"task_options":{},"plan_books":{}},{"RUN_CLOUD_LADDER":{"state":"expired"}},{"RUN_CLOUD_LADDER"})
        self.assertEqual(p,[])
        radar=activity_radar(now,self.root)
        self.assertIn("987655", [row["id"] for row in radar["activities"]])

    def test_stage_selection_and_status_and_sweep_list(self):
        with patch.object(elite,"STAGES",va.stage_ids("elite",self.new)),patch.object(nightmare,"STAGES",va.stage_ids("nightmare",self.new)):
            data={"dungeon":{"30830":{"passNum":1,"dailyCount":0},"40280":{"passNum":1}}}
            self.assertEqual(elite._choose_stage(data,0,0,1,{})[0],30830)
            self.assertEqual(nightmare._choose_stage(data,0)[0],40280)
        with patch.object(elite_sweep_plan,"STAGES",frozenset(va.stage_ids("elite",self.new))):
            self.assertEqual(parse_sweep_list("30830:2"),[(30830,2)])
            with self.assertRaises(ValueError):parse_sweep_list("30840:1")
        with patch("game_version.latest_config_folder",return_value=self.new):
            groups,_=_first_group_rows({"dungeon":{"30820":{"passNum":1}}})
        self.assertEqual(dict(groups)["绝煞"][-1],["模拟绝煞新关",1])

if __name__=="__main__":unittest.main()
