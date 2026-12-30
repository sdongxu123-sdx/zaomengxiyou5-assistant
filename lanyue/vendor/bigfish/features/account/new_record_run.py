# -*- coding: utf-8 -*-
"""新号开荒：空存档槽建角色 → 福禄寿 → 主线首通 → 装备进阶 → 到目标等级。

独立于一键日常：只处理「建号 + 冲级」，不领日常/周常奖励。
默认每个账号只开 1 个存档、1 个角色，职业按账号顺序在 2001–2008 轮换。

流程：
  登录（不进档）→ getUserInfo 找第一个空槽 → createRecord 建号 → entry 进档
  → 福禄寿三关免费各打 1 次（寿星＝经验加成）→ 主线逐关首通，每次结算后
  重新进档读 p1.level，顺手把材料已齐的防具/头盔/武器各进阶一次；
  到目标等级停止（默认 20）。批次里勾选「抽神汪」时，到级后只抽当日免费次数。

事件：__NR_RUN__（每个账号的阶段/结果，驱动新号开荒页表格）。
"""
import argparse
import json
import os
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

from pypomelo.endpoints import GATE_IPS, GATE_PORT
from pypomelo.flow import GameLoginFlow
from pypomelo.login4399 import fetch_game_token
from session import PROTO_CACHE_FILE

import account_store
import daily_auto as da
import double11_dog_data as dog_data
import double11_dog_run as dog_run
import gear_advance_run as gar
import main_farm as mf
import main_progress
from runtime_paths import LOGS_DIR

ROLES = (
    (2001, "孙悟空"), (2002, "唐三藏"), (2003, "小龙女"), (2004, "二郎神"),
    (2005, "猪八戒"), (2006, "沙悟净"), (2007, "小白龙"), (2008, "瑶瑶"),
)
ROLE_NAMES = dict(ROLES)
DEFAULT_ROLE = 2008            # 配置里的 isDefault=1（瑶瑶）
TARGET_LEVEL = 20
SAFE_SECONDS = 10
MAX_WORKERS = 8                # 账号级并行上限：每个账号一条独立连接，互不干扰
MAX_ROUNDS = 120
ADVANCE_PARTS = ["armor", "helmet", "weapon"]
ROLE_IDS = tuple(role_id for role_id, _name in ROLES)
_SLOT_LOCK = threading.Lock()
_EMIT_LOCK = threading.Lock()   # 事件行必须整行写出，避免多线程拼行


def log(text):
    print(text, flush=True)


def emit(row):
    # 多线程同时 print 会把两行事件拼成一行，界面解析失败就只能原样落到日志
    line = "__NR_RUN__" + json.dumps(row, ensure_ascii=False) + "\n"
    with _EMIT_LOCK:
        sys.stdout.write(line)
        sys.stdout.flush()


def checked(reply, action):
    if not isinstance(reply, dict) or reply.get("error") or reply.get("code") != 200:
        detail = (reply or {}).get("error") if isinstance(reply, dict) else reply
        raise RuntimeError("%s失败：%s" % (action, detail or (reply or {}).get("code")))
    return reply


# ---------- 登录 / 存档 ----------

def login(account):
    """只登录游戏服，不进档；返回 GameLoginFlow。"""
    cookies = account.get("cookies") or {}
    for key in ("Pauth", "Uauth", "Xauth", "USESSIONID"):
        if not cookies.get(key):
            raise ValueError("账号 Cookie 缺少 " + key)
    token = fetch_game_token(account["uid"], account["username"], cookies)
    last = None
    for gate in GATE_IPS:
        flow = GameLoginFlow(uid=account["uid"], token=token,
                             proto_cache_path=PROTO_CACHE_FILE)
        try:
            host, port = flow.query_entry(gate, GATE_PORT)
            checked(flow.auth(host, port), "游戏服认证")
            return flow
        except Exception as exc:
            last = exc
            flow.disconnect()
    raise RuntimeError("登录游戏服失败：%s" % last)


def records(flow):
    reply = checked(flow.request("connector.roleHandler.getUserInfo", {}), "读取存档列表")
    return (reply.get("user") or reply).get("records") or []


def first_empty_slot(rows):
    for row in rows:
        try:
            if int(row.get("status") or 0) == 0:
                return int(row.get("index"))
        except (TypeError, ValueError):
            continue
    return None


def create_role(flow, slot, role_id):
    reply = checked(flow.request("connector.roleHandler.createRecord", {
        "index": int(slot), "isNewPlayer": True, "roleId1": int(role_id),
    }), "创建角色")
    record = reply.get("record")
    if not isinstance(record, dict):
        raise RuntimeError("服务器没有返回新存档")
    return record


def enter(flow, slot):
    reply = checked(flow.request("connector.entryHandler.entry", {
        "index": int(slot), "userAgent": flow.user_agent}), "进入存档")
    info = reply.get("info")
    if not isinstance(info, dict) or not info.get("uid"):
        raise RuntimeError("存档未创建或缺少角色资料")
    return info


def level_of(info):
    try:
        return int((info.get("p1") or {}).get("level") or 1)
    except (TypeError, ValueError):
        return 1


_NEWBIE_IDS = None


def newbie_task_ids():
    """新手成长任务/新手任务的 id 集合；只用来限定领取范围。"""
    global _NEWBIE_IDS
    if _NEWBIE_IDS is not None:
        return _NEWBIE_IDS
    ids = set()
    from runtime_paths import find_table
    for name in ("GrowthNewPlayerTask.json", "NewPlayerTask.json"):
        try:
            data = json.loads(Path(find_table("game", name)).read_text(encoding="utf-8-sig"))
            ids.update(str(key) for key in data)
        except Exception:
            continue
    _NEWBIE_IDS = ids
    return ids


def claim_newbie_tasks(flow):
    """只领「已完成」且属于新手任务表里的奖励，不接任务、不消耗任何货币。"""
    ids = newbie_task_ids()
    if not ids:
        return 0
    try:
        reply = flow.request("scene.questHandler.getQuestList", {})
    except Exception:
        return 0
    if not isinstance(reply, dict) or reply.get("code") != 200:
        return 0
    count = 0
    for quest in reply.get("quest") or []:
        quest_id = str(quest.get("id"))
        ready = int(quest.get("state", quest.get("status", 0)) or 0) == 2
        if quest_id not in ids or not ready:
            continue
        try:
            result = flow.request("scene.questHandler.commitQuest", {"qId": quest["id"]})
        except Exception:
            continue
        if isinstance(result, dict) and result.get("code") == 200 and not result.get("error"):
            count += 1
    if count:
        log("[新号开荒] 领取新手任务奖励 %d 个" % count)
    return count


# ---------- 升级 ----------

def flushou(flow, info):
    """福禄寿三关各打 1 次免费；寿星给经验加成，所以放在推关之前。"""
    try:
        da.FLUSHOU_MODE = "all"
        da.run_flushou(flow, info)
    except Exception as exc:  # 低等级/未开放时只跳过，不中断建号
        log("[新号开荒] 福禄寿跳过：%s" % exc)


def next_stage(info):
    """第一关起顺序解锁；已通关的是一段前缀，全通后重复最后一关。"""
    cleared = [mid for mid in main_progress.MIDS if main_progress.pass_num(info, mid) > 0]
    for mid in main_progress.MIDS:
        if mid in cleared:
            continue
        if mid == 1 or main_progress.pass_num(info, mid - 1) > 0:
            # 穹顶宫首通曾在测试槽触发封禁，这里不自动首通，改用前一关补经验
            if mid == 64:
                return 63 if main_progress.pass_num(info, 63) > 0 else None
            return mid
    return cleared[-1] if cleared else None


def clear_stage(flow, mid, seconds):
    """主图一次通关结算；经验由服务器在 finish 时结算。"""
    client_rnd, created = mf._create(flow, mid)
    try:
        mf._pickup_all(flow, created, client_rnd, "all", pickup_supplies=False)
        time.sleep(seconds)
        mf._finish(flow, created, client_rnd, win=True, mid=mid)
    except Exception:
        try:
            mf._finish(flow, created, client_rnd, win=False)
        except Exception:
            pass
        raise
    time.sleep(seconds)


def advance_gear(flow, info, slot):
    """材料已齐就进阶一次（只发一条请求/件），没有可进阶的装备时安静跳过。"""
    try:
        info, done, _refused = gar.advance_ready(flow, info, ADVANCE_PARTS, slot=slot)
    except Exception as exc:
        log("[新号开荒] 装备进阶跳过：%s" % exc)
        return info
    for text in done:
        log("[新号开荒] " + text)
    return info


def level_to(flow, slot, target, seconds, advance=True):
    info = enter(flow, slot)
    if level_of(info) >= target:
        return info
    for round_no in range(1, MAX_ROUNDS + 1):
        # 福禄寿可能要到一定等级才开放：开局试一次，之后每 5 轮再试，成功一次后当天免费次数就用完了
        if round_no in (1, 6, 11, 16):
            flushou(flow, info)
            info = enter(flow, slot)
        level = level_of(info)
        if level >= target:
            break
        mid = next_stage(info)
        if mid is None:
            log("[新号开荒] 已无可打主线关，停在 Lv%d" % level)
            break
        name = mf.STAGES.get(mid, str(mid))
        log("[新号开荒] 第%d轮：主线第%d关 %s（当前 Lv%d）" % (round_no, mid, name, level))
        clear_stage(flow, mid, seconds)
        info = enter(flow, slot)
        if advance:
            info = advance_gear(flow, info, slot)
        # 新手成长任务里的等级/通关类会自动完成，顺手领掉；领到经验后重新进档看等级
        if round_no % 3 == 0 and claim_newbie_tasks(flow):
            info = enter(flow, slot)
        log("[新号开荒] 第%d轮结束：Lv%d" % (round_no, level_of(info)))
    claim_newbie_tasks(flow)
    return info


def draw_dogs(flow, info):
    if dog_data.activity().get("phase") != "draw":
        log("[新号开荒] 当前不在抽神汪期，跳过抽奖")
        return "非抽奖期，未抽"
    cfg = dog_data.config()
    reply = checked(flow.request(dog_run.R_INFO, {}), "读取抽神汪")
    remaining, _used, _extra = dog_run._remaining(info, cfg, reply)
    if remaining <= 0:
        log("[新号开荒] 今日免费抽奖已用完")
        return "今日免费次数已用完"
    dog_run._draw(flow, cfg, remaining)
    return "已免费抽 %d 次" % remaining


# 记录本页建号得到的存档槽，供之后每天批量抽神汪时定位（与账号 Cookie 无关）
SLOT_MAP_FILE = os.path.join(LOGS_DIR, "newrecord_slots.json")


def load_slot_map():
    try:
        return json.loads(Path(SLOT_MAP_FILE).read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_slot_map(data):
    try:
        os.makedirs(os.path.dirname(SLOT_MAP_FILE), exist_ok=True)
        Path(SLOT_MAP_FILE).write_text(json.dumps(data, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    except OSError as exc:
        log("[新号开荒] 存档槽记录写入失败：%s" % exc)


# ---------- 单账号 ----------

def process(account, slot, role_id, target, seconds, advance, draw, label):
    """slot 为 None 时沿用上次建号记录的槽，没有记录才找第一个空槽；
    该槽已有角色就接着冲级，不重复建号。target 为 None 时只建号进档、不冲级。
    返回 (ok, level, slot)。"""
    flow = login(account)
    try:
        rows = records(flow)
        keep = slot if slot is not None else load_slot_map().get(label)
        row = None
        if keep is not None:
            row = next((item for item in rows
                        if int(item.get("index", -1)) == int(keep)), None)
            if row is None:
                raise ValueError("存档槽 %s 不存在" % keep)
        if row is not None and int(row.get("status") or 0) != 0:
            slot, reuse = int(keep), True
        elif row is not None:
            slot, reuse = int(keep), False
        else:
            slot = first_empty_slot(rows)
            reuse = False
            if slot is None:
                raise ValueError("8 个存档槽都已有角色")
        if reuse:
            log("[新号开荒] %s：槽%d 已有角色，沿用并继续冲级" % (label, slot))
            emit({"uid": str(account["uid"]), "name": label,
                  "slot": int(slot), "roleId": 0, "roleName": "已有角色",
                  "phase": "created", "level": 0,
                  "detail": "沿用已有角色，开始冲级"})
        else:
            create_role(flow, slot, role_id)
            with _SLOT_LOCK:
                slots = load_slot_map()
                slots[label] = int(slot)
                save_slot_map(slots)
            log("[新号开荒] %s：槽%d 已创建 %s" %
                (label, slot, ROLE_NAMES.get(role_id, role_id)))
            emit({"uid": str(account["uid"]), "name": label,
                  "slot": int(slot), "roleId": int(role_id),
                  "roleName": ROLE_NAMES.get(role_id, ""), "phase": "created",
                  "level": 0, "detail": "建号成功，开始冲级"})
        info = enter(flow, slot) if target is None else level_to(flow, slot, target, seconds, advance)
        level = level_of(info)
        detail = "建号完成 Lv%d" % level if target is None else "Lv%d" % level
        if target is not None and draw:
            try:
                detail += "，" + draw_dogs(flow, info)
            except Exception as exc:
                detail += "，抽奖失败（%s）" % type(exc).__name__
                log("[新号开荒] %s 抽奖失败：%s" % (label, type(exc).__name__))
        if target is not None and level < target:
            detail += "（未到 %d 级）" % target
        emit({"uid": str(account["uid"]), "name": label,
              "slot": int(slot), "roleId": int(role_id),
              "roleName": ROLE_NAMES.get(role_id, ""), "phase": "ok",
              "level": level, "detail": detail})
        log("[新号开荒] %s：完成 %s" % (label, detail))
        return True, level, int(slot)
    finally:
        flow.disconnect()


def load_account(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run_batch(options):
    jobs = load_jobs(options.batch_file)
    target = max(2, min(80, int(options.target_level)))
    workers = max(1, min(MAX_WORKERS, int(options.workers)))
    seconds = max(5.0, float(options.seconds))
    results = []

    def worker(index, job):
        name = job.get("name") or Path(job["path"]).stem
        account = load_account(job["path"])
        role_id, role_name = ROLES[index % len(ROLES)]
        label = "%s" % name
        emit({"uid": str(account.get("uid") or ""), "name": label,
              "slot": -1, "roleId": role_id, "roleName": role_name,
              "phase": "running", "level": 0, "detail": "正在登录建号"})
        try:
            ok, level, _slot = process(account, job.get("slot"), role_id, target, seconds,
                                       not options.no_advance, options.draw, label)
            results.append(ok)
            return ok
        except ValueError as exc:
            log("[新号开荒] %s 失败：%s" % (label, exc))
            emit({"uid": str(account.get("uid") or ""), "name": label,
                  "slot": -1, "roleId": role_id, "roleName": role_name,
                  "phase": "fail", "level": 0, "detail": str(exc)})
        except Exception as exc:
            log("[新号开荒] %s 执行异常：%s: %s" % (label, type(exc).__name__, exc))
            log(traceback.format_exc().strip())
            emit({"uid": str(account.get("uid") or ""), "name": label,
                  "slot": -1, "roleId": role_id, "roleName": role_name,
                  "phase": "fail", "level": 0,
                  "detail": "执行异常（%s），详见日志" % type(exc).__name__})
        results.append(False)
        return False

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(jobs)))) as pool:
        futures = [pool.submit(worker, index, job) for index, job in enumerate(jobs)]
        for future in as_completed(futures):
            future.result()
    ok_count = sum(1 for value in results if value)
    log("[新号开荒] 完成 %d / %d" % (ok_count, len(results)))
    return ok_count == len(results)


def run_draw_batch(options):
    """只对「本页建过号」的账号抽当日免费神汪，按记录的存档槽直接进档。"""
    jobs = load_jobs(options.batch_file)
    slots = load_slot_map()
    workers = max(1, min(MAX_WORKERS, int(options.workers)))
    results = []

    def worker(job):
        name = job.get("name") or Path(job["path"]).stem
        account = load_account(job["path"])
        slot = slots.get(name)
        emit({"uid": str(account.get("uid") or ""), "name": name,
              "slot": -1, "roleId": 0, "roleName": "已有角色",
              "phase": "running", "level": 0, "detail": "正在抽神汪"})
        if slot is None:
            emit({"uid": str(account.get("uid") or ""), "name": name,
                  "slot": -1, "roleId": 0, "roleName": "已有角色",
                  "phase": "fail", "level": 0,
                  "detail": "没有建号记录，请先在本页建号/冲级"})
            results.append(False)
            return False
        flow = None
        try:
            flow = login(account)
            info = enter(flow, slot)
            note = draw_dogs(flow, info)
            emit({"uid": str(account.get("uid") or ""), "name": name,
                  "slot": int(slot), "roleId": 0, "roleName": "已有角色",
                  "phase": "ok", "level": level_of(info), "detail": note})
            results.append(True)
            return True
        except Exception as exc:
            log("[新号开荒] %s 抽奖失败：%s" % (name, type(exc).__name__))
            emit({"uid": str(account.get("uid") or ""), "name": name,
                  "slot": int(slot), "roleId": 0, "roleName": "已有角色",
                  "phase": "fail", "level": 0,
                  "detail": "抽奖异常（%s），详见日志" % type(exc).__name__})
            results.append(False)
            return False
        finally:
            if flow is not None:
                flow.disconnect()

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(jobs)))) as pool:
        for future in as_completed([pool.submit(worker, job) for job in jobs]):
            future.result()
    log("[新号开荒] 抽奖完成 %d / %d" % (sum(1 for v in results if v), len(results)))
    return all(results)


def load_jobs(path):
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("请至少选择一个账号")
    jobs = []
    for row in rows:
        path_value = row.get("path")
        if not path_value or not os.path.isfile(path_value):
            raise ValueError("账号文件不存在：" + str(path_value))
        slot = row.get("slot")
        if slot is not None:
            slot = int(slot)
            if not 0 <= slot <= 7:
                raise ValueError("存档槽位须为 0～7")
        jobs.append({"name": row.get("name"), "path": path_value, "slot": slot})
    return jobs


def run_single(slot, role_id):
    account = account_store.load()
    label = account.get("username") or str(account.get("uid"))
    ok, _level, _slot = process(account, slot, role_id, None, SAFE_SECONDS,
                                False, False, label)
    return ok


def main():
    parser = argparse.ArgumentParser(description="新号开荒：空槽建角色并冲到 20 级")
    parser.add_argument("--batch-file", help="账号清单 JSON：[{name,path,slot?}]")
    parser.add_argument("--target-level", type=int, default=TARGET_LEVEL)
    parser.add_argument("--workers", type=int, default=2,
                        help="同时并行的账号数（1–%d），每个账号一条独立连接" % MAX_WORKERS)
    parser.add_argument("--seconds", type=float, default=SAFE_SECONDS,
                        help="每次副本请求之间的等待秒数，低于 5 秒有封号风险")
    parser.add_argument("--draw", action="store_true", help="到级后抽当日免费神汪")
    parser.add_argument("--draw-only", action="store_true",
                        help="不建号，只给本页建过号的存档抽当日免费神汪")
    parser.add_argument("--no-advance", action="store_true", help="不自动进阶装备")
    parser.add_argument("--single", action="store_true", help="用当前账号单独建一个槽")
    parser.add_argument("--slot", type=int, choices=range(8))
    parser.add_argument("--role", type=int, choices=ROLE_IDS, default=DEFAULT_ROLE)
    args = parser.parse_args()

    if args.single:
        if args.slot is None:
            parser.error("--single 需要 --slot")
        return 0 if run_single(args.slot, args.role) else 1
    if not args.batch_file:
        parser.error("需要 --batch-file，或使用 --single --slot")
    if args.draw_only:
        return 0 if run_draw_batch(args) else 1
    return 0 if run_batch(args) else 1


if __name__ == "__main__":
    sys.exit(main())
