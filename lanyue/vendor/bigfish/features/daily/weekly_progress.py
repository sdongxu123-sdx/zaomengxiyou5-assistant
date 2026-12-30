# -*- coding: utf-8 -*-
"""周常进度：只读计算五个周常执行项的剩余次数，并附带三条提醒。

字段来源与执行脚本保持一致（执行项都不带 notice 标记，会被算进周常任务数）：
  蛮荒      info.dungeonTreasure["1400100"].remainCnt     共享宝箱剩余
  十绝阵    info.halo.haloRewardCnt                      可领奖励次数
  镇妖塔    info.demonTower.count                        今日剩余挑战次数
  星斗幻境  info.everyWeekSetting.mazeCnt/rewardMazeCnt   本周通关层数 / 已领周宝箱
  噩梦天树王 scene.copyHandler.getDungeonWingId.cnt      本周剩余次数（额外一次只读请求）

提醒项（notice=True，只进 summary.warn，不进未完成/已完成）：
  时光能量  info.energy                                  当前存了多少点
  宠物采集  info.collectData                             三档里有没有到期没领的材料
  黑市灵魂货 black_market 的扫描结果（同一次进档预取，复用不重复请求）

时光之礼的离线天数（info.energyOfflineDay）不在这里展开，由时光之舟面板说明。
字段缺失或数值越界时标成 unknown，不按 0 当成已完成。
不满足前置通关或战力门槛的项标成 locked（目前未解锁），不算进未完成。
"""
import json
from datetime import datetime
from pathlib import Path

from runtime_paths import res_roots, table_dirs
import weekly_unlock as unlock

MAZE_CHAPTERS = 3
MAZE_REWARD_MAX = 3
MANHUANG_CHEST_MAX = 10
HALO_REWARD_MAX = 5
DEMON_TOWER_MAX = 5
NIGHTMARE_SKY_MAX = 2
NIGHTMARE_SKY_NAMES = {
    700601: "噩梦盘云根",
    700602: "噩梦擎天茎",
    700603: "噩梦覆日梢",
}

STATE_LABELS = {"open": "未完成", "done": "已完成", "locked": "目前未解锁",
                "unknown": "无法确认"}
NOTICE_LABELS = {"warn": "会溢出", "ok": "无需处理", "unknown": "无法确认"}
NOTICE_TONES = {"warn": "warn", "ok": "ok", "unknown": "dim"}
# 提醒项各有自己的口径，不能沿用时光能量的「会溢出 / 无需处理」
COLLECT_NOTICE_LABELS = {"warn": "可领奖", "ok": "无需领奖", "unknown": "无法确认"}
MARKET_NOTICE_LABELS = {"warn": "有可买", "ok": "暂无可买", "unknown": "未读取"}

# 时光能量：上限与每日回复量读配置，读不到才退回官方公示值
ENERGY_MAX_FALLBACK = 12
ENERGY_REGEN_FALLBACK = 2
# 时光之礼按「离线天数」寻回能量，天数按 Common.json 的 offlineTimeMax 封顶
GIFT_OFFLINE_MAX_FALLBACK = 5
ENERGY_CONFIG_FOLDERS = tuple(Path(p) for p in table_dirs("feature_config"))
GIFT_CONFIG_FOLDERS = ENERGY_CONFIG_FOLDERS + tuple(
    Path(p) for p in res_roots("附件", "配置表_20261012_1"))
ENERGY_CONFIG = None


def _json_rows(folders, name):
    for folder in folders:
        path = folder / name
        if not path.is_file():
            continue
        try:
            with path.open(encoding="utf-8-sig") as stream:
                data = json.load(stream)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            return list(data.values())
        return data if isinstance(data, list) else []
    return []


def energy_config():
    """返回 (上限, 每日回复, 突破上限, 每天寻回量, 寻回封顶天数)。配置缺失时用公示值。"""
    global ENERGY_CONFIG
    if ENERGY_CONFIG is not None:
        return ENERGY_CONFIG
    cap, regen = ENERGY_MAX_FALLBACK, ENERGY_REGEN_FALLBACK
    gift_max, gift_energy, offline_max = None, None, GIFT_OFFLINE_MAX_FALLBACK
    for row in _json_rows(ENERGY_CONFIG_FOLDERS, "Common.json"):
        if not isinstance(row, dict):
            continue
        value = row.get("timeEnergyMax")
        reply = row.get("timeEnergyRePoint")
        offline = row.get("offlineTimeMax")
        if isinstance(value, int) and value > 0:
            cap = value
        if isinstance(reply, int) and reply > 0:
            regen = reply
        if isinstance(offline, int) and offline > 0:
            offline_max = offline
        break
    for row in _json_rows(GIFT_CONFIG_FOLDERS, "TimeGift.json"):
        if not isinstance(row, dict) or "timeEnergyMax" not in row:
            continue
        value = row.get("timeEnergyMax")
        if isinstance(value, int) and value > cap:
            gift_max = value
        parts = str(row.get("count") or "").split(",")
        if len(parts) >= 3 and "energy" in str(row.get("subType") or ""):
            try:
                gift_energy = int(parts[2])
            except ValueError:
                gift_energy = None
        break
    ENERGY_CONFIG = (cap, regen, gift_max, gift_energy, offline_max)
    return ENERGY_CONFIG


def _int_field(container, key):
    if not isinstance(container, dict) or key not in container:
        return None
    value = container.get(key)
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _item(key, name, state, headline, detail, remain=None, max_value=None, source="存档",
          notice=False, labels=None):
    labels = labels if labels is not None else (NOTICE_LABELS if notice else STATE_LABELS)
    return {
        "key": key,
        "name": name,
        "state": state,
        "stateLabel": labels.get(state, "无法确认"),
        "headline": headline,
        "detail": detail,
        "remain": remain,
        "max": max_value,
        "source": source,
        "notice": notice,
    }


def _unknown(key, name, detail, source="存档"):
    return _item(key, name, "unknown", "无法确认剩余次数", detail, source=source)


def _apply_unlock(item, check):
    """把本地解锁校验结果贴到卡片上；locked 优先于剩余次数。"""
    item["needPower"] = check.get("needPower")
    item["power"] = check.get("power")
    item["shortfall"] = check.get("shortfall")
    item["reason"] = check.get("reason") or ""
    state = check.get("state")
    if state == "open":
        return item
    if state == "locked":
        item.update(state="locked", stateLabel=STATE_LABELS["locked"],
                    headline="目前未解锁", detail=check.get("reason") or "",
                    remain=None)
        return item
    item.update(state="unknown", stateLabel=STATE_LABELS["unknown"],
                headline="无法确认是否解锁",
                detail=check.get("reason") or item.get("detail") or "",
                remain=None)
    return item


def _counter(key, name, value, max_value, unit, active_detail, done_detail, missing,
             source="存档"):
    if value is None:
        return _unknown(key, name, missing, source)
    if value < 0 or value > max_value:
        return _unknown(
            key, name,
            "服务器返回 %s，超出 0–%d 的合理范围，请到游戏内确认。" % (value, max_value),
            source)
    if value > 0:
        return _item(key, name, "open", "剩 %d %s" % (value, unit), active_detail,
                     remain=value, max_value=max_value, source=source)
    return _item(key, name, "done", "剩余 0 %s" % unit, done_detail,
                 remain=0, max_value=max_value, source=source)


def _manhuang(info):
    record = (info.get("dungeonTreasure") or {}).get("1400100")
    value = _int_field(record, "remainCnt")
    item = _counter(
        "RUN_MANHUANG", "蛮荒", value, MANHUANG_CHEST_MAX, "次",
        "共享宝箱每天 +2，最多存 10 次；右侧「本次」可选打几次，默认 1 次。",
        "共享宝箱已全部打开，等次日 6:00 恢复。",
        "存档未下发 dungeonTreasure.1400100.remainCnt。")
    return _apply_unlock(item, unlock.manhuang_unlock(info))


def _halo(info):
    value = _int_field(info.get("halo"), "haloRewardCnt")
    item = _counter(
        "RUN_HALO", "十绝阵", value, HALO_REWARD_MAX, "次",
        "奖励次数每天 +1，最多存 5 次；右侧「本次」可选结算几次，默认 1 次。",
        "本周奖励次数已用完，等次日恢复。",
        "存档未下发 halo.haloRewardCnt。")
    return _apply_unlock(item, unlock.halo_unlock(info))


def _demon_tower(info):
    value = _int_field(info.get("demonTower"), "count")
    item = _counter(
        "RUN_DEMON_TOWER2", "镇妖塔", value, DEMON_TOWER_MAX, "次",
        "挑战次数每天 +1，最多存 5 次；1 次挑战 = 从所选层段第 1 层起连打 5 层；右侧「本次」选的是整段打几遍，默认用完剩余次数。",
        "今日挑战次数已用完，等次日恢复。",
        "存档未下发 demonTower.count。")
    return _apply_unlock(item, unlock.demon_tower_unlock(info))


def _star_maze(info):
    return _apply_unlock(_star_maze_item(info), unlock.star_maze_unlock(info))


def _star_maze_item(info):
    weekly = info.get("everyWeekSetting")
    if not isinstance(weekly, dict):
        return _unknown("RUN_STAR_MAZE", "星斗幻境",
                        "存档未下发 everyWeekSetting。")
    maze_count = _int_field(weekly, "mazeCnt")
    if maze_count is None and "mazeCnt" in weekly:
        # 字段在但值不可用才算读取失败；客户端 setData 只在字段存在时覆盖，
        # 缺省值就是 0（本周尚未通关），不能显示成无法确认。
        return _unknown("RUN_STAR_MAZE", "星斗幻境",
                        "服务器返回的 mazeCnt=%s 不是有效数字。" % weekly.get("mazeCnt"))
    if maze_count is None:
        maze_count = 0
    if maze_count < 0:
        return _unknown("RUN_STAR_MAZE", "星斗幻境",
                        "服务器返回的 mazeCnt=%d 不在合理范围。" % maze_count)
    chapters = min(MAZE_CHAPTERS, maze_count)
    claimed = _int_field(weekly, "rewardMazeCnt")
    if claimed is None and isinstance(weekly.get("mazeReward"), dict):
        # 与 star_maze._remaining_weekly_maze_rewards 一致：有奖励库存字段时
        # rewardMazeCnt 缺省按 0 处理；两者都没有就停止判断领奖状态。
        claimed = 0
    if claimed is not None and (claimed < 0 or claimed > MAZE_REWARD_MAX):
        claimed = None
    if chapters < MAZE_CHAPTERS:
        detail = "一次打通 3 大层；还差 %d 层。" % (MAZE_CHAPTERS - chapters)
        if claimed is not None:
            detail += " 已领周宝箱 %d 个。" % claimed
        return _item(
            "RUN_STAR_MAZE", "星斗幻境", "open",
            "本周已通 %d/%d 层" % (chapters, MAZE_CHAPTERS), detail,
            remain=MAZE_CHAPTERS - chapters, max_value=MAZE_CHAPTERS)
    if claimed is None:
        return _unknown("RUN_STAR_MAZE", "星斗幻境",
                        "3 层已通，但存档未下发周宝箱领取计数。")
    reward_left = max(0, chapters - claimed)
    if reward_left > 0:
        return _item(
            "RUN_STAR_MAZE", "星斗幻境", "open",
            "周宝箱剩 %d 个" % reward_left,
            "3 大层已通；周宝箱数 = min(3, 通关层数) − 已领，执行时会用免费接口领完。",
            remain=reward_left, max_value=MAZE_REWARD_MAX)
    return _item(
        "RUN_STAR_MAZE", "星斗幻境", "done",
        "3 层已通 · 周宝箱已领",
        "本周星斗幻境已完成，等周一刷新。",
        remain=0, max_value=MAZE_REWARD_MAX)


def _nightmare_sky(wing, info):
    item = _nightmare_sky_item(wing)
    return _apply_unlock(item, unlock.nightmare_unlock(info))


def _nightmare_sky_item(wing):
    name = "噩梦天树王"
    if wing is None:
        return _unknown("RUN_NIGHTMARE_SKY", name,
                        "本次没有读取服务器次数；点刷新进度重试。", "服务器")
    if not isinstance(wing, dict):
        return _unknown("RUN_NIGHTMARE_SKY", name, "服务器返回格式异常。", "服务器")
    if wing.get("error"):
        return _unknown("RUN_NIGHTMARE_SKY", name,
                        "读取失败：%s" % str(wing.get("error"))[:120], "服务器")
    if wing.get("code") not in (None, 200):
        return _unknown("RUN_NIGHTMARE_SKY", name,
                        "读取失败（code %s）。" % wing.get("code"), "服务器")
    count = _int_field(wing, "cnt")
    if count is None or count < 0 or count > NIGHTMARE_SKY_MAX:
        return _unknown("RUN_NIGHTMARE_SKY", name,
                        "本周次数无法确认：%s。" % wing.get("cnt"), "服务器")
    mid = _int_field(wing, "dungeonId")
    if count == 0:
        return _item("RUN_NIGHTMARE_SKY", name, "done", "本周剩 0 次",
                     "本周 2 次已用完，等周一刷新。",
                     remain=0, max_value=NIGHTMARE_SKY_MAX, source="服务器")
    if mid not in NIGHTMARE_SKY_NAMES:
        return _unknown("RUN_NIGHTMARE_SKY", name,
                        "服务器返回未知关卡 %s，执行会跳过。" % wing.get("dungeonId"),
                        "服务器")
    return _item(
        "RUN_NIGHTMARE_SKY", name, "open",
        "本周剩 %d 次 · %s" % (count, NIGHTMARE_SKY_NAMES[mid]),
        "每周 2 次；服务器下发本周关卡，不购买次数；右侧「本次」可选次数，默认用完剩余。",
        remain=count, max_value=NIGHTMARE_SKY_MAX, source="服务器")


def _time_energy(info):
    """时光能量提醒：只在「明天回复会溢」时提示，读不到就当未知。

    抽屉里只留一句规则说明，时光之礼的离线天数细节在时光之舟面板讲，
    免得这条提醒占满整张卡片。
    """
    cap, regen = energy_config()[:2]
    value = _int_field(info, "energy")
    name = "时光能量"
    key = "TIME_ENERGY"
    base = "每天自动回复 %d 点，正常上限 %d 点。" % (regen, cap)
    if value is None:
        return _item(key, name, "unknown", "无法确认能量",
                     "这次没读到存档里的时光能量。", max_value=cap, notice=True)
    if value < 0:
        return _item(key, name, "unknown", "无法确认能量",
                     "服务器返回 energy=%d，不在合理范围，请到游戏内确认。" % value,
                     max_value=cap, notice=True)
    waste = max(0, value + regen - cap)
    if value >= cap:
        return _item(
            key, name, "warn", "能量已满 %d/%d" % (value, cap),
            base + " 再等回复就是纯亏，去时光之舟把能量换成副本次数。",
            remain=value, max_value=cap, notice=True)
    if waste > 0:
        return _item(
            key, name, "warn",
            "能量 %d/%d · 明天会溢 %d 点" % (value, cap, waste),
            base + " 今天用掉 %d 点就不亏。" % waste,
            remain=value, max_value=cap, notice=True)
    return _item(
        key, name, "ok", "能量 %d/%d" % (value, cap),
        base + " 还能再存 %d 点到上限，暂时不用兑换。" % (cap - value),
        remain=value, max_value=cap, notice=True)


def _collect_status(info):
    """只读算一次采集状态；异常在这里兜住，让整份周常报告不至于因为一项崩掉。"""
    try:
        import pet_collect_data as collect_data
        return collect_data.status(info), None
    except Exception as exc:
        return None, exc


def _pet_collect(status, error=None):
    """宠物采集提醒：三档里有没有到期没领的材料；纯读存档，不多发一次请求。

    判据与宠物采集页表格完全同源（pet_collect_data.status），所以抽屉说「可领奖」
    时页面里一定有点得动的按钮；读不到 collectData 只记无法确认，不说「没得领」。
    """
    name, key = "宠物采集", "PET_COLLECT"
    labels = COLLECT_NOTICE_LABELS
    if status is None:
        return _item(key, name, "unknown", "无法确认采集状态",
                     "读取存档里的采集记录失败：%s" % type(error).__name__,
                     max_value=3, notice=True, labels=labels)
    if not status["hasField"]:
        return _item(key, name, "unknown", "无法确认采集状态",
                     "这次读取的存档里没有 collectData：可能是功能还没解锁，"
                     "也可能服务器没带这个字段，不能当成没有可领。",
                     max_value=status["slotCount"], notice=True, labels=labels)
    rows = status["rows"]
    claimable = [row for row in rows if row["canClaim"]]
    if claimable:
        return _item(
            key, name, "warn",
            "可领奖 %d 档" % len(claimable),
            "已到期还没领材料：%s；到宠物采集页逐档点「领取」（不双倍、不花点券）。"
            % "、".join("档位%d %s" % (row["pos"] + 1, row["collectName"] or "材料")
                        for row in claimable),
            remain=len(claimable), max_value=status["slotCount"],
            notice=True, labels=labels)
    if any(row["state"] == "unknown" for row in rows):
        return _item(key, name, "unknown", "无法确认采集状态",
                     "有档位读不到到期时间或领取标记，先回宠物采集页刷新再看。",
                     max_value=status["slotCount"], notice=True, labels=labels)
    running = [row for row in rows if row["state"] == "running"]
    if running:
        timed = [row for row in running if row["finishTime"] is not None]
        first = min(timed, key=lambda row: row["finishTime"]) if timed else None
        tail = ("最早 %s 到期（%s）；到期后这里会变成可领奖。"
                % (first["remainText"], first["collectName"] or "材料")) if first else \
            "还有档位在采集里，到期后这里会变成可领奖。"
        return _item(key, name, "ok", "暂无可领 · %d 档在采" % len(running), tail,
                     remain=0, max_value=status["slotCount"], notice=True, labels=labels)
    return _item(key, name, "ok", "暂无可领",
                 "三档都是空档或材料已领；先派宠物采集才会出货。",
                 remain=0, max_value=status["slotCount"], notice=True, labels=labels)


def _market_target(market, slot):
    """从黑市扫描结果里挑出本存档那条；一次只读当前存档时 targets 只有一条。"""
    if not isinstance(market, dict):
        return None
    targets = [item for item in (market.get("targets") or []) if isinstance(item, dict)]
    if not targets:
        return None
    wanted = _int_field({"slot": slot}, "slot")
    if wanted is None:
        return targets[0]
    for target in targets:
        if _int_field(target, "slot") == wanted:
            return target
    return None


def _black_market(market, slot):
    """黑市提醒：本轮有没有还在架的灵魂货；复用随存档的黑市预读，不额外发请求。"""
    name, key = "黑市灵魂货", "BLACK_MARKET"
    labels = MARKET_NOTICE_LABELS
    target = _market_target(market, slot)
    if target is None:
        return _item(key, name, "unknown", "未读取黑市",
                     "这次没有黑市结果：读存档时会自动预读一次，也可以直接去黑市页点读取。",
                     notice=True, labels=labels)
    if not target.get("ok"):
        return _item(key, name, "unknown", "未读取黑市",
                     "黑市读取失败：%s" % str(target.get("error") or "未知原因")[:120],
                     notice=True, labels=labels)
    count = len(target.get("spiritItems") or [])
    wallet = _int_field(target, "spirit")
    balance = "当前灵魂 %s" % ("{:,}".format(wallet) if wallet is not None else "未知")
    stamp = str(target.get("scannedAt") or "")[-8:]
    if target.get("hasSpirit"):
        return _item(key, name, "warn", "有灵魂货 %d 件" % count,
                     "%s；本轮还有在架的灵魂商品，具体货单去黑市页看（读取 %s）。"
                     % (balance, stamp),
                     remain=count, notice=True, labels=labels)
    if not market.get("nextRefresh"):
        return _item(key, name, "ok", "暂无灵魂货",
                     "%s；这次没读到刷新时间，不能确认下一轮什么时候换货。" % balance,
                     remain=0, notice=True, labels=labels)
    return _item(key, name, "ok", "暂无灵魂货",
                 "%s；本轮灵魂货已买空或没上架，下次刷新 %s。"
                 % (balance, market["nextRefresh"]),
                 remain=0, notice=True, labels=labels)


def weekly_progress(info, wing=None, market=None, slot=None):
    """返回 {"items": [...], "summary": {...}, "wingRaw": wing, "collectRaw": ..., ...}。

    wing 是 scene.copyHandler.getDungeonWingId 的原始回包；为 None 表示
    本次没有成功发出该请求（对应项会显示无法确认，不会伪装成已完成）。
    market 是黑市扫描结果（含 targets）；为 None 时黑市提醒显示「未读取」。
    items 里的提醒项（notice=True，如时光能量、宠物采集、黑市灵魂货）
    不计入 total/未完成/已完成，单独算进 summary.warn，
    免得「还有 N 项未完成」把提醒算成周常任务。
    """
    info = info if isinstance(info, dict) else {}
    tasks = [
        _manhuang(info),
        _halo(info),
        _demon_tower(info),
        _star_maze(info),
        _nightmare_sky(wing, info),
    ]
    collect_status, collect_error = _collect_status(info)
    notices = [_time_energy(info), _pet_collect(collect_status, collect_error),
               _black_market(market, slot)]
    items = tasks + notices
    unfinished = [i["key"] for i in tasks if i["state"] == "open"]
    locked = [i["key"] for i in tasks if i["state"] == "locked"]
    unknown = [i["key"] for i in tasks if i["state"] == "unknown"]
    done = [i["key"] for i in tasks if i["state"] == "done"]
    warn = [i["key"] for i in notices if i["state"] == "warn"]
    return {
        "items": items,
        "summary": {
            "total": len(tasks),
            "unfinished": len(unfinished),
            "locked": len(locked),
            "unknown": len(unknown),
            "done": len(done),
            "warn": len(warn),
            "unfinishedKeys": unfinished,
            "lockedKeys": locked,
            "unknownKeys": unknown,
            "doneKeys": done,
            "warnKeys": warn,
        },
        "chars": unlock.char_powers(info),
        "wingRaw": wing,
        # 抽屉的原始数据开关用：采集三档直接来自存档字段，能和游戏内面板逐字对
        "collectRaw": (collect_status or {}).get("raw"),
        "scannedAt": datetime.now().strftime("%H:%M:%S"),
    }
