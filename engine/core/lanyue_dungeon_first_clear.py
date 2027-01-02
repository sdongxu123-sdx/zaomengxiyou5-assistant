# -*- coding: utf-8 -*-
"""副本首次挑战（副本首通）协议编排：精英 / 噩梦 / 上古蛮荒 / 神兽森林 /
天树王 / 万象古树 / 万兽秘境。

与主线首通共用状态语义（挑战中 / 已获胜，等待记录同步 / 首通已确认 /
挑战失败 / 结果待核实 / 已跳过首通）与回读原则：

  * 进入前先只读核对存档：记录状态、前置关卡、等级、每日次数、共享宝箱次数；
  * 通过真实协议创建副本并提交一次胜利结算（不重发）；
  * 同一账号同一存档回读同一关卡的权威记录（passNum 或万兽秘境 copy），
    只有读到通关次数增加才返回 confirmed；记录延迟只做有限次只读复查；
  * 副本首通不领取场景掉落、宝箱奖励或翻牌，不购买次数、能量或道具。

各副本协议差异：
  * single_copy（精英/噩梦/蛮荒/万象古树）：createSinglePlayerCopy(mid)
    → 等待 → finishSingleCopy(win=1)；蛮荒创建使用“入口+10000”的单人关卡号。
  * forest（神兽森林）：创建需 costGem=0；不拾取掉落，避免非选中怪掉落异常。
  * sky（天树王）：先创建入口关，再创建首领房，在首领房 finishSingleCopy
    （官方由首领房 finishBId 给入口关记账）。
  * pet_pve（万兽秘境）：沿用既有 enterPveWait → startPveBattle →
    endPveBattle(预设结果参数 btlResult=5、hps) 流程，回读 petPve.copy。

本模块只做协议编排：不读写账号文件、不自行联网；IO 与等待通过 flow / entry /
notify / sleep 注入，便于离线假传输验证。
"""

from __future__ import annotations

import json
import random
import time
from pathlib import Path

from lanyue_first_clear import main_pass_count, stage_state
from lanyue_main_first_clear import (
    AWAITING_SYNC, CHALLENGING, CONFIRMED, FAILED, LABELS, SKIPPED, UNVERIFIED,
    Rejected, call_create, call_finish, ok_reply,
)

_CATALOG = None
PET_INFO_ROUTE = "scene.petPvpHandler.getPetPVPInfo"
PET_WAIT_ROUTE = "scene.petPvpHandler.enterPveWait"
PET_START_ROUTE = "scene.petPvpHandler.startPveBattle"
PET_END_ROUTE = "scene.petPvpHandler.endPveBattle"
PET_BATTLE_RESULT = 5
PET_ROUNDS = 5
PET_WIN_TYPES = (1, 3)


def load_catalog():
    global _CATALOG
    if _CATALOG is None:
        path = Path(__file__).with_name("lanyue_dungeon_catalog.json")
        _CATALOG = json.loads(path.read_text(encoding="utf-8"))
    return _CATALOG


def catalog_kinds():
    return load_catalog().get("kinds", [])


def find_kind(key, catalog=None):
    for kind in (catalog or load_catalog()).get("kinds", []):
        if kind.get("key") == key:
            return kind
    return None


def find_stage(kind, mid):
    for stage in (kind or {}).get("stages", []):
        if stage.get("mid") == mid:
            return stage
    return None


def _short(exc, limit=160):
    text = str(exc).replace("\n", " ").strip() or type(exc).__name__
    return text[:limit]


def _count(value):
    if type(value) is int and value >= 0:
        return value
    return None


def player_level(info):
    if not isinstance(info, dict):
        return None
    roles = ("p1",) if info.get("pMode") == 1 else ("p1", "p2")
    levels = []
    for role in roles:
        row = info.get(role)
        if isinstance(row, dict) and type(row.get("level")) is int and row["level"] >= 1:
            levels.append(row["level"])
    return max(levels) if levels else None


def treasure_remain(info, treasure_id):
    if not isinstance(info, dict):
        return None
    treasure = info.get("dungeonTreasure")
    if not isinstance(treasure, dict):
        return None
    row = treasure.get(str(treasure_id), treasure.get(treasure_id))
    if not isinstance(row, dict):
        return None
    return _count(row.get("remainCnt"))


def daily_used(info, kind, mid):
    """Validated daily count: per-stage for elite, kind-wide shared for forest/sky."""
    dungeon = info.get("dungeon") if isinstance(info, dict) else None
    if not isinstance(dungeon, dict):
        return None
    mids = [s["mid"] for s in kind["stages"]] if kind.get("daily_scope") == "kind" else [mid]
    total = 0
    for m in mids:
        row = dungeon.get(str(m))
        if row is None:
            continue
        if not isinstance(row, dict):
            return None
        value = row.get("dailyCount", 0)
        if value is None:
            value = 0
        if type(value) is not int or value < 0:
            return None
        total += value
    return total


def _create_forest(flow, mid):
    client_rnd = random.randint(0, 9999)
    reply = flow.request("scene.copyHandler.createSinglePlayerCopy",
                         {"mid": int(mid), "rnd": client_rnd, "costGem": 0})
    if not isinstance(reply, dict):
        raise RuntimeError("创建副本回包格式异常")
    if reply.get("error") or reply.get("code", 200) != 200:
        raise Rejected(str(reply.get("error") or ("code=%s" % reply.get("code"))))
    if type(reply.get("rnd")) is not int:
        raise RuntimeError("创建副本回包缺少有效随机数")
    return client_rnd, reply


def _create_for(kind, flow, mid, stage):
    if kind.get("protocol") == "forest":
        return _create_forest(flow, mid)
    create_mid = int(stage.get("create_mid") or mid)
    return call_create(flow, create_mid)


def _pet_state(flow):
    """读取万兽秘境进度；明确拒绝抛 Rejected，格式异常抛 RuntimeError。"""
    reply = flow.request(PET_INFO_ROUTE, {"type": 2})
    if not isinstance(reply, dict):
        raise RuntimeError("万兽秘境状态回包格式异常")
    if reply.get("error") or reply.get("code", 200) != 200:
        raise Rejected(str(reply.get("error") or ("code=%s" % reply.get("code"))))
    pve = reply.get("petPve")
    if not isinstance(pve, dict):
        raise RuntimeError("万兽秘境进度缺失")
    copy = pve.get("copy")
    if not isinstance(copy, dict):
        raise RuntimeError("万兽秘境通关记录格式异常")
    values = {}
    for key, value in copy.items():
        if not str(key).isdigit():
            continue
        parsed = _count(value)
        if parsed is None:
            raise RuntimeError("万兽秘境通关记录格式异常")
        values[str(key)] = parsed
    used = pve.get("count", 0)
    if used is None:
        used = 0
    if type(used) is not int or used < 0:
        raise RuntimeError("万兽秘境次数格式异常")
    return {"copy": values, "count": used}


def _pet_post(flow, route, payload, label):
    reply = flow.request(route, payload)
    if not isinstance(reply, dict):
        raise RuntimeError("%s回包格式异常" % label)
    if reply.get("error") or reply.get("code", 200) != 200:
        raise Rejected(str(reply.get("error") or ("code=%s" % reply.get("code"))))
    if reply.get("consume"):
        raise Rejected("%s出现非预期消耗" % label)
    return reply


def run_dungeon_first_clear(flow, kind_key, mid, *, entry, notify=None,
                            sleep=time.sleep, wait_seconds=None, pet_round_wait=None,
                            sync_attempts=3, sync_interval=1.5, catalog=None,
                            allow_repeat=False):
    """执行一次副本挑战并回读确认；返回与主线首通同结构的结果字典。

    allow_repeat=False 只允许首次挑战（已有通关记录时跳过）。allow_repeat=True
    仅供刷图编排器在已核验通关记录后逐次调用；它仍先只读核对存档与额度，
    每次只创建一次、结算一次，并以本次回读的通关次数相对调用前增加为确认。
    """
    cat = catalog or load_catalog()
    kind = find_kind(kind_key, cat)
    stage = find_stage(kind, int(mid)) if kind else None
    attempts_cap = max(1, min(10, int(sync_attempts or 0) or 1))
    gap = max(0.0, float(sync_interval or 0))

    def note(state, text):
        if notify is not None:
            try:
                notify(state, text)
            except Exception:
                pass

    def result(state, reason, *, before=0, after=None, created=False, settled=False, reads=0):
        if state in (FAILED, UNVERIFIED):
            note(state, reason)
        display = str(stage["name"]) if kind and stage else str(mid)
        if kind and stage and not display.startswith(kind["label"]):
            display = "%s·%s" % (kind["label"], display)
        return {"state": state, "label": LABELS[state], "kind": kind_key,
                "mid": int(mid), "name": display,
                "reason": reason, "before": before, "after": after, "created": created,
                "settled": settled, "readbacks": reads}

    if kind is None:
        return result(FAILED, "不支持的副本类型，未进入副本")
    if stage is None:
        return result(FAILED, "所选关卡不在该副本目录中，未进入副本")
    mid = int(stage["mid"])
    label = kind["label"]
    name = str(stage["name"]) if str(stage["name"]).startswith(label) else "%s·%s" % (label, stage["name"])
    protocol = kind.get("protocol")
    wait = float(kind.get("wait_seconds", 20) if wait_seconds is None else wait_seconds)
    wait = max(0.0, wait)
    pet_wait = max(0.0, float(3.0 if pet_round_wait is None else pet_round_wait))

    def finish_result(state, reason, *, before=0, after=None, created=False, settled=False, reads=0):
        return result(state, reason, before=before, after=after, created=created,
                      settled=settled, reads=reads)

    # ---------- 万兽秘境：独立进度来源（petPve.copy） ----------
    if protocol == "pet_pve":
        try:
            state0 = _pet_state(flow)
        except Rejected as exc:
            return result(FAILED, "无法读取%s进度（%s），未进入副本" % (label, _short(exc)))
        except Exception as exc:
            return result(FAILED, "无法读取%s进度（%s），未进入副本" % (label, _short(exc)))
        before = state0["copy"].get(str(mid), 0)
        if before >= 1 and not allow_repeat:
            text = "%s 已有通关记录（copy=%s），跳过首次挑战" % (name, before)
            note(SKIPPED, text)
            return result(SKIPPED, text, before=before, after=before)
        if before < 1 and allow_repeat:
            return result(FAILED, "%s 尚无通关记录，不能直接重复；未进入副本" % name)
        prev_id = stage.get("prev_id", 1)
        if prev_id not in (1, "1", None):
            prev = state0["copy"].get(str(prev_id), 0)
            if prev < 1:
                prev_name = next((n for p, n in stage.get("prev") or [] if p == prev_id), str(prev_id))
                return result(FAILED, "前置第 %s 层 %s 尚未通关，%s 未解锁，未进入副本"
                              % (prev_id, prev_name, name))
        note(CHALLENGING, "%s（%s）正在挑战：已开始进入万兽秘境" % (name, mid))
        try:
            _pet_post(flow, PET_WAIT_ROUTE, {"copyId": mid}, "进入万兽秘境")
        except Rejected as exc:
            return result(FAILED, "进入%s被服务器拒绝：%s" % (name, _short(exc)))
        except Exception as exc:
            return result(UNVERIFIED, "进入%s结果不明（%s）；不会重试" % (name, _short(exc)))
        won = False
        failure = None
        for _round in range(PET_ROUNDS):
            try:
                started = _pet_post(flow, PET_START_ROUTE, {}, "开始战斗")
            except Rejected as exc:
                failure = ("rejected", "开始战斗被服务器拒绝：%s" % _short(exc))
                break
            except Exception as exc:
                failure = ("unknown", "开始战斗结果不明（%s）" % _short(exc))
                break
            session = started.get("session")
            if type(session) is not int:
                failure = ("unknown", "开始战斗回包缺少有效场次")
                break
            sleep(pet_wait)
            payload = {"roomId": None, "btlResult": PET_BATTLE_RESULT,
                       "hps": [1, 0] if session % 2 else [0, 1]}
            try:
                ended = _pet_post(flow, PET_END_ROUTE, payload, "第 %d 场结算" % (_round + 1))
            except Rejected as exc:
                failure = ("rejected", "战斗结算被服务器拒绝：%s" % _short(exc))
                break
            except Exception as exc:
                failure = ("unknown", "战斗结算结果不明（%s）" % _short(exc))
                break
            if ended.get("finish"):
                if ended.get("winType") in PET_WIN_TYPES:
                    won = True
                else:
                    failure = ("rejected", "本场未获胜（winType=%s）" % ended.get("winType"))
                break
        if failure is not None:
            state = FAILED if failure[0] == "rejected" else UNVERIFIED
            return result(state, failure[1] + "；" + ("未继续重复挑战" if state == FAILED else "结果待核实，未重发"),
                          before=before, created=True)
        if not won:
            return result(UNVERIFIED, "五局内未结束%s，结果待核实，请稍后读取万兽秘境进度核对" % name,
                          before=before, created=True)
        note(AWAITING_SYNC, "胜利结算已提交，正在回读万兽秘境通关记录")
        after = None
        reads = 0
        last_error = None
        for attempt in range(attempts_cap):
            if attempt:
                sleep(gap)
            reads += 1
            try:
                after_state = _pet_state(flow)
            except Exception as exc:
                last_error = exc
                continue
            after = after_state["copy"].get(str(mid), 0)
            if after > before:
                note(CONFIRMED, "copy %s→%s，首通已确认" % (before, after))
                return result(CONFIRMED, "回读确认首通：copy %s→%s" % (before, after),
                              before=before, after=after, created=True, settled=True, reads=reads)
        detail = ("回读失败（%s）" % _short(last_error)) if last_error is not None and after is None else (
            "结算回包成功但记录未同步（copy 仍为 %s，已只读复查 %d 次）" % (after, reads))
        return result(UNVERIFIED, detail + "；结果待核实，未继续重复挑战，请稍后读取进度核对",
                      before=before, after=after, created=True, settled=True, reads=reads)

    # ---------- 其余副本：以 entry 存档为权威来源 ----------
    try:
        info = entry()
    except Exception as exc:
        return result(FAILED, "无法读取当前存档（%s），未进入副本" % _short(exc))
    if not isinstance(info, dict):
        return result(FAILED, "存档回包格式异常，未进入副本")
    state0 = stage_state(info.get("dungeon"), mid)
    if state0 == "invalid":
        return result(FAILED, "%s 通关记录格式异常，无法确认是否已首通，未进入副本" % name)
    if state0 == "cleared" and not allow_repeat:
        count = main_pass_count(info, mid)
        text = "%s 已有通关记录（passNum=%s），跳过首次挑战" % (name, count)
        note(SKIPPED, text)
        return result(SKIPPED, text, before=count, after=count)
    before = main_pass_count(info, mid)
    if before is None:
        return result(FAILED, "%s 通关记录无法校验，未进入副本" % name)
    if allow_repeat and before <= 0:
        return result(FAILED, "%s 尚无通关记录，不能直接重复；未进入副本" % name)
    # 前置关卡（Dungeon.prevId，多项须全部通关）
    for prev_mid, prev_name in stage.get("prev") or []:
        prev_count = main_pass_count(info, prev_mid)
        if prev_count is None:
            return result(FAILED, "前置关卡 %s（%s）通关记录格式异常，未进入副本" % (prev_name, prev_mid))
        if prev_count <= 0:
            return result(FAILED, "前置关卡 %s（%s）尚无通关记录，%s 未解锁，未进入副本"
                          % (prev_name, prev_mid, name))
    # 等级要求
    need_level = stage.get("need_level") or 1
    if need_level > 1:
        level = player_level(info)
        if level is None:
            return result(FAILED, "无法确认角色等级，未进入副本")
        if level < need_level:
            return result(FAILED, "角色等级未达到 %s 要求（需要 %s 级，当前 %s 级），未进入副本"
                          % (name, need_level, level))
    # 共享宝箱次数（噩梦 / 蛮荒 / 万象古树）
    if kind.get("treasure_id"):
        remain = treasure_remain(info, int(kind["treasure_id"]))
        if remain is None:
            return result(FAILED, "无法确认%s共享宝箱次数，未进入副本" % label)
        if remain <= 0:
            return result(FAILED, "%s共享宝箱次数已用完（剩余 0），不会购买次数，未进入副本" % label)
    # 每日免费次数（精英按关 / 神兽森林、天树王按类共享）
    if kind.get("daily_scope"):
        used = daily_used(info, kind, mid)
        if used is None:
            return result(FAILED, "%s每日次数记录格式异常，未进入副本" % label)
        maximum = int(kind.get("daily_max") or 0)
        if maximum and used >= maximum:
            scope_text = "今日共享免费次数" if kind.get("daily_scope") == "kind" else "本关今日免费次数"
            return result(FAILED, "%s%s已用完（%s/%s），不会购买次数，未进入副本"
                          % (label, scope_text, used, maximum))
    advanced_wallet = None
    if kind_key in ("advanced", "haojie"):
        from lanyue_advanced_elite_runner import _wallet, MAX_DAILY
        try:
            if remain > MAX_DAILY:
                return result(FAILED,"%s共享次数超出配置，未进入副本" % label)
            advanced_wallet=_wallet(flow)
        except Exception as exc:
            return result(FAILED,"%s钱包无法确认，未进入副本：%s" % (label, _short(exc)))
    save_id = info.get("_id")
    note(CHALLENGING, "%s（%s）正在挑战：已开始创建副本" % (name, mid))

    created = False
    settled = False
    finish_error = None
    if protocol == "sky":
        boss_mid = int(stage.get("boss_mid") or 0)
        if not boss_mid:
            return result(FAILED, "天树王首领房配置缺失，未进入副本")
        try:
            entry_rnd, entry_created = call_create(flow, mid)
        except Rejected as exc:
            return result(FAILED, "创建入口关被服务器拒绝：%s" % _short(exc))
        except Exception as exc:
            return result(UNVERIFIED, "创建入口关结果不明（%s）；不会重试" % _short(exc))
        try:
            boss_rnd, boss_created = call_create(flow, boss_mid)
        except Rejected as exc:
            return result(FAILED, "创建首领房被服务器拒绝：%s；入口关未结算，未获得通关" % _short(exc),
                          before=before, created=True)
        except Exception as exc:
            return result(UNVERIFIED, "创建首领房结果不明（%s）；入口关未结算，结果待核实" % _short(exc),
                          before=before, created=True)
        created = True
        sleep(wait)
        try:
            call_finish(flow, boss_created, boss_rnd, True)
            settled = True
        except Rejected as exc:
            finish_error = ("rejected", _short(exc))
        except Exception as exc:
            finish_error = ("unknown", _short(exc))
    else:
        try:
            if kind_key in ("advanced", "haojie"):
                from lanyue_advanced_elite_runner import _checked, _same_wallet
                client_rnd=random.randint(0,9999)
                created_reply=_checked(flow,"scene.copyHandler.createSinglePlayerCopy",{"mid":mid,"rnd":client_rnd})
                if type(created_reply.get("rnd")) is not int:raise RuntimeError("副本开局校验字段缺失")
                _same_wallet(flow,advanced_wallet)
            else:
                client_rnd, created_reply = _create_for(kind, flow, mid, stage)
        except Rejected as exc:
            return result(FAILED, "创建副本被服务器拒绝：%s" % _short(exc))
        except Exception as exc:
            return result(UNVERIFIED, "创建副本结果不明（%s）；不会重试" % _short(exc))
        created = True
        sleep(wait)
        try:
            if kind_key in ("advanced", "haojie"):
                from lanyue_advanced_elite_runner import _checked,_same_wallet
                _checked(flow,"scene.copyHandler.finishSingleCopy",{"win":1,"rnd":created_reply["rnd"]^client_rnd,"star":3,"starInfo":7,
                    "sceneBuffScore":0,"maxCombo":0,"killMonsterCnt":0,"useMagicWeaponCnt":0,"useBossCardCnt":0})
                _same_wallet(flow,advanced_wallet)
            else:
                call_finish(flow, created_reply, client_rnd, True)
            settled = True
        except Rejected as exc:
            finish_error = ("rejected", _short(exc))
        except Exception as exc:
            finish_error = ("unknown", _short(exc))

    if settled:
        note(AWAITING_SYNC, "胜利结算已提交，正在回读同一存档的通关记录")

    reads = 0
    after = None
    last_exc = None
    mismatch = False
    attempts = 1 if (finish_error and finish_error[0] == "rejected") else attempts_cap
    for attempt in range(attempts):
        if attempt:
            sleep(gap)
        reads += 1
        try:
            fresh = entry()
        except Exception as exc:
            last_exc = exc
            continue
        if not isinstance(fresh, dict):
            last_exc = ValueError("存档回包格式异常")
            continue
        fresh_id = fresh.get("_id")
        if save_id is not None and fresh_id is not None and fresh_id != save_id:
            mismatch = True
            break
        after = main_pass_count(fresh, mid)
        if after is not None and after > before:
            if kind_key in ("advanced", "haojie"):
                from lanyue_advanced_elite_runner import _wallet
                try:
                    if not settled or _wallet(flow)!=advanced_wallet or treasure_remain(fresh,1400700) not in (remain,remain-1):
                        return result(UNVERIFIED,"%s通关记录已变化但共享宝箱、钱包或结算未确认；请核查，不重发" % label,before=before,after=after,created=True,settled=settled,reads=reads)
                except Exception:
                    return result(UNVERIFIED,"%s通关核对中断，请核查，不重发" % label,before=before,after=after,created=True,settled=settled,reads=reads)
            note(CONFIRMED, "passNum %s→%s，首通已确认" % (before, after))
            return result(CONFIRMED, "回读确认首通：passNum %s→%s" % (before, after),
                          before=before, after=after, created=True, settled=settled, reads=reads)
    if mismatch:
        return result(UNVERIFIED, "回读到的存档身份与挑战前不一致，结果待核实；未继续重复挑战",
                      before=before, after=after, created=True, settled=settled, reads=reads)
    if finish_error and finish_error[0] == "rejected":
        reason = "胜利结算被服务器拒绝（%s）" % finish_error[1]
        if after is not None and after != before:
            reason += "；回读 passNum %s→%s" % (before, after)
        return result(FAILED, reason, before=before, after=after, created=True, settled=False, reads=reads)
    if finish_error and finish_error[0] == "unknown":
        return result(UNVERIFIED, "结算回包异常（%s），回读记录未增加（passNum 仍为 %s）；结果待核实，未重发结算"
                      % (finish_error[1], after if after is not None else "未知"),
                      before=before, after=after, created=True, settled=False, reads=reads)
    if after is None:
        detail = "回读的通关记录格式异常"
    elif last_exc is not None:
        detail = "回读失败（%s）" % _short(last_exc)
    else:
        detail = "结算回包成功但记录未同步（passNum 仍为 %s，已只读复查 %d 次）" % (after, reads)
    return result(UNVERIFIED, detail + "；结果待核实，未继续重复挑战，请稍后读取进度核对",
                  before=before, after=after, created=True, settled=settled, reads=reads)


def main(argv=None):
    """独立 CLI：从已保存账号连接游戏服，执行一次副本首通并输出 [首通] 状态行。"""
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--kind", required=True)
    parser.add_argument("--mid", type=int, required=True)
    parser.add_argument("--wait-seconds", type=float, default=None)
    parser.add_argument("--sync-attempts", type=int, default=3)
    parser.add_argument("--sync-interval", type=float, default=1.5)
    args = parser.parse_args(argv)

    import main_farm

    def _notify(state, text):
        print("[首通] %s：%s" % (LABELS.get(state, state), text), flush=True)

    flow = main_farm._connect()
    try:
        slot = main_farm._slot_status(flow)
        if not slot or slot.get("status") != 1:
            raise RuntimeError("所选存档槽不可用或已被限制")
        outcome = run_dungeon_first_clear(
            flow, args.kind, args.mid,
            entry=lambda: main_farm._entry(flow), notify=_notify,
            wait_seconds=args.wait_seconds, sync_attempts=args.sync_attempts,
            sync_interval=args.sync_interval)
        if outcome["state"] not in (CONFIRMED, SKIPPED):
            raise RuntimeError("首次挑战未确认（%s）：%s；未继续重复挑战"
                               % (outcome["label"], outcome["reason"]))
        print("[一键刷图] 本批完成", flush=True)
        return 0
    finally:
        try:
            flow.disconnect()
        except Exception:
            pass


if __name__ == "__main__":
    import sys

    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        print("[一键刷图] 已停止：%s" % exc, flush=True)
        sys.exit(1)
