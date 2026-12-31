"""Offline transport and user-scope checks only. Never load an installed profile."""
import copy
import json
import os
import secrets
import tempfile
import threading
import unittest
from pathlib import Path

import test_plan_scopes as scopes
import test_station as st
import test_inventory_execution as inv
from lanyue import secondary as vault, station
from lanyue.service import ConflictError
from lanyue.engine import LegacyEngine
from lanyue.catalog import TASKS, normalize_options, execution_options, summarize_options
from lanyue.inventory_engine import InventoryWriteRunner


class CountTests(unittest.TestCase):
    def test_manual_values_and_all_modes(self):
        for key, task in TASKS.items():
            for o in task["options"]:
                if not o.get("manual_count"):
                    continue
                with self.subTest(key=key, field=o["key"]):
                    context = {c["key"]: c["in"][0] for c in o["visible_if"]}
                    n = 305 if o["type"] == "number" else "305"
                    v = normalize_options(key, {**context, o["key"]: n})
                    self.assertEqual(v[o["key"]], n)
                    self.assertTrue(summarize_options(task, v))
                    config = execution_options(key, v)
                    self.assertEqual(v[o["key"]], n)
                    if o["type"] != "number":
                        from lanyue.catalog import BOSS_KEYS,task_view
                        window=next(x['batch_window'] for x in task_view(key)['options'] if x['key']==o['key']) if key in BOSS_KEYS else o['batch_window']
                        self.assertEqual(config[o["key"]], str(window or 305))
                        for bad in ["0","-1","1.0","2e3","2147483648",True]:
                            with self.assertRaises(ValueError):
                                normalize_options(key, {**context, o["key"]:bad})
        # 灵宠试炼新增「本次通关数」：可选全部或正整数，不参与固定上限截断（batch_window=None）。
        times = next(o for o in TASKS["RUN_PET_TOWER"]["options"] if o["key"] == "times")
        self.assertTrue(times.get("manual_count"))
        self.assertIsNone(times.get("batch_window"))
        pet = normalize_options("RUN_PET_TOWER", {"rounds": "1", "times": "200"})
        self.assertEqual((pet["rounds"], pet["times"]), ("1", "200"))
        for bad in ("0", "-1", "1.0", True, ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                normalize_options("RUN_PET_TOWER", {"times": bad})

    def test_custom_counts_reach_engine(self):
        for name, opts, field, expected in [
          ("FOREST",dict(mode="manual",manual_limit=1),"FOREST_PLAN_TIMES",1),
          ("FOREST",dict(mode="sweep",sweep_limit=3),"FOREST_PLAN_TIMES",3),
          ("FOREST",dict(mode="manual",manual_limit=300),"FOREST_PLAN_TIMES",4),
          ("BEAST_INVASION",dict(attempts="37"),"BEAST_ATTEMPTS",37),
          ("CLOUD_LADDER",dict(mode="roll",rolls="29"),"CLOUD_LADDER_MAX_ROLLS",29),
          ("ARENA",dict(rounds="7"),"ARENA_FREE_ROUNDS",7),
          ("PET_ARENA",dict(rounds="4"),"PET_ARENA_FREE_ROUNDS",4),
          ("GROWTH_DUNGEON",dict(battles="11"),"GROWTH_DUNGEON_BATTLES",11),
          ("GROWTH_MANHUANG",dict(battles="13"),"GROWTH_MANHUANG_BATTLES",13),
          ("GROWTH_HALO",dict(rounds="4"),"GROWTH_HALO_ROUNDS",4),
          ("FAIRY_FEED",dict(count="9"),"FAIRY_FEED_COUNT","9"),
          ("ACT_GM",dict(rounds="27"),"GM_ROUNDS",2),
        ]:
            k = "RUN_"+name
            with self.subTest(k=k):
                plan = normalize_options(k,opts)
                actual = LegacyEngine.validate(None,[k],{k:execution_options(k,plan)})
                self.assertEqual(actual[field],expected)


class ProtectedActions(unittest.TestCase):
    @unittest.skipUnless(os.name=="nt","Windows credential API")
    def test_save_toggle_clear_isolation_no_plaintext(self):
        case=scopes.WorkbenchScopeTests()
        case.setUp()
        self.addCleanup(case.tearDown)
        b=case.bench
        scope=b.accounts.active_scope()
        other=("a"*16 if not scope.startswith("a") else "b"*16)+":1"
        pin=secrets.token_hex(18)
        def conf(op,**opts):
            data=vault.configure(b,dict(op=op,scope=scope,**opts))
            self.assertTrue(pin not in json.dumps(data))
            return data["secondary"]
        self.assertFalse(conf("save",password=pin,enabled=False)["enabled"])
        self.assertFalse(vault.for_action(b,scope))
        self.assertTrue(conf("toggle",enabled=True)["enabled"])
        self.assertTrue(vault.for_action(b,scope)==pin)
        p=vault._path(b.storage.root,scope)
        self.assertTrue(vault._path(b.storage.root,scope[:-1]+"7")==p)
        self.assertFalse(vault.status(b.storage.root,other)["saved"])
        with self.assertRaises(ConflictError):
            vault.configure(b,dict(op="clear",scope=other))
        for f in b.storage.root.rglob("*"):
            if f.is_file():
                self.assertTrue(pin.encode() not in f.read_bytes())
        with self.assertRaises(vault.VaultError):
            vault._dpapi(p.read_bytes()[4:],other[:16],False)
        self.assertFalse(conf("toggle",enabled=False)["enabled"])
        self.assertFalse(conf("clear")["saved"])
        self.assertFalse(p.exists())

    def test_wash_and_confirm(self):
        case=st.TestStation()
        case.setUp()
        flow=case.flow
        flow.user["secondPassword"]={"havePwd":True}
        snap=st.data.read(flow,copy.deepcopy(flow.info),st.SCOPE,"wash_free",accept_secondary=True)
        token=next(t for t,v in snap.commands.items() if "rune" in v.values())
        pin=secrets.token_hex(12)
        job=dict(kind="wash_free",scope=st.SCOPE,token=token,count=1,confirmed=True)
        self.assertEqual(case.do(job),"changed")
        self.assertFalse(flow.writes)
        seen=[]
        raw=flow.request
        def inspect(route,payload):
            if "password" in payload:
                self.assertTrue(payload["password"]==pin)
                seen.append(route)
                payload=dict(payload,password="")
            return raw(route,payload)
        flow.request=inspect
        self.assertEqual(case.do(dict(job,secondary=pin),lambda rows:"replace"),"replaced")
        self.assertEqual(len(seen),2)

    def test_pin_bound_to_confirmed_item_only(self):
        pin=secrets.token_hex(12)
        for action, route, payload in [
            ("use_time_crystal","scene.itemHandler.useItem",dict(id=inv.CRYSTAL_ID,index=0,count=1)),
            ("sell_material","scene.itemHandler.sellObject",dict(type="item",id="123",count=1,password=""))]:
            raw=inv.BoundaryTests.Raw()
            g=inv._Boundary(raw,0,{},inv.BoundaryTests.Session(),action=action,item_id="123",secondary=pin)
            g.request("connector.roleHandler.getUserInfo",{})
            g.request(route,payload)
            self.assertTrue("password" not in raw.calls[0][1])
            self.assertTrue(raw.calls[-1][1]["password"]==pin)
            self.assertTrue(pin not in repr(g.session.events))
            with self.assertRaises(RuntimeError):
                g.request(route,payload)
            self.assertEqual(len(raw.calls),2)

    def test_inventory_child_pipe(self):
        import sys
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            script=root/"child.py"
            script.write_text("""import sys,json,os,hashlib
from pathlib import Path
secret=json.loads(sys.stdin.readline())
data=Path(sys.argv[1]).read_text('utf8')
ok=secret not in data+repr(sys.argv)+repr(dict(os.environ))
ok=ok and hashlib.sha256(secret.encode()).hexdigest()==json.loads(data)['challenge']
print('@@LANYUE_INVENTORY@@'+json.dumps(dict(type='result',ok=ok)))
""","utf8")
            import hashlib
            engine=LegacyEngine(root,python_exe=sys.executable)
            runner=InventoryWriteRunner(engine,runner_script=script)
            secret=secrets.token_hex(18)
            outcome=runner.run("test-pin",dict(_secondary=secret,challenge=hashlib.sha256(secret.encode()).hexdigest()),
                               lambda e:None,threading.Event())
            self.assertTrue(outcome["terminal"]["ok"])
