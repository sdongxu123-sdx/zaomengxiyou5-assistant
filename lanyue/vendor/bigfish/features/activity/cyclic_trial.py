# -*- coding: utf-8 -*-
"""轮回试炼：按出战战力逐层挑战到天阶伍重，并领取已达标奖励。

口径见 docs/api-analysis/活动-轮回试炼.md：
- 下一层 = dungeonIds[rebirthTower.cur]，关卡由 openChallenge 回包决定，客户端不传。
- 结算 endChallenge 只发 bossHp（0 = BOSS 已击杀）；绝不伪造 frames/cg。
- 每层一次开战一次结算，cur 没推进就停，不重试、不补造战报。
- 没有挑战次数限制；排行比用时（越快挑战分越高），所以每层拖到接近 3 分钟
  限时才结算，把挑战分压到最低，尽量不上榜。
"""
import json
import random
import time
from datetime import datetime

import weekly_unlock
from item_labels import give_text
from runtime_paths import static_table

_TABLE = None
_FLOORS = None
_BOSS = None
_BOSS_DONE = False

# 单层限时 180 秒。排行的挑战分含用时（同样层数下越快分越高），
# 为了不冲榜，每层拖到临近限时再结算；上限留 6 秒给网络往返，避免被判超时。
SLOW_SECONDS = (160.0, 174.0)


def table():
    global _TABLE
    if _TABLE is None:
        try:
            with open(static_table("cyclic_trial.json"), encoding="utf-8-sig") as stream:
                _TABLE = json.load(stream)
        except (OSError, ValueError):
            _TABLE = {}
    return _TABLE


def floors():
    """楼层行，Boss 名按官方表动态改写。

    随包静态表带着生成那期的 Boss 名（比如「觜火猴·人阶壹重」），每期只有
    名字前缀会换，关卡号/战力门槛/奖励不变。本期 Boss 名能从官方表匹配到时
    就把前缀换成当期（「文曲星君·人阶壹重」）；匹配不到沿用随包表，不猜。
    """
    global _FLOORS
    if _FLOORS is None:
        rows = table().get("floors")
        rows = rows if isinstance(rows, list) else []
        boss = boss_name()
        if boss:
            renamed = []
            for row in rows:
                if isinstance(row, dict):
                    row = dict(row)
                    name = str(row.get("name") or "")
                    suffix = name.split("·", 1)[-1] if "·" in name else name
                    row["staleName"] = name
                    row["name"] = "%s·%s" % (boss, suffix)
                    renamed.append(row)
                else:
                    renamed.append(row)
            rows = renamed
        _FLOORS = rows
    return _FLOORS


def boss_name():
    """本期 Boss 名：官方配置表匹配，不再随期硬编码。

    CyclicTrial.json 的 activityId 指向本期 Activity.json 行，行名是
    「轮回试炼-文曲星君」这样的格式，取「-」后的部分；activityId 对不上时
    退回扫描 posName 含 cyclicTrial、今天在期内的行。都读不到返回 None。
    """
    global _BOSS, _BOSS_DONE
    if _BOSS_DONE:
        return _BOSS
    _BOSS_DONE = True
    _BOSS = ""
    try:
        import game_config
        from activity_config_source import load_table
        table_rows = game_config.table("CyclicTrial")
        table_rows = list(table_rows.values()) if isinstance(table_rows, dict) else table_rows
        activity_id = 0
        for row in table_rows:
            if isinstance(row, dict):
                activity_id = _as_int(row.get("activityId"), 0) or activity_id
        table = load_table()
        if not isinstance(table, dict):
            table = {}
        row = table.get(str(activity_id)) if activity_id else None
        name = str((row or {}).get("name") or "")
        if "轮回" not in name:
            name = ""
            now = datetime.now()
            best_end = None
            for candidate in table.values():
                if not isinstance(candidate, dict) or \
                        "cyclicTrial" not in str(candidate.get("posName") or ""):
                    continue
                start = _parse_time(candidate.get("shelfTime"))
                end = _parse_time(candidate.get("underTime"))
                if not start or not end or not (start <= now <= end):
                    continue
                if best_end is None or end > best_end:
                    best_end = end
                    name = str(candidate.get("name") or "")
        if "-" in name:
            _BOSS = name.split("-", 1)[1].strip()
    except Exception:
        _BOSS = ""
    return _BOSS


def _parse_time(raw):
    try:
        return datetime.strptime(str(raw), "%Y/%m/%d-%H:%M:%S")
    except (TypeError, ValueError):
        return None


def target_index():
    value = _as_int(table().get("targetIndex"), 0)
    return value if value > 0 else 0


def floor_at(index):
    """1-based 层号 -> 表行；越界返回 None。"""
    rows = floors()
    if isinstance(index, int) and 1 <= index <= len(rows):
        return rows[index - 1]
    return None


def floor_by_mid(mid):
    for row in floors():
        if _as_int(row.get("mid"), 0) == mid:
            return row
    return None


def state(info):
    raw = info.get("rebirthTower") if isinstance(info, dict) else None
    return raw if isinstance(raw, dict) else None


def current(info):
    """已通关层数；存档里没有 rebirthTower 时返回 None（未知），不伪装成 0。"""
    st = state(info)
    if st is None or "cur" not in st:
        return None
    return _as_int(st.get("cur"), 0)


def claimable(info):
    st = state(info) or {}
    reward = st.get("reward") if isinstance(st.get("reward"), dict) else {}
    return sorted(mid for mid, value in
                  ((_as_int(k, 0), _as_int(v, 0)) for k, v in reward.items())
                  if mid > 0 and value == 1)


def report(info):
    """给界面/日志的一行进度：已通层数、下一层战力门槛、可领奖励数。"""
    cur = current(info)
    tgt = target_index()
    power = weekly_unlock.active_power(info)
    if cur is None:
        return {"text": "进度未读取", "unknown": True, "target": tgt}
    left = claimable(info)
    parts = ["已通 %d/%d" % (cur, tgt)]
    if cur >= tgt:
        target = floor_at(tgt) or {}
        parts.append("已通%s（已达上限）" % (target.get("name") or "目标层"))
    else:
        nxt = floor_at(cur + 1)
        if nxt:
            need = _as_int(nxt.get("power"), 0)
            if power is None:
                parts.append("下一关 %s（战力未知）" % nxt.get("name"))
            elif power < need:
                parts.append("下一关 %s 需 %s，当前 %s" % (
                    nxt.get("name"), weekly_unlock.format_power(need),
                    weekly_unlock.format_power(power)))
            else:
                parts.append("下一关 %s" % nxt.get("name"))
    if left:
        parts.append("可领 %d 个" % len(left))
    nxt = floor_at(cur + 1) or {}
    return {
        "text": " · ".join(parts),
        "cur": cur, "target": tgt, "score": _as_int((state(info) or {}).get("score"), 0),
        "nextMid": _as_int(nxt.get("mid"), 0), "nextName": nxt.get("name"),
        "needPower": _as_int(nxt.get("power"), 0), "power": power,
        "claimable": len(left),
    }


def run(flow, info, record_index, fight_delay=True):
    rows = floors()
    tgt = target_index()
    if not rows or tgt <= 0:
        print("[轮回试炼] 缺少楼层配置，跳过", flush=True)
        return
    if current(info) is None:
        _refresh(flow, info, record_index)
    cur = current(info)
    if cur is None:
        print("[轮回试炼] 读不到 rebirthTower 进度，本项跳过", flush=True)
        return
    power = weekly_unlock.active_power(info)
    boss = boss_name()
    if boss:
        packed = str((floor_at(1) or {}).get("staleName") or "")
        if packed and not packed.startswith(boss):
            print("[轮回试炼] Boss 名按官方表匹配：%s（随包表还是 %s，已自动改写）"
                  % (boss, packed.split("·", 1)[0]), flush=True)
    else:
        print("[轮回试炼] 官方表里没匹配到本期 Boss 名，沿用随包表 %s"
              % str((floor_at(1) or {}).get("name") or "").split("·", 1)[0], flush=True)
    print("[轮回试炼] 进度 %d/%d 层，当前战力 %s，目标 %s" % (
        cur, tgt, weekly_unlock.format_power(power),
        (floor_at(tgt) or {}).get("name") or tgt), flush=True)

    _claim(flow, info, record_index)
    cur = current(info)

    while cur is not None and cur < tgt:
        floor = floor_at(cur + 1)
        if not floor:
            print("[轮回试炼] 第 %d 层不在配置里，停止" % (cur + 1), flush=True)
            break
        need = _as_int(floor.get("power"), 0)
        if power is None:
            print("[轮回试炼] 读不到出战战力，无法判断 %s 的门槛，停止"
                  % floor.get("name"), flush=True)
            break
        if power < need:
            print("[轮回试炼] 停在 %s：需战力 %s，当前 %s" % (
                floor.get("name"), weekly_unlock.format_power(need),
                weekly_unlock.format_power(power)), flush=True)
            break
        print("[轮回试炼] 挑战 %s（需 %s，当前 %s）" % (
            floor.get("name"), weekly_unlock.format_power(need),
            weekly_unlock.format_power(power)), flush=True)
        after = _challenge(flow, info, record_index, floor, power, tgt, fight_delay)
        if after is None:
            break
        if after <= cur:
            print("[轮回试炼] 服务器未推进进度（cur 仍为 %d）。"
                  "可能要求真实战报：本项停止，不重试" % after, flush=True)
            break
        print("[轮回试炼] 通关 %s，进度 %d → %d" % (
            floor.get("name"), cur, after), flush=True)
        cur = after

    _claim(flow, info, record_index)
    cur = current(info)
    left = claimable(info)
    if cur is not None:
        print("[轮回试炼] 本轮结束：进度 %d/%d，挑战分 %d，可领奖励 %d 个"
              % (cur, tgt, _as_int((state(info) or {}).get("score"), 0), len(left)),
              flush=True)


def _challenge(flow, info, record_index, floor, power, tgt, fight_delay):
    """开一层、直接结算（bossHp=0）。返回结算后的 cur；任何异常情况返回 None。"""
    expected = _as_int(floor.get("mid"), 0)
    reply = flow.request("scene.rebirthTowerHandler.openChallenge",
                         {"rnd": random.randint(0, 999999)})
    if not _ok(reply):
        print("[轮回试炼] %s 开启失败：%s" % (floor.get("name"), _why(reply)), flush=True)
        return None
    if reply.get("isOnline"):
        print("[轮回试炼] 服务器返回联机战斗，本项只支持单人，停止", flush=True)
        return None
    picked = _as_int(reply.get("dungeonId"), 0)
    if picked != expected:
        print("[轮回试炼] 服务器选的关卡 %s 与本地进度不一致（本地 %s），先刷新存档"
              % (picked, expected), flush=True)
        fresh = _refresh(flow, info, record_index)
        if not fresh:
            return None
        server_cur = current(info)
        server_next = floor_at((server_cur or 0) + 1)
        if not server_next or _as_int(server_next.get("mid"), 0) != picked:
            _quit(flow, picked)
            print("[轮回试炼] 服务器进度已变化，本项停止，请重跑", flush=True)
            return None
        if (server_cur or 0) >= tgt:
            _quit(flow, picked)
            print("[轮回试炼] 服务器进度已达到目标层，本次不再挑战", flush=True)
            return None
        floor = server_next
        need = _as_int(floor.get("power"), 0)
        if power is not None and need and power < need:
            _quit(flow, picked)
            print("[轮回试炼] 服务器下一层 %s 需战力 %s，当前 %s，停止" % (
                floor.get("name"), weekly_unlock.format_power(need),
                weekly_unlock.format_power(power)), flush=True)
            return None
    need_report = reply.get("needReport")
    if need_report is None:
        need_report = True
    if need_report:
        print("[轮回试炼] 本层要求上传战报；按原则不伪造 frames，只发 bossHp 结算",
              flush=True)
    if fight_delay:
        _slow_wait(floor)
    else:
        print("[轮回试炼] 模拟战斗延迟已关闭：本层立即结算，挑战分会偏高", flush=True)
    end = flow.request("scene.rebirthTowerHandler.endChallenge", {"bossHp": 0})
    if not _ok(end):
        print("[轮回试炼] %s 结算失败：%s（已开战，不重发）"
              % (floor.get("name"), _why(end)), flush=True)
        return None
    updated = end.get("rebirthTower")
    if not isinstance(updated, dict):
        updated = _refresh(flow, info, record_index)
    if not isinstance(updated, dict):
        print("[轮回试炼] 结算回包没有进度且读不到存档，本项停止", flush=True)
        return None
    info["rebirthTower"] = updated
    return current(info)


def _slow_wait(floor):
    """拖到接近单层限时再结算：排行比用时，慢打才能把挑战分压低、避开榜单。"""
    seconds = random.uniform(*SLOW_SECONDS)
    print("[轮回试炼] %s 慢打 %d 秒后结算（压低挑战分，尽量不上榜）"
          % (floor.get("name"), int(seconds)), flush=True)
    time.sleep(seconds)


def _quit(flow, mid):
    """把服务器已经开好的挑战按「退出」收掉，避免下一次开战被未结束状态挡住。"""
    if mid <= 0:
        return
    reply = flow.request("scene.rebirthTowerHandler.endChallenge", {"bossHp": 1})
    if not _ok(reply):
        print("[轮回试炼] 关闭已开启的挑战失败：%s" % _why(reply), flush=True)


def _claim(flow, info, record_index):
    targets = claimable(info)
    if not targets:
        return
    for mid in targets:
        floor = floor_by_mid(mid) or {}
        reply = flow.request("scene.rebirthTowerHandler.getReward", {"id": mid})
        if not _ok(reply):
            print("[轮回试炼] 领奖未成功：%s（%s）"
                  % (floor.get("name") or mid, _why(reply)), flush=True)
            continue
        updated = reply.get("rebirthTower")
        if isinstance(updated, dict):
            info["rebirthTower"] = updated
        print("[轮回试炼] 领取 %s 奖励：%s" % (
            floor.get("name") or mid, give_text(reply.get("give"))), flush=True)
        if not isinstance(updated, dict):
            _refresh(flow, info, record_index)
    if current(info) is None:
        _refresh(flow, info, record_index)


def _refresh(flow, info, record_index):
    reply = flow.request("connector.entryHandler.entry",
                         {"index": record_index, "userAgent": flow.user_agent})
    if _ok(reply) and isinstance(reply.get("info"), dict):
        info.update(reply["info"])
        return state(info)
    return None


def _ok(reply):
    return (isinstance(reply, dict) and reply.get("code", 200) == 200
            and not reply.get("error"))


def _why(reply):
    if isinstance(reply, dict):
        return reply.get("error") or ("code=%s" % reply.get("code"))
    return str(reply)


def _as_int(value, default=None):
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
