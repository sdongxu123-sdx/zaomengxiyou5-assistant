# -*- coding: utf-8 -*-
"""从 4399 游戏页读取线上客户端版本。

链路（2026-12 实测）：
  https://www.4399.com/flash/zmhj.htm?g=5
    -> game_url_arr[5] = .../z54840f.htm   （旧版命名 v4770y.htm，官方 48.4 起改成 z+5 位数字）
    -> 页面内 <param name="movie" value="z54840.swf">
  z54840 -> 取末 4 位 4840 -> 48.40
  （末 4 位前多出的一位是游戏编号 5，v 时代没有这一位，因此统一取末 4 位换算）

只读公开页面，不需要登录，也不发任何游戏服请求。
读到的版本由 game_version.update_local_version() 覆盖进本地记录，
界面与执行子进程共用那份记录，这里只负责探测。
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

from runtime_paths import config_path

GAME_PAGE = "https://www.4399.com/flash/zmhj.htm?g=5"
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
TIMEOUT = 8.0
OK_TTL = 6 * 3600
FAIL_TTL = 5 * 60

_ENTRY_RE = re.compile(r"game_url_arr\s*\[\s*5\s*\]\s*=\s*['\"]([^'\"]+)['\"]")
# 入口页命名：旧 v4770y.htm，新 z54840f.htm（字母前缀 + 数字 + 可选字母后缀）
_ENTRY_FALLBACK_RE = re.compile(r"['\"](https?://[^'\"]*[a-z]\d{4,5}[a-z]?\.htm)['\"]", re.I)
_SWF_RES = (
    re.compile(r"<param[^>]+name=['\"]movie['\"][^>]+value=['\"]([^'\"]+\.swf[^'\"]*)['\"]", re.I),
    re.compile(r"<embed[^>]+src=['\"]([^'\"]+\.swf[^'\"]*)['\"]", re.I),
)
_SWF_VERSION_RE = re.compile(r"[a-z](\d{4,5})[a-z]?\.swf(?:[?#]|$)", re.I)
_PAGE_VERSION_RE = re.compile(r"[a-z](\d{4,5})[a-z]?\.htm(?:[?#]|$)", re.I)

CACHE_FILE = config_path("client_version.json")

_cache = {"at": 0.0, "data": None}
_lock = threading.Lock()


def version_from_swf(name):
    """z54840.swf -> 48.40、v4770.swf -> 47.70；取数字末 4 位换算，格式不符返回 None。"""
    match = _SWF_VERSION_RE.search(name or "")
    if not match:
        return None
    digits = match.group(1)[-4:]
    return digits[:2] + "." + digits[2:]


def current(force=False):
    """返回线上版本信息；失败时 ok=False，调用方继续沿用本地版本记录。"""
    with _lock:
        data = _cache["data"]
        age = time.time() - _cache["at"]
        ttl = OK_TTL if data and data.get("ok") else FAIL_TTL
        if data is not None and not force and age < ttl:
            return dict(data)
    if not force:
        data, at = _read_disk()
        age = time.time() - at
        ttl = OK_TTL if data and data.get("ok") else FAIL_TTL
        if data is not None and age < ttl:
            with _lock:
                _cache["at"] = at
                _cache["data"] = data
            return dict(data)
    try:
        data = _fetch()
    except Exception as exc:
        data = {"ok": False, "error": _error_text(exc)}
    data["checkedAt"] = datetime.now(
        timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    at = time.time()
    with _lock:
        _cache["at"] = at
        _cache["data"] = data
    _write_disk(data, at)
    return dict(data)


def _read_disk():
    """(数据, 写入时间戳)；文件缺失或损坏返回 (None, 0.0)。"""
    try:
        with open(CACHE_FILE, encoding="utf-8") as stream:
            raw = json.load(stream)
        data = raw.get("data")
        at = float(raw.get("at") or 0)
        if isinstance(data, dict) and at > 0:
            return data, at
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None, 0.0


def _write_disk(data, at):
    tmp = CACHE_FILE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as stream:
            json.dump({"at": at, "data": data}, stream, ensure_ascii=False, indent=2)
        os.replace(tmp, CACHE_FILE)
    except OSError:
        pass


def _fetch():
    page = _http_get(GAME_PAGE)
    match = _ENTRY_RE.search(page) or _ENTRY_FALLBACK_RE.search(page)
    if not match:
        raise RuntimeError("4399 游戏页未找到造梦西游5入口")
    game_url = urllib.parse.urljoin(GAME_PAGE, match.group(1))

    swf = None
    try:
        game_html = _http_get(game_url, referer=GAME_PAGE)
    except Exception:
        game_html = ""
    for pattern in _SWF_RES:
        found = pattern.search(game_html)
        if found:
            swf = found.group(1)
            break
    if not swf:
        page_match = _PAGE_VERSION_RE.search(game_url)
        if not page_match:
            raise RuntimeError("游戏页未找到 vXXXX/zXXXXXXX 入口")
        swf = "v%s.swf" % page_match.group(1)

    version = version_from_swf(swf)
    if not version:
        raise RuntimeError("SWF 文件名不是 vXXXX/zXXXXX.swf 格式")
    return {
        "ok": True,
        "version": version,
        "swf": urllib.parse.urljoin(game_url, swf),
        "swfName": swf,
        "gamePage": game_url,
        "source": "4399 游戏页",
    }


def _http_get(url, referer=None):
    headers = {"User-Agent": USER_AGENT}
    if referer:
        headers["Referer"] = referer
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return _decode(response.read())


def _decode(raw):
    match = re.search(rb"charset\s*=\s*['\"]?([\w-]+)", raw[:4096], re.I)
    declared = ""
    if match:
        declared = match.group(1).decode("ascii", "ignore").lower()
    if declared in ("gb2312", "gbk", "gb18030"):
        declared = "gbk"
    for encoding in ([declared] if declared else []) + ["gbk", "utf-8", "latin1"]:
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("latin1")


def _error_text(exc):
    if isinstance(exc, urllib.error.URLError):
        if isinstance(exc.reason, TimeoutError):
            return "访问 4399 页面超时"
        return "网络不可用或 4399 页面无法访问"
    if isinstance(exc, TimeoutError):
        return "访问 4399 页面超时"
    return str(exc)[:120]
