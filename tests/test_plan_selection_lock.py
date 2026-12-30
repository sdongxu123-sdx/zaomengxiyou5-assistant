"""Local selection lock: persist UI preference only, never rewrite a daily plan."""
from pathlib import Path
import importlib.util
import json
import tempfile
import threading
import unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from lanyue import server

class PlanSelectionLockTests(unittest.TestCase):
    @staticmethod
    def request(base, path, body=None):
        req=Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json"},method="GET" if body is None else "PUT")
        with urlopen(req, timeout=5) as r:
            return r.read()

    def test_platform_persistence_and_saved_plan_untouched(self):
        overlay=Path(server.__file__).resolve().parent.parent/"android"/"overlay"/"lanyue"/"server.py"
        spec=importlib.util.spec_from_file_location("lanyue._lock_mobile_test",overlay)
        mobile=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mobile)
        for mod in (server,mobile):
            with self.subTest(platform=mod.__name__), tempfile.TemporaryDirectory(prefix="lanyue-lock-tests-") as tmp:
                root=Path(tmp)
                srv=mod.create_server("127.0.0.1",0,data_dir=root)
                th=threading.Thread(target=srv.serve_forever,daemon=True);th.start()
                base=f"http://127.0.0.1:{srv.server_port}"
                try:
                    state=root/"state.json"
                    original=state.read_bytes() if state.exists() else None
                    self.assertIn(b'data-plan-locked="false"',self.request(base,"/"))
                    self.assertEqual(json.loads(self.request(base,"/api/local/plan-lock",{"locked":True})),{"locked":True})
                    self.assertIn(b'data-plan-locked="true"',self.request(base,"/"))
                    self.assertEqual((root/"daily-selection-lock.txt").read_text(encoding="ascii"),"on")
                    self.assertTrue(mod._read_plan_lock(root))
                    for bad in ({"locked":"true"},{"locked":1},{"locked":False,"plan":[]},{}):
                        with self.assertRaises(HTTPError) as exc:
                            self.request(base,"/api/local/plan-lock",bad)
                        self.assertEqual(exc.exception.code,400)
                    self.assertIn(b'data-plan-locked="true"',self.request(base,"/"))
                    self.assertEqual(json.loads(self.request(base,"/api/local/plan-lock",{"locked":False})),{"locked":False})
                    self.assertIn(b'data-plan-locked="false"',self.request(base,"/"))
                    self.assertEqual(original,state.read_bytes() if state.exists() else None)
                finally:
                    srv.shutdown();srv.server_close();th.join(timeout=2)
