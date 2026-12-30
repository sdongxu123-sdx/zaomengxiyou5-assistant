# -*- coding: utf-8 -*-
r"""宠物采集 编排层：只读状态 + 两个动作（领取 / 再来一次）。

Web 工具箱页面靠这里的 __PC_*__ 标记事件渲染三档表格：
  __PC_STATE__   只读状态（3 个档位 + 汇总 + 原始 collectData）
  __PC_RESULT__  一次动作的结果（附最新 state）
  __PC_ERROR__   执行失败
命令行默认只打几行摘要，加 --verbose 打印完整文字表格。

动作与路由（协议号见 feature_config/Router.json，客户端调用处见
docs/api-analysis/宠物-灵宠采集.md）：
  领取      scene.petHandler.getCollectReward  {pos, double:0, must:0}
  再来一次  scene.petHandler.collect           {collectId, entityId, gear, pos}
  日常任务  do_daily：在同一次进档读取里先领完到期档位，再逐个重派

安全约束：
  - 每个动作最多发送一条请求，被服务器拒绝或超时都不重发。
  - double 固定 0、must 固定 0：双倍领取和「点券必得照片」都要花点券，本页不做。
  - 召回（resetCollect）、立即完成（collectFinishWithTicket）、图鉴奖励
    （getCollectPhotoReward）同样不在本页范围里。
  - 发请求前用只读的 collectData 做预检：档位是否存在、是否到期、材料是否已领、
    原来那只宠物是否还在背包；任一不过就直接拒绝，不发请求。
  - 写请求回包里带着最新的 collectData（客户端也是拿回包直接刷新界面），
    所以动作之后不额外重新进档，避免多一次登录进档读取。

测试期开关 RAW_DUMP=True：把回包里的 collectData 原样打进运行日志窗口，
核对完改成 False 即可。

用法示例：
  python pet_collect_run.py
  python pet_collect_run.py --reward --pos 1 --apply
  python pet_collect_run.py --reward --apply
  python pet_collect_run.py --rego --pos 0 --apply
"""
import json
import os
import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path


HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)
import pet_collect_data as cd                   # noqa: E402

TOOLBOX = HERE
sys.path.insert(0, TOOLBOX)
import daily_auto as da                         # noqa: E402
import events                                   # noqa: E402
import item_labels                              # noqa: E402
import reply as replies                         # noqa: E402
import session                                  # noqa: E402

REWARD_ROUTE = "scene.petHandler.getCollectReward"
COLLECT_ROUTE = "scene.petHandler.collect"


def connect():
    return session.connect({"uid": da.UID, "username": da.USERNAME,
                            "cookies": da.COOKIES})


def entry(flow):
    return session.enter(flow, da.RECORD_INDEX)


def log(message):
    print(message, flush=True)


def emit(kind, payload):
    events.emit(kind, payload)


# 原样回包/存档字段只在「调试输出」开启时打印（webui 会给本脚本追加 --verbose），
# 平时运行日志只留人能一眼读完的结果行。
RAW_DUMP = False
_DUMP_KEEP = 6
_DUMP_LAST = {}


def _leaf(obj):
    if isinstance(obj, dict):
        keys = list(obj.keys())
        out = {k: _leaf(obj[k]) for k in keys[:_DUMP_KEEP]}
        if len(keys) > _DUMP_KEEP:
            rest = [str(k) for k in keys[_DUMP_KEEP:]]
            out["…"] = "另有 %d 项：%s%s" % (
                len(rest), "、".join(rest[:5]), "…" if len(rest) > 5 else "")
        return out
    if isinstance(obj, (list, tuple)):
        out = [_leaf(v) for v in list(obj)[:3]]
        if len(obj) > 3:
            out.append("…共 %d 项" % len(obj))
        return out
    return obj


def _lines(path, obj, out, depth=0):
    if isinstance(obj, dict) and len(obj) > 1 and depth < 2:
        for key, value in obj.items():
            _lines("%s.%s" % (path, key), value, out, depth + 1)
        return
    out.append("%s = %s" % (path, json.dumps(
        _leaf(obj), ensure_ascii=False, default=str)))


def dump(tag, obj):
    """打印原样数据；同一次动作里内容没变就不重复刷。"""
    if not RAW_DUMP:
        return
    lines = []
    _lines(tag, obj, lines)
    if _DUMP_LAST.get(tag) == lines:
        return
    _DUMP_LAST[tag] = lines
    for line in lines:
        log("[宠物采集·原始] %s" % line)


def checked(reply, action):
    """服务器拒绝（code 非 200 或带 error）时抛错；调用方不重试。"""
    return replies.expect(reply, action)


def give_text(reply):
    """回包 give 用统一的「名称×数量」；没有 give 字段要说没下发，不能写成「无」。"""
    rows = (reply or {}).get("give") if isinstance(reply, dict) else None
    if not rows:
        return "服务器未回 give 列表"
    return item_labels.give_text(rows)


def merged_info(info, reply):
    """把写请求回包里最新的 collectData / 时间合进当前存档资料。

    客户端拿到回包后也是直接用回包刷新 CollectManager（CollectProxy.as:33/80），
    所以这里不需要再重新进一次存档。
    """
    merged = dict(info or {})
    if isinstance(reply, dict):
        if isinstance(reply.get("collectData"), dict):
            merged["collectData"] = reply["collectData"]
        stamp = reply.get("serverTime") or reply.get("time")
        if stamp:
            merged["serverTime"] = stamp
    return merged


def state_payload(status):
    """页面表格直接可用的载荷。"""
    rows = []
    for row in status["rows"]:
        item = dict(row)
        item["petText"] = ("%s Lv%s" % (row["petName"], row["petLevel"])
                           if row["petName"] and row["petLevel"] is not None
                           else (row["petName"] or row["petEntityId"] or "—"))
        item["outputText"] = (str(row["outputCount"])
                              if row["outputCount"] is not None else "—")
        rows.append(item)
    return {
        "recordName": status["recordName"],
        "slot": status["slot"],
        "serverTime": status["serverTime"],
        "hasField": status["hasField"],
        "slotCount": status["slotCount"],
        "rows": rows,
        "summary": status["summary"],
        "raw": status["raw"],
    }


def get_status(info, slot=None):
    status = cd.status(info, slot)
    dump("存档里的 info.collectData（三档采集记录）", status["raw"])
    return status


def state_only(info, slot=None):
    """界面随存档预读用的形状：只算状态，不打原始日志。"""
    return state_payload(cd.status(info, slot))


def _pos_text(positions):
    """档位下标列表 → 「档位1、3」；空列表说「无」，不打 [] 给人猜。"""
    if not positions:
        return "无"
    return "档位" + "、".join(str(int(p) + 1) for p in positions)


def print_status(status):
    log("存档: %s（槽位 %s）｜serverTime %s" % (
        status["recordName"] or "-", status["slot"], status["serverTime"] or "-"))
    if not status["hasField"]:
        log("[宠物采集] 存档里没有 collectData：三档都按「无法确认」处理，不会发送任何请求。")
    summary = status["summary"]
    log("可领取 %s｜采集中 %s｜已领可再采 %s｜空档 %s｜无法确认 %s" % (
        _pos_text(summary["claimable"]), _pos_text(summary["running"]),
        _pos_text(summary["reGo"]), _pos_text(summary["idle"]),
        _pos_text(summary["unknown"])))
    for row in status["rows"]:
        log("  [%s] 档位 %d：%s" % (row["stateLabel"], row["pos"] + 1, row["headline"]))
        if row["detail"]:
            log("        %s" % row["detail"])


def do_reward(flow, info, pos=None, apply=False):
    """领取到期采集材料；pos 为空时把所有可领的档位逐个领一次。"""
    status = get_status(info, da.RECORD_INDEX)
    targets = [row for row in status["rows"]
               if row["canClaim"] and (pos is None or row["pos"] == int(pos))]
    if not targets:
        row = next((r for r in status["rows"] if r["pos"] == int(pos)), None) \
            if pos is not None else None
        detail = (row["headline"] + ("；" + row["stopText"] if row["stopText"] else "")
                  if row else "档位 %s 不存在" % pos)
        return False, "没有可领取的采集档位：%s" % detail, info, None
    if not apply:
        return False, "预演：将领取 %s 的材料，加 --apply 执行" % (
            _pos_text([r["pos"] for r in targets])), info, None
    latest = info
    done = []
    stopped = None
    for row in targets:
        body = {"pos": int(row["pos"]), "double": 0, "must": 0}
        log("[宠物采集] 领取档位 %d（%s）→ 发送一次 %s" % (
            row["pos"] + 1, row["collectName"] or "材料", REWARD_ROUTE))
        try:
            reply = checked(flow.request(REWARD_ROUTE, body),
                            "档位 %d 领取" % (row["pos"] + 1))
        except Exception as exc:
            stopped = str(exc)
            log("[!] %s；未重试" % stopped)
            break
        dump("%s 服务器原始回复（档位 %d）" % (REWARD_ROUTE, row["pos"] + 1), reply)
        log("[宠物采集] 档位 %d 已领取：%s" % (row["pos"] + 1, give_text(reply)))
        latest = merged_info(latest, reply)
        done.append({"pos": row["pos"], "collectName": row["collectName"],
                     "give": give_text(reply)})
    text = ("已领取 %d 档：%s%s" % (
        len(done), "、".join("档位%d（%s）" % (r["pos"] + 1, r["give"])
                            for r in done) or "无",
        "；停在：%s" % stopped if stopped else "")) if done else (
        "未领取任何档位：%s" % (stopped or "无"))
    return bool(done), text, latest, done


def do_rego(flow, info, pos, apply=False):
    """再来一次：沿用该档位原来的材料与时长档位，把原来那只宠物再派出去。"""
    try:
        args = cd.re_go_args(info, pos)
    except ValueError as exc:
        return False, "再来一次停止：%s" % exc, info, None
    status_row = next((r for r in cd.status(info, da.RECORD_INDEX)["rows"]
                       if r["pos"] == int(pos)), {})
    if not apply:
        return False, ("预演：档位 %d 将用 %s（%s）重新派出 %s，加 --apply 执行" % (
            int(pos) + 1, status_row.get("collectName") or "材料",
            status_row.get("gearText") or "原档位",
            status_row.get("petName") or status_row.get("petEntityId") or "原宠物")
            ), info, None
    if status_row.get("petInBag") is False:
        log("[宠物采集] 提示：存档里（背包 / 角色身上）没读到这只（%s），仍按服务器判定发一次。"
            % (status_row.get("petEntityId") or "未知"))
    log("[宠物采集] 再来一次 档位 %d → 发送一次 %s（%s）" % (
        int(pos) + 1, COLLECT_ROUTE, json.dumps(args, ensure_ascii=False)))
    try:
        reply = checked(flow.request(COLLECT_ROUTE, args),
                        "档位 %d 再来一次" % (int(pos) + 1))
    except Exception as exc:
        return False, "未再来一次：%s；未重试" % exc, info, None

    dump("%s 服务器原始回复（档位 %s）" % (COLLECT_ROUTE, pos), reply)
    latest = merged_info(info, reply)
    row = next((r for r in cd.status(latest, da.RECORD_INDEX)["rows"]
                if r["pos"] == int(pos)), {})
    since = ("剩 %s 到期" % row["remainText"]) if row.get("remainText") else "已开始"
    return True, ("档位 %d 已重新派出：%s（%s），%s" % (
        int(pos) + 1, row.get("collectName") or "材料",
        row.get("gearText") or "原档位", since)), latest, reply


def do_daily(flow, info, apply=False):
    """日常任务入口：一次进档读取覆盖全部判定，先把到期档位领完，再逐档重派。

    两步的先后是刻意的：领取的回包把最新 collectData 合进 info 之后，该档位才变成
    「材料已领取」，再采的两个前置（reward != 0、这只宠物没占着别的未领档位）才成立，
    所以再采的目标档位等领完再算，不在这一步预先猜。
    空档位不新开（材料和时长得人选），采集中、读不出状态的档位只跳过。
    """
    claim_pos = [row["pos"] for row in cd.status(info, da.RECORD_INDEX)["rows"]
                 if row["canClaim"]]
    if not apply:
        return False, ("[灵宠采集] 预演：将领取 %s，领完后对已领取的档位（含本轮刚领完的）"
                       "逐个重新派出，加 --apply 执行" % _pos_text(claim_pos)), None
    latest = info
    claimed, rego, blocked, stopped = 0, 0, [], ""
    if claim_pos:
        _ok, _text, latest, done_rows = do_reward(flow, latest, apply=True)
        claimed = len(done_rows or [])
    for row in cd.status(latest, da.RECORD_INDEX)["rows"]:
        if row["state"] != "claimed":
            continue
        if not row["canReGo"]:
            blocked.append(row["pos"])
            continue
        ok, text, latest, _reply = do_rego(flow, latest, row["pos"], apply=True)
        if not ok:
            stopped = text
            break
        rego += 1
    if not claim_pos and not (rego or blocked or stopped):
        return False, ("[灵宠采集] 无可做动作：没有到期可领的档位，"
                       "也没有已领取待重派的档位"), None
    parts = ["领取 %d/%d 档" % (claimed, len(claim_pos)) if claim_pos else "无到期档位",
             "重派 %d 档" % rego]
    if blocked:
        parts.append("%s 的宠物还占着未领取的档位" % _pos_text(blocked))
    if stopped:
        parts.append(stopped)
    text = "[灵宠采集] " + "；".join(parts)
    emit("PC_RESULT", {"action": "daily", "ok": bool(claimed or rego),
                       "applied": True, "text": text, "pos": None})
    emit("PC_STATE", state_payload(cd.status(latest, da.RECORD_INDEX)))
    return bool(claimed or rego), text, None


def main(argv):
    global RAW_DUMP
    apply_ = "--apply" in argv
    verbose = "--verbose" in argv
    RAW_DUMP = verbose
    flow = connect()
    try:
        info = entry(flow)
        raw_pos = _arg(argv, "--pos")
        try:
            pos = int(raw_pos) if raw_pos is not None else None
        except (TypeError, ValueError):
            pos = None
        if "--daily" in argv:
            ok, text, _latest = do_daily(flow, info, apply=apply_)
            if not apply_:
                emit("PC_RESULT", {"action": "daily", "ok": False,
                                   "applied": False, "text": text, "pos": None})
            log(text)
            return 0 if ok else 1
        if "--reward" in argv:
            ok, text, latest, _rows = do_reward(flow, info, pos, apply=apply_)
            emit("PC_RESULT", {"action": "reward", "ok": bool(ok),
                               "applied": apply_, "text": text, "pos": pos})
            emit("PC_STATE", state_payload(get_status(latest, da.RECORD_INDEX)))
            log("[宠物采集] %s" % text)
            return 0 if ok else 1
        if "--rego" in argv:
            if pos is None:
                text = "再来一次需要指定 --pos N（0/1/2）"
                emit("PC_RESULT", {"action": "rego", "ok": False,
                                   "applied": apply_, "text": text, "pos": pos})
                log("[宠物采集] %s" % text)
                return 1
            ok, text, latest, _reply = do_rego(flow, info, pos, apply=apply_)
            emit("PC_RESULT", {"action": "rego", "ok": bool(ok),
                               "applied": apply_, "text": text, "pos": pos})
            emit("PC_STATE", state_payload(get_status(latest, da.RECORD_INDEX)))
            log("[宠物采集] %s" % text)
            return 0 if ok else 1
        status = get_status(info, da.RECORD_INDEX)
        emit("PC_STATE", state_payload(status))
        if verbose:
            print_status(status)
        else:
            summary = status["summary"]
            log("[宠物采集] 可领取 %s｜采集中 %s｜可再采 %s｜空档 %s" % (
                _pos_text(summary["claimable"]), _pos_text(summary["running"]),
                _pos_text(summary["reGo"]), _pos_text(summary["idle"])))
        return 0
    except (Exception, SystemExit) as exc:
        log("[宠物采集] 执行失败：%s" % exc)
        emit("PC_ERROR", {"error": str(exc)})
        return 1
    finally:
        flow.disconnect()


def _arg(argv, flag):
    if flag in argv:
        index = argv.index(flag)
        if index + 1 < len(argv):
            return argv[index + 1]
    return None


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
