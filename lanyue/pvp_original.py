"""Isolated worker for the DSH PvP module.

This file only launches the unmodified toolbox PvP scripts.  The web page
cannot supply command names, Python code or environment variables.  Raw
game output can contain account details, so only whitelisted progress
categories (and small counters) leave this process.
"""
from __future__ import annotations

import json
import re
import runpy
import sys
import threading
from pathlib import Path

PREFIX = "@@DSPVP@@"
_EMIT_LOCK=threading.Lock()
SCRIPTS = {
    "world": "world_boss.py",
    "union": "union_boss.py",
    "duel": "pvp_idle.py",
    "brawl": "pet_brawl.py",
}


def _emit(payload):
    with _EMIT_LOCK:
        print(PREFIX + json.dumps(payload, ensure_ascii=True, separators=(",", ":")),
              file=sys.__stdout__, flush=True)


def _counts(text, pattern, count=3):
    match = re.search(pattern, text)
    if not match:
        return None
    return tuple(int(match.group(i)) for i in range(1, count + 1))


def _friendly(kind, line):
    """Return (human progress, terminal reason hint) without echoing a line."""
    if kind in {"world", "union"}:
        if line.startswith(("[世界Boss] 已停止：", "[联盟Boss] 已停止：")):
            detail = line.split("：", 1)[1].strip()
            if detail.startswith("面板估算模型"):
                return "面板估算模型异常，已停止且未改用随机伤害。", detail[:180]
        if "面板估算模型缺少必要数据" in line:
            return "面板估算模型缺少必要数据，本次使用随机期望兜底。", ""
        if "退出回包未确认" in line:
            return "退出回包未确认，未自动重发。", "退出回包未确认，未重发；实际结算请核对。"
        if "结算成功标志未确认" in line:
            return "结算成功标志未确认。", "结算成功标志未确认，实际奖励请核对。"
    if kind == "world":
        if line.startswith("[世界Boss] 结算核对："):
            summary = line.split("：", 1)[1][:160]
            return summary, summary
        if "伤害回包未确认" in line:
            return "伤害上报已停止，未自动重发。", "伤害回包未确认，已停止且未重发。"
        if "已加入" in line:
            return "已加入世界 BOSS 房间，正在按原版策略输出。", ""
        if "自动选择" in line or "面板战力不可用" in line:
            return "正在按面板战力选择目标，随后进入房间。", ""
        if "已达目标" in line:
            return "已达到目标；原版脚本按所选策略继续。", ""
        if "等待超时" in line:
            return "等待结算超时，原版脚本即将退出。", "等待世界 BOSS 结算超时，未确认奖励。"
        if "结算后退出" in line or "次数" in line:
            return "已收到结算相关信息，正在回读挑战次数。", ""
        if "连接已断开" in line or "踢出连接" in line:
            return "连接已断开，原版脚本停止上报。", "连接断开，未确认奖励。"
        if "已计伤害" in line or "共发送" in line:
            return "正在上报伤害并等待本场结算。", ""
    elif kind == "union":
        if "伤害回包未确认" in line:
            return "伤害上报已停止，未自动重发。", "伤害回包未确认，已停止且未重发。"
        if "已入场" in line:
            return "已进入联盟 BOSS，正在按原版策略输出。", ""
        if "等待开战" in line:
            return "已进入联盟 BOSS，等待开战。", ""
        if "已达目标" in line:
            return "已达到目标；原版脚本按所选策略继续。", ""
        if "尚未收到结算推送" in line:
            return "等待结算结束，尚未收到结算推送。", "未收到联盟 BOSS 结算推送，未确认奖励。"
        if "已上报" in line:
            return "正在上报伤害并等待本场结算。", ""
        if "连接已断开" in line or "伤害上报停止" in line:
            return "伤害上报已停止，原版脚本即将退出。", "伤害上报中断，未确认结算。"
        if "结算后退出" in line:
            return "已收到结算相关信息，原版脚本正在退出。", ""
    elif kind == "duel":
        if "今日斗宠币已满" in line:
            return "今日斗宠币额度已满，原版流程停止。", "今日斗宠币额度已满，原版脚本停止匹配。"
        if "真人局进度" in line:
            nums = _counts(line, r"进度\s*(\d+)\s*/\s*(\d+)", 2)
            if nums:
                return "斗神大会：正在处理第 %d / %d 场真人局。" % nums, ""
            return "斗神大会：正在处理下一场真人局。", ""
        if "本场为机器人局" in line:
            return "遇到机器人局；原版脚本按机器人策略处理。", ""
        if "机器人已连续失败" in line or "已匹配" in line:
            return "触发原版停止条件，正在断开并退出。", "达到原版策略停止条件，流程已结束。"
        if "当前连败" in line:
            nums = _counts(line, r"当前连败\s*(\d+)", 1)
            return ("斗神大会：当前连败 %d 场。" % nums[0]) if nums else "斗神大会：已更新连败计数。", ""
        if "投降" in line or "已报" in line or "胜利" in line or "失败" in line:
            return "已提交本场结果，等待原版脚本继续。", ""
    elif kind == "brawl":
        if "今日乱斗币已满" in line:
            return "今日乱斗币额度已满，原版流程停止。", "今日乱斗币额度已满，原版脚本停止匹配。"
        if "已打" in line:
            nums = _counts(line, r"已打\s*(\d+)\s*/\s*(\d+)\s*场，逃跑\s*(\d+)\s*次", 3)
            if nums:
                return "灵宠乱斗：已打 %d / %d 场，逃跑 %d 次。" % nums, ""
            return "灵宠乱斗：已更新场次和逃跑计数。", ""
        if "已完成" in line:
            nums = _counts(line, r"已完成\s*(\d+)\s*场", 1)
            return ("灵宠乱斗：原版计数已完成 %d 场。" % nums[0]) if nums else "灵宠乱斗：原版计数已结束。", ""
        if "达到上限" in line or "按策略停止" in line or "连续逃跑" in line:
            nums = _counts(line, r"连续逃跑\s*(\d+)\s*次", 1)
            hint = ("已连续逃跑 %d 次，达到原版上限。" % nums[0]) if nums else "达到原版策略停止条件，流程已结束。"
            return "触发原版停止条件，正在断开并退出。", hint
        if "断开连接逃跑" in line:
            return "原版脚本已断开逃跑，2 秒后重连。", ""
    return "原版脚本仍在运行，等待下一条进度。", ""


class _Capture:
    def __init__(self, kind):
        self.kind = kind
        self.pending = ""
        self.last = ""
        self.reason = ""

    def write(self, text):
        if not isinstance(text, str):
            return 0
        self.pending += text
        while "\n" in self.pending:
            line, self.pending = self.pending.split("\n", 1)
            friendly, reason = _friendly(self.kind, line.strip())
            if reason:
                self.reason = reason
            if friendly and friendly != self.last:
                self.last = friendly
                _emit({"progress": friendly})
        return len(text)

    def flush(self):
        if self.pending.strip():
            friendly, reason = _friendly(self.kind, self.pending.strip())
            self.pending = ""
            if reason:
                self.reason = reason
            if friendly and friendly != self.last:
                self.last = friendly
                _emit({"progress": friendly})

    def isatty(self):
        return False


def main():
    job = json.loads(sys.stdin.readline())
    kind = job.get("kind")
    argv = job.get("argv")
    if kind not in SCRIPTS or not isinstance(argv, list) or not all(isinstance(x, str) for x in argv):
        _emit({"terminal": {"code": 64, "reason": "无效的原版战斗任务。"}})
        return
    script = Path(__file__).resolve().parents[1] / "engine" / "core" / SCRIPTS[kind]
    # Re-check the script allow-list again immediately before execution.
    if script.name != SCRIPTS[kind] or not script.is_file():
        _emit({"terminal": {"code": 66, "reason": "未找到原版脚本。"}})
        return
    capture = _Capture(kind)
    code = 1
    _emit({"progress": "正在连接游戏服务器并进入原版流程…"})
    try:
        if kind in {"world","union"}:
            try:
                import lanyue_boss_telemetry as telemetry
                telemetry.set_sink(lambda patch:_emit({"telemetry":patch}))
                import lanyue_boss_live_control as live_control
                live_control.set_sink(lambda state:_emit({"live_control":state}))
            except ImportError:
                pass
        sys.argv = [str(script)] + argv
        sys.stdout = capture
        sys.stderr = capture
        try:
            runpy.run_path(str(script), run_name="__main__")
            code = 0
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
        except BaseException:
            code = 1
        capture.flush()
    finally:
        # sys.__stdout__ remains the private protocol pipe, not game output.
        _emit({"terminal": {"code": code, "reason": capture.reason}})


if __name__ == "__main__":
    main()
