"""Official release monitoring and limited-activity radar, without real network use."""
from __future__ import annotations

import hashlib
import io
import json
import lzma
import copy
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lanyue.release_monitor import (  # noqa: E402
    BEIJING, ENTRY_URL, GameReleaseMonitor, OfficialReleaseReader, ReleaseError,
    RELEASE_SCHEMA, activity_radar, decode_swf, extract_gamedata_version, parse_entry,
    parse_loader, parse_release_version,
)
from lanyue.server import create_server  # noqa: E402
from lanyue.service import Workbench  # noqa: E402

LOADER = "https://sda.4399.com/4399swf/upload_swf/ftp22/csya/20170622/1/v4850g.htm"
SWF = "https://sda.4399.com/4399swf/upload_swf/ftp22/csya/20170622/1/v4850.swf"
BODY = b"ABCD_gameVersion\x00v 6.3\x00 padding for bounded parse \x00"


def cws(body=BODY):
    import zlib
    return b"CWS" + b"\x00" * 5 + zlib.compress(body)


def zws(body=BODY):
    lp, lc, pb, dictionary = 0, 3, 2, 1 << 16
    packed = lzma.compress(body, format=lzma.FORMAT_RAW, filters=[{
        "id": lzma.FILTER_LZMA1, "dict_size": dictionary, "lc": lc, "lp": lp, "pb": pb,
    }])
    prop = bytes([(pb * 5 + lp) * 9 + lc]) + dictionary.to_bytes(4, "little")
    return b"ZWS" + b"\x00" * 5 + len(packed).to_bytes(4, "little") + prop + packed


def record(version="6.3", name="v4850.swf", digest="a", when="2026-12-20T14:10:00+08:00"):
    digest = digest if len(digest) == 64 else digest * 64
    release = parse_release_version(name)
    return {"release_version": release["release_version"], "release_label": release["release_label"],
            "release_code": release["release_code"], "official_version": release["release_version"],
            "gamedata_version": version, "version_literal": "v " + version, "swf_file": name,
            "swf_bytes": 1234, "swf_sha256": digest, "last_modified": "",
            "entry_url": ENTRY_URL, "loader_url": LOADER, "swf_url": SWF,
            "observed_at": when, "source": "fixture official public reader", "version_scheme": RELEASE_SCHEMA}


class SequenceReader:
    def __init__(self, results):
        self.results = list(results)
        self.results_final = None
        self.calls = 0

    def read(self):
        self.calls += 1
        value = self.results.pop(0) if self.results else self.results_final
        if isinstance(value, Exception):
            raise value
        return dict(value)


class ReleaseReaderTests(unittest.TestCase):
    def test_double_suffix_and_distinct_loader_and_asset_codes(self):
        url = LOADER.replace("4850g", "4860xf")
        self.assertEqual(parse_entry("game_url_arr[5]='" + url + "';"), url)
        self.assertTrue(parse_loader('<embed src="v4861xf.swf">', url).endswith('/v4861xf.swf'))
        self.assertEqual(parse_release_version("v4861xf.swf")["release_version"], "48.61")
        with self.assertRaises(ReleaseError):
            parse_loader('<embed src="v4861xxx.swf">', url)
        with self.assertRaises(ReleaseError):
            parse_entry("game_url_arr[5]='" + url.replace('xf.htm','xxx.htm') + "';")

    def test_entry_reads_only_the_expected_official_loader(self):
        self.assertEqual(parse_entry(b'<script>game_url_arr[5]="' + LOADER.encode() + b'";</script>'), LOADER)
        for text in ("", "game_url_arr[4]='"+LOADER+"'", "game_url_arr[5]='http://sda.4399.com/x/v1g.htm'",
                     "game_url_arr[5]='https://evil.example/x/v1g.htm'", "game_url_arr[5]='https://u:p@sda.4399.com/x'",
                     "game_url_arr[5]='https://sda.4399.com:8443/x'", "game_url_arr[5]='https://sda.4399.com/other/v1g.htm'"):
            with self.subTest(text=text), self.assertRaises(ReleaseError):
                parse_entry(text)

    def test_loader_resolves_only_a_versioned_swf_from_the_same_official_folder(self):
        document = '<EMBED TYPE="x" SRC="v4850.swf"><param VALUE="v4850.swf" NAME="movie">'
        self.assertEqual(parse_loader(document, LOADER), SWF)
        for text in ("<html>访问错误</html>", '<param name="movie" value="../v4850.swf">',
                     '<param name="movie" value="v4850.exe">', '<embed src="https://evil.example/v3.swf">'):
            with self.subTest(text=text), self.assertRaises(ReleaseError):
                parse_loader(text, LOADER)

    def test_fws_cws_and_zws_are_expanded_without_execution(self):
        self.assertEqual(decode_swf(b"FWS" + b"\x00" * 5 + BODY), BODY)
        self.assertEqual(decode_swf(cws()), BODY)
        self.assertEqual(decode_swf(zws()), BODY)
        for raw in (b"", b"ABC", b"GIF89a" + BODY, b"FWS1234", b"ZWS" + b"\x00" * 9,
                    zws()[:-1], cws() + b"trailing"):
            with self.subTest(raw=raw[:12]), self.assertRaises(ReleaseError):
                decode_swf(raw)

    def test_release_number_comes_from_the_official_versioned_filename(self):
        self.assertEqual(parse_release_version("v4850.swf"), {
            "release_version": "48.5", "release_label": "v48.5", "release_code": "4850"})
        for name, expected in (("v4860.swf", "48.6"), ("v4805.swf", "48.05"), ("v5000.swf", "50"),
                               ("v5005.swf", "50.05")):
            with self.subTest(name=name):
                self.assertEqual(parse_release_version(name)["release_version"], expected)
        for name in ("4850.swf", "v0.swf", "v4850.exe", "../v4850.swf", "", None):
            with self.subTest(name=name), self.assertRaises(ReleaseError):
                parse_release_version(name)

    def test_gamedata_constant_requires_one_explicit_value_and_is_separate(self):
        self.assertEqual(extract_gamedata_version(BODY), {"gamedata_version": "6.3", "version_literal": "v 6.3"})
        for body in (b"no marker and no official version string at all", BODY + b"\x00v 6.2\x00",
                     b"_gameVersion\x00v 6.3.1.2\x00v 6.3.2\x00"):
            with self.subTest(body=body[:50]), self.assertRaises(ReleaseError):
                extract_gamedata_version(body)

    def test_public_reader_uses_referers_and_returns_digested_release(self):
        class Response:
            def __init__(self, url, payload, headers=None):
                self.url, self.payload, self.headers = url, io.BytesIO(payload), headers or {}
                self.status, self.closed = 200, False
            def geturl(self): return self.url
            def read(self, n=-1): return self.payload.read(n)
            def close(self): self.closed = True

        pages = {
            ENTRY_URL: Response(ENTRY_URL, ("game_url_arr[5] = '" + LOADER + "';").encode()),
            LOADER: Response(LOADER, ('<param value="v4850.swf" name="movie"/>').encode()),
            SWF: Response(SWF, cws(), {"Last-Modified": "Tue, 15 Dec 2026 02:08:31 GMT"}),
        }
        requests, responses = [], []

        def opener(req, timeout):
            requests.append(req)
            response = pages[req.full_url]
            responses.append(response)
            return response

        reader = OfficialReleaseReader(opener=opener, timeout=9)
        result = reader.read()
        self.assertEqual([r.full_url for r in requests], [ENTRY_URL, LOADER, SWF])
        self.assertEqual(requests[0].get_header("Referer"), "https://www.4399.com/")
        self.assertEqual(requests[1].get_header("Referer"), ENTRY_URL)
        self.assertEqual(requests[2].get_header("Referer"), LOADER)
        self.assertTrue(all(response.closed for response in responses))
        self.assertEqual(result["release_version"], "48.5")
        self.assertEqual(result["release_label"], "v48.5")
        self.assertEqual(result["official_version"], "48.5")
        self.assertEqual(result["gamedata_version"], "6.3")
        self.assertEqual(result["version_literal"], "v 6.3")
        self.assertEqual(result["swf_file"], "v4850.swf")
        self.assertEqual(result["swf_sha256"], hashlib.sha256(cws()).hexdigest())
        self.assertEqual(result["last_modified"], "Tue, 15 Dec 2026 02:08:31 GMT")
        self.assertEqual(result["source"], "4399 官方公开入口与版本化 SWF；发布号取官方文件名，GameData 内嵌常量单列")
        self.assertEqual(result["version_scheme"], RELEASE_SCHEMA)

    def test_reader_rejects_redirect_size_declaration_and_network_errors(self):
        class Response:
            status = 200
            headers = {"Content-Length": "999999"}
            def geturl(self): return ENTRY_URL
            def read(self, n): raise AssertionError("oversized declaration must be rejected before read")
            def close(self): pass
        for opener in (lambda req, timeout: Response(), lambda req, timeout: (_ for _ in ()).throw(OSError("secret upstream text"))):
            with self.assertRaises(ReleaseError): OfficialReleaseReader(opener=opener)._get(ENTRY_URL, 10, "entry")
        self.assertNotIn("secret", str(ReleaseError))


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-release-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.reader = SequenceReader([record()])
        self.monitor = GameReleaseMonitor(self.root, reader=self.reader)

    def test_first_observation_is_persisted_as_baseline(self):
        self.assertEqual(self.monitor.snapshot()["last_result"], "never")
        state = self.monitor.refresh()
        self.assertEqual(state["last_result"], "baseline")
        self.assertEqual(state["schema"], RELEASE_SCHEMA)
        self.assertEqual(state["current"]["release_version"], "48.5")
        self.assertEqual(state["current"]["official_version"], "48.5")
        self.assertEqual(state["current"]["gamedata_version"], "6.3")
        self.assertEqual(len(state["releases"]), 1)
        reloaded = GameReleaseMonitor(self.root, reader=self.reader).snapshot()
        self.assertEqual(reloaded, state)

    def test_same_release_refreshes_time_without_duplicate_history(self):
        self.monitor.refresh()
        self.reader.results.append(record(when="2026-12-20T15:00:00+08:00"))
        state = self.monitor.refresh()
        self.assertEqual(state["last_result"], "same")
        self.assertEqual(len(state["releases"]), 1)
        self.assertEqual(state["releases"][0]["first_seen"], "2026-12-20T14:10:00+08:00")
        self.assertEqual(state["releases"][0]["last_seen"], "2026-12-20T15:00:00+08:00")

    def test_new_release_becomes_current_and_older_is_retained(self):
        self.monitor.refresh()
        self.reader.results.append(record("6.3", "v4860.swf", "b"))
        state = self.monitor.refresh()
        self.assertEqual(state["last_result"], "changed")
        self.assertEqual([row["release_version"] for row in state["releases"]], ["48.6", "48.5"])
        self.assertEqual([row["official_version"] for row in state["releases"]], ["48.6", "48.5"])
        self.assertEqual([row["gamedata_version"] for row in state["releases"]], ["6.3", "6.3"])
        self.assertEqual(state["current"]["swf_sha256"], "b" * 64)

    def test_new_swf_release_is_detected_even_when_gamedata_constant_is_unchanged(self):
        self.monitor.refresh()
        self.reader.results.append(record("6.3", "v4851.swf", "c"))
        state = self.monitor.refresh()
        self.assertEqual(state["last_result"], "changed")
        self.assertEqual(state["current"]["release_version"], "48.51")
        self.assertEqual(state["current"]["gamedata_version"], "6.3")

    def test_error_keeps_last_confirmed_release_and_never_leaks_exception_text(self):
        self.monitor.refresh()
        before = self.monitor.snapshot()
        self.reader.results.extend([ReleaseError("官方公开页面暂时无法连接"), RuntimeError("token=secret upstream")])
        first = self.monitor.refresh()
        self.assertEqual(first["current"], before["current"])
        self.assertEqual(first["releases"], before["releases"])
        self.assertEqual(first["last_result"], "error")
        second = self.monitor.refresh()
        self.assertNotIn("secret", second["last_error"])
        self.assertEqual(len(second["releases"]), 1)

    def test_incomplete_or_bad_digest_record_is_rejected(self):
        bad_alias = {**record(), "official_version": "6.3"}
        mismatched = {**record(), "release_version": "49.0", "official_version": "49.0"}
        for bad in ({"official_version": ""}, {**record(), "swf_sha256": "123"},
                    {**record(), "swf_sha256": "G" * 64}, bad_alias, mismatched,
                    {k: v for k, v in record().items() if k != "release_version"}):
            self.reader.results[:] = [bad]
            state = self.monitor.refresh()
            self.assertEqual(state["last_result"], "error")
            self.assertIsNone(state["current"])

    def test_bad_local_json_is_ignored_and_not_mistaken_for_release(self):
        for raw in ("", "null", "[]", "{bad", json.dumps({"schema": 1, "releases": {}, "last_result": "same"})):
            self.monitor.path.write_text(raw, encoding="utf-8")
            state = GameReleaseMonitor(self.root, reader=self.reader).snapshot()
            self.assertIsNone(state["current"])
            self.assertEqual(state["last_result"], "never")

    def test_history_is_bounded_to_fifty_actual_observations(self):
        self.reader.results[:] = []
        for index in range(52):
            self.reader.results.append(record(f"6.{index}", f"v{4800+index}.swf", format(index + 1, "064x")))
            self.monitor.refresh()
        state = self.monitor.snapshot()
        self.assertEqual(len(state["releases"]), 50)
        self.assertEqual(state["releases"][0]["release_version"], "48.51")
        self.assertEqual(state["releases"][-1]["release_version"], "48.02")
        self.assertEqual(state["releases"][0]["gamedata_version"], "6.51")
        self.assertEqual(state["releases"][-1]["gamedata_version"], "6.2")

    def test_legacy_gamedata_label_is_migrated_from_recorded_swf_without_new_observation(self):
        legacy = {k: v for k, v in record().items() if k not in {
            "release_version", "release_label", "release_code", "gamedata_version", "version_scheme"}}
        legacy["official_version"] = "6.3"
        legacy["first_seen"] = legacy["observed_at"]
        legacy["last_seen"] = legacy["observed_at"]
        legacy_state = {"schema": 1, "current": copy.deepcopy(legacy), "releases": [copy.deepcopy(legacy)],
                        "last_attempt_at": legacy["observed_at"], "last_success_at": legacy["observed_at"],
                        "last_result": "baseline", "last_error": ""}
        self.monitor.path.write_text(json.dumps(legacy_state, ensure_ascii=False), encoding="utf-8")
        upgraded_monitor = GameReleaseMonitor(self.root, reader=self.reader)
        migrated = upgraded_monitor.snapshot()
        self.assertEqual(migrated["schema"], RELEASE_SCHEMA)
        for row in (migrated["current"], migrated["releases"][0]):
            self.assertEqual(row["release_version"], "48.5")
            self.assertEqual(row["official_version"], "48.5")
            self.assertEqual(row["gamedata_version"], "6.3")
            self.assertEqual(row["version_literal"], "v 6.3")
            self.assertEqual(row["swf_file"], "v4850.swf")
            self.assertEqual(row["observed_at"], "2026-12-20T14:10:00+08:00")
        self.reader.results.append(record(when="2026-12-20T15:00:00+08:00"))
        refreshed = upgraded_monitor.refresh()
        self.assertEqual(refreshed["last_result"], "same")
        self.assertEqual(len(refreshed["releases"]), 1)
        self.assertEqual(refreshed["releases"][0]["first_seen"], "2026-12-20T14:10:00+08:00")
        self.assertEqual(refreshed["releases"][0]["release_version"], "48.5")
        persisted = json.loads(upgraded_monitor.path.read_text(encoding="utf-8"))
        self.assertEqual(persisted["schema"], RELEASE_SCHEMA)
        self.assertEqual(persisted["current"]["gamedata_version"], "6.3")


class ActivityRadarTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-radar-")
        self.addCleanup(self.tmp.cleanup)
        self.core = Path(self.tmp.name)
        self.now = datetime(2026, 12, 20, 12, 0, tzinfo=BEIJING)  # Sunday
        self.folder = self.core / "cg_config_out_cg1_20261220_1"
        self.folder.mkdir()
        for name in ("Pet", "Shop", "Dungeon", "Prop"):
            (self.folder / (name + ".json")).write_text("{}", encoding="utf-8")
        self.rows = {
            "1": {"id": 1001, "name": "今日开放活动", "shelfTime": "2026/12/20-00:00:00", "underTime": "2026/12/21-23:59:59", "weekDay": "0;1;2;3;4;5;6"},
            "2": {"id": 1002, "name": "<b>明日开始</b>", "shelfTime": "2026/12/21-00:00:00", "underTime": "2026/12/22-23:59:59"},
            "3": {"id": 1003, "name": "已结束", "shelfTime": "2026/12/01-00:00:00", "underTime": "2026/12/19-23:59:59"},
            "4": {"id": 1004, "name": "永久占位", "shelfTime": "2020/01/01-00:00:00", "underTime": "2120/01/01-00:00:00"},
            "5": {"id": 1005, "name": "仅周一开放", "shelfTime": "2026/12/19-00:00:00", "underTime": "2026/12/22-00:00:00", "weekDay": "1"},
            "6": {"id": "bad id", "name": "编号异常", "shelfTime": "2026/12/19-00:00:00", "underTime": "2026/12/22-00:00:00"},
            "7": {"id": 1007, "name": "password=should-not-display", "shelfTime": "2026/12/19-00:00:00", "underTime": "2026/12/22-00:00:00"},
            "8": {"id": 1008, "name": "日期倒置", "shelfTime": "2026/12/22-00:00:00", "underTime": "2026/12/19-00:00:00"},
            "9": "not a row",
        }
        self.write_rows()

    def write_rows(self):
        (self.folder / "Activity.json").write_text(json.dumps(self.rows, ensure_ascii=False), encoding="utf-8")

    def test_filters_permanent_expired_invalid_and_weekday_closed_entries(self):
        result = activity_radar(now=lambda: self.now, core_dir=self.core)
        self.assertEqual(result["error"], "")
        self.assertEqual(result["version"], "cg1_20261220_1")
        self.assertEqual((result["open_count"], result["upcoming_count"]), (1, 1))
        rows = {row["id"]: row for row in result["activities"]}
        self.assertEqual(set(rows), {"1001", "1002", "1005"})
        self.assertEqual(rows["1001"]["status"], "open")
        self.assertEqual(rows["1002"]["status"], "upcoming")
        self.assertEqual(rows["1002"]["name"], "明日开始")
        self.assertEqual(rows["1005"]["status"], "weekday_closed")
        self.assertNotIn("password", json.dumps(result, ensure_ascii=False))
        self.assertEqual(result["activities"][0]["id"], "1001")
        self.assertIn("不代表账号资格", result["notice"])

    def test_newest_complete_table_wins_and_future_or_incomplete_versions_are_ignored(self):
        newer = self.core / "cg_config_out_cg1_20261221_1"
        newer.mkdir()
        for name in ("Pet", "Shop", "Dungeon", "Prop"):
            (newer / (name + ".json")).write_text("{}", encoding="utf-8")
        (newer / "Activity.json").write_text('{"x":{"name":"明天表","id":1,"shelfTime":"2026/12/20-00:00:00","underTime":"2026/12/21-00:00:00"}}', encoding="utf-8")
        # A future-dated cache is not evidence that it applies today.
        future = self.core / "cg_config_out_cg1_20261225_1"
        future.mkdir()
        result = activity_radar(now=lambda: self.now, core_dir=self.core)
        self.assertEqual(result["version"], "cg1_20261220_1")

    def test_missing_or_malformed_official_table_returns_safe_error(self):
        (self.folder / "Activity.json").write_text("{not-json", encoding="utf-8")
        result = activity_radar(now=lambda: self.now, core_dir=self.core)
        self.assertIn("官方限时活动表暂时无法读取", result["error"])
        self.assertEqual(result["activities"], [])
        self.assertEqual((result["open_count"], result["upcoming_count"]), (0, 0))
        empty = activity_radar(now=lambda: self.now, core_dir=self.core / "absent")
        self.assertIn("还没有完整的官方配置表", empty["error"])
        self.assertEqual(empty["activities"], [])


class ReleaseIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-release-api-")
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)
        self.reader = SequenceReader([record()])
        self.reader.results_final = record()
        self.wb = Workbench(self.data)
        self.wb.release_monitor = GameReleaseMonitor(self.data, reader=self.reader)

    def test_bootstrap_exposes_monitor_local_config_and_radar_without_network(self):
        state = self.wb.bootstrap()["game_release"]
        self.assertEqual(state["monitor"]["last_result"], "never")
        self.assertEqual(self.reader.calls, 0)
        self.assertIn("radar", state)
        self.assertIn("notice", state["radar"])
        self.assertIn("local_config", state)
        self.assertIsNone(state["last_config_sync"])
        ledger = state["activity_ledger"]
        self.assertEqual((ledger["status"], ledger["stored"], ledger["current"]["total_limited"] > 1000),
                         ("baseline", 1, True))
        self.assertNotIn("activities", ledger["current"])
        self.assertIn("不代表账号资格", ledger["notice"])
        self.assertTrue((self.data / "game-activity-ledger.json").is_file())

    def test_refresh_public_monitor_and_config_actions_return_fresh_bootstrap(self):
        state = self.wb.refresh_game_release()
        self.assertEqual(state["game_release"]["monitor"]["current"]["release_version"], "48.5")
        self.assertEqual(state["game_release"]["monitor"]["current"]["gamedata_version"], "6.3")
        self.assertEqual(self.reader.calls, 1)
        with patch("lanyue.updater.sync_config", return_value={"ok": True, "version": "cg1_test", "tables": 54}) as sync:
            state = self.wb.sync_game_config()
            sync.assert_called_once_with()
        self.assertEqual(state["game_release"]["last_config_sync"]["version"], "cg1_test")
        self.assertEqual(state["game_release"]["monitor"]["current"]["release_version"], "48.5")


class ReleaseHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lanyue-release-http-")
        self.server = create_server(host="127.0.0.1", port=0, data_dir=self.tmp.name)
        self.reader = SequenceReader([])
        self.reader.results_final = record()
        self.server.workbench.release_monitor = GameReleaseMonitor(self.tmp.name, reader=self.reader)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def call(self, method, path, body=None):
        raw = None if body is None else json.dumps(body).encode()
        request = Request(self.base + path, data=raw, method=method, headers={"Content-Type": "application/json"} if raw is not None else {})
        with urlopen(request, timeout=3) as response:
            return response.status, json.loads(response.read())

    def test_only_post_refresh_mutates_and_returns_full_bootstrap(self):
        status, initial = self.call("GET", "/api/bootstrap")
        self.assertEqual(status, 200)
        self.assertEqual(initial["game_release"]["monitor"]["last_result"], "never")
        self.assertEqual(self.reader.calls, 0)
        with self.assertRaises(HTTPError) as caught:
            self.call("GET", "/api/game-release/refresh")
        self.assertEqual(caught.exception.code, 404)
        self.assertEqual(self.reader.calls, 0)
        status, updated = self.call("POST", "/api/game-release/refresh", {})
        self.assertEqual(status, 200)
        self.assertEqual(updated["game_release"]["monitor"]["current"]["release_version"], "48.5")
        self.assertEqual(updated["game_release"]["monitor"]["current"]["gamedata_version"], "6.3")
        self.assertEqual(updated["version"], "1.0")
        self.assertEqual(self.reader.calls, 1)
        _, persisted = self.call("GET", "/api/bootstrap")
        self.assertEqual(persisted["game_release"]["monitor"]["last_result"], "baseline")

    def test_manual_config_sync_route_uses_public_updater_and_returns_result(self):
        with patch("lanyue.updater.sync_config", return_value={"ok": True, "updated": True, "version": "cg1_fixture"}):
            status, updated = self.call("POST", "/api/game-release/sync-config", {})
        self.assertEqual(status, 200)
        self.assertTrue(updated["game_release"]["last_config_sync"]["updated"])
        self.assertEqual(self.reader.calls, 0)

    def test_release_page_is_local_and_wired_to_both_actions(self):
        with urlopen(self.base + "/app.js", timeout=3) as response:
            script = response.read().decode("utf-8")
        with urlopen(self.base + "/styles.css", timeout=3) as response:
            style = response.read().decode("utf-8")
        for marker in ("function renderReleasePage()", "版本与限时活动", "data-action=\"release-refresh\"",
                       "data-action=\"release-sync-config\"", "/api/game-release/refresh", "/api/game-release/sync-config",
                       "官方游戏发布号", "releaseInfo.release_version", "releaseInfo.gamedata_version", "版本化游戏文件"):
            self.assertIn(marker, script)
        for marker in (".release-hero", ".release-activity-list", ".release-history-row"):
            self.assertIn(marker, style)


if __name__ == "__main__":
    unittest.main()
