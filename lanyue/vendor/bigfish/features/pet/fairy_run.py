# -*- coding: utf-8 -*-
"""幻兽试炼（幻兽派遣）编排层。

Web 工具箱页面靠这里的 __FAIRY_*__ 标记事件渲染三档表格：
  __FAIRY_STATE__    只读状态（档位 + 任务 + 奖励 + 可派组合 + 配额）
  __FAIRY_RESULT__   一次动作的结果（附最新 state）
  __FAIRY_ERROR__    执行失败
命令行默认只打两行摘要，加 --verbose 打印完整文字表格。

默认【只读看状态】。写操作都要显式加参数：
  （无参）                  只读：3 个档位现状 + 今日配额 + 可派情况，
                            并顺带用同一份存档推一份 __FEED_STATE__（喂养表）
  --refresh                 刷新任务（优先用每日免费次数，用完自动拒绝）
  --refresh --ticket        强制用点券刷新
  --collect --pos N         给第 N 档派遣（自动挑满足条件的 2 只幻兽）
  --collect --pos N --ids A,B   指定两只幻兽 entityId
  --collect-all             一键派遣：把所有可派的档位都派出去
  --reward [--pos N]        领取奖励（不指定 pos 则领所有可领的）
  --complete --pos N        用点券(10)立即完成
  --reset --pos N           用点券(100)提前召回
  --buy                     用点券(100)购买今日派遣次数
  --apply                   对所有写操作生效；缺省是预演

安全约束：每个动作最多发送一次请求，失败（含服务器拒绝）都不重发；
一键派遣按档位逐条发送，某档被拒就停在该档、不重发被拒的那一条；
写操作后重新进入存档一次，把最新档位与配额推回页面。

用法示例：
  python fairy_run.py
  python fairy_run.py --refresh --apply
  python fairy_run.py --collect --pos 0 --apply
  python fairy_run.py --collect-all --apply
  python fairy_run.py --reward --apply
"""
import os
import sys
import time
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path


HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)

import fairy_api as api   # noqa: E402
import fairy_data as fd   # noqa: E402

TOOLBOX = HERE
sys.path.insert(0, TOOLBOX)
import daily_auto as da  # noqa: E402
import events  # noqa: E402
import session  # noqa: E402


def connect():
    return session.connect({"uid": da.UID, "username": da.USERNAME,
                            "cookies": da.COOKIES})


def entry(flow):
    return session.enter(flow, da.RECORD_INDEX)


def _fmt_left(ms):
    if ms <= 0:
        return "已到期"
    secs = int(ms // 1000)
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    return "%d小时%02d分%02d秒" % (h, m, s)


def get_status(info, config_dir=fd.DEFAULT_CONFIG_DIR):
    """只读状态：3 个档位的任务、奖励、派遣情况、可派性。"""
    help_ = fd.load_help(config_dir)
    tasks = fd.load_tasks(config_dir)
    all_reward_ids = sorted({r for t in tasks.values() for r in t["rewardIds"]})
    rewards = fd.load_rewards(all_reward_ids, config_dir)
    fairies = fd.list_fairies(info, config_dir)
    q = api.quota(info, help_)
    slots = api.slots(info)

    rows = []
    for pos in range(int(help_["stallNum"])):
        slot = slots.get(pos)
        st = api.slot_state(slot)
        task = tasks.get((slot or {}).get("id"))
        names = {r["subType"]: r["name"]
                 for node in rewards.values() for r in node["items"]}
        # 该档位的奖励：优先用服务器下发的 reward，其次用配表
        slot_reward = None
        if isinstance(slot, dict) and slot.get("reward"):
            slot_reward = []
            for entry_ in slot["reward"]:
                sub = entry_.get("subType")
                try:
                    sub_i = int(sub)
                except (TypeError, ValueError):
                    sub_i = sub
                slot_reward.append({
                    "subType": sub_i,
                    "count": entry_.get("count", 1),
                    "name": names.get(sub_i) or ("item%s" % sub_i),
                })
        pick = fd.pick_fairies(task, fairies) if task else None
        rows.append({
            "pos": pos, "state": st, "task": task,
            "slotReward": slot_reward, "pick": pick,
            "fairyIds": (slot or {}).get("fairy") or [],
        })
    return {"recordName": info.get("name"), "help": help_, "quota": q,
            "slots": rows, "fairies": fairies, "rewards": rewards,
            "tasks": tasks}


def log(message):
    print(message, flush=True)


def emit(kind, payload):
    """kind 是完整事件名（FAIRY_STATE/FAIRY_RESULT/FAIRY_ERROR），标记形如 __FAIRY_STATE__{json}。"""
    events.emit(kind, payload)


def state_payload(st):
    """把 get_status 的结果整理成页面表格直接可用的行。"""
    help_ = st["help"]
    alloc = _allocate(st)
    rows = []
    for row in st["slots"]:
        task = row["task"]
        task_text = ""
        reward_text = ""
        if task:
            task_text, reward_texts = fd.describe_task(task, st["rewards"])
            reward_text = " / ".join(reward_texts)
        # 可派组合优先用“跨档位互不重复”的分配结果，避免两档选中同一只幻兽。
        pick = alloc.get(row["pos"]) or row["pick"] or {}
        ok = bool(pick.get("ok"))
        picked = [pick.get("first"), pick.get("second")] if ok else []
        names = []
        ids = []
        for f in picked:
            if f:
                names.append("%s(%d阶)" % (f["name"], f["step"]))
                ids.append(f["entityId"])
        sent = [fd.fairy_by_entity(fid, st["fairies"]) for fid in row["fairyIds"]]
        sent_text = "、".join("%s(%d阶)" % (f["name"], f["step"])
                              for f in sent if f)
        if not sent_text:
            sent_text = "、".join(str(fid) for fid in row["fairyIds"])
        state = row["state"]
        rows.append({
            "pos": row["pos"],
            "state": state["state"],
            "stateText": _state_text(state),
            "remainText": (_fmt_left(state["remainMs"])
                           if state["state"] == "running" else ""),
            "dispatched": state["dispatched"],
            "claimable": state["claimable"],
            "taskText": task_text,
            "taskName": task["name"] if task else "",
            "grade": task["grade"] if task else "",
            "cdText": task["cdText"] if task else "",
            "require": (task["describe"].replace("\n", " + ")
                        if task and task["describe"] else ""),
            "rewardText": reward_text,
            "slotRewardText": "、".join(
                "%s×%s" % (r["name"], r["count"])
                for r in (row["slotReward"] or [])),
            "sentText": sent_text,
            "canDispatch": ok and not state["dispatched"],
            "pickText": " + ".join(names),
            "pickIds": ids,
            "reason": pick.get("reason") or ("任务不在配表里" if not task else ""),
        })
    q = st["quota"]
    return {
        "recordName": st["recordName"],
        "slot": da.RECORD_INDEX,
        "quota": q,
        "costs": {"refreshTicket": help_["refreshTicket"],
                  "sendTicket": help_["sendTicket"],
                  "completeTicket": help_["completeTicket"]},
        "stallNum": int(help_["stallNum"]),
        "slots": rows,
        "fairies": [{"entityId": f["entityId"], "name": f["name"],
                     "step": f["step"], "equipped": f.get("equipped")}
                    for f in st["fairies"]],
        "summary": {
            "canDispatch": [r["pos"] for r in rows if r["canDispatch"]],
            "claimable": [r["pos"] for r in rows if r["claimable"]],
            "running": [r["pos"] for r in rows if r["state"] == "running"],
        },
    }


def print_summary(st):
    q = st["quota"]
    payload = state_payload(st)
    log("存档: %s（槽位 %d）  幻兽 %d 只" % (
        st["recordName"], da.RECORD_INDEX, len(st["fairies"])))
    log("今日配额: 免费刷新 %d/%d（剩 %d）| 点券刷新 %d/%d | 派遣 %d/%d（剩 %d）"
        % (q["refreshFreeUsed"], q["refreshFreeTotal"], q["refreshFreeLeft"],
           q["refreshTicketUsed"], q["refreshTicketTotal"],
           q["sendUsed"], q["sendTotal"], q["sendLeft"]))
    log("可派遣档位 %s | 可领取 %s | 派遣中 %s" % (
        payload["summary"]["canDispatch"] or "无",
        payload["summary"]["claimable"] or "无",
        payload["summary"]["running"] or "无"))


def emit_state(flow):
    """重新进入存档读一次状态并推送给页面。"""
    st = get_status(entry(flow))
    emit("FAIRY_STATE", state_payload(st))
    return st


def emit_feed_state(info):
    """无参读取时顺带把喂养表格的数据也推一份——用同一份存档资料，不再多发包。"""
    try:
        import fairy_feed_run as ffr
        payload = ffr.state_payload(ffr.get_status(info))
        payload["slot"] = da.RECORD_INDEX
        ffr.emit("FEED_STATE", payload)
    except Exception as exc:
        log("[幻兽喂养] 状态读取失败：%s" % exc)


def _print_status(st):
    print("存档: %s" % st["recordName"])
    q = st["quota"]
    print("今日配额: 免费刷新 %d/%d（剩 %d）| 点券刷新 %d/%d | 派遣 %d/%d（剩 %d）"
          % (q["refreshFreeUsed"], q["refreshFreeTotal"], q["refreshFreeLeft"],
             q["refreshTicketUsed"], q["refreshTicketTotal"],
             q["sendUsed"], q["sendTotal"], q["sendLeft"]))
    help_ = st["help"]
    print("消耗: 点券刷新 %s/次 | 提前召回 %s | 立即完成 %s | 买次数 %s"
          % (help_["refreshTicket"], help_["sendTicket"],
             help_["completeTicket"], help_["sendTicket"]))

    print("\n=== 三个档位 ===")
    for row in st["slots"]:
        task = row["task"]
        slot_reward = row["slotReward"]
        print("\n[档位 %d] %s" % (row["pos"], _state_text(row["state"])))
        if task:
            line, reward_texts = fd.describe_task(task, st["rewards"])
            print("   任务: %s" % line)
            if task["describe"]:
                print("   要求: %s" % task["describe"].replace("\n", " + "))
            if reward_texts:
                print("   配表奖励: %s" % " / ".join(reward_texts))
        else:
            print("   任务: （服务器给的 id 不在配表里：%s）"
                  % (row["task"] if row["task"] else "无"))
        if slot_reward:
            print("   本档奖励(服务器): %s"
                  % "、".join("%s×%s" % (r["name"], r["count"]) for r in slot_reward))
        if row["fairyIds"]:
            for fid in row["fairyIds"]:
                f = fd.fairy_by_entity(fid, st["fairies"])
                if f:
                    print("   已派幻兽: %s %d阶" % (f["name"], f["step"]))
                else:
                    print("   已派幻兽: %s" % fid)
        pick = row["pick"]
        if pick and not row["state"]["dispatched"]:
            if pick["ok"]:
                print("   可派遣: %s(%d阶) + %s(%d阶)"
                      % (pick["first"]["name"], pick["first"]["step"],
                         pick["second"]["name"], pick["second"]["step"]))
            else:
                print("   不可派遣: %s" % pick["reason"])

    print("\n=== 背包幻兽 (%d 只) ===" % len(st["fairies"]))
    for f in st["fairies"]:
        print("  %-12s %d阶  %s" % (f["name"], f["step"], f["entityId"]))

    # 汇总：哪些档位现在能派、哪些能领
    q = st["quota"]
    alloc = _allocate(st)
    can_collect = [r["pos"] for r in st["slots"]
                   if not r["state"]["dispatched"] and alloc.get(r["pos"], {}).get("ok")]
    claimable = [r["pos"] for r in st["slots"] if r["state"]["claimable"]]
    running = [r["pos"] for r in st["slots"] if r["state"]["state"] == "running"]
    print("\n=== 汇总 ===")
    print("  可派遣档位: %s（今日派遣 %d/%d，剩 %d）"
          % (can_collect or "无", q["sendUsed"], q["sendTotal"], q["sendLeft"]))
    print("  可领取档位: %s" % (claimable or "无"))
    print("  派遣中档位: %s" % (running or "无"))


def _allocate(st):
    """给可派遣的档位各自分配（互不重复的）幻兽组合。

    幻兽只能同时派一处，所以先到先得，后面档位用剩下的幻兽再挑。
    """
    used = set()
    # 正在派遣中的幻兽先占用
    for row in st["slots"]:
        if row["state"]["dispatched"]:
            used.update(row["fairyIds"])
    out = {}
    for row in st["slots"]:
        if row["state"]["dispatched"]:
            continue
        if not row["task"]:
            out[row["pos"]] = {"ok": False, "reason": "任务不在配表里"}
            continue
        pool = [f for f in st["fairies"] if f["entityId"] not in used]
        pick = fd.pick_fairies(row["task"], pool)
        if pick["ok"]:
            used.add(pick["first"]["entityId"])
            used.add(pick["second"]["entityId"])
        out[row["pos"]] = pick
    return out


def _state_text(st):
    return {
        "idle": "空档（可派遣）",
        "running": "派遣中（剩 %s）" % _fmt_left(st["remainMs"]),
        "claimable": "已到期（可领取）",
        "empty": "无数据",
    }.get(st["state"], st["state"])


# ---------- 动作 ----------

def do_refresh(flow, info, apply=False, use_ticket=False,
               config_dir=fd.DEFAULT_CONFIG_DIR):
    help_ = fd.load_help(config_dir)
    q = api.quota(info, help_)
    if not apply:
        if q["refreshFreeLeft"] > 0 and not use_ticket:
            return False, ("预演：将用【免费】刷新（今日剩 %d 次），加 --apply 执行"
                           % q["refreshFreeLeft"]), None
        if use_ticket or q["refreshFreeLeft"] <= 0:
            if q["refreshTicketLeft"] <= 0:
                return False, "预演：点券刷新次数也已达上限（%d/%d）" % (
                    q["refreshTicketUsed"], q["refreshTicketTotal"]), None
            return False, ("预演：将用【点券】刷新，消耗 %d 点券（今日点券刷新 %d/%d），"
                           "加 --apply 执行" % (help_["refreshTicket"],
                                             q["refreshTicketUsed"],
                                             q["refreshTicketTotal"])), None
    if use_ticket:
        if q["refreshTicketLeft"] <= 0:
            return False, ("点券刷新已达今日上限 %d/%d，不刷新"
                           % (q["refreshTicketUsed"], q["refreshTicketTotal"])), None
    else:
        if q["refreshFreeLeft"] <= 0:
            return False, ("今日免费刷新次数已用完（%d/%d），如需继续请加 --ticket "
                           "用点券刷新（%d 点券/次）"
                           % (q["refreshFreeUsed"], q["refreshFreeTotal"],
                              help_["refreshTicket"])), None
    raw = api.refresh(flow, use_ticket=use_ticket, config_dir=config_dir)
    new_q = api.quota_from_reply(raw, help_) or q
    return True, ("已刷新（%s）：免费剩 %d，点券 %d/%d，消耗 %s"
                  % ("点券" if use_ticket else "免费",
                     new_q["refreshFreeLeft"], new_q["refreshTicketUsed"],
                     new_q["refreshTicketTotal"],
                     api.format_give(raw) or "无")), raw


def do_collect(flow, info, pos, ids=None, apply=False,
               config_dir=fd.DEFAULT_CONFIG_DIR):
    if pos is None:
        return False, "派遣需要指定 --pos N", None
    pos = int(pos)
    st = get_status(info, config_dir)
    row = next((r for r in st["slots"] if r["pos"] == int(pos)), None)
    if row is None:
        return False, "档位 %s 不存在" % pos, None
    if row["state"]["dispatched"]:
        return False, "档位 %d 已经派遣过了（%s）" % (pos, _state_text(row["state"])), None
    if st["quota"]["sendLeft"] <= 0:
        return False, ("今日派遣次数已用完（%d/%d）"
                       % (st["quota"]["sendUsed"], st["quota"]["sendTotal"])), None
    if ids:
        fairy_ids = list(ids)
    else:
        # 用跨档位分配结果：正在别处派遣的幻兽不能重复派出去
        pick = _allocate(st).get(pos) or row["pick"]
        if not pick or not pick["ok"]:
            return False, "无法自动挑选幻兽：%s" % (
                pick["reason"] if pick else "无任务"), None
        fairy_ids = [pick["first"]["entityId"], pick["second"]["entityId"]]
    if len(fairy_ids) != 2:
        return False, "需要正好 2 只幻兽，当前给了 %d 只" % len(fairy_ids), None
    if not apply:
        return False, ("预演：档位 %d 将派遣 %s，加 --apply 执行"
                       % (pos, " + ".join(fairy_ids))), None
    raw = api.collect(flow, pos, fairy_ids)
    return True, "档位 %d 已派遣 %s（剩余派遣次数 %s）" % (
        pos, " + ".join(fairy_ids),
        (api.quota_from_reply(raw, st["help"]) or st["quota"])["sendLeft"]), raw


def do_collect_all(flow, info, apply=False, config_dir=fd.DEFAULT_CONFIG_DIR):
    """一键派遣：把所有"空档 + 有任务 + 能凑出两只不重复幻兽"的档位依次派出去。

    每个档位一条 collect 请求；某档被服务器拒绝就停在这里，不重发那一条。
    今日派遣次数（quota.sendLeft）是硬上限，用完立即停止。
    """
    st = get_status(info, config_dir)
    alloc = _allocate(st)
    q = st["quota"]
    targets = [row for row in st["slots"]
               if not row["state"]["dispatched"] and alloc.get(row["pos"], {}).get("ok")]
    if not targets:
        return False, "没有可派遣的档位（任务条件不满足或幻兽不够）", None
    if q["sendLeft"] <= 0:
        return False, "今日派遣次数已用完（%d/%d）" % (
            q["sendUsed"], q["sendTotal"]), None
    if not apply:
        return False, ("预演：将派遣档位 %s（今日剩余次数 %d），加 --apply 执行"
                       % ([row["pos"] for row in targets], q["sendLeft"])), None
    done = []
    stopped = None
    for row in targets:
        if q["sendLeft"] <= 0:
            stopped = "今日派遣次数已用完"
            break
        pick = alloc[row["pos"]]
        try:
            raw = api.collect(flow, row["pos"],
                              [pick["first"]["entityId"], pick["second"]["entityId"]])
        except Exception as exc:
            stopped = "档位 %d 派遣失败：%s" % (row["pos"] + 1, exc)
            break
        done.append({"pos": row["pos"],
                     "fairyText": "%s + %s" % (pick["first"]["name"],
                                               pick["second"]["name"]),
                     "give": api.format_give(raw)})
        q = api.quota_from_reply(raw, st["help"]) or dict(
            q, sendLeft=max(0, q["sendLeft"] - 1))
    text = ("已派遣 %d 个档位：%s%s" % (
        len(done), "、".join("档位%d（%s）" % (r["pos"] + 1, r["fairyText"])
                            for r in done) or "无",
        "；停在：%s" % stopped if stopped else "")) if done else (
        "未派遣任何档位：%s" % (stopped or "无"))
    return bool(done), text, None


def do_reward(flow, info, pos=None, apply=False,
              config_dir=fd.DEFAULT_CONFIG_DIR):
    if pos is not None:
        pos = int(pos)
    st = get_status(info, config_dir)
    targets = [r for r in st["slots"]
               if r["state"]["claimable"] and (pos is None or r["pos"] == int(pos))]
    if not targets:
        if pos is None:
            return False, "没有已到期可领取的档位", None
        row = next((r for r in st["slots"] if r["pos"] == int(pos)), None)
        return False, "档位 %s 不可领取（%s）" % (
            pos, _state_text(row["state"]) if row else "不存在"), None
    if not apply:
        return False, "预演：将领取档位 %s 的奖励，加 --apply 执行" % (
            [t["pos"] for t in targets]), None
    names = {r["subType"]: r["name"]
             for node in st["rewards"].values() for r in node["items"]}
    msgs = []
    last_raw = None
    for t in targets:
        raw = api.get_reward(flow, t["pos"])
        last_raw = raw
        got = api.format_give(raw, names)
        msgs.append("档位 %d%s" % (t["pos"], ("：%s" % got) if got else ""))
    return True, "已领取 " + "；".join(msgs), last_raw


def do_simple(flow, action, pos, apply=False):
    """complete / reset 这类只带 pos 的动作。"""
    if not apply:
        return False, "预演：将执行 %s（档位 %d），加 --apply 执行" % (action, pos), None
    if action == "complete":
        raw = api.complete(flow, pos)
        return True, "档位 %d 已立即完成" % pos, raw
    raw = api.reset(flow, pos)
    return True, "档位 %d 已召回" % pos, raw


def do_buy(flow, info, apply=False, config_dir=fd.DEFAULT_CONFIG_DIR):
    help_ = fd.load_help(config_dir)
    if not apply:
        return False, ("预演：将用 %d 点券购买派遣次数，加 --apply 执行"
                       % help_["sendTicket"]), None
    raw = api.buy_count(flow)
    return True, "已购买派遣次数", raw


# ---------- 命令行 ----------

def _get_arg(argv, flag):
    if flag in argv:
        i = argv.index(flag)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


def _action_of(argv):
    for flag, action in (("--refresh", "refresh"), ("--collect-all", "collect_all"),
                         ("--collect", "collect"),
                         ("--reward", "reward"), ("--complete", "complete"),
                         ("--reset", "reset"), ("--buy", "buy")):
        if flag in argv:
            return action
    return None


def main(argv):
    apply_ = "--apply" in argv
    verbose = "--verbose" in argv
    flow = connect()
    try:
        info = entry(flow)
        action = _action_of(argv)
        if action is None:
            st = get_status(info)
            emit("FAIRY_STATE", state_payload(st))
            emit_feed_state(info)
            if verbose:
                _print_status(st)
            else:
                print_summary(st)
            return 0
        raw_pos = _get_arg(argv, "--pos")
        try:
            pos = int(raw_pos) if raw_pos is not None else None
        except (TypeError, ValueError):
            pos = None
        if action == "refresh":
            ok, msg, _ = do_refresh(flow, info, apply=apply_,
                                    use_ticket=("--ticket" in argv))
        elif action == "collect":
            if pos is None:
                ok, msg = False, "派遣需要指定 --pos N"
            else:
                ids = _get_arg(argv, "--ids")
                id_list = ([x.strip() for x in ids.split(",") if x.strip()]
                           if ids else None)
                ok, msg, _ = do_collect(flow, info, pos, id_list, apply=apply_)
        elif action == "collect_all":
            ok, msg, _ = do_collect_all(flow, info, apply=apply_)
        elif action == "reward":
            ok, msg, _ = do_reward(flow, info, pos, apply=apply_)
        elif action in ("complete", "reset"):
            if pos is None:
                ok, msg = False, "需要 --pos N"
            else:
                ok, msg, _ = do_simple(flow, action, pos, apply=apply_)
        else:
            ok, msg, _ = do_buy(flow, info, apply=apply_)
        log("[幻兽派遣] %s" % msg)
        emit("FAIRY_RESULT", {"action": action, "ok": bool(ok),
                              "applied": apply_, "text": str(msg), "pos": pos})
        emit_state(flow)
        return 0
    except (Exception, SystemExit) as exc:
        log("[幻兽派遣] 执行失败：%s" % exc)
        emit("FAIRY_ERROR", {"error": str(exc)})
        return 1
    finally:
        flow.disconnect()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
