"""Official-manifest config updater contracts; no real network is used."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "engine" / "core"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import game_config_sync as sync  # noqa: E402
import game_version  # noqa: E402
from lanyue import updater  # noqa: E402

LOADER = "https://sda.4399.com/4399swf/upload_swf/ftp22/csya/20170622/1/v4871x.htm"
SWF = "https://sda.4399.com/4399swf/upload_swf/ftp22/csya/20170622/1/v4871x.swf"
MANIFEST = "https://sda.4399.com/4399swf/upload_swf/ftp22/csya/20170622/1/assets/data/gameresources_20261228_2.xml"
CONFIG = "https://sda.4399.com/4399swf/upload_swf/ftp22/csya/20170622/1/assets/data/cg1_20261228_2.swf"
ENTRY = "https://www.4399.com/flash/zmhj.htm?g=5"
SWF_BODY = b"FWS" + b"\x00" * 5 + b" prefix assets/data/gameresources_20261228_2.xml suffix "
MANIFEST_BODY = (b'<?xml version="1.0" encoding="utf-8" ?><data><item><name>config</name>'
                 b'<url>assets/data/cg1_20261228_2.swf</url><type>fz</type></item></data>')
CONFIG_BODY = b"NEW-CONFIG-BYTES"


class Response:
    def __init__(self, url, body=b"", headers=None, status=200):
        self.url, self.body, self.headers, self.status = url, body, headers or {}, status
        self.closed = False
    def geturl(self):
        return self.url
    def read(self, n=-1):
        return self.body if n is None or n < 0 else self.body[:n]
    def close(self):
        self.closed = True


def opener_for(pages, calls=None, fail=()):
    def opener(request, timeout=20):
        url = request.full_url
        method = request.get_method() if hasattr(request, "get_method") else "GET"
        if calls is not None:
            calls.append((method, url))
        if url in fail:
            raise OSError("fixture network error")
        if url not in pages:
            raise AssertionError("unexpected fixture URL: " + url)
        value = pages[url]
        if value is None:
            return Response(url, status=404)
        if isinstance(value, Exception):
            raise value
        if isinstance(value, tuple):
            body, headers = value
        else:
            body, headers = value, {}
        return Response(url, body, headers)
    return opener


def base_pages(**overrides):
    pages = {
        ENTRY: ("game_url_arr[5] = '" + LOADER + "';").encode(),
        LOADER: b'<param value="v4871x.swf" name="movie"/>',
        SWF: SWF_BODY,
        MANIFEST: MANIFEST_BODY,
        CONFIG: (CONFIG_BODY, {"Content-Length": str(len(CONFIG_BODY)), "Last-Modified": "Tue, 29 Dec 2026 03:53:30 GMT"}),
    }
    pages.update(overrides)
    return pages


class OfficialChainTests(unittest.TestCase):
    def test_resolve_official_chain_to_config(self):
        calls = []
        target = sync._official_target(opener=opener_for(base_pages(), calls))
        self.assertEqual(target["release"], "48.71")
        self.assertEqual(target["swf_file"], "v4871x.swf")
        self.assertEqual(target["manifest"], "gameresources_20261228_2.xml")
        self.assertEqual(target["config_name"], "cg1_20261228_2.swf")
        self.assertEqual(target["config_url"], CONFIG)
        self.assertEqual([u for _, u in calls], [ENTRY, LOADER, SWF, MANIFEST])

    def test_cached_target_refreshes_manifest_without_redownloading_swf(self):
        calls = []
        cached = {"swf_url": SWF, "swf_sha256": "b" * 64, "swf_bytes": 123,
                  "manifest": "gameresources_20261228_2.xml", "manifest_url": MANIFEST,
                  "release": "48.71"}
        target = sync._official_target(opener=opener_for(base_pages(), calls), cached=cached)
        self.assertEqual(target["config_name"], "cg1_20261228_2.swf")
        self.assertNotIn(SWF, [u for _, u in calls])
        self.assertIn(MANIFEST, [u for _, u in calls])

    def test_rejects_unexpected_entry_and_config_paths(self):
        for text in ("", "game_url_arr[4] = '" + LOADER + "'", "game_url_arr[5] = 'http://x'",
                     "game_url_arr[5] = 'https://evil.example/a/v1.htm'"):
            with self.assertRaises(ValueError):
                sync._parse_entry_document(text)
        for block in ("<data><item><name>other</name><url>assets/data/cg1_20261228_2.swf</url></item></data>",
                      "<data><item><name>config</name><url>../cg1_20261228_2.swf</url></item></data>",
                      "<data></data>"):
            with self.assertRaises(ValueError):
                sync._parse_manifest_config(block)
        with self.assertRaises(ValueError):
            sync._validate_url("http://sda.4399.com/4399swf/x/assets/data/cg1_20261228_2.swf", "assets")

    def test_release_number_comes_from_versioned_swf(self):
        self.assertEqual(sync._release_from_swf_file("v4871x.swf"), "48.71")
        self.assertEqual(sync._release_from_swf_file("v4850.swf"), "48.5")
        self.assertEqual(sync._release_from_swf_file("v5000.swf"), "50")
        with self.assertRaises(ValueError):
            sync._release_from_swf_file("v04871.swf")


class SyncBehaviourTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-config-sync-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def make_folder(self, name, files=5):
        folder = self.root / name
        folder.mkdir()
        for key in (sync.KEY_TABLES if files == 5 else [str(i) for i in range(files)]):
            (folder / (key + ".json")).write_text("{}", encoding="utf-8")
        return folder

    def test_up_to_date_head_check_avoids_redownload(self):
        folder = self.make_folder("cg_config_out_cg1_20261228_2")
        state = {"schema": 1, "installed_folder": folder.name, "config_name": "cg1_20261228_2.swf",
                 "config_sha256": "a" * 64, "config_size": len(CONFIG_BODY),
                 "config_last_modified": "Tue, 29 Dec 2026 03:53:30 GMT",
                 "swf_url": SWF, "swf_sha256": "b" * 64, "swf_bytes": 123,
                 "manifest": "gameresources_20261228_2.xml", "manifest_url": MANIFEST, "release": "48.71"}
        (self.root / sync.STATE_FILE).write_text(json.dumps(state), encoding="utf-8")
        calls = []
        result = sync.sync(dest_root=self.root, log=lambda _m: None,
                           opener=opener_for(base_pages(), calls))
        self.assertTrue(result["up_to_date"])
        self.assertTrue(result["verified"])
        self.assertFalse(result["updated"])
        self.assertEqual(result["release"], "48.71")
        self.assertEqual(result["config_sha256"], "a" * 64)
        self.assertNotIn(("GET", CONFIG), calls)
        self.assertIn(("HEAD", CONFIG), calls)
        saved = sync.read_state(self.root)
        self.assertEqual(saved["manifest"], "gameresources_20261228_2.xml")
        from datetime import datetime, timezone
        checked=datetime.fromisoformat(saved["checked_at"].replace('Z','+00:00'))
        self.assertLess(abs((datetime.now(timezone.utc)-checked.astimezone(timezone.utc)).total_seconds()),120)

    def test_new_official_config_is_downloaded_and_installed(self):
        self.make_folder("cg_config_out_cg1_20261221_2")
        calls = []
        installed = {}
        def fake_install(data, name, root, log, allow_replace=False):
            installed.update(data=data, name=name, allow_replace=allow_replace)
            folder = Path(root) / ("cg_config_out_" + name[:-4])
            folder.mkdir(exist_ok=True)
            return {"name": name, "folder": str(folder), "tables": 407, "skipped": [], "replaced": False}
        with patch.object(sync, "install_config", side_effect=fake_install):
            result = sync.sync(dest_root=self.root, log=lambda _m: None,
                               opener=opener_for(base_pages(), calls))
        self.assertTrue(result["updated"])
        self.assertFalse(result["up_to_date"])
        self.assertEqual(result["version"], "cg1_20261228_2")
        self.assertEqual(result["release"], "48.71")
        self.assertEqual(result["config_sha256"], __import__("hashlib").sha256(CONFIG_BODY).hexdigest())
        self.assertEqual(installed["data"], CONFIG_BODY)
        self.assertEqual(installed["name"], "cg1_20261228_2.swf")
        self.assertTrue(installed["allow_replace"])
        saved = sync.read_state(self.root)
        self.assertEqual(saved["installed_folder"], "cg_config_out_cg1_20261228_2")
        self.assertEqual(saved["config_size"], len(CONFIG_BODY))

    def test_same_name_changed_content_replaces_after_hash_mismatch(self):
        self.make_folder("cg_config_out_cg1_20261228_2")
        calls = []
        replaced = {}
        def fake_install(data, name, root, log, allow_replace=False):
            replaced.update(name=name, allow_replace=allow_replace)
            return {"name": name, "folder": str(Path(root) / ("cg_config_out_" + name[:-4])),
                    "tables": 407, "skipped": [], "replaced": True}
        pages = base_pages(CONFIG=(b"CHANGED-CONFIG", {"Content-Length": "14"}))
        with patch.object(sync, "_folder_matches", return_value=(False, 0)), \
             patch.object(sync, "install_config", side_effect=fake_install):
            result = sync.sync(dest_root=self.root, log=lambda _m: None,
                               opener=opener_for(pages, calls))
        self.assertTrue(result["updated"])
        self.assertTrue(result["up_to_date"] is False)
        self.assertEqual(replaced, {"name": "cg1_20261228_2.swf", "allow_replace": True})

    def test_same_name_identical_content_records_hash_without_reinstall(self):
        self.make_folder("cg_config_out_cg1_20261228_2")
        calls = []
        with patch.object(sync, "_folder_matches", return_value=(True, 407)), \
             patch.object(sync, "install_config") as install:
            result = sync.sync(dest_root=self.root, log=lambda _m: None,
                               opener=opener_for(base_pages(), calls))
        self.assertFalse(result["updated"])
        self.assertTrue(result["up_to_date"])
        self.assertTrue(result["verified"])
        self.assertEqual(result["tables"], 407)
        install.assert_not_called()
        saved = sync.read_state(self.root)
        self.assertEqual(saved["config_name"], "cg1_20261228_2.swf")

    def test_missing_manifest_does_not_claim_up_to_date(self):
        with patch.object(sync, "discover", return_value=None):
            with self.assertRaises(RuntimeError):
                sync.sync(dest_root=self.root, log=lambda _m: None,
                          opener=opener_for(base_pages(**{MANIFEST: None})))


class DerivedBehaviourTests(unittest.TestCase):
    def test_dungeon_catalog_refreshes_only_when_source_changes(self):
        with tempfile.TemporaryDirectory(prefix="lanyue-derived-") as tmp:
            core = Path(tmp) / "core"
            core.mkdir()
            folder = Path(tmp) / "cg_config_out_cg1_20990101_1"
            folder.mkdir()
            # A real supported class requires corroborating tables; incomplete
            # updates must preserve the last valid catalog.
            self.assertFalse(updater.refresh_dungeon_catalog(folder, core))
            from engine.core.version_adaptation import TABLES
            import shutil
            for table in (*TABLES,"PetBattleDungeonPve"):
                shutil.copy2(CORE/"cg_config_out_cg1_20261228_2"/(table+".json"),folder/(table+".json"))
            self.assertTrue(updater.refresh_dungeon_catalog(folder, core))
            catalog = json.loads((core / "lanyue_dungeon_catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(catalog["source"], folder.name)
            self.assertEqual([k["key"] for k in catalog["kinds"]],
                             ["elite", "advanced", "nightmare", "manhuang", "forest", "sky", "wanxiang", "pet_pve"])
            self.assertEqual(catalog["kinds"][0]["stages"][0]["mid"], 30010)
            self.assertFalse(updater.refresh_dungeon_catalog(folder, core))

    def test_forest_quote_does_not_require_yesterdays_folder_name(self):
        with tempfile.TemporaryDirectory(prefix="lanyue-quote-") as tmp:
            folder = Path(tmp) / "cg_config_out_cg1_20990101_1"
            folder.mkdir()
            stages = ";".join(str(i) for i in range(300101, 300113))
            (folder / "DungeonHelper.json").write_text(json.dumps({
                "300101": {"id": 300101, "group": 25, "shareDailyDungeonId": stages},
            }, ensure_ascii=False), encoding="utf-8")
            (folder / "Dungeon.json").write_text(json.dumps({
                "300101": {"id": 300101, "dailyCountMax": 4},
            }, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(game_version.extra_quote("RUN_FOREST", folder, {}), 100)

    def test_poll_delay_and_refresh_checks_config_in_real_product(self):
        self.assertEqual(updater.poll_delay({"ok": True, "updated": True}), 60)
        self.assertEqual(updater.poll_delay({"ok": True, "updated": False}), updater.POLL_SECONDS)
        self.assertEqual(updater.poll_delay({"ok": False}), updater.RETRY_SECONDS)
        from lanyue.service import Workbench
        class Engine:
            app_dir = None
            def status(self):
                return {"id": "fixture", "ready": True, "issues": [], "real_tasks": ["RUN_FOREST"],
                        "starter_plan": ["RUN_FOREST"], "read_only_tools": []}
        with tempfile.TemporaryDirectory(prefix="lanyue-refresh-") as tmp:
            bench = Workbench(tmp, engine=Engine())
            bench.real_only = True
            with patch.object(bench.release_monitor, "refresh", return_value={}), \
                 patch("lanyue.updater.sync_config", return_value={"ok": True, "updated": False}) as sync_fn:
                bench.refresh_game_release()
                sync_fn.assert_called_once_with()
            self.assertEqual(bench._last_config_sync, {"ok": True, "updated": False})


if __name__ == "__main__":
    unittest.main()
