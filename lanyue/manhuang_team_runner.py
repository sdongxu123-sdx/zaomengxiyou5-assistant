"""One strictly confirmed, non-retrying Manhuang two/three-player receipt run.

The public ids identify local saved sessions. Credentials stay in this child
process and are never put into events, receipts or the request file.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time
from collections import Counter
from pathlib import Path

PREFIX = "@@LANYUE_MH_TEAM@@"
CREATE_ROOM = "room.waitingRoomHandler.createWaitingRoom"
SET_PASSWORD = "room.waitingRoomHandler.setPasswordForWaitingRoom"
JOIN_ROOM = "room.waitingRoomHandler.joinWaitingRoom"
CHANGE_STATUS = "room.waitingRoomHandler.changePlayerStatus"
PREPARE = "room.waitingRoomHandler.prepareCreateOnlineCopy"
LOADING = "room.waitingRoomHandler.loadingProgress"
EXIT_ROOM = "room.waitingRoomHandler.exitWaitingRoom"
DROP = "scene.copyHandler.getDungeonTreasureDrop"
REWARD = "scene.copyHandler.getDungeonTreasureReward"
PROFILE_ID = re.compile(r"[0-9a-f]{16}\Z")


class TeamAbort(Exception):
    pass


def _ok(reply):
    return isinstance(reply, dict) and reply.get("code") == 200 and not reply.get("error")


def _need(condition, message):
    if not condition:
        raise TeamAbort(message)


def _decimal_id(value):
    """Accept a JSON integer or its plain ASCII decimal wire form."""
    if type(value) is int:
        return value
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value)
    return None


def resolve_profiles(app_dir, selections):
    """Resolve public ids against local account files inside the child only."""
    _need(isinstance(selections, list) and 2 <= len(selections) <= 3,
          "请选择两个或三个不同的本机存档。")
    ids = []
    for row in selections:
        _need(isinstance(row, dict) and set(row) == {"profile_id"}
              and isinstance(row.get("profile_id"), str)
              and PROFILE_ID.fullmatch(row["profile_id"]) is not None,
              "组队账号选择格式无效。")
        ids.append(row["profile_id"])
    _need(len(set(ids)) == len(ids), "同一个本机存档不能重复加入队伍。")
    found = {}
    for path in sorted((Path(app_dir) / "accounts").glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if not isinstance(raw, dict):
            continue
        uid, name, cookies = raw.get("uid"), raw.get("username"), raw.get("cookies")
        slot = raw.get("record_index", 0)
        if (isinstance(uid, bool) or not isinstance(uid, (int, str)) or not str(uid).strip()
                or not isinstance(name, str) or not name or not isinstance(cookies, dict)
                or any(not cookies.get(k) for k in ("USESSIONID", "Uauth", "Pauth", "Xauth"))
                or type(slot) is not int or not 0 <= slot <= 7):
            continue
        public_id = hashlib.sha256(str(uid).encode("utf-8")).hexdigest()[:16]
        if public_id in ids:
            found[public_id] = raw
    _need(set(found) == set(ids), "所选本机存档已变化，请重新读取账号列表。")
    return [found[i] for i in ids]


class _Runtime:
    def __init__(self):
        core = Path(__file__).resolve().parent.parent / "engine" / "core"
        if str(core) not in sys.path:
            sys.path.insert(0, str(core))
        import teacher_trial
        from halo_solo import _request
        from pypomelo.client import PomeloClient
        from lanyue_weekly_pve_runner import (
            _man_state, _inventory, _has_room, _gains, _wallet, _same_wallet,
            _no_consume, _policy_manhuang, MULTI_IDS,
        )
        self.connect = teacher_trial.connect
        self.enter = teacher_trial.enter
        self.request = _request
        self.client_factory = PomeloClient
        self.sleep = time.sleep
        self.state = _man_state
        self.inventory = _inventory
        self.has_room = _has_room
        self.gains = _gains
        self.wallet = _wallet
        self.same_wallet = _same_wallet
        self.no_consume = _no_consume
        self.policy = _policy_manhuang
        self.ids = MULTI_IDS


def execute(request, rt=None, emit=None):
    """Run from full preflight through readback; never retries a submitted round."""
    attempted = False
    completed = 0
    total_rewards = 0
    sessions, teams, room_id = [], [], None
    rt = rt or _Runtime()
    emit = emit or (lambda event: print(PREFIX + json.dumps(event, ensure_ascii=False), flush=True))
    try:
        _need(isinstance(request, dict) and request.get("schema") == 1, "请求格式无效。")
        mid, rounds, selections = request.get("mid"), request.get("rounds"), request.get("profiles")
        _need(type(mid) is int and mid in rt.ids, "所选关卡不在官方蛮荒多人白名单中。")
        _need(type(rounds) is int and 1 <= rounds <= 5, "最多执行轮数只能是1至5。")
        accounts = resolve_profiles(request["app_dir"], selections)
        emit({"type": "stage", "stage": "connecting"})
        for index, raw in enumerate(accounts):
            slot = raw.get("record_index", 0)
            _need(type(slot) is int and 0 <= slot <= 7, "存档槽位无效。")
            flow, info = rt.connect(raw, slot)
            sessions.append({"number": index + 1, "flow": flow, "info": info, "slot": slot})
        emit({"type": "stage", "stage": "checking"})
        policy = rt.policy()
        _need(isinstance(policy, dict) and isinstance(policy.get("stages"), dict), "官方配置资料无效。")
        chosen = policy["stages"].get(str(mid))
        _need(isinstance(chosen, dict) and type(chosen.get("mid")) is int
              and chosen.get("mid") == mid + 10000
              and isinstance(chosen.get("classes"), dict) and chosen["classes"],
              "所选关卡没有可核对的官方奖励分类。")
        _need(all(type(v) is int and v in (0, 1) for v in chosen["classes"].values()),
              "奖励分类配置格式异常。")
        expected_uids = set()
        for session in sessions:
            info, flow = session["info"], session["flow"]
            _need(isinstance(info, dict), "存档资料格式异常。")
            uid = str(info.get("uid") or "")
            _need(uid and uid not in expected_uids, "未读到唯一的角色标识，停止组队。")
            expected_uids.add(uid)
            session["uid"] = uid
            state = rt.state(info, None)
            dungeon = info.get("dungeon")
            _need(isinstance(dungeon, dict), "通关资料缺失。")
            try:
                from engine.core.lanyue_first_clear import main_pass_count
            except ImportError:
                from lanyue_first_clear import main_pass_count
            passed = main_pass_count(info, mid)
            if not (type(passed) is int and passed > 0):
                try:
                    from engine.core.lanyue_manhuang_unlock import unlock_state
                except ImportError:
                    from lanyue_manhuang_unlock import unlock_state
                state_code = unlock_state(info, mid)
                detail = {"unlocked": "已解锁但尚无通关记录，请先完成首通",
                          "locked": "前置关卡尚未通关，请先完成前置",
                          "unknown": "无法核对官方解锁条件，请刷新存档"}[state_code]
                _need(False, "至少一个所选存档尚无该关通关记录：%s；未建房、未领奖。" % detail)
            _need(state["remain"] > 0, "至少一个所选存档没有剩余共享宝箱次数，未建房、未领奖。")
            _need(state["remain"] <= policy["max"], "共享宝箱次数超过官方上限，停止。")
            totals, free = rt.inventory(info, None)
            _need(rt.has_room(chosen["classes"], totals, free, None),
                  "至少一个角色普通背包空位不足，未建房、未自动出售或合并。")
            session.update(state=state, totals=totals, free=free, wallet=rt.wallet(flow))
        planned = min(rounds, min(s["state"]["remain"] for s in sessions))
        _need(planned >= 1, "没有可执行轮数。")
        for session in sessions:
            def callback(event, s=session):
                def receive(payload):
                    if not isinstance(payload, dict):
                        return
                    if event == "onPrepareCreateOnlineCopy":
                        s["prepared"].set()
                    elif event == "onCreateOnlineCopy" and _decimal_id(payload.get("copyType")) == mid:
                        s["online"] = payload
                        s["online_event"].set()
                return receive
            session["flow"].on("onPrepareCreateOnlineCopy", callback("onPrepareCreateOnlineCopy"))
            session["flow"].on("onCreateOnlineCopy", callback("onCreateOnlineCopy"))
        for number in range(1, planned + 1):
            for session in sessions:
                session.update(prepared=threading.Event(), online_event=threading.Event(), online=None, chest=None)
            host = sessions[0]
            # Everything before this boundary is a read. From here on every
            # exception is an unknown outcome; this method never loops back.
            emit({"type": "stage", "stage": "submitting"})
            attempted = True
            made = host["flow"].request(CREATE_ROOM, {"dungeonId": mid, "type": "dungeon3"})
            _need(_ok(made) and isinstance(made.get("room"), dict)
                  and made["room"].get("roomId") not in (None, "", 0), "创建多人房间失败。")
            room_id = made["room"]["roomId"]
            password = "%04d" % secrets.randbelow(10000)
            locked = host["flow"].request(SET_PASSWORD, {"roomId": room_id, "pwd": password})
            _need(_ok(locked), "设置房间密码失败。")
            last_room = made["room"]
            for session in sessions[1:]:
                joined = session["flow"].request(JOIN_ROOM, {"roomId": room_id, "pwd": password})
                _need(_ok(joined) and isinstance(joined.get("room"), dict), "队员加入房间失败。")
                last_room = joined["room"]
            players = last_room.get("players")
            _need(isinstance(players, list) and all(isinstance(row, dict) for row in players),
                  "房间成员资料异常。")
            _need({str(row.get("uid")) for row in players} == expected_uids
                  and len(players) == len(sessions), "房间成员与所选账号不一致，停止且不重试。")
            for session in sessions:
                _need(_ok(session["flow"].request(CHANGE_STATUS, {"roomId": room_id, "status": 1})),
                      "队员准备状态提交失败。")
            rt.sleep(0.5)
            _need(_ok(host["flow"].request(PREPARE, {"roomId": room_id})), "房间准备开局失败。")
            for session in sessions:
                _need(session["prepared"].wait(15), "未收到准备通知，停止且不重试。")
            for percent in (5, 50, 100):
                for session in sessions:
                    session["flow"].game.notify(LOADING, {"roomId": room_id, "percent": percent, "version": 1})
                rt.sleep(0.5)
            for session in sessions:
                _need(session["online_event"].wait(30) and isinstance(session["online"], dict),
                      "未收到战斗实例通知。")
            first = host["online"]
            port_value = first.get("port")
            port = _decimal_id(port_value)
            _need(isinstance(first.get("ip"), str) and first["ip"]
                    and port is not None and 0 < port < 65536
                    and type(first.get("instId")) in (int, str)
                    and str(first.get("instId")) not in ("", "0"), "战斗实例地址或编号异常。")
            instance_id = str(first["instId"])
            for session in sessions[1:]:
                other = session["online"]
                _need(isinstance(other.get("ip"), str)
                      and other.get("ip") == first["ip"]
                      and _decimal_id(other.get("port")) == port
                      and type(other.get("instId")) in (int, str)
                      and str(other.get("instId")) == instance_id,
                      "各账号收到的战斗实例不一致。")
            rows = first.get("playerInfos")
            _need(isinstance(rows, list) and all(isinstance(row, dict) for row in rows),
                  "实例玩家资料异常。")
            _need({str(row.get("uid") or row.get("playerId")) for row in rows} == expected_uids
                  and len(rows) == len(sessions), "实例玩家与登录账号不一致。")
            emit({"type": "stage", "stage": "verifying", "round": number})
            try:
                for session in sessions:
                    online = session["online"]
                    team = rt.client_factory()
                    connected = threading.Event()
                    team.connect(online["ip"], port, user={},
                                 handshake_cb=lambda _arg: connected.set())
                    teams.append(team)
                    _need(connected.wait(12), "战斗服握手超时。")
                    session["team"] = team
                    session["loaded"] = threading.Event()
                    team.on("onAllLoadComplete", lambda _d, s=session: s["loaded"].set())
                    entered = rt.request(team, "copy.copyHandler.enter", {
                        "instId": online["instId"], "playerId": session["uid"],
                        "password": online.get("password"), "abnormalFrameNum": 0,
                        "cg": online.get("cg") or "cg1",
                    }, 15)
                    _need(_ok(entered), "进入战斗实例失败。")
                    team.notify("copy.copyHandler.loadComplete", {})
                for session in sessions:
                    _need(session["loaded"].wait(30), "等待队伍加载完成超时。")
                rt.sleep(2)
                for session in sessions:
                    finished = rt.request(session["team"], "copy.copyHandler.battleExit", {
                        "battleResult": 4, "playerInfo": [], "data": [], "frameNum": 0, "bossHp": 0,
                    }, 15)
                    _need(_ok(finished), "队伍结算请求失败。")
                rt.sleep(3)
                for session in sessions:
                    session["chest"] = Counter()
                    found = session["flow"].request(DROP, {})
                    _need(_ok(found), "查询多人共享宝箱掉落失败。")
                    rows = found.get("drop")
                    _need(isinstance(rows, list) and rows, "共享宝箱没有可核对的掉落列表。")
                    indices = []
                    for ordinal, row in enumerate(rows):
                        _need(isinstance(row, dict), "共享宝箱掉落记录格式异常。")
                        index = row.get("dropIndex", ordinal)
                        _need(type(index) is int and index >= 0 and index not in indices,
                              "共享宝箱掉落序号无效或重复。")
                        indices.append(index)
                    for position, index in enumerate(indices):
                        reward = session["flow"].request(REWARD, {"i": index})
                        _need(_ok(reward), "领取多人共享宝箱奖励失败。")
                        rt.no_consume(session["flow"], reward, "蛮荒组队领奖")
                        items, _unused = rt.gains(reward, chosen["classes"], None, None, "蛮荒组队宝箱")
                        _need(bool(items), "本次奖励回包没有配置内的材料。")
                        session["chest"].update(items)
                        rt.same_wallet(session["flow"], session["wallet"], "组队领奖")
                        if position + 1 < len(indices):
                            rt.sleep(0.35)
                for session in sessions:
                    fresh = rt.enter(session["flow"], session["slot"])
                    _need(isinstance(fresh, dict) and str(fresh.get("uid")) == session["uid"],
                          "结算后回读的角色与提交前不一致。")
                    after = rt.state(fresh, None)
                    _need(after["marker"] == session["state"]["marker"] and after["day"] == session["state"]["day"],
                          "结算跨过重置时间或标记变化，停止后续轮次。")
                    _need(after["remain"] == session["state"]["remain"] - 1,
                          "结算后共享宝箱次数未恰减一次。")
                    after_totals, after_free = rt.inventory(fresh, None)
                    expected = session["totals"].copy()
                    expected.update(session["chest"])
                    _need(after_totals == expected, "结算后背包材料与发奖回包不一致。")
                    rt.same_wallet(session["flow"], session["wallet"], "组队结算核验后")
                    session.update(info=fresh, state=after, totals=after_totals, free=after_free)
                completed += 1
                total_rewards += sum(sum(s["chest"].values()) for s in sessions)
                emit({"type": "log", "text": f"多人蛮荒第{number}轮已回读核对：{len(sessions)}位成员各扣1次共享次数并核对入包。"})
            finally:
                for team in teams:
                    try:
                        team.disconnect()
                    except Exception:
                        pass
                teams.clear()
                if room_id is not None:
                    try:
                        host["flow"].request(EXIT_ROOM, {"roomId": room_id})
                    except Exception:
                        pass
                    room_id = None
            # Let the previous room close before opening the next one. This
            # happens only after every member's receipt and inventory matched.
            if number < planned:
                rt.sleep(1.2)
        _need(completed == planned, "执行轮数与确认计划不一致。")
        return {"type": "result", "status": "done",
                "receipt": {"mid": mid, "members": len(sessions), "requested": rounds,
                            "planned": planned, "completed": completed, "reward_pieces": total_rewards}}
    except (TeamAbort, RuntimeError) as exc:
        return {"type": "error", "status": "unknown" if attempted else "failed",
                "message": str(exc) + ("" if not attempted else " 流程已到提交边界，请先核对各账号宝箱次数和背包，勿连续重试。")}
    except Exception as exc:
        return {"type": "error", "status": "unknown" if attempted else "failed",
                "message": (f"多人流程异常（{type(exc).__name__}）；已核对完成{completed}轮。 流程已到提交边界，请先核对各账号宝箱次数和背包，勿连续重试。" if attempted
                            else f"提交前读取或连接异常（{type(exc).__name__}），未建房。")}
    finally:
        for team in teams:
            try:
                team.disconnect()
            except Exception:
                pass
        for session in sessions:
            try:
                session["flow"].disconnect()
            except Exception:
                pass


def main(argv=None):
    """Read the capability-bound request once and emit one terminal event."""
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 1:
        return 2
    try:
        path = Path(args[0])
        request = json.loads(path.read_text(encoding="utf-8"))
        token = request.get("token")
        if (not isinstance(token, str) or not token
                or os.environ.get("LANYUE_MH_TEAM_CHILD_CAPABILITY") != token):
            return 3
        terminal = execute(request)
    except Exception as exc:
        terminal = {"type": "error", "status": "failed",
                    "message": f"多人适配器读取请求失败（{type(exc).__name__}）。"}
    print(PREFIX + json.dumps(terminal, ensure_ascii=False), flush=True)
    return 0 if terminal.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
