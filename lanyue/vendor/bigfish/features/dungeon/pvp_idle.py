"""斗神大会：真人场按键战斗（--no-fight 退回纯挂机），机器人场立即结算胜利。"""

import argparse
import json
import queue
import random
import threading
import time
from pathlib import Path

import os
import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

from halo_solo import _request
from pvp_shadow import (Arena, BODY_HALF_WIDTH, BattleShadow, ShadowTracker)
from teacher_trial import connect, enter, seat_info, team_connect

TASK_ID = 990013
TARGET = 3
EVENTS = ("onPVPMatchResult", "onPlayerJoinWaitingRoom", "onPrepareCreateOnlineCopy",
          "onCreateOnlineCopy", "onCreateOnlineCopyError", "onPlayerLeaveWaitingRoom",
          "onPVPFinish", "onCopyAbnormal", "kicked")
PING_INTERVAL = 10
BATTLE_SIGNAL_TIMEOUT = 30
CLOSE_GRACE = 3
# 开局倒计时 10 秒（300 帧）：真实客户端 _isKeyReady=false 时一个键都不发
# （BattleMapBase L1217/L1250），倒计时动画播完 ondjsComplete 才放行（L1157-1164）。
# 2026-11-24 实测对手首动 frame 277（≈9.2s），取 300 保险。
COUNTDOWN_FRAMES = 300
# 引擎判"敌死"后的等待窗口：对手真死则其客户端会上报 4 并触发结算（白捡胜利）；
# 超时未结算说明推演偏乐观（对手实际还活着），报 4 认输止损。
WIN_WAIT_SECONDS = 10.0
ESCAPE_PENALTY_SECONDS = 300


class KeyFighter:
    """实际携带技能的保守择招：走位/近身普攻 + 有配置证据的伤害技能。

    BattleShadow 按 seat 提供本玩家的 charId 普攻与 keyboard 技能；只选择
    CD 已就绪、有显式伤害段且静态水平范围覆盖当前距离的技能。无伤害段、
    位移/选择/召唤段或配置不足均不冒充输出，退回移动/普攻。这只是通用
    策略，不是各角色 AI、连招、Buff、召唤物或弹体轨迹的完整复刻。
    """

    ENGAGE = 170.0    # 无角色/技能资料时的普攻近似距离
    TOO_CLOSE = 75.0  # 贴脸阈值，低于此先拉开
    KEY_ATTACK = 74

    def __init__(self, team, seat, shadow=None, clock=time.monotonic):
        self.team = team
        self.seat = seat
        self.move_key = 65 if seat == 1 else 68  # 出生朝向：座位0按D朝敌
        self.shadow = shadow
        self.clock = clock
        self.events = []
        self.cycle_end = 0.0
        self.cycles = 0
        self.last_choice = "尚无择招"
        self.range_attack = self.ENGAGE
        if isinstance(shadow, BattleShadow):
            self.range_attack = max(shadow.my_skill_range(74) + BODY_HALF_WIDTH, 1.0)

    def _toward_key(self):
        """朝敌方向键；影子推演不可用时退回出生侧推断。"""
        if self.shadow is not None and self.shadow.ready():
            try:
                return 68 if self.shadow.enemy_x() >= self.shadow.me_x() else 65
            except Exception:
                pass
        return self.move_key

    def _distance(self):
        if self.shadow is None or not self.shadow.ready():
            return None
        try:
            return self.shadow.distance()
        except Exception:
            return None

    def _press(self, events, start, code, hold, gap, scale):
        events.append((start, code))
        events.append((start + hold * scale, code + 300))
        return start + gap * scale

    def _build_engine_cycle(self, engine, start, scale):
        """只在当前分支允许的动作集合中择招；随机化不用于绕过范围/CD约束。"""
        events = []
        state = {"t": start}
        distance = engine.distance()
        toward = 68 if engine.enemy_x() >= engine.me_x() else 65
        away = 65 if toward == 68 else 68
        can_basic = engine.has_basic_attack()
        options = [row for row in engine.my_skill_catalog()
                   if row["ready"] and row["effect"] == "damage" and row["range"] > 0]
        usable = [row for row in options if distance <= row["range"]]
        unusable = [row["id"] for row in options if distance > row["range"]]

        def press(code, hold=.08, gap=.3):
            state["t"] = self._press(events, state["t"], code, hold, gap, scale)

        def skill(row):
            press(row["key"], .08, .4)
            self.last_choice = "%s/%s：%s" % (row["id"], row["name"], row["reason"])

        def basic(gap=.22):
            if can_basic:
                press(self.KEY_ATTACK, .07, gap)

        if distance > self.range_attack and not usable:
            # 当前没有射程足够且已就绪的输出技能：只逼近，不盲发其他键。
            press(toward, .85, .55)
            self.last_choice = "逼近：可用伤害技能射程不足%s" % (
                "（%s）" % ",".join(map(str, unusable)) if unusable else "或配置不足")
        elif distance < self.TOO_CLOSE:
            # 保留近身脱离/普攻；范围内技能可补一次，不把控制/位移当输出。
            press(away, .4, .25)
            basic(.3)
            if usable:
                skill(random.choice(usable))
        elif engine.enemy_stunned():
            # 敌僵直：普攻 + 当前确实覆盖敌人的伤害技能，非全键轮放。
            basic(.2)
            basic(.25)
            for row in usable:
                skill(row)
            basic(.25)
            self.last_choice = "敌僵直；使用%d个射程内伤害技能" % len(usable)
        else:
            # 中近距离保留普攻，至多补一发符合范围/CD的实际技能。
            basic(.22)
            if usable:
                skill(random.choice(usable))
            basic(.3)
            if not usable:
                self.last_choice = "近身普攻：无射程/CD/伤害配置均合格的技能"
        self.events = events
        self.cycle_end = state["t"] + .2
        self.cycles += 1

    def _build_cycle(self, start):
        scale = random.uniform(0.85, 1.2)
        if isinstance(self.shadow, BattleShadow) and self.shadow.ready():
            self._build_engine_cycle(self.shadow, start, scale)
            return
        # 非引擎/引擎未就绪时无法确认携带技能与CD：不得虚构键位语义。
        events = []
        t = start
        toward = self._toward_key()
        distance = self._distance()
        if distance is None:
            # 信息不足：朝敌移动 + 通用普攻，不按未知技能/跳跃键。
            if self.cycles % 3 == 2:
                t = self._press(events, t, 65 if toward == 68 else 68,
                                .08, .35, scale)
            t = self._press(events, t, toward, .9, 1.0, scale)
            t = self._press(events, t, 74, .07, .22, scale)
            t = self._press(events, t, 74, .07, .3, scale)
            self.last_choice = "降级：无战斗帧/技能配置，只移动与普攻"
        elif distance > self.ENGAGE:
            # 逼近分支没有已确认的技能，不允许随机到集合外动作。
            t = self._press(events, t, toward, .85, 1.0, scale)
            self.last_choice = "降级：超出普攻近似距离，只逼近"
        elif distance < self.TOO_CLOSE:
            # 贴脸：先拉开半步再补一刀
            t = self._press(events, t, 65 if toward == 68 else 68, .45, .3,
                            scale)
            t = self._press(events, t, 74, .07, .3, scale)
            self.last_choice = "降级：贴脸拉开后普攻"
        else:
            # 攻击距离内：只保留可解释的普攻连段。
            t = self._press(events, t, 74, .07, .22, scale)
            t = self._press(events, t, 74, .07, .3, scale)
            t = self._press(events, t, 74, .07, .25, scale)
            self.last_choice = "降级：仅有位置推演，近身普攻"
        self.events = events
        self.cycle_end = t + .2
        self.cycles += 1

    def tick(self):
        now = self.clock()
        if not self.events or now >= self.cycle_end:
            self._build_cycle(max(now, self.cycle_end))
        while self.events and self.events[0][0] <= now:
            _, code = self.events.pop(0)
            self.team.notify("copy.copyHandler.keyOperation",
                             {"objs": [], "keys": [code]})


def _message(body):
    if not isinstance(body, dict):
        return {}
    value = body.get("message")
    return value if isinstance(value, dict) else body


def _task_progress(info):
    for task in info.get("quest") or []:
        if str(task.get("id")) == str(TASK_ID):
            if int(task.get("status") or 0) == 3:
                return TARGET
            return min(TARGET, int((task.get("progress") or {}).get("0") or 0))
    # 每日任务领取后可能不再出现在 quest 中，不影响继续匹配。
    return None


def _match_count(info):
    season = info.get("pvpSeason") or {}
    played = season.get("pvpNum") or []
    reported = int(played[0] or 0) if isinstance(played, list) and played else 0
    settled = int(season.get("win") or 0) + int(season.get("fail") or 0)
    return max(reported, settled)


def _checked(reply, action):
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        raise RuntimeError("%s失败：%s" % (action, reply.get("error") or reply.get("code")
                                      if isinstance(reply, dict) else reply))
    return reply


def _daily_coins(source):
    """今日乱斗币获取计数（everyDaySetting.addPetPvpM，与灵宠乱斗共享每日上限20）。"""
    if not isinstance(source, dict):
        return 0
    setting = source.get("everyDaySetting")
    if not isinstance(setting, dict):
        return 0
    value = setting.get("addPetPvpM")
    return value if isinstance(value, int) and value > 0 else 0


def _record_daily_coins(state, data):
    """仅当结算回包携带今日乱斗币计数时才更新，避免旧回包覆盖最新值。"""
    if state is None or not isinstance(data, dict):
        return
    setting = data.get("everyDaySetting")
    if isinstance(setting, dict) and isinstance(setting.get("addPetPvpM"), int) \
            and setting["addPetPvpM"] >= 0:
        state["coins"] = setting["addPetPvpM"]


def _escape_wait(info, now=None):
    """逃跑处罚剩余等待秒数：封禁从 pvpSeason.escapeTime 起持续 5 分钟（抓包实测）。"""
    season = (info or {}).get("pvpSeason") if isinstance(info, dict) else None
    escape_time = (season or {}).get("escapeTime")
    now = time.time() if now is None else now
    if not isinstance(escape_time, (int, float)) or escape_time <= 0:
        return float(ESCAPE_PENALTY_SECONDS)
    remaining = escape_time / 1000.0 + ESCAPE_PENALTY_SECONDS - now
    return min(max(remaining, 30.0), ESCAPE_PENALTY_SECONDS + 10.0)


def _match_start(flow, slot, attempts=3):
    """发起匹配；逃跑处罚不再直接失败，按 escapeTime 等到期后自动重试。"""
    for attempt in range(attempts):
        reply = flow.request("scene.pvpHandler.matchStart", {})
        error = reply.get("error") if isinstance(reply, dict) else None
        if isinstance(reply, dict) and reply.get("code") == 200 and not reply.get("error"):
            return reply
        if not (error and "逃跑" in str(error)):
            raise RuntimeError("斗神匹配失败：%s"
                               % (error or reply.get("code") if isinstance(reply, dict) else reply))
        try:
            info = enter(flow, slot)
        except Exception:
            info = {}
        wait = _escape_wait(info)
        print("[斗神大会] 匹配被拒：%s，等待 %.0f 秒后自动重试（第 %d/%d 次）"
              % (error, wait, attempt + 1, attempts), flush=True)
        time.sleep(wait)
    raise RuntimeError("逃跑处罚等待后仍无法匹配，停止本场")


def _confirm_match(flow, slot, before):
    for _ in range(5):
        count = _match_count(enter(flow, slot))
        if count > before:
            print("[斗神大会] 已结算场次 %d → %d" % (before, count), flush=True)
            return True
        time.sleep(2)
    print("[斗神大会] 结算场次未增加，停止连续匹配", flush=True)
    return False


_ROLE_JSON = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..",
    "zm5-wiki", "assets", "tables", "Role.json"))
_ROLE_CACHE = None


def _role_name(char_id):
    """charId → 角色系名（个位尾数定系：2011→2001 孙悟空）。查不到时回退编号。"""
    global _ROLE_CACHE
    try:
        cid = int(char_id)
    except (TypeError, ValueError):
        return "未知"
    if _ROLE_CACHE is None:
        try:
            with open(_ROLE_JSON, encoding="utf-8") as handle:
                table = json.load(handle)
            rows = table if isinstance(table, list) else list(table.values())
            _ROLE_CACHE = {int(row.get("id") or row.get("ID") or 0):
                           row.get("name") or row.get("Name") or ""
                           for row in rows if isinstance(row, dict)}
        except (OSError, ValueError):
            _ROLE_CACHE = {}
    raw = 2000 + (cid - 2000) % 10 if 2000 < cid < 2100 else cid
    return _ROLE_CACHE.get(raw) or ("角色#%d" % cid)


def _log_settlement(data):
    data = _message(data)
    outcome = {0: "负", 1: "胜", 2: "战斗异常"}.get(data.get("winType"), "未知")
    reward = data.get("addPetBtlM")
    reward_text = "+%d" % reward if type(reward) is int else "未知"
    daily = (data.get("everyDaySetting") or {}).get("addPetPvpM")
    daily_text = str(daily) if type(daily) is int else "未知"
    score = data.get("addScore")
    score_text = "积分%+d" % score if type(score) is int else "积分未知"
    # 积分0+0币=战斗无效（对方断线结算不一致）；积分-50=正常判负
    print("[斗神大会] 服务器结算：%s，本场乱斗币%s，今日累计%s（与灵宠乱斗共享），%s"
          % (outcome, reward_text, daily_text, score_text), flush=True)


class BattleKeepalive:
    def __init__(self, team, seat, opponent_index, events, clock=time.monotonic,
                 fight=True, player_infos=None):
        self.team = team
        self.seat = seat
        self.opponent_index = opponent_index
        self.events = events
        self.clock = clock
        self.fight = fight
        self.fighter = None
        self.fight_at = None
        self.pending = queue.Queue()
        self.stopped = threading.Event()
        self.finished = threading.Event()
        self.started_at = clock()
        self.loaded_at = None
        self.last_frame_at = None
        self.frame_num = 0
        self.opponent_gone = False
        self.disconnect_frame_num = None  # 对手逃跑帧（frameNum 上报上限）
        self.win_wait_at = None           # 判"敌死"后的等待结算截止时刻
        self.next_ping = None
        self.closed_at = None
        self.exit_sent = False       # battleExit 只上报一次
        self.battle_over = False     # 引擎判定一方死亡后停止按键，等结算
        # 影子推演：双方 playerInfos 齐全时启用完整战斗引擎（血量/伤害/CD），
        # 否则退回纯位置推演（阶段1）
        if fight and isinstance(player_infos, list) and len(player_infos) >= 2:
            self.shadow = BattleShadow(Arena.load(), seat, player_infos)
        else:
            self.shadow = ShadowTracker(Arena.load(), seat) if fight else None
        self.last_engine_log = None
        team.on("onAllLoadComplete", lambda body: self._push("loaded", body))
        team.on("onSendFrame", lambda body: self._push("frame", body))
        for route in ("onPVPFinish", "onCopyAbnormal"):
            team.on(route, lambda body, name=route: self._finish(name, body))
        team.set_close_callback(self._close)
        team.set_kicked_callback(self._close)

    def _push(self, route, body):
        if not self.stopped.is_set() and not self.finished.is_set():
            self.pending.put((route, body))

    def _finish(self, route, body):
        if self.stopped.is_set() or self.finished.is_set():
            return
        if route == "onCopyAbnormal" and _message(body).get("code") == 200:
            return
        self.finished.set()
        self.events.put((route, body))

    def _close(self):
        if not self.stopped.is_set() and self.closed_at is None:
            self.closed_at = self.clock()

    def stop(self):
        self.stopped.set()

    def _log_engine(self, now):
        """每 5 秒输出一次推演状态：距离 + 血量（引擎模式）用于实跑校准。"""
        shadow = self.shadow
        if shadow is None or not shadow.ready():
            return
        if self.last_engine_log is not None and now - self.last_engine_log < 5:
            return
        self.last_engine_log = now
        try:
            extra = ""
            if isinstance(shadow, BattleShadow):
                my_hp, my_max, enemy_hp, enemy_max = shadow.hp_status()
                extra = "，推演血量 我%.0f/%.0f 敌%.0f/%.0f" % (
                    my_hp, my_max, enemy_hp, enemy_max)
                if self.fighter is not None:
                    extra += "，择招：" + self.fighter.last_choice
            print("[斗神大会] 推演：距离 %.0f px%s" % (shadow.distance(), extra),
                  flush=True)
        except Exception:
            pass

    def _frame(self, body):
        data = _message(body)
        frames = [row for row in (data.get("frames") or []) if isinstance(row, dict)]
        numbers = [data.get("serFrameNum")] + [row.get("currFrame") for row in frames]
        latest = max([self.frame_num] + [n for n in numbers if type(n) is int and n >= 0])
        if latest > self.frame_num:
            if self.last_frame_at is None:
                print("[斗神大会] 已收到战斗帧，倒计时 %d 帧（10 秒）后开打"
                      % COUNTDOWN_FRAMES, flush=True)
            self.frame_num = latest
            self.last_frame_at = self.clock()
            if self.fight_at is None and self.frame_num >= COUNTDOWN_FRAMES:
                self.fight_at = self.clock()  # 倒计时 10 秒结束，放行按键
        for row in frames:
            if self.shadow is not None:
                self.shadow.feed_row(row)
            for state in row.get("status") or []:
                if (isinstance(state, dict) and not self.opponent_gone
                        and state.get("battlePos") == self.opponent_index
                        and state.get("connected") in (False, 0)):
                    self.opponent_gone = True
                    gone_at = state.get("disconnectFrameNum")
                    if type(gone_at) is int and gone_at >= 0:
                        self.disconnect_frame_num = gone_at
                    print("[斗神大会] 对手连接已断开（frame %s），按认输负场上报"
                          % gone_at, flush=True)

    def _report_surrender(self, tag, frame_num=None, enemy_hp=0.0):
        """上报认输负场（battleResult=4）。

        报文照抄 19:29/19:48 被服务器采信的成功样本：我方 hp=0、dead:false、
        exit:false；对手推演值、dead:false。frameNum 不超过对手断线帧。
        """
        if frame_num is None:
            frame_num = max(0, int(self.frame_num))
            if self.disconnect_frame_num is not None:
                frame_num = min(frame_num, int(self.disconnect_frame_num))
        entries = sorted([
            {"isme": True, "campId": self.seat + 1, "exit": False,
             "hp": 0.0, "dead": False, "from": "gate"},
            {"isme": False, "campId": 2 - self.seat, "exit": False,
             "hp": float(enemy_hp), "dead": False, "from": "gate"},
        ], key=lambda row: row["campId"])
        payload = {"data": [], "playerInfo": entries, "battleResult": 4,
                   "frameNum": frame_num}
        print("[斗神大会] %s，认输负场上报（frame %d）" % (tag, frame_num),
              flush=True)
        try:
            _request(self.team, "copy.copyHandler.battleExit", payload, timeout=5)
        except (TimeoutError, OSError) as exc:
            print("[斗神大会] battleExit 上报失败：%s（继续等待服务器判定）" % exc,
                  flush=True)

    def _maybe_battle_exit(self):
        """引擎判定一方血量归零后的处理。

        2026-11-24 五场实证：报 5（含引擎判敌死的"自然胜利"）0/5 成功——
        推演偏乐观，对手客户端不认"已死"，服务器判 winType=2 战斗异常
        并累计逃跑次数（3 次触发 5 分钟封禁）。因此**永不报 5**：
        - 我方 hp≤0：立即报 4（+3 币，19:48 验证）；
        - 敌方 hp≤0：停手等待结算——对手真死则其客户端上报 4、服务器结算
          我方 winType=1（白捡 +6 币）；WIN_WAIT_SECONDS 超时未结算说明
          推演失真，报 4 认输止损（+3 币）。
        """
        if self.exit_sent or self.battle_over or self.loaded_at is None:
            return
        if not isinstance(self.shadow, BattleShadow) or not self.shadow.ready():
            return
        try:
            my_hp, _, enemy_hp, _ = self.shadow.hp_status()
        except Exception:
            return
        if my_hp > 0 and enemy_hp > 0:
            return
        self.battle_over = True  # 停止按键
        if enemy_hp <= 0 and my_hp > 0:
            self.win_wait_at = self.clock() + WIN_WAIT_SECONDS
            print("[斗神大会] 引擎判定敌方倒地（我 %.0f 敌 %.0f），停手等待对手"
                  "客户端结算，%d 秒未结算则认输" % (my_hp, enemy_hp,
                  WIN_WAIT_SECONDS), flush=True)
            return
        self.exit_sent = True
        self._report_surrender("引擎判定我方倒地", enemy_hp=enemy_hp)

    def _maybe_win_wait(self):
        """判敌死等待期结束仍未结算：推演失真，报 4 认输。"""
        if self.exit_sent or self.win_wait_at is None:
            return
        if self.clock() < self.win_wait_at:
            return
        self.exit_sent = True
        try:
            enemy_hp = self.shadow.hp_status()[2] if self.shadow.ready() else 0.0
        except Exception:
            enemy_hp = 0.0
        self._report_surrender("等待超时（推演失真）", enemy_hp=enemy_hp)

    def _maybe_escape_exit(self):
        """对手断线（playerEscape:true）：一律按"认输负场"上报 battleResult=4。

        2026-11-23/24 五场实证：
        - 报 4（我方 hp=0, dead:false, frameNum ≤ disconnectFrameNum，照抄
          19:29 成功场报文）→ winType=0 正常负场，乱斗币+3；
        - 报 5（逃跑胜）→ winType=2 战斗异常，0 币 0 分（19:50、11-24 19:19 两场）；
        - 不报 → 不稳定（-50 逃跑记录 或 0 币）。
        -50 分是 winType=0 负场的正常扣分（打满全场的负场同样 -50），
        逃跑处罚与加分只与上报结果挂钩，服务器不比对血量精确值。
        """
        if self.exit_sent or self.loaded_at is None or not self.opponent_gone:
            return
        if not isinstance(self.shadow, BattleShadow) or not self.shadow.ready():
            return
        try:
            my_hp, my_max, enemy_hp, enemy_max = self.shadow.hp_status()
        except Exception:
            return
        self.exit_sent = True
        self.battle_over = True
        self._report_surrender("对手断线", enemy_hp=enemy_hp)

    def tick(self):
        if self.stopped.is_set() or self.finished.is_set():
            return
        if self.closed_at is not None:
            if self.clock() - self.closed_at >= CLOSE_GRACE:
                raise RuntimeError("战斗服已断开，仍未收到服务器结算，停止连续匹配")
            return
        while True:
            try:
                route, body = self.pending.get_nowait()
            except queue.Empty:
                break
            if self.stopped.is_set() or self.finished.is_set() or self.closed_at is not None:
                return
            if route == "loaded" and self.loaded_at is None:
                self.team.notify("copy.copyHandler.keyOperation", {
                    "keys": [84],
                    # 与抓包一致：{"teamPs":座位,"ready":true}，真实客户端不带 uid
                    "objs": [{"ready": True, "teamPs": self.seat}]})
                self.loaded_at = self.clock()
                self.next_ping = self.loaded_at + PING_INTERVAL
                if self.fight:
                    self.fighter = KeyFighter(self.team, self.seat,
                                              shadow=self.shadow,
                                              clock=self.clock)
                    # fight_at 在帧号 ≥ COUNTDOWN_FRAMES（倒计时 10 秒）时才置位
                    print("[斗神大会] 双方加载完成，已确认准备，倒计时结束后开打", flush=True)
                else:
                    print("[斗神大会] 双方加载完成，已确认准备，等待服务器结算", flush=True)
            elif route == "frame":
                self._frame(body)
        now = self.clock()
        if self.loaded_at is None:
            if now - self.started_at >= BATTLE_SIGNAL_TIMEOUT:
                raise RuntimeError("等待双方加载完成超时，停止本场")
            return
        last_progress = max(self.loaded_at, self.last_frame_at or self.loaded_at)
        if now - last_progress >= BATTLE_SIGNAL_TIMEOUT:
            raise RuntimeError("战斗帧长时间未推进，停止本场，不提交胜负")
        self._maybe_battle_exit()
        self._maybe_escape_exit()
        self._maybe_win_wait()
        if (not self.battle_over and self.fighter is not None
                and self.fight_at is not None and now >= self.fight_at):
            self.fighter.tick()
        self._log_engine(now)
        if now < self.next_ping:
            return
        sent_at = self.clock()
        stamp = int(time.time() * 1000)
        try:
            reply = _request(self.team, "copy.copyHandler.ping", {"time": stamp}, timeout=3)
        except (TimeoutError, OSError):
            if self.finished.is_set() or self.closed_at is not None or self.stopped.is_set():
                return
            raise RuntimeError("战斗服心跳未确认，停止本场") from None
        if self.finished.is_set() or self.closed_at is not None or self.stopped.is_set():
            return
        # 战斗服心跳可能回 code=500，以原样回显的时间确认，不按业务码判定。
        if _message(reply).get("time") != stamp:
            raise RuntimeError("战斗服心跳回显不符，停止本场")
        self.team.notify("copy.copyHandler.keyOperation", {
            "keys": [84],
            "objs": [{"ping": True, "pingTime": max(0, int((self.clock() - sent_at) * 1000)),
                      "teamPs": self.seat}]})
        self.next_ping = self.clock() + PING_INTERVAL


def _one_match(flow, events, slot, before, match_seconds, battle_seconds, fight=True,
               state=None):
    reply = _match_start(flow, slot)
    if reply.get("robot"):
        robot = reply["robot"]
        if not isinstance(robot, dict) or not robot.get("name") or not robot.get("entityId"):
            raise RuntimeError("机器人匹配缺少对手资料")
        print("[斗神大会] 匹配到机器人，立即提交胜利结算", flush=True)
        result = _checked(flow.request("scene.pvpHandler.robotPVPFinish", {
            "win": 1, "name": robot["name"], "entityId": robot["entityId"]}), "机器人战斗结算")
        if int((result.get("data") or {}).get("winType") or 0) != 1:
            raise RuntimeError("机器人结算未确认胜利，停止连续匹配")
        _log_settlement(result.get("data"))
        _record_daily_coins(state, result.get("data"))
        return _confirm_match(flow, slot, before)
    print("[斗神大会] 已发起匹配", flush=True)
    room_id = None
    team = None
    battle = None
    matched = False
    next_ping = 0.0
    match_deadline = time.monotonic() + match_seconds
    battle_deadline = None
    battle_error = None
    try:
        while True:
            deadline = battle_deadline or match_deadline
            timeout = min(.2 if battle else 2, max(.1, deadline - time.monotonic()))
            try:
                route, body = events.get(timeout=0 if battle_error else timeout)
            except queue.Empty:
                if battle_error:
                    raise battle_error
                route, body = None, {}
            data = _message(body)
            if route == "kicked":
                raise RuntimeError("游戏服断开连接")
            if route == "onPVPFinish":
                if battle:
                    battle.stop()
                _log_settlement(data)
                if battle is not None and battle.opponent_gone:
                    print("[斗神大会] 对方中途断线，本场按无效战斗结算不产收益"
                          "（规则：双方结算结果不一致时战斗无效），乱斗币+0 属正常",
                          flush=True)
                _record_daily_coins(state, data)
                return _confirm_match(flow, slot, before)
            if route == "onCopyAbnormal" and data.get("code") != 200:
                if battle:
                    battle.stop()
                print("[斗神大会] 服务器异常结束本场，停止连续匹配", flush=True)
                return False
            if battle_error:
                continue
            if route == "onPVPMatchResult":
                if data.get("code") != 200:
                    raise RuntimeError("匹配失败：%s" % (data.get("error") or data.get("code")))
                matched = True
                battle_deadline = time.monotonic() + battle_seconds
                print("[斗神大会] 已匹配到对手", flush=True)
            elif route == "onPlayerJoinWaitingRoom":
                room_id = data.get("roomId") or (data.get("room") or {}).get("roomId") or room_id
            elif route == "onPrepareCreateOnlineCopy":
                room_id = data.get("roomId") or room_id
                if not room_id:
                    raise RuntimeError("缺少等待房间号")
                matched = True
                battle_deadline = time.monotonic() + battle_seconds
                flow.game.notify("room.waitingRoomHandler.loadingProgress", {
                    "roomId": room_id, "percent": 100, "version": 1})
                print("[斗神大会] 已上报加载完成", flush=True)
            elif route == "onCreateOnlineCopy" and team is None:
                matched = True
                if battle_deadline is None:
                    battle_deadline = time.monotonic() + battle_seconds
                for key in ("ip", "port", "instId"):
                    if not data.get(key):
                        raise RuntimeError("战斗实例缺少 " + key)
                if 'password' not in data or data['password'] is None:
                    raise RuntimeError('战斗实例缺少 password')
                array_index, player = seat_info(data, flow.uid)
                others = [row for row in (data.get("playerInfos") or [])
                          if isinstance(row, dict) and row is not player]
                # 玩家判断校验：客户端出生位按 users 数组下标定（BattleMapBase
                # L2242/L2511），帧归属/推演按 playerIdIndex——两者必须一致，
                # 否则会左右打反，宁可跳过本场。
                seat = player.get("playerIdIndex")
                opponent_index = others[0].get("playerIdIndex") if len(others) == 1 else None
                if (type(seat) is not int or seat < 0 or type(opponent_index) is not int
                        or opponent_index < 0 or seat == opponent_index):
                    raise RuntimeError("战斗实例缺少有效的双方座位编号，停止本场")
                if seat != array_index:
                    print("[斗神大会] 警告：我方 playerIdIndex=%s 与房内数组下标 %s "
                          "不一致（正常两者恒等），出生侧可能错位，请核对单场日志"
                          % (seat, array_index), flush=True)
                foe = others[0] if others else {}
                side = "左边 x=380" if seat == 0 else "右边 x=1120"
                print("[斗神大会] 身份对账 我方：%s（uid %s，charId %s，数组位%s = %s侧）"
                      % (player.get("name") or "?", flow.uid, player.get("charId"),
                         seat, side), flush=True)
                print("[斗神大会] 身份对账 对手：%s（uid %s，charId %s，数组位%s）"
                      % (foe.get("name") or "?", foe.get("uid"), foe.get("charId"),
                         opponent_index), flush=True)
                print("[斗神大会] 匹配到对手：%s Lv%s 战力%s（%s，charId %s，座位%s）"
                      % (foe.get("name") or "?", foe.get("level") or "?",
                         foe.get("fightPower") or "?", _role_name(foe.get("charId")),
                         foe.get("charId"), foe.get("playerIdIndex")), flush=True)
                try:
                    from raw_capture import set_pvp_match
                    set_pvp_match("inst%s_%s" % (data.get("instId"),
                                                 foe.get("name") or "match"))
                except (ImportError, OSError):
                    pass  # 单场日志失败不影响对局
                team = team_connect(data)
                team.raw_tag = "pvp"  # 战斗服收发走斗神回包通道
                battle = BattleKeepalive(team, seat, opponent_index, events,
                                         fight=fight,
                                         player_infos=data.get("playerInfos"))
                _checked(_request(team, "copy.copyHandler.enter", {
                    "instId": data["instId"], "playerId": str(flow.uid),
                    "password": data["password"], "abnormalFrameNum": 0,
                    "cg": player.get("cg") or data.get("cg") or "cg1"}), "进入战斗服")
                team.notify("copy.copyHandler.loadComplete", {})
                print("[斗神大会] 已进入战斗服，等待双方加载完成", flush=True)
            elif route == "onCreateOnlineCopyError":
                raise RuntimeError("创建战斗实例失败：%s" % (data.get("error") or data))
            elif route == "onPlayerLeaveWaitingRoom":
                print("[斗神大会] 对手离开等待房间，继续等待服务器结算", flush=True)
            now = time.monotonic()
            if now >= (battle_deadline or match_deadline):
                print("[斗神大会] %s超时，本场停止"
                      % (("战斗" if fight else "挂机") if matched else "匹配"), flush=True)
                return False
            if battle:
                try:
                    battle.tick()
                except RuntimeError as exc:
                    # 心跳等待期间游戏服可能已结算，先处理已入队的终态。
                    battle_error = exc
            elif room_id and now >= next_ping:
                flow.request("room.waitingRoomHandler.ping", {
                    "roomId": str(room_id), "code": 200,
                    "time": int(time.time() * 1000)})
                next_ping = time.monotonic() + 5
    finally:
        try:
            from raw_capture import set_pvp_match
            set_pvp_match(None)  # 单场日志收口
        except (ImportError, OSError):
            pass
        if battle:
            battle.stop()
        if team:
            team.disconnect()
        if not matched:
            try:
                flow.request("scene.pvpHandler.matchCancel", {})
            except Exception:
                pass


def main():
    parser = argparse.ArgumentParser(description="斗神大会匹配，默认3场")
    parser.add_argument("--matches", type=int, default=3)
    parser.add_argument("--match-seconds", type=int, default=90)
    parser.add_argument("--battle-seconds", type=int, default=600)
    parser.add_argument("--no-fight", action="store_true",
                        help="纯挂机，不发战斗按键（旧行为）")
    parser.add_argument("--coin-target", type=int, default=0,
                        help="今日乱斗币目标（0-20），达到即提前收工；0=不启用")
    parser.add_argument("--raw-log", action="store_true",
                        help="记录斗神通信收发数据到 logs/斗神回包_日期.log")
    args = parser.parse_args()
    if args.matches < 1:
        parser.error("匹配场数须为正整数")
    if not 0 <= args.coin_target <= 20:
        parser.error("乱斗币目标须为 0～20（0=不启用）")
    if args.match_seconds < 10 or not 60 <= args.battle_seconds <= 600:
        parser.error("匹配至少等待10秒，单场挂机时间须为60～600秒")
    flow = None
    try:
        from raw_capture import set_pvp_enabled, set_pvp_match
        set_pvp_enabled(bool(args.raw_log))  # 斗神通道：连接带 raw_tag="pvp" 才落盘
        from runtime_paths import config_path
        with Path(config_path("account.local.json")).open(encoding="utf-8") as stream:
            account = json.load(stream)
        slot = int(account.get("record_index", 0))
        flow, info = connect(account, slot)
        game = getattr(flow, "game", flow)  # 游戏服真实连接（ResidentFlow 包装时也要打标）
        game.raw_tag = "pvp"
        events = queue.Queue()
        for route in EVENTS:
            flow.on(route, lambda body, name=route: events.put((name, body)))
        progress = _task_progress(info)
        state = {}
        coins = _daily_coins(info)
        season = info.get("pvpSeason") if isinstance(info, dict) else None
        escape = (season or {}).get("escape")
        escape_text = ("，今日逃跑 %d/3（对手断线的异常战斗也会计入）" % escape
                       if type(escape) is int and escape > 0 else "")
        print("[斗神大会] 存档槽 %d，今日任务 %s，今日乱斗币 %d，本次计划 %d 场%s%s" %
              (slot, "%d/%d" % (progress, TARGET) if progress is not None else "未显示",
               coins, args.matches,
               "，目标 %d" % args.coin_target if args.coin_target else "",
               escape_text), flush=True)
        if args.coin_target and coins >= args.coin_target:
            print("[斗神大会] 今日乱斗币已 %d/%d，无需再打" % (coins, args.coin_target),
                  flush=True)
            return 0
        for number in range(args.matches):
            while not events.empty():
                events.get_nowait()
            print("[斗神大会] 第 %d/%d 场" % (number + 1, args.matches), flush=True)
            if not _one_match(flow, events, slot, _match_count(info),
                              args.match_seconds, args.battle_seconds,
                              fight=not args.no_fight, state=state):
                break
            info = enter(flow, slot)
            coins = max(state.get("coins") or 0, _daily_coins(info))
            if args.coin_target and coins >= args.coin_target:
                print("[斗神大会] 今日乱斗币已 %d/%d，提前收工" % (coins, args.coin_target),
                      flush=True)
                break
            if number + 1 < args.matches:
                time.sleep(3)
    except (OSError, ValueError, RuntimeError) as exc:
        print("[斗神大会] %s" % exc, flush=True)
        return 1
    finally:
        try:
            from raw_capture import set_pvp_enabled
            set_pvp_enabled(False)  # 长连接复用时防止后续任务被误记进斗神回包
        except Exception:
            pass
        if flow:
            flow.disconnect()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
