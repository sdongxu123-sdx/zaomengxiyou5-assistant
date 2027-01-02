"""精英副本：按已保存的逐关清单顺序执行耗能扫荡。

核对速通能量、精英关记录、钱包与背包物品变化，不购买次数，不改成点券续费。
每轮都从刚读取的状态重新生成剩余计划，并在请求前后核对实际变化。
这是一条真实业务路径；测试使用内存 FakeFlow，不把 Fake 当成游戏结果。
"""
from lanyue_reward_names import stage_name, format_items
from hashlib import sha256
import json
import time

from elite_sweep_plan import (COST, MAX_DAILY, STAGES, build_plan, natural,
                              parse_sweep_list, revalidate)

ROUTE = "scene.copyHandler.sweep"
LABEL = "[精英逐关]"


def _fail(flow, message):
    deny = getattr(flow, "deny", None)
    if callable(deny):
        deny(message)
    raise RuntimeError(LABEL + message)


def _ok(reply):
    return type(reply) is dict and type(reply.get("code")) is int and reply["code"] == 200 and not reply.get("error")


def _wallet(flow):
    reply = flow.request("connector.roleHandler.getUserInfo", {})
    if not _ok(reply):
        _fail(flow, "无法核对点券和元宝，停止")
    user = reply.get("user")
    if not isinstance(user, dict):
        _fail(flow, "钱包字段缺失，停止")
    out = {}
    for name in ("ticket", "yuanbao"):
        value = user.get(name)
        if type(value) is not int or value < 0:
            _fail(flow, "钱包字段无效，停止")
        out[name] = value
    return out


def _rows(rows):
    """Validate caller-owned configuration, preserving its order."""
    if type(rows) not in (list, tuple) or not rows:
        raise ValueError("精英逐关：请至少配置一关及次数")
    out, seen = [], set()
    for row in rows:
        if type(row) not in (list, tuple) or len(row) != 2:
            raise ValueError("精英逐关：关卡与次数格式无效")
        mid, count = row
        if type(mid) is not int or mid not in STAGES:
            raise ValueError("精英逐关：含不支持的关卡")
        if mid in seen:
            raise ValueError("精英逐关：关卡重复")
        if not natural(count) or count > MAX_DAILY:
            raise ValueError("精英逐关：每关次数必须为 0 至 2")
        seen.add(mid)
        if count:
            out.append((mid, count))
    if not out:
        raise ValueError("精英逐关：清单没有正次数")
    return tuple(out)


def _normalize(flow, info, record_index):
    """Read only the verified save fields; missing official stages stay absent."""
    if not isinstance(info, dict):
        _fail(flow, "存档资料无效，停止")
    energy = info.get("sweepEnergy")
    if type(energy) is not int or energy < 0:
        _fail(flow, "无法确认速通能量，停止")
    dungeons = info.get("dungeon")
    if not isinstance(dungeons, dict):
        _fail(flow, "无法确认精英关卡记录，停止")
    records, raw = {}, {}
    for mid in sorted(STAGES):
        key = str(mid)
        if key not in dungeons:
            continue
        rec = dungeons[key]
        if not isinstance(rec, dict):
            _fail(flow, "精英关卡记录格式异常，停止")
        from lanyue_wire_values import wire_uint
        passed, used, rid = rec.get("passNum"), rec.get("dailyCount"), wire_uint(rec.get("id"),1)
        if (type(passed) is not int or passed < 0 or type(used) is not int
                or not 0 <= used <= MAX_DAILY or type(rid) is not int or rid != mid):
            _fail(flow, "精英关卡记录字段异常，停止")
        raw[mid] = {"passNum": passed, "dailyCount": used}
        records[mid] = {"passed": passed > 0, "available": MAX_DAILY - used}
    basis = {"slot": record_index, "energy": energy,
             "records": {str(mid): row for mid, row in raw.items()}}
    revision = sha256(json.dumps(basis, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"revision": revision, "energy": energy, "stages": records}, raw


def _consume_only_energy(flow, reply):
    rows = reply.get("consume")
    if (type(rows) is not list or len(rows) != 1 or type(rows[0]) is not dict
            or rows[0].get("subType") != "sweepEnergy"
            or type(rows[0].get("count")) is not int or rows[0]["count"] != COST):
        _fail(flow, "速通扣费明细缺失或不等于单轮能耗，停止且不重发")


def _item_id(value):
    return (type(value) is str and value.isascii() and value.isdigit()
            and not value.startswith("0"))


def _stock(flow, info):
    bag = info.get("bag")
    items = bag.get("item") if type(bag) is dict else None
    if type(items) is not dict:
        _fail(flow, "缺少可核对的背包物品明细，停止")
    stock = {}
    for key, row in items.items():
        if (not _item_id(key) or type(row) is not dict
                or str(row.get("id", key)) != key or not natural(row.get("count"))):
            _fail(flow, "背包物品编号或数量不明确，停止")
        if row["count"]:
            stock[key] = row["count"]
    return stock


def _rewards(flow, reply, before, after):
    rows = reply.get("give")
    if type(rows) is not list:
        _fail(flow, "奖励回执缺失，不能确认入包，停止且不重发")
    expected, gains = before.copy(), {}
    for row in rows:
        if (type(row) is not dict or row.get("type") != "item"
                or not _item_id(row.get("subType"))
                or not natural(row.get("count")) or not row["count"]):
            _fail(flow, "奖励含尚不能核对的种类或数量，停止且不重发")
        key = row["subType"]
        gains[key] = gains.get(key, 0) + row["count"]
        expected[key] = expected.get(key, 0) + row["count"]
    if expected != after:
        _fail(flow, "奖励与物品增量不符，停止且不重发")
    return gains


def run_custom_sweep(flow, info, record_index, rows, budget, *, sleep=time.sleep):
    """Execute one saved custom sweep list; reject the entire plan if unsafe.

    rows is an ordered sequence of (official_stage_id, rounds 1..2). budget is
    the explicit total energy allowance in points, a positive multiple of ten.
    Returns a JSON-serialisable report. Any uncertain write raises after
    denying the flow; this function never retries or re-sends a request.
    """
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("精英逐关：存档槽位无效")
    if not isinstance(info, dict):
        raise ValueError("精英逐关：存档资料无效")
    original_rows = _rows(rows if type(rows) in (list, tuple) else
                          (parse_sweep_list(rows) if type(rows) is str else rows))
    if not natural(budget) or budget <= 0 or budget % COST:
        raise ValueError("精英逐关：能量预算必须是 10 的正整数倍")
    from teacher_trial import enter

    def refresh():
        try:
            fresh = enter(flow, record_index)
        except Exception:
            if callable(getattr(flow, "deny", None)):
                flow.deny("刷新失败，停止且不重发")
            raise
        if not isinstance(fresh, dict):
            _fail(flow, "刷新存档资料失败，停止")
        info.clear()
        info.update(fresh)
        return info

    def policy_for(counts_left, allowance):
        return {"stages": [[mid, n] for mid, n in counts_left], "budget": allowance}

    started = refresh()
    current, raw = _normalize(flow, started, record_index)
    owner = started.get("uid")
    if type(owner) not in (str, int) or not owner:
        _fail(flow, "缺少账号标识，停止")
    baseline = _stock(flow, started)
    initial_policy = policy_for(original_rows, budget)
    try:
        plan = build_plan(initial_policy, current)
    except ValueError as exc:
        print(LABEL + str(exc) + "；整单拒绝，未发送扫荡请求")
        return {"status": "blocked", "reason": str(exc), "planned": 0, "completed": 0,
                "energy_spent": 0, "steps": [], "wallet_unchanged": True}

    expected = plan.steps
    counts_left = {mid: n for mid, n in original_rows}
    completed, steps = 0, []
    print(LABEL + "已保存清单共 %d 轮，预算%d点，预计耗能%d点；逐轮核对" %
          (len(expected), budget, plan.spent))
    for index, target in enumerate(expected):
        # This fresh read narrows the window between preview and each request.
        current, raw = _normalize(flow, refresh(), record_index)
        if info.get("uid") != owner or _stock(flow, info) != baseline:
            _fail(flow, "账号或库存与上次核对不符，停止")
        remaining_rows = [(mid, counts_left[mid]) for mid, _ in original_rows
                          if counts_left[mid] > 0]
        allowance = budget - completed * COST
        policy = policy_for(remaining_rows, allowance)
        try:
            current_plan = revalidate(plan, policy, current,
                                      trusted_fingerprint=plan.fingerprint)
        except ValueError as exc:
            _fail(flow, str(exc) + "；未发送下一轮请求")
        if current_plan.steps != expected[index:]:
            _fail(flow, "剩余计划与已保存顺序不一致，未发送下一轮请求")

        rec_before = raw[target]
        energy_before = current["energy"]
        wallet = _wallet(flow)
        params = {"mid": target, "type": 0, "passNum": rec_before["passNum"]}
        try:
            reply = flow.request(ROUTE, params)
        except Exception as exc:
            _fail(flow, "扫荡请求异常，结果不明，停止且不重发：" + type(exc).__name__)
        if not _ok(reply):
            _fail(flow, "扫荡未返回明确成功，结果不明，停止且不重发")
        try:
            _consume_only_energy(flow, reply)
            if _wallet(flow) != wallet:
                _fail(flow, "扫荡后点券或元宝发生变化，停止且不重发")
            sleep(1.2)
            after = refresh()
            after_state, after_raw = _normalize(flow, after, record_index)

            if after_state["energy"] != energy_before - COST:
                _fail(flow, "扫荡后速通能量扣除与预期不符，停止且不重发")
            if after_raw.get(target) != {"passNum": rec_before["passNum"],
                                         "dailyCount": rec_before["dailyCount"] + 1}:
                _fail(flow, "扫荡后目标关进度或次数变化不符，停止且不重发")
            for mid, before_row in raw.items():
                if mid != target and after_raw.get(mid) != before_row:
                    _fail(flow, "扫荡后其它精英关记录发生变化，停止且不重发")
            if raw.get(target) is None or set(after_raw) != set(raw):
                _fail(flow, "扫荡后精英关记录集合发生变化，停止且不重发")
            if _wallet(flow) != wallet:
                _fail(flow, "扫荡刷新后点券或元宝发生变化，停止且不重发")

            if after.get("uid") != owner:
                _fail(flow, "账号发生变化，停止且不重发")
            for field in ("remian", "remain"):
                charge = reply["consume"][0]
                if field in charge and (not natural(charge[field]) or charge[field] != after_state["energy"]):
                    _fail(flow, "回执能量余额不符，停止且不重发")
            stock = _stock(flow, after)
            gains = _rewards(flow, reply, baseline, stock)
            baseline = stock
        except Exception:
            # A sweep has already been submitted. No later task may run on
            # an uncertain wallet, bag or stage snapshot.
            if not getattr(flow, "halted", False):
                _fail(flow, "扫荡已提交，但核对中断，结果未知；请检查背包、次数和能量，不要重试")
            raise
        counts_left[target] -= 1
        completed += 1
        steps.append({"mid": target, "verified_items": gains, "energy_before": energy_before,
                      "energy_after": after_state["energy"],
                      "daily_count_after": after_raw[target]["dailyCount"]})
        print("%s %d 完成：%s，速通能量-%d，剩余%d；奖励：%s" %
              (LABEL, completed, stage_name(target), COST, after_state["energy"], format_items("item", gains) or "无"))
        if completed < len(expected):
            next_rows = [(mid, counts_left[mid]) for mid, _ in original_rows
                         if counts_left[mid] > 0]
            try:
                plan = build_plan(policy_for(next_rows, budget - completed * COST), after_state)
            except ValueError as exc:
                _fail(flow, "后续预算核对失败，停止且不重发：" + type(exc).__name__)
            if plan.steps != expected[completed:]:
                _fail(flow, "后续计划与已保存顺序不一致，停止且不重发")
            # Keep fixed post-sweep readback buffer intact. Only add the
            # user's extra pacing after confirmation, before the next round.
            from lanyue_elite_runner import ROUND_DELAY
            extra = ROUND_DELAY - 1.2
            if extra > 0:
                sleep(extra)

    print(LABEL + "完成 %d/%d 轮，实际速通能量共消耗%d点" % (completed, len(expected), completed * COST))
    return {"status": "completed" if completed else "blocked", "planned": len(expected),
            "completed": completed, "energy_spent": completed * COST, "steps": steps,
            "budget": budget, "wallet_unchanged": True}
