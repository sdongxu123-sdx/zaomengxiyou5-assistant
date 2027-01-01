"""Run the original quick-capture script in an isolated child process.

Only one script name is known here.  Arguments are assembled by petlab.py;
stdout and stderr from the original script are represented as small progress
events, so the HTTP bridge never has to parse mixed raw text and JSON.
"""
import io
import json
import os
from pathlib import Path
import re
import runpy
import sys
import traceback

PREFIX = "@@DSPET@@"
SCRIPTS = {"capture": "pet_catch_filter.py"}
_SENSITIVE = re.compile(r"(?i)(password|passwd|cookie|authorization|bearer|token|密码|凭据|账号)")
_COLOR = re.compile(r"\x1b\[[0-9;]*m")


def _emit(value):
    stream = sys.__stdout__
    stream.write(PREFIX + json.dumps(value, ensure_ascii=False) + "\n")
    stream.flush()


def _clean(value):
    text = _COLOR.sub("", str(value)).replace("\r", " ").replace("\n", " ").strip()
    if not text or _SENSITIVE.search(text):
        return ""
    return text[:180]


def _reason(exc):
    value = _COLOR.sub("", str(exc)).replace("\r", " ").replace("\n", " ").strip()
    if not value:
        return "原版脚本异常退出"
    if _SENSITIVE.search(value):
        return "原版脚本异常；原因含敏感字段，已隐藏。"
    return value[:160]


class _Capture(io.TextIOBase):
    def __init__(self, kind, previous, pin=""):
        self.kind = kind
        self.previous = previous
        self.pin = pin
        self.buffer = ""
        self.last = ""

    def writable(self):
        return True

    def write(self, value):
        text = str(value)
        self.buffer += text
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            cleaned = _clean(line.replace(self.pin, "[已隐藏]") if self.pin else line)
            if cleaned and cleaned != self.last:
                self.last = cleaned
                _emit({"progress": cleaned})
        return len(text)

    def flush(self):
        if self.buffer:
            cleaned = _clean(self.buffer.replace(self.pin, "[已隐藏]") if self.pin else self.buffer)
            self.buffer = ""
            if cleaned and cleaned != self.last:
                self.last = cleaned
                _emit({"progress": cleaned})


def main():
    raw = sys.stdin.readline()
    try:
        job = json.loads(raw)
    except (ValueError, TypeError):
        _emit({"terminal": {"code": 64, "reason": "运行请求无法解析"}})
        return
    if not isinstance(job, dict) or not {"kind", "argv"} <= set(job) <= {"kind", "argv", "secondary"}:
        _emit({"terminal": {"code": 64, "reason": "运行请求字段异常"}})
        return
    kind, argv = job["kind"], job["argv"]
    pin = job.pop("secondary", "")
    if not isinstance(pin, str) or len(pin)>128:
        _emit({"terminal": {"code": 64, "reason": "二级密码参数异常"}})
        return
    if kind not in SCRIPTS or not isinstance(argv, list) or not all(isinstance(x, str) for x in argv):
        _emit({"terminal": {"code": 64, "reason": "不支持的灵宠操作"}})
        return
    script = Path(__file__).resolve().parents[1] / "engine" / "core" / SCRIPTS[kind]
    if not script.is_file():
        _emit({"terminal": {"code": 66, "reason": "缺少原版灵宠脚本"}})
        return
    sys.argv = [str(script)] + argv
    capture = _Capture(kind, sys.stdout, pin)
    sys.stdout = capture
    sys.stderr = capture
    code, reason = 0, ""
    try:
        runpy.run_path(str(script), run_name="__main__", init_globals={"_LANYUE_SECONDARY": pin})
    except SystemExit as exc:
        if isinstance(exc.code, int) and exc.code != 0:
            code, reason = exc.code, "原版脚本以非零状态退出"
        elif exc.code not in (None, 0):
            value=str(exc.code)
            code, reason = 1, _reason(value.replace(pin, "[已隐藏]") if pin else value)
    except BaseException as exc:
        message = str(exc)
        if message == "游戏二级密码校验失败（502）；放生未确认，已停止抓宠，不重发，请先核对宠物背包。":
            code, reason = 1, message
        else:
            code, reason = 1, _reason(message.replace(pin, "[已隐藏]") if pin else message)
    finally:
        try:
            capture.flush()
        finally:
            sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
        _emit({"terminal": {"code": code, "reason": reason}})


if __name__ == "__main__":
    main()
