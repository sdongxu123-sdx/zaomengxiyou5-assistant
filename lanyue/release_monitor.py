"""Official game-release and limited-activity radar for Lanyue.

This module only reads public 4399 pages and official configuration tables.
It never imports an account, game socket, cookie jar or write routine.  An
official table entry proves what the downloaded game data says, not that the
current server or character is eligible for an activity.
"""
from __future__ import annotations

import copy
import hashlib
import json
import lzma
import os
import re
import threading
import zlib
from decimal import Decimal, InvalidOperation
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

BEIJING = timezone(timedelta(hours=8))
ENTRY_URL = "https://www.4399.com/flash/zmhj.htm?g=5"
ALLOWED_HOSTS = frozenset({"www.4399.com", "sda.4399.com"})
MAX_HTML_BYTES = 4 * 1024 * 1024
MAX_SWF_BYTES = 8 * 1024 * 1024
MAX_SWF_EXPANDED = 32 * 1024 * 1024
MAX_RELEASES = 50
MONITOR_FILE = "game-release-monitor.json"
RELEASE_SCHEMA = 2
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) LanyueReleaseReader/1.0"


class ReleaseError(RuntimeError):
    """A public source was unavailable or no longer had the expected shape."""


def _now(clock=None):
    value = clock() if clock else datetime.now(BEIJING)
    if value.tzinfo is None:
        value = value.replace(tzinfo=BEIJING)
    return value.astimezone(BEIJING)


def _stamp(value):
    return value.isoformat(timespec="seconds")


def _checked_url(url, role):
    if not isinstance(url, str) or len(url) > 500 or any(ch in url for ch in "\r\n\t\\ "):
        raise ReleaseError("官方资源地址格式异常")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS or
            parsed.username is not None or parsed.password is not None or parsed.port not in (None, 443)):
        raise ReleaseError("官方资源跳转到了不在白名单中的地址")
    if role == "loader" and not re.fullmatch(
            r"/4399swf/upload_swf/ftp\d+/[A-Za-z0-9_]+/\d{8}/\d+/v\d+[a-z]{0,2}\.htm", parsed.path):
        raise ReleaseError("官方入口没有指向预期的游戏加载页")
    if role == "swf" and not re.fullmatch(r"/.+?/v\d+[a-z]{0,2}\.swf", parsed.path):
        raise ReleaseError("官方加载页没有指向预期的游戏 SWF")
    return url


def parse_entry(document):
    """Read only the canonical 4399 game #5 loader advertised by its entry page."""
    if isinstance(document, bytes):
        document = document.decode("gb18030", "ignore")
    if not isinstance(document, str) or len(document) > MAX_HTML_BYTES:
        raise ReleaseError("官方入口页面格式异常")
    match = re.search(r"game_url_arr\s*\[\s*5\s*\]\s*=\s*['\"]([^'\"]+)['\"]", document)
    if not match:
        raise ReleaseError("官方入口页面未找到游戏 5 的加载入口")
    return _checked_url(match.group(1), "loader")


def parse_loader(document, loader_url):
    """Resolve the versioned SWF named by an already-vetted loader page."""
    loader_url = _checked_url(loader_url, "loader")
    if isinstance(document, bytes):
        document = document.decode("gb18030", "ignore")
    if not isinstance(document, str) or len(document) > MAX_HTML_BYTES:
        raise ReleaseError("官方游戏加载页格式异常")
    match = None
    for tag in re.finditer(r"<param\b[^>]*>", document, re.IGNORECASE):
        if re.search(r"\bname\s*=\s*['\"]movie['\"]", tag.group(0), re.IGNORECASE):
            match = re.search(r"\bvalue\s*=\s*['\"]([^'\"]+)['\"]", tag.group(0), re.IGNORECASE)
            if match:
                break
    if not match:
        match = re.search(r"<embed\b[^>]*\bsrc\s*=\s*['\"]([^'\"]+\.swf)['\"]", document, re.IGNORECASE)
    if not match:
        raise ReleaseError("官方游戏加载页未找到版本化 SWF")
    name = match.group(1)
    if not re.fullmatch(r"v\d+[a-z]{0,2}\.swf", name):
        raise ReleaseError("官方游戏 SWF 文件名异常")
    parent = loader_url.rsplit("/", 1)[0]
    return _checked_url(parent + "/" + name, "swf")


def decode_swf(raw):
    """Expand an FWS/CWS/ZWS container without executing any ActionScript."""
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 8 or len(raw) > MAX_SWF_BYTES:
        raise ReleaseError("官方游戏 SWF 大小或文件头异常")
    raw = bytes(raw)
    signature = raw[:3]
    try:
        if signature == b"ZWS":
            if len(raw) < 17 or int.from_bytes(raw[8:12], "little") != len(raw) - 17:
                raise ReleaseError("官方 LZMA SWF 压缩长度不一致")
            prop = raw[12:17]
            first = prop[0]
            pb, remainder = divmod(first, 45)
            lp, lc = divmod(remainder, 9)
            dict_size = int.from_bytes(prop[1:5], "little")
            if pb > 4 or lp > 4 or lc > 8 or dict_size < 4096 or dict_size > (64 * 1024 * 1024):
                raise ReleaseError("官方 LZMA SWF 属性超出支持范围")
            decoder = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=[{
                "id": lzma.FILTER_LZMA1, "dict_size": dict_size, "lc": lc, "lp": lp, "pb": pb,
            }])
            body = decoder.decompress(raw[17:], max_length=MAX_SWF_EXPANDED + 1)
            if len(body) > MAX_SWF_EXPANDED or not decoder.eof or decoder.unused_data:
                raise ReleaseError("官方 LZMA SWF 展开结果异常")
            return body
        if signature == b"CWS":
            decoder = zlib.decompressobj()
            body = decoder.decompress(raw[8:], MAX_SWF_EXPANDED + 1)
            if len(body) > MAX_SWF_EXPANDED or not decoder.eof or decoder.unused_data:
                raise ReleaseError("官方压缩 SWF 展开结果异常")
            return body
        if signature == b"FWS":
            if len(raw) - 8 > MAX_SWF_EXPANDED:
                raise ReleaseError("官方 SWF 超出大小限制")
            return raw[8:]
    except ReleaseError:
        raise
    except (lzma.LZMAError, zlib.error, ValueError, MemoryError) as exc:
        raise ReleaseError("官方 SWF 容器无法安全展开") from exc
    raise ReleaseError("官方游戏文件不是受支持的 SWF 容器")


def parse_release_version(swf_file):
    """Read the player-facing release from the official versioned SWF filename.

    The official loader points at names such as ``v4850.swf``.  Its filename
    version is 48.50, displayed to players as v48.5.  This is a distinct value
    from the SWF's embedded GameData development constant (``v 6.3``).
    """
    match = re.fullmatch(r"v(\d{3,8})[a-z]{0,2}\.swf", swf_file) if isinstance(swf_file, str) else None
    if not match or match.group(1).startswith("0"):
        raise ReleaseError("官方游戏文件名中没有可识别的发布版本号")
    try:
        numeric = Decimal(int(match.group(1))) / Decimal(100)
        literal = format(numeric, "f")
    except (InvalidOperation, ValueError) as exc:
        raise ReleaseError("官方游戏文件名中的发布版本号无法解析") from exc
    if "." in literal:
        literal = literal.rstrip("0").rstrip(".")
    if not literal or "." in literal and len(literal.split(".", 1)[1]) > 4:
        raise ReleaseError("官方游戏发布版本号格式异常")
    return {"release_version": literal, "release_label": "v" + literal, "release_code": match.group(1)}


def extract_gamedata_version(expanded):
    """Read the embedded GameData constant; it is not the public release number."""
    if not isinstance(expanded, bytes) or not 16 <= len(expanded) <= MAX_SWF_EXPANDED:
        raise ReleaseError("展开后的官方游戏数据大小异常")
    if b"_gameVersion" not in expanded:
        raise ReleaseError("官方游戏数据未包含预期的版本字段")
    tokens = re.findall(rb"[\x20-\x7e]{4,}", expanded)
    versions = sorted({token.decode("ascii") for token in tokens
                       if re.fullmatch(rb"v \d+(?:\.\d+){1,3}", token)})
    if len(versions) != 1:
        raise ReleaseError("官方游戏数据未能唯一识别版本号")
    literal = versions[0]
    return {"gamedata_version": literal[1:].strip(), "version_literal": literal}


class OfficialReleaseReader:
    """Bounded GET-only reader for the public official entry and SWF."""

    def __init__(self, *, clock=None, timeout=22, opener=None):
        self._clock = clock
        self.timeout = timeout
        self._opener = opener or urlopen

    def _get(self, url, limit, role, *, referer=None):
        url = _checked_url(url, role)
        headers_out = {"User-Agent": USER_AGENT, "Accept": "*/*"}
        if referer:
            headers_out["Referer"] = referer
        request = Request(url, headers=headers_out)
        try:
            response = self._opener(request, timeout=self.timeout)
            try:
                final_url = response.geturl() if hasattr(response, "geturl") else url
                _checked_url(final_url, role)
                status = getattr(response, "status", 200)
                if status != 200:
                    raise ReleaseError("官方公开资源没有返回成功状态")
                headers = getattr(response, "headers", {})
                declared = headers.get("Content-Length") if headers else None
                if declared is not None and int(declared) > limit:
                    raise ReleaseError("官方公开资源超出大小限制")
                data = response.read(limit + 1)
                if len(data) > limit:
                    raise ReleaseError("官方公开资源超出大小限制")
                return data, headers or {}
            finally:
                response.close()
        except ReleaseError:
            raise
        except Exception as exc:
            raise ReleaseError("官方公开页面暂时无法连接，请检查网络后重试") from exc

    def read(self):
        entry, _ = self._get(ENTRY_URL, MAX_HTML_BYTES, "entry", referer="https://www.4399.com/")
        loader_url = parse_entry(entry)
        loader, _ = self._get(loader_url, MAX_HTML_BYTES, "loader", referer=ENTRY_URL)
        swf_url = parse_loader(loader, loader_url)
        swf, headers = self._get(swf_url, MAX_SWF_BYTES, "swf", referer=loader_url)
        expanded = decode_swf(swf)
        gamedata = extract_gamedata_version(expanded)
        swf_file = swf_url.rsplit("/", 1)[1]
        release = parse_release_version(swf_file)
        modified = headers.get("Last-Modified") if headers else None
        if not isinstance(modified, str) or len(modified) > 80 or any(ord(c) < 32 for c in modified):
            modified = ""
        return {
            "release_version": release["release_version"],
            "release_label": release["release_label"],
            "release_code": release["release_code"],
            # Kept as an alias for older API consumers; it now has the same
            # player-facing meaning as release_version, never the GameData constant.
            "official_version": release["release_version"],
            "gamedata_version": gamedata["gamedata_version"],
            "version_literal": gamedata["version_literal"],
            "swf_file": swf_file,
            "swf_bytes": len(swf),
            "swf_sha256": hashlib.sha256(swf).hexdigest(),
            "last_modified": modified,
            "entry_url": ENTRY_URL,
            "loader_url": loader_url,
            "swf_url": swf_url,
            "observed_at": _stamp(_now(self._clock)),
            "source": "4399 官方公开入口与版本化 SWF；发布号取官方文件名，GameData 内嵌常量单列",
            "version_scheme": RELEASE_SCHEMA,
        }


class GameReleaseMonitor:
    """Persist which official releases have actually been observed.

    Failures keep the last confirmed snapshot and its history.  Nothing is
    overwritten with inferred, placeholder or locally guessed version data.
    """

    def __init__(self, root, *, reader=None, clock=None):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / MONITOR_FILE
        self._clock = clock
        self._reader = reader or OfficialReleaseReader(clock=clock)
        self._state_lock = threading.RLock()
        self._refresh_lock = threading.Lock()
        self._stop = threading.Event()
        self._worker = None
        self._state = self._load()

    @staticmethod
    def _empty():
        return {"schema": RELEASE_SCHEMA, "current": None, "releases": [], "last_attempt_at": "",
                "last_success_at": "", "last_result": "never", "last_error": ""}

    @staticmethod
    def _upgrade_legacy_record(raw):
        """Interpret an already observed v1 record without a new network read.

        v1 mistakenly stored GameData's ``v 6.3`` constant in official_version.
        The original swf_file was kept alongside it, so the release number can
        be recovered deterministically as v48.5.  No timestamps or observations
        are invented, and the embedded constant is preserved separately.
        """
        if not isinstance(raw, dict):
            return None
        record = copy.deepcopy(raw)
        try:
            release = parse_release_version(record.get("swf_file"))
        except ReleaseError:
            return None
        if record.get("release_version"):
            if record.get("release_version") != release["release_version"]:
                return None
        else:
            gamedata = record.get("gamedata_version") or record.get("official_version")
            if not isinstance(gamedata, str) or not re.fullmatch(r"\d+(?:\.\d+){1,3}", gamedata):
                return None
            record["gamedata_version"] = gamedata
            record["release_version"] = release["release_version"]
            record["release_label"] = release["release_label"]
            record["release_code"] = release["release_code"]
            record["official_version"] = release["release_version"]
            record["version_scheme"] = RELEASE_SCHEMA
        return record

    def _load(self):
        empty = self._empty()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("schema") not in (1, RELEASE_SCHEMA):
                return empty
            result = {key: raw.get(key, value) for key, value in empty.items()}
            if not isinstance(result["releases"], list) or not isinstance(result["last_result"], str):
                return empty
            if result["current"] is not None:
                result["current"] = self._upgrade_legacy_record(result["current"])
                if result["current"] is None:
                    return empty
            releases = []
            for row in result["releases"]:
                upgraded = self._upgrade_legacy_record(row)
                if upgraded is not None:
                    releases.append(upgraded)
            result["releases"] = releases
            result["schema"] = RELEASE_SCHEMA
            return result
        except (OSError, ValueError, TypeError):
            return empty

    def snapshot(self):
        with self._state_lock:
            return copy.deepcopy(self._state)

    def _persist_locked(self):
        temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        temporary.write_text(json.dumps(self._state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, self.path)

    def refresh(self):
        with self._refresh_lock:
            attempt = _stamp(_now(self._clock))
            try:
                record = self._reader.read()
                required = ("release_version", "release_label", "gamedata_version", "version_literal",
                            "swf_file", "swf_sha256", "observed_at")
                if any(not isinstance(record.get(key), str) or not record[key] for key in required):
                    raise ReleaseError("官方版本记录字段不完整")
                if not re.fullmatch(r"[0-9a-f]{64}", record["swf_sha256"]):
                    raise ReleaseError("官方版本记录摘要异常")
                record = copy.deepcopy(record)
                release = parse_release_version(record["swf_file"])
                if record["release_version"] != release["release_version"]:
                    raise ReleaseError("官方发布号与版本化文件名不一致")
                if record.get("official_version", release["release_version"]) != release["release_version"]:
                    raise ReleaseError("官方版本别名字段不一致")
                record["official_version"] = release["release_version"]
                record["version_scheme"] = RELEASE_SCHEMA
            except Exception as exc:
                error = str(exc) if isinstance(exc, ReleaseError) else "官方公开资源检查失败，请稍后重试"
                with self._state_lock:
                    self._state["last_attempt_at"] = attempt
                    self._state["last_result"] = "error"
                    self._state["last_error"] = error[:200]
                    try:
                        self._persist_locked()
                    except OSError:
                        pass
                return self.snapshot()
            with self._state_lock:
                previous = self._state.get("current")
                same = (previous is not None and previous.get("swf_sha256") == record["swf_sha256"]
                        and previous.get("release_version") == record["release_version"])
                releases = self._state["releases"]
                observed = next((row for row in releases if isinstance(row, dict) and
                                 row.get("swf_sha256") == record["swf_sha256"]), None)
                if observed is None:
                    observed = copy.deepcopy(record)
                    observed.update(first_seen=record["observed_at"], last_seen=record["observed_at"])
                    releases.insert(0, observed)
                    del releases[MAX_RELEASES:]
                else:
                    observed.update(record)
                    observed["last_seen"] = record["observed_at"]
                self._state["current"] = record
                self._state["last_attempt_at"] = attempt
                self._state["last_success_at"] = record["observed_at"]
                self._state["last_result"] = "same" if same else ("changed" if previous else "baseline")
                self._state["last_error"] = ""
                self._persist_locked()
                return copy.deepcopy(self._state)

    def start_background(self, interval=6 * 60 * 60, initial_delay=0):
        """Start one daemon refresh loop; tests never start it implicitly."""
        with self._state_lock:
            if self._worker is not None and self._worker.is_alive():
                return self._worker
            self._stop.clear()

            def work():
                if initial_delay and self._stop.wait(initial_delay):
                    return
                while not self._stop.is_set():
                    self.refresh()
                    if self._stop.wait(interval):
                        return

            self._worker = threading.Thread(target=work, name="lanyue-release-monitor", daemon=True)
            self._worker.start()
            return self._worker

    def stop_background(self):
        self._stop.set()
        worker = self._worker
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=2)


def _activity_name(value):
    if not isinstance(value, str):
        return ""
    value = re.sub(r"<[^>]*>", "", value)
    value = re.sub(r"[\x00-\x1f\x7f<>]+", " ", value)
    value = " ".join(value.split())[:40]
    if not value or value == "-1" or re.search(r"(?i)(token|password|cookie)\s*[=:]", value):
        return ""
    return value


def _activity_date(value):
    for pattern in ("%Y/%m/%d-%H:%M:%S", "%Y/%m/%d-%H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(str(value), pattern).replace(tzinfo=BEIJING)
        except (ValueError, TypeError):
            pass
    return None


def activity_radar(now=None, core_dir=None):
    """Summarize bounded official limited-time windows from the newest cg1.

    This is a radar, not an execution whitelist: names may include recharge or
    other non-PvE promotions, and an open table window does not establish that
    this account can claim or play it.
    """
    current = _now(now if callable(now) else (lambda: now)) if now is not None else _now()
    core = Path(core_dir) if core_dir is not None else Path(__file__).resolve().parent.parent / "engine" / "core"
    result = {"observed_at": _stamp(current), "source": "", "version": "", "activities": [],
              "open_count": 0, "upcoming_count": 0, "error": "", "notice": "官方本地配置表的日期雷达，不代表账号资格或已到账"}
    try:
        folders = []
        today = current.strftime("%Y%m%d")
        for folder in core.glob("cg_config_out_cg1_*"):
            match = re.fullmatch(r"cg_config_out_cg1_(\d{8})_(\d+)", folder.name)
            if match and folder.is_dir() and match.group(1) <= today and all(
                    (folder / (name + ".json")).is_file() for name in ("Pet", "Shop", "Dungeon", "Activity", "Prop")):
                folders.append((match.group(1), int(match.group(2)), folder))
        if not folders:
            result["error"] = "还没有完整的官方配置表；等待自动更新后可重试。"
            return result
        folder = max(folders)[-1]
        result["source"] = folder.name
        result["version"] = folder.name.removeprefix("cg_config_out_")
        raw = json.loads((folder / "Activity.json").read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            raise ValueError("activity table")
        limited = []
        for row in raw.values():
            if not isinstance(row, dict):
                continue
            name = _activity_name(row.get("name"))
            start, end = _activity_date(row.get("shelfTime")), _activity_date(row.get("underTime"))
            if not name or start is None or end is None or start > end:
                continue
            # Placeholder permanent entries use years 2115+, 2117+, 2119+, etc.
            if end.year >= 2100:
                continue
            if end < current:
                continue
            status = "open" if start <= current <= end else "upcoming"
            weekdays = sorted({int(part) for part in str(row.get("weekDay", "0;1;2;3;4;5;6")).split(";")
                               if re.fullmatch(r"[0-6]", part.strip())})
            if status == "open" and weekdays and ((current.weekday() + 1) % 7) not in weekdays:
                status = "weekday_closed"
            raw_id = str(row.get("id", ""))
            if not re.fullmatch(r"[0-9]{1,20}", raw_id):
                continue
            limited.append({"id": raw_id, "name": name, "status": status,
                            "start": _stamp(start), "end": _stamp(end), "weekdays": weekdays})
        limited.sort(key=lambda row: (0 if row["status"] == "open" else 1, row["end"] if row["status"] == "open" else row["start"], row["name"]))
        result["open_count"] = sum(row["status"] == "open" for row in limited)
        result["upcoming_count"] = sum(row["status"] == "upcoming" for row in limited)
        try:
            from .activity_intel import PRODUCT_ACTIVITY_RULES, annotate_activities
            annotated, linked_count, unreviewed_count, coverage_errors = annotate_activities(limited, folder)
        except Exception:
            from .activity_intel import PRODUCT_ACTIVITY_RULES, _unknown_annotations
            annotated = _unknown_annotations(limited)
            linked_count = unreviewed_count = 0
            coverage_errors = ["mapping_unavailable"]
        result["activities"] = annotated[:80]
        result["linked_count"] = linked_count
        result["unreviewed_count"] = unreviewed_count
        result["coverage_rule_count"] = len(PRODUCT_ACTIVITY_RULES)
        result["coverage_errors"] = coverage_errors
    except Exception as exc:
        result["error"] = "官方限时活动表暂时无法读取：" + ("" if isinstance(exc, (OSError, ValueError, TypeError)) else type(exc).__name__)
        result["activities"] = []
        result["open_count"] = result["upcoming_count"] = 0
    return result
