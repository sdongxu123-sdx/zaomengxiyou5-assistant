# -*- coding: utf-8 -*-
"""线上配置表同步：解 4399 最新 cg1 配置包，整目录替换本地 tables/game/。

链路（与读版本同源，只读公开页面/资源，不登录，也不发游戏服请求）：
  swf_version.current()                        -> .../1/z54840.swf（旧版 v4780.swf）
  .../1/assets/data/cg1_<日期>_<序号>.swf      -> 按天往前探，取最新一份
  fz 容器解包                                  -> 400+ 张表（Activity / Prop / Dungeon…）
  落地                                         -> <数据目录>/tables/game/（先写临时目录再整体替换）

版本没变时不重复下载；下载或解包失败只报错、不删除上一份可用表。
导入本模块不会联网，刷新由 refresh() / refresh_async() / 界面显式触发。
"""
import io
import json
import lzma
import os
import shutil
import struct
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timedelta, timezone

import os as _os
import sys as _sys
_root = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
if _root not in _sys.path:
    _sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

import swf_version
from runtime_paths import config_path, synced_tables_dir

ZONE = timezone(timedelta(hours=8))
UA = swf_version.USER_AGENT
TIMEOUT = 30.0
# 配置包按版本更新日发，往前探 21 天足够覆盖停更一周以上；序号一般就是 _1。
PROBE_DAYS = 21
PROBE_SERIES = (1, 2)
STATE_FILE = config_path("config_sync.json")

_lock = threading.Lock()
_async = {"running": False, "last": None}


# ---------- fz 容器（cg1_*.swf）解包 ----------

def _u29(data, pos):
    value = data[pos] & 0x7f
    more = data[pos] & 0x80
    pos += 1
    if more:
        value = (value << 7) | (data[pos] & 0x7f)
        more = data[pos] & 0x80
        pos += 1
        if more:
            value = (value << 7) | (data[pos] & 0x7f)
            more = data[pos] & 0x80
            pos += 1
            if more:
                value = (value << 8) | data[pos]
                pos += 1
    return value, pos


class _Reader(object):
    def __init__(self, data, pos=0):
        self.data = data
        self.pos = pos
        self.strs = []

    def string(self):
        head, self.pos = _u29(self.data, self.pos)
        if not head & 1:
            return self.strs[head >> 1]
        size = head >> 1
        text = self.data[self.pos:self.pos + size].decode("utf-8", "replace")
        self.pos += size
        if size:
            self.strs.append(text)
        return text

    def value(self):
        tag = self.data[self.pos]
        self.pos += 1
        if tag in (0x00, 0x01):
            return None
        if tag == 0x02:
            return False
        if tag == 0x03:
            return True
        if tag == 0x04:
            raw, self.pos = _u29(self.data, self.pos)
            return raw - 0x20000000 if raw & 0x10000000 else raw
        if tag == 0x05:
            value = struct.unpack(">d", self.data[self.pos:self.pos + 8])[0]
            self.pos += 8
            return value
        if tag == 0x06:
            return self.string()
        if tag == 0x09:
            head, self.pos = _u29(self.data, self.pos)
            if not head & 1:
                raise ValueError("array ref @%d" % (self.pos - 1))
            return [self.value() for _ in range(head >> 1)]
        if tag == 0x0A:
            self.string()
            return self.fields()
        if tag == 0x0C:
            head, self.pos = _u29(self.data, self.pos)
            if not head & 1:
                raise ValueError("bytearray ref @%d" % (self.pos - 1))
            size = head >> 1
            value = self.data[self.pos:self.pos + size]
            self.pos += size
            return value
        raise ValueError("type 0x%02x @%d" % (tag, self.pos - 1))

    def fields(self):
        out = {}
        while True:
            key = self.string()
            if key == "":
                return out
            out[key] = self.value()


def _unpack_entries(raw):
    reader = _Reader(raw, 3)
    header = reader.fields()
    pos = reader.pos
    entries = []
    while pos < len(raw):
        if raw[pos] != 0x0C:
            raise ValueError("expect blob @%d got 0x%02x" % (pos, raw[pos]))
        pos += 1
        size, pos = _u29(raw, pos)
        size >>= 1
        blob = zlib.decompressobj(-15).decompress(raw[pos:pos + size])
        pos += size
        entries.append(blob)
    return int(header.get("fn") or 0), entries


def _unpack_meta(blob):
    reader = _Reader(blob, 3)
    meta = {}
    while True:
        key = reader.string()
        if key == "":
            break
        if key == "data":
            if blob[reader.pos] != 0x0C:
                raise ValueError("data marker 0x%02x @%d" % (blob[reader.pos], reader.pos))
            reader.pos += 1
            head, reader.pos = _u29(blob, reader.pos)
            size = head >> 1
            meta["data"] = lzma.decompress(blob[reader.pos:reader.pos + size],
                                           format=lzma.FORMAT_ALONE)
            reader.pos += size
        else:
            meta[key] = reader.value()
    return meta


def _parse_table(meta):
    data = meta["data"]
    if meta.get("ver") == 2:
        return _Reader(data, 3).fields()
    try:
        text = zlib.decompress(data).decode("utf-8")
    except (zlib.error, ValueError):
        text = data.decode("utf-8", "replace")
    return json.loads(text)


def extract_tables(raw):
    """cg1 配置包字节 -> {表文件名: 表格数据}；解不出来的条目（如 xml）直接跳过。"""
    _fn, entries = _unpack_entries(raw)
    tables = {}
    for blob in entries:
        try:
            meta = _unpack_meta(blob)
        except (ValueError, lzma.LZMAError):
            continue
        name = str(meta.get("name") or "")
        if not name.lower().endswith(".json"):
            continue
        try:
            tables[name] = _parse_table(meta)
        except (KeyError, IndexError, ValueError, UnicodeDecodeError,
                zlib.error, lzma.LZMAError):
            # 个别表不是 JSON 也不是 fz 表（如 filterworld），没功能读它就跳过
            continue
    return tables


# ---------- 线上探测 / 下载 ----------

def asset_base():
    """z54840.swf（旧版 v4780.swf）所在的 4399 资源目录（同级 assets/data/）。"""
    info = swf_version.current(False)
    if not info.get("ok") or not info.get("swf"):
        raise RuntimeError(info.get("error") or "读不到线上客户端版本")
    return urllib.parse.urljoin(info["swf"], "assets/data/")


def _request(url, method="GET", extra=None):
    headers = {"User-Agent": UA, "Referer": url.rsplit("/", 1)[0] + "/"}
    headers.update(extra or {})
    return urllib.request.Request(url, headers=headers, method=method)


def _exists(url):
    """资源是否存在：优先 HEAD，服务器不支持时用 Range GET 兜底。"""
    try:
        with urllib.request.urlopen(_request(url, "HEAD"), timeout=8) as resp:
            return getattr(resp, "status", 200) < 400
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return False
    except Exception:
        pass
    try:
        with urllib.request.urlopen(_request(url, extra={"Range": "bytes=0-0"}),
                                    timeout=8) as resp:
            return getattr(resp, "status", 200) < 400
    except Exception:
        return False


def _download(url):
    with urllib.request.urlopen(_request(url), timeout=TIMEOUT) as resp:
        return resp.read()


def probe_name(base, days=PROBE_DAYS):
    """按天往前找最新的 cg1_YYYYMMDD_N.swf，返回 (目录名, 文件名)。"""
    today = datetime.now(ZONE).date()
    for delta in range(days + 1):
        tag = (today - timedelta(days=delta)).strftime("%Y%m%d")
        for series in PROBE_SERIES:
            name = "cg1_%s_%d.swf" % (tag, series)
            if _exists(urllib.parse.urljoin(base, name)):
                return "%s_%d" % (tag, series), name
    raise RuntimeError("4399 资源目录里最近 %d 天没有新配置包" % days)


# ---------- 落地 ----------

def _stamp():
    return datetime.now(ZONE).strftime("%Y-%m-%d %H:%M")


def _state():
    try:
        with io.open(STATE_FILE, encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_state(data):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE_FILE)


def status():
    """最近一次同步记录；没同步过返回空字典。"""
    return _state()


def _table_count(directory):
    try:
        return sum(1 for name in os.listdir(directory) if name.lower().endswith(".json"))
    except OSError:
        return 0


def _write_tables(target, tables):
    """先写临时目录再整体替换，写到一半失败不会破坏上一份可用表。"""
    staging = target + ".new"
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging, exist_ok=True)
    for name, table in tables.items():
        with io.open(os.path.join(staging, name), "w", encoding="utf-8", newline="\n") as stream:
            json.dump(table, stream, ensure_ascii=False, separators=(",", ":"))
    shutil.rmtree(target, ignore_errors=True)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    try:
        os.rename(staging, target)
    except OSError:
        # 目标目录被占用时退化成逐文件覆盖，至少这批表是完整的
        os.makedirs(target, exist_ok=True)
        for name in os.listdir(staging):
            os.replace(os.path.join(staging, name), os.path.join(target, name))
        shutil.rmtree(staging, ignore_errors=True)


def sync(force=False, days=PROBE_DAYS):
    """下载最新配置包并整目录替换 tables/game/；同版本已同步过时直接复用。"""
    with _lock:
        base = asset_base()
        version, file_name = probe_name(base, days)
        target = synced_tables_dir()
        state = _state()
        if not force and state.get("version") == version and _table_count(target):
            return {"ok": True, "cached": True, "version": version,
                    "tables": state.get("tables"), "path": target,
                    "checkedAt": _stamp()}
        raw = _download(urllib.parse.urljoin(base, file_name))
        tables = extract_tables(raw)
        if not tables:
            raise RuntimeError("%s 里没有解析出可用的配置表" % file_name)
        _write_tables(target, tables)
        result = {"ok": True, "cached": False, "version": version, "file": file_name,
                  "tables": len(tables), "bytes": len(raw), "path": target,
                  "syncedAt": _stamp()}
        _write_state(result)
        return result


def refresh_async(force=False, days=PROBE_DAYS):
    """后台同步（界面点版本胶囊时调用），失败只记状态不抛异常。"""
    if _async["running"]:
        return False

    def run():
        _async["running"] = True
        try:
            _async["last"] = sync(force, days)
        except Exception as exc:
            _async["last"] = {"ok": False, "error": str(exc)[:120]}
        finally:
            _async["running"] = False

    threading.Thread(target=run, name="config-sync", daemon=True).start()
    return True


def main():
    force = "--force" in sys.argv
    try:
        result = sync(force)
    except Exception as exc:
        result = {"ok": False, "error": str(exc)[:120]}
    print(json.dumps(result, ensure_ascii=False,
                     indent=2 if "--json" in sys.argv else None))


if __name__ == "__main__":
    main()
