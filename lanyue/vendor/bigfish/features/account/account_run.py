"""账号级执行：读取本账号所有有角色的存档槽，逐槽运行同一份 gui_config。

每个存档使用独立子进程，失败只记录并继续下一个槽位；不会并行登录，存档之间间隔10秒。
子进程输出经管道转发回本进程，账号级运行也能看到每个槽的完整任务日志。
"""
import json
import os
import re
import subprocess
import sys
import time
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
from bootstrap_paths import domain_paths, script_path  # noqa: E402  功能域子目录进 sys.path

from runtime_paths import DATA_DIR, RES_DIR, CONFIG_DIR
import stop_control  # noqa: E402

_ENTER_MARK = re.compile(r"已进入存档槽\s*(\d+)")
SLOT_GAP_SECONDS = 10


def _wait_gap(seconds):
    """存档之间的间隔：收到「做完本项停」就提前结束等待。"""
    deadline = time.time() + seconds
    while time.time() < deadline:
        if stop_control.requested():
            return False
        time.sleep(0.5)
    return True


def _slot_label(row):
    def role_text(role):
        role = role or {}
        if not role.get("name"):
            return ""
        return "%s Lv%s" % (role["name"], role.get("level", "?"))
    parts = [text for text in (role_text(row.get("p1")), role_text(row.get("p2"))) if text]
    return " / ".join(parts) or "无角色"


def main():
    import daily_auto

    try:
        records = daily_auto.account_slot_details()
    except Exception as exc:
        print("[账号执行] 读取存档列表失败：%s" % exc, flush=True)
        return 1
    if not records:
        print("[账号执行] 该账号没有状态为“有角色”的存档槽，已停止。", flush=True)
        return 1

    current = int(daily_auto.RECORD_INDEX)
    raw_filter = os.environ.get("ZM5_SLOT_FILTER", "").strip()
    if raw_filter:
        try:
            picked = json.loads(raw_filter)
            if not isinstance(picked, list):
                raise ValueError
            picked = {int(value) for value in picked}
        except (TypeError, ValueError):
            print("[账号执行] [!] 存档白名单格式不正确，已停止。", flush=True)
            return 1
        if not picked:
            print("[账号执行] [!] 勾选的存档槽为空，已停止。", flush=True)
            return 1
        found = {int(row["index"]) for row in records}
        missing = sorted(picked - found)
        if missing:
            print("[账号执行] [!] 勾选的存档槽 %s 已无角色或不存在，已跳过。"
                  % "、".join(str(slot) for slot in missing), flush=True)
        records = [row for row in records if int(row["index"]) in picked]
        if not records:
            print("[账号执行] [!] 勾选的存档槽均无法执行，已停止。", flush=True)
            return 1
        print("[账号执行] 已按勾选执行 %d 个存档槽，跳过 %d 个有角色的存档槽。"
              % (len(records), len(found - picked)), flush=True)

    ordered = sorted(records, key=lambda row: (row["index"] != current, row["index"]))
    if any(int(row["index"]) == current for row in ordered):
        print("[账号执行] 当前配置槽位 %d 将优先执行。" % current, flush=True)
    print("[账号执行] 将依次执行存档槽：%s" % "、".join(
        "%d(%s)" % (row["index"], _slot_label(row)) for row in ordered), flush=True)

    target = script_path("daily_auto.py")
    base = [sys.executable, "--worker", target] if getattr(sys, "frozen", False) \
        else [sys.executable, "-u", target]
    failures = []
    success = 0
    stopped = False
    remaining = 0
    for position, row in enumerate(ordered):
        if stop_control.requested():
            print("\n[账号执行] 已按「做完本项停」结束：剩余存档槽不再执行。", flush=True)
            stopped = True
            remaining = len(ordered) - position
            break
        slot = int(row["index"])
        print("\n[账号执行] ===== 存档槽 %d | %s | 开始 %s =====" % (
            slot, _slot_label(row), time.strftime("%H:%M:%S")), flush=True)
        env = os.environ.copy()
        env["PYTHONPATH"] = os.pathsep.join(
            [DATA_DIR, CONFIG_DIR, RES_DIR] + domain_paths()
            + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
        env["PYTHONIOENCODING"] = "utf-8"
        env["ZM5_RECORD_INDEX"] = str(slot)
        started = time.time()
        try:
            proc = subprocess.Popen(
                base, cwd=DATA_DIR, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                encoding="utf-8", errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        except Exception as exc:
            print("[账号执行] 存档槽 %d 启动失败：%s" % (slot, exc), flush=True)
            failures.append(slot)
            continue

        entered = None
        for line in proc.stdout:
            line = line.rstrip("\r\n")
            print(line, flush=True)
            match = _ENTER_MARK.search(line)
            if match:
                entered = int(match.group(1))
        code = proc.wait()
        elapsed = time.time() - started

        failed = code != 0
        if entered is None:
            print("[账号执行] [!] 存档槽 %d 未出现“已进入存档槽”标记，无法确认实际进入的存档。"
                  % slot, flush=True)
            failed = True
        elif entered != slot:
            print("[账号执行] [!] 槽位不一致：请求槽位 %d，子进程实际进入槽位 %d；"
                  "该槽任务已终止，请先排查再执行。" % (slot, entered), flush=True)
            failed = True
        print("[账号执行] 存档槽 %d 结束，耗时 %.1f 秒，返回码 %s" % (slot, elapsed, code), flush=True)
        if failed:
            failures.append(slot)
        else:
            success += 1
        if position < len(ordered) - 1:
            print("[账号执行] 存档之间休眠 %d 秒，模拟人手操作..." % SLOT_GAP_SECONDS,
                  flush=True)
            if not _wait_gap(SLOT_GAP_SECONDS):
                print("\n[账号执行] 已按「做完本项停」结束：剩余存档槽不再执行。", flush=True)
                stopped = True
                remaining = len(ordered) - position - 1
                break

    print("\n[账号执行] 完成：成功 %d 个，失败 %d 个%s" % (
        success, len(failures),
        "（槽位 %s）" % "、".join(str(slot) for slot in failures) if failures else ""), flush=True)
    if stopped:
        print("[账号执行] 已按「做完本项停」结束：剩余 %d 个存档槽未执行。" % remaining,
              flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
