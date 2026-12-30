# -*- coding: utf-8 -*-
"""接口原始回包落盘：把游戏服返回的完整数据原样追加到本地文件。

两条独立通道：
- 全量：环境变量 ZM5_RAW_LOG=1（Web 界面「原始回包落盘」注入子进程），
  写 logs/接口回包_YYYYMMDD.log。
- 斗神：环境变量 ZM5_PVP_RAW_LOG=1 或 raw_capture.set_pvp_enabled(True)
  （斗神脚本 --raw-log 注入），写 logs/斗神回包_YYYYMMDD.log。
  连接对象带 raw_tag="pvp" 属性时其收发数据走这条通道。

文件与运行日志同目录、一天一个、只追加。
每行一条 JSON（ensure_ascii=False 保留中文原文）：
    [HH:MM:SS.mmm] -> route {请求参数}
    [HH:MM:SS.mmm] <- route {服务器完整回包}
    [HH:MM:SS.mmm] push route {服务端推送体}

注意：文件里是完整存档数据（掉落、背包、面板数值），勿外发。
写盘失败只静默关闭自己，绝不影响任务执行。
"""
import json
import os
import threading
import time

from runtime_paths import LOGS_DIR


_SENSITIVE_KEYS = ("token", "ticket", "sid")

# 通道 -> (开关环境变量, 文件名前缀)
_CHANNELS = {
    "raw": ("ZM5_RAW_LOG", "接口回包_"),
    "pvp": ("ZM5_PVP_RAW_LOG", "斗神回包_"),
}

_locks = {key: threading.Lock() for key in _CHANNELS}
_days = {}
_paths = {}
_streams = {}
# 环境变量之外的进程内开关（斗神 CLI --raw-log 用），None=按环境变量判定
_pvp_enabled = None
# 单场日志：斗神通道内容同时落 logs/斗神/<场名>.log（None=关闭）
_pvp_match = None
_match_lock = threading.Lock()
_match_name = None
_match_stream = None


def enabled(channel="raw"):
    if channel == "pvp":
        if _pvp_enabled is not None:
            return _pvp_enabled
        value = os.environ.get(_CHANNELS["pvp"][0], "")
    else:
        value = os.environ.get(_CHANNELS["raw"][0], "")
    return str(value).strip().lower() in ("1", "on", "true", "yes")


def set_pvp_enabled(value):
    """进程内开关斗神通道（任务结束时记得关回，避免长连接复用误记）。"""
    global _pvp_enabled
    _pvp_enabled = bool(value)


def set_pvp_match(name):
    """开启/切换单场日志：斗神通道内容同时写 logs/斗神/<name>.log。

    传 None 关闭并关闭句柄。场名建议 时间_对手名，重复场名追加写。
    """
    global _pvp_match, _match_name, _match_stream
    with _match_lock:
        _pvp_match = name or None
        if _pvp_match is None and _match_stream is not None:
            try:
                _match_stream.close()
            except OSError:
                pass
            _match_stream = None
            _match_name = None


def _open_match_stream():
    """单场日志句柄：写 logs/斗神/ 目录，场名变化时换文件。"""
    global _match_name, _match_stream
    name = _pvp_match
    if _match_name == name and _match_stream is not None:
        return _match_stream
    try:
        folder = os.path.join(LOGS_DIR, "斗神")
        os.makedirs(folder, exist_ok=True)
        safe = "".join(c for c in str(name) if c not in '\\/:*?"<>|').strip()
        _match_stream = open(os.path.join(folder, (safe or "match") + ".log"),
                             "a", encoding="utf-8")
        _match_name = name
        return _match_stream
    except OSError:
        _match_stream = None
        return None


def _sanitize(value):
    if isinstance(value, dict):
        return {k: ("***" if str(k).lower() in _SENSITIVE_KEYS else _sanitize(v))
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize(v) for v in value]
    return value


def _open_stream(channel):
    """进程内每通道只开一个句柄追加写，跨天换文件。"""
    global _days, _paths, _streams
    day = time.strftime("%Y%m%d")
    if _days.get(channel) == day and _streams.get(channel) is not None:
        return _streams[channel]
    try:
        os.makedirs(LOGS_DIR, exist_ok=True)
        path = os.path.join(LOGS_DIR, _CHANNELS[channel][1] + day + ".log")
        _streams[channel] = open(path, "a", encoding="utf-8")
        _days[channel] = day
        _paths[channel] = path
        return _streams[channel]
    except OSError:
        _streams[channel] = None
        return None


def record(kind, route, payload, tag=None):
    """kind: '->' 请求、'notify' 无回包通知、'<-' 回包、'push' 服务端推送。

    tag='pvp'（连接带 raw_tag="pvp"）走斗神通道，其余走全量通道。
    """
    channel = "pvp" if tag == "pvp" else "raw"
    if not enabled(channel):
        return
    try:
        body = json.dumps(_sanitize(payload), ensure_ascii=False,
                          separators=(",", ":"))
        now = time.time()
        stamp = "%s.%03d" % (time.strftime("%H:%M:%S", time.localtime(now)),
                             int(now * 1000) % 1000)
        line = "[%s] %s %s %s\n" % (stamp, kind, route, body)
        with _locks[channel]:
            stream = _open_stream(channel)
            if stream is not None:
                stream.write(line)
                stream.flush()
            if channel == "pvp" and _pvp_match is not None:
                match_stream = _open_match_stream()
                if match_stream is not None:
                    match_stream.write(line)
                    match_stream.flush()
    except (OSError, ValueError, TypeError):
        pass
