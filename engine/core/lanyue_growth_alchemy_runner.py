"""成长挑战炼丹：只完成已有免费丹引支持的配方，逐次核对材料、任务与奖励。

可选地用背包中已有的同大类高阶木/矿/布置换缺口，不购买、不升炉、不出售。
任何失败或未确认的回包都停止且不重试；未在真实账号上提交过这些写请求。
"""
from lanyue_reward_names import format_items, reward_name
import copy
import time
from collections import Counter

import lanyue_growth_combat_runner as growth_rules
import lanyue_taskbook_runner as taskbook


GROWTH_CLASS = 83
TASK_IDS = tuple(range(831039, 831048))
SLEEP = 1.2
MATERIAL_MODES = ("exchange", "held")
LABEL = "[成长炼丹]"


def _fail(flow, message):
    deny = getattr(flow, "deny", None)
    if callable(deny):
        deny(message)
    raise RuntimeError(LABEL + message)


def _ok(reply):
    return isinstance(reply, dict) and reply.get("code") == 200 and not reply.get("error")


def _read(flow, route, params, stage):
    try:
        reply = flow.request(route, params)
    except Exception:
        if getattr(flow, "halted", False):
            raise
        _fail(flow, stage + "未确认成功，停止且不重试")
    if not _ok(reply):
        _fail(flow, stage + "未确认成功，停止且不重试")
    return reply


def _entries(text):
    return [part.strip() for part in str(text).replace(";", ",").split(",") if part.strip()]


def _positive(raw):
    return raw.isascii() and raw.isdigit() and int(raw) > 0


def _policy(task_table, compose_table, prop_table, exchange_table, reward_table, helper_table):
    """只接受可逐项核验的官方配置；配置改变或不完整时在联网前拒绝。"""
    try:
        if not all(isinstance(x, dict) for x in
                   (task_table, compose_table, prop_table, exchange_table, reward_table, helper_table)):
            raise ValueError("table")
        conf = helper_table["1"]
        raw_max = str(conf["growthExpMax"])
        if str(conf.get("buffTaskId")) != "839001" or not _positive(raw_max):
            raise ValueError("helper")
        exp_max = int(raw_max)
        classes = {}
        for pid, prop in prop_table.items():
            if not isinstance(prop, dict):
                raise ValueError("prop row")
            if prop.get("type") != "item":
                continue
            if not str(pid).isascii() or not str(pid).isdigit() or str(prop.get("id")) != str(pid):
                raise ValueError("prop id")
            cls = prop.get("isConsume")
            # 其它玩法的特殊物品可能带有第三种分类；只有本流程实际用到的
            # 配方材料、产物和任务奖励必须属于可核对的普通/消耗栏。
            if type(cls) is int and cls in (0, 1):
                classes[str(pid)] = cls
        tasks, all_recipes = {}, set()
        for qid in TASK_IDS:
            raw = task_table[str(qid)]
            name = raw.get("name")
            cids_raw, nums = _entries(raw.get("targetId")), _entries(raw.get("targetNum"))
            if (raw.get("id") != str(qid) or raw.get("taskClass") != GROWTH_CLASS
                    or raw.get("taskType") != 62 or raw.get("openModule") != "stove"
                    or len(cids_raw) != 6 or len(nums) != 6 or any(n != "1" for n in nums)
                    or any(not _positive(x) for x in cids_raw) or len(set(cids_raw)) != 6
                    or not isinstance(name, str) or not name.strip()):
                raise ValueError("task")
            recipes = []
            for raw_cid in sorted(cids_raw, key=int):
                cid = int(raw_cid)
                recipe = compose_table[raw_cid]
                if (type(recipe.get("id")) is not int or recipe["id"] != cid
                        or recipe.get("consume_type") != "item" or recipe.get("targetType") != "item"
                        or recipe.get("succRate") != 1 or recipe.get("specialRate") != 0
                        or recipe.get("isBonus") != 0):
                    raise ValueError("recipe deterministic shape")
                product = recipe.get("targetId")
                if type(product) is not int or str(product) not in classes:
                    raise ValueError("product")
                subs, counts = _entries(recipe.get("consume_subType")), _entries(recipe.get("consume_count"))
                if not subs or len(subs) != len(counts) or len(set(subs)) != len(subs):
                    raise ValueError("ingredients")
                if any(not _positive(pid) or pid not in classes or not _positive(n) for pid, n in zip(subs, counts)):
                    raise ValueError("ingredient fields")
                if str(product) in subs or cid in all_recipes:
                    raise ValueError("recipe id or product")
                all_recipes.add(cid)
                recipes.append({"id": cid, "name": recipe.get("name") or "",
                                "product": str(product), "ingredients": tuple((pid, int(n)) for pid, n in zip(subs, counts))})
            reward = growth_rules._reward_policy(raw, reward_table, prop_table)
            if reward["item"] not in classes:
                raise ValueError("reward item")
            tasks[qid] = {"id": qid, "name": name, "recipes": tuple(recipes), "reward": reward}
        if len(all_recipes) != 54:
            raise ValueError("recipe coverage")
        exchange = {}
        for recipe in (r for t in tasks.values() for r in t["recipes"]):
            for pid, _ in recipe["ingredients"]:
                if pid in exchange:
                    continue
                target = exchange_table.get(pid)
                if target is None:
                    exchange[pid] = None
                    continue
                if (str(target.get("id")) != pid or target.get("way_2") != "propExchange"
                        or type(target.get("type")) is not int or type(target.get("level")) is not int
                        or target["level"] <= 0):
                    raise ValueError("exchange target")
                sources = []
                for sid, src in exchange_table.items():
                    sid = str(sid)
                    if (sid == pid or not isinstance(src, dict) or sid not in classes
                            or str(src.get("id")) != sid or src.get("type") != target["type"]
                            or type(src.get("level")) is not int or src["level"] <= target["level"]):
                        continue
                    sources.append((src["level"], int(sid)))
                exchange[pid] = {"type": target["type"], "level": target["level"],
                                 "sources": tuple(str(sid) for _, sid in sorted(sources))}
        return {"tasks": tasks, "exp_max": exp_max, "classes": classes, "exchange": exchange}
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValueError("成长炼丹：官方配方、材料或奖励策略无法确认")


def _policy_default():
    return _policy(*taskbook._tables(
        "GrowthChallengeTask.json", "Compose.json", "Prop.json",
        "PropExchange.json", "Reward.json", "GrowthHelper.json"))


def _checked_policy(policy):
    try:
        if (not isinstance(policy, dict) or set(policy["tasks"]) != set(TASK_IDS)
                or type(policy["exp_max"]) is not int or policy["exp_max"] <= 0
                or not isinstance(policy["classes"], dict) or not isinstance(policy["exchange"], dict)):
            raise ValueError
        for qid in TASK_IDS:
            task = policy["tasks"][qid]
            if task["id"] != qid or not task["name"] or len(task["recipes"]) != 6:
                raise ValueError
            reward = task["reward"]
            if (type(reward["exp"]) is not int or reward["exp"] <= 0
                    or type(reward["count"]) is not int or reward["count"] <= 0
                    or reward["item"] not in policy["classes"]
                    or reward["item_class"] != policy["classes"][reward["item"]]):
                raise ValueError
            for recipe in task["recipes"]:
                if (recipe["product"] not in policy["classes"] or not recipe["ingredients"]
                        or any(pid not in policy["classes"] or type(n) is not int or n <= 0
                               for pid, n in recipe["ingredients"])):
                    raise ValueError
        if len({r["id"] for t in policy["tasks"].values() for r in t["recipes"]}) != 54:
            raise ValueError
        return policy
    except (KeyError, TypeError, ValueError):
        raise ValueError("成长炼丹：策略资料无效")


def _refresh(flow, info, slot):
    taskbook._refresh(flow, info, slot)
    return info


def _quests(flow, policy):
    listed = taskbook._quest_list(flow)
    out = {}
    for qid in TASK_IDS:
        entry = listed.get(qid)
        if entry is None:
            continue
        row, status = entry["row"], entry["status"]
        progress = row.get("progress", {})
        cids = {str(r["id"]) for r in policy["tasks"][qid]["recipes"]}
        valid = isinstance(progress, dict)
        if valid:
            if status in (2, 3):
                valid = len(progress) == 1 and next(iter(progress)) in cids and next(iter(progress.values())) == 1
            else:
                valid = progress == {}
        if entry["taskClass"] != GROWTH_CLASS or not valid:
            _fail(flow, "%s任务分类或炼制进度异常，停止" % policy["tasks"][qid]["name"])
        out[qid] = {"row": copy.deepcopy(row), "status": status}
    return out


def _others_same(before, after, qid, stage, flow):
    for other in TASK_IDS:
        if other != qid and before.get(other) != after.get(other):
            _fail(flow, stage + "后其它成长任务发生变化，停止")


def _expected_inventory(flow, info, totals, free, runes, deltas, policy, stage):
    delta = Counter({pid: amount for pid, amount in deltas.items() if amount})
    expected = Counter(totals)
    expected_free = dict(free)
    for pid, amount in delta.items():
        if pid not in policy["classes"]:
            _fail(flow, stage + "出现未配置的物品，停止")
        old = totals.get(pid, 0)
        new = old + amount
        if new < 0:
            _fail(flow, stage + "前材料数量不足，停止")
        expected[pid] = new
        kind = policy["classes"][pid]
        if old > 0 and new == 0:
            expected_free[kind] += 1
        elif old == 0 and new > 0:
            expected_free[kind] -= 1
        if expected_free[kind] < 0:
            _fail(flow, stage + "前背包空位不足，停止")
    after_totals, after_free, after_runes = taskbook._inventory(info, flow)
    if after_totals != expected or after_free != expected_free or after_runes != runes:
        _fail(flow, stage + "后实际材料、背包空位或灵符与预期不一致，停止")
    return after_totals, after_free, after_runes


def _plan(task, totals, free, material, policy):
    """在写入前完整模拟；只有丹引齐全、缺口可由已有材料覆盖的配方才入选。"""
    for recipe in sorted(task["recipes"], key=lambda r: r["id"]):
        need = Counter(dict(recipe["ingredients"]))
        virtual, virtual_free, steps = Counter(totals), dict(free), []
        feasible = True
        for pid, amount in sorted(need.items()):
            gap = max(0, amount - virtual[pid])
            if gap <= 0:
                continue
            target = policy["exchange"].get(pid)
            if material != "exchange" or not target:
                feasible = False
                break
            for source in target["sources"]:
                if gap <= 0:
                    break
                available = virtual[source]
                if available <= 0:
                    continue
                use = min(gap, available)
                kind_src, kind_dst = policy["classes"][source], policy["classes"][pid]
                room = dict(virtual_free)
                if virtual[source] - use == 0:
                    room[kind_src] += 1
                if virtual[pid] == 0:
                    room[kind_dst] -= 1
                if room[kind_dst] < 0:
                    continue
                virtual[source] -= use
                virtual[pid] += use
                virtual_free = room
                steps.append((source, pid, use))
                gap -= use
            if gap > 0:
                feasible = False
                break
        if feasible and all(virtual[pid] >= amount for pid, amount in need.items()):
            return recipe, tuple(steps)
    return None, None


def _claim(flow, info, slot, task, before, totals, free, runes, exp, policy, sleep, baseline_wallet):
    reward = task["reward"]
    if not taskbook._has_room(totals, free, {reward["item"]: reward["item_class"]}):
        return False, totals, free, runes, exp, 0, "no_room"
    if exp + reward["exp"] > policy["exp_max"]:
        return False, totals, free, runes, exp, 0, "exp_cap"
    stage = task["name"] + "领奖"
    taskbook._same_wallet(flow, baseline_wallet, stage)
    reply = _read(flow, "scene.questHandler.commitQuest", {"qId": task["id"]}, stage)
    taskbook._no_consume(flow, reply, stage)
    taskbook._same_wallet(flow, baseline_wallet, stage)
    growth_rules._report_give(flow, reply, reward, stage)
    if sleep:
        sleep(SLEEP)
    _refresh(flow, info, slot)
    after = _quests(flow, policy)
    _others_same(before, after, task["id"], stage, flow)
    target = after.get(task["id"])
    if not target or target["status"] != 3 or target["row"].get("progress") != before[task["id"]]["row"].get("progress"):
        _fail(flow, stage + "后任务未标记已领取，停止且不重发")
    totals, free, runes = _expected_inventory(
        flow, info, totals, free, runes, {reward["item"]: reward["count"]}, policy, stage)
    if growth_rules._growth_exp(info, flow) != exp + reward["exp"]:
        _fail(flow, stage + "后成长经验增量与官方奖励不一致，停止")
    taskbook._same_wallet(flow, baseline_wallet, stage + "回读")
    return True, totals, free, runes, exp + reward["exp"], reward["count"], "claimed"


def run_growth_alchemy(flow, info, record_index, task_choice="all", material="exchange", *, sleep=time.sleep, policy=None):
    """逐项接取/炼制/领奖；每次写后刷新存档并严格核对，异常即停不重试。"""
    if type(record_index) is not int or not 0 <= record_index <= 7:
        raise ValueError("成长炼丹：存档槽位无效")
    if not isinstance(info, dict):
        raise ValueError("成长炼丹：存档资料无效")
    if task_choice != "all" and (not isinstance(task_choice, str) or not task_choice.isascii()
                                or not task_choice.isdigit() or int(task_choice) not in TASK_IDS):
        raise ValueError("成长炼丹：所选任务不在官方炼丹任务中")
    if material not in MATERIAL_MODES:
        raise ValueError("成长炼丹：材料策略无效")
    policy = _checked_policy(_policy_default() if policy is None else policy)
    chosen = list(TASK_IDS) if task_choice == "all" else [int(task_choice)]
    _refresh(flow, info, record_index)
    before = _quests(flow, policy)
    totals, free, runes = taskbook._inventory(info, flow)
    exp = growth_rules._growth_exp(info, flow)
    accepted, exchanged, crafted, claimed, kept, gains = [], [], [], [], [], Counter()
    for qid in chosen:
        task = policy["tasks"][qid]
        current = before.get(qid)
        status = current["status"] if current else "missing"
        if status == 3:
            continue
        if status == 2:
            baseline_wallet = taskbook._wallet(flow)
            ok, totals, free, runes, exp, _, why = _claim(
                flow, info, record_index, task, before, totals, free, runes, exp, policy, sleep, baseline_wallet)
            if ok:
                claimed.append(qid)
                gains[task["reward"]["item"]] += task["reward"]["count"]
                before = _quests(flow, policy)
                print("%s %s 官方奖励已核对入包：%s×%d、%s×%d" % (LABEL, task["name"], reward_name("item", task["reward"]["item"]), task["reward"]["count"], reward_name("coin", "growthExp"), task["reward"]["exp"]))
            else:
                kept.append((qid, why))
            continue
        recipe, steps = _plan(task, totals, free, material, policy)
        if recipe is None:
            print("%s %s 暂无丹引齐全且可安全完成的配方，跳过且不写" % (LABEL, task["name"]))
            continue
        if status in (0, "missing"):
            stage = task["name"] + "接取"
            baseline_wallet = taskbook._wallet(flow)
            reply = _read(flow, "scene.questHandler.acceptQuest", {"qId": qid}, stage)
            taskbook._no_consume(flow, reply, stage)
            if reply.get("give") not in (None, []):
                _fail(flow, stage + "出现非预期奖励，停止")
            taskbook._same_wallet(flow, baseline_wallet, stage)
            if sleep:
                sleep(SLEEP)
            _refresh(flow, info, record_index)
            after = _quests(flow, policy)
            if set(after) != set(before) | {qid}:
                _fail(flow, stage + "后任务列表出现范围外变化，停止")
            _others_same(before, after, qid, stage, flow)
            if after[qid]["status"] != 1 or after[qid]["row"].get("progress", {}) != {}:
                _fail(flow, stage + "后任务未进入零进度进行中，停止")
            ctotals, cfree, crunes = taskbook._inventory(info, flow)
            if ctotals != totals or cfree != free or crunes != runes or growth_rules._growth_exp(info, flow) != exp:
                _fail(flow, stage + "后背包或成长经验发生变化，停止")
            taskbook._same_wallet(flow, baseline_wallet, stage + "回读")
            before, accepted = after, accepted + [qid]
        for source, target, amount in steps:
            stage = "%s置换%s→%s" % (task["name"], source, target)
            baseline_wallet = taskbook._wallet(flow)
            if growth_rules._growth_exp(info, flow) != exp:
                _fail(flow, stage + "前成长经验发生变化，停止")
            reply = _read(flow, "scene.itemHandler.propExchange",
                          {"sId": int(source), "tId": int(target), "num": amount}, stage)
            taskbook._same_wallet(flow, baseline_wallet, stage)
            if sleep:
                sleep(SLEEP)
            _refresh(flow, info, record_index)
            after = _quests(flow, policy)
            if after != before:
                _fail(flow, stage + "后任务状态发生变化，停止")
            totals, free, runes = _expected_inventory(
                flow, info, totals, free, runes, {source: -amount, target: amount}, policy, stage)
            if growth_rules._growth_exp(info, flow) != exp:
                _fail(flow, stage + "后成长经验发生变化，停止")
            taskbook._same_wallet(flow, baseline_wallet, stage + "回读")
            exchanged.append((source, target, amount))
            print("%s 已核对背包置换：%s×%d → %s×%d，无点券元宝变化" %
                  (LABEL, reward_name("item", source), amount, reward_name("item", target), amount))
        stage = task["name"] + "炼制" + str(recipe["id"])
        baseline_wallet = taskbook._wallet(flow)
        if growth_rules._growth_exp(info, flow) != exp:
            _fail(flow, stage + "前成长经验发生变化，停止")
        reply = _read(flow, "scene.itemHandler.compose", {"composeId": recipe["id"]}, stage)
        taskbook._same_wallet(flow, baseline_wallet, stage)
        if sleep:
            sleep(SLEEP)
        _refresh(flow, info, record_index)
        after = _quests(flow, policy)
        _others_same(before, after, qid, stage, flow)
        target_entry = after.get(qid)
        if (not target_entry or target_entry["status"] != 2
                or target_entry["row"].get("progress") != {str(recipe["id"]): 1}):
            _fail(flow, stage + "后任务未进入对应配方的可领奖状态，停止且不重发")
        deltas = {recipe["product"]: 1}
        for pid, amount in recipe["ingredients"]:
            deltas[pid] = deltas.get(pid, 0) - amount
        totals, free, runes = _expected_inventory(flow, info, totals, free, runes, deltas, policy, stage)
        if growth_rules._growth_exp(info, flow) != exp:
            _fail(flow, stage + "后成长经验发生变化，停止")
        taskbook._same_wallet(flow, baseline_wallet, stage + "回读")
        before, crafted = after, crafted + [qid]
        print("%s %s 完成一次炼制，消耗：%s；产物：%s×1，已核对入包" % (LABEL, task["name"], format_items("item", dict(recipe["ingredients"])), reward_name("item", recipe["product"])))
        ok, totals, free, runes, exp, _, why = _claim(
            flow, info, record_index, task, before, totals, free, runes, exp, policy, sleep, baseline_wallet)
        if ok:
            claimed.append(qid)
            gains[task["reward"]["item"]] += task["reward"]["count"]
            before = _quests(flow, policy)
            print("%s %s 官方奖励已核对入包：%s×%d、%s×%d" % (LABEL, task["name"], reward_name("item", task["reward"]["item"]), task["reward"]["count"], reward_name("coin", "growthExp"), task["reward"]["exp"]))
        else:
            kept.append((qid, why))
            print("%s %s 炼制完成但奖励暂不领取（%s），保留任务且不重发" % (LABEL, task["name"], why))
    if not any((accepted, exchanged, crafted, claimed)):
        print("%s 当前没有可安全完成的炼丹任务，不提交新写入" % LABEL)
    else:
        print("%s 本次接取%d项、置换%d次、炼制%d次、领奖%d项；只用已有材料，无购买" %
              (LABEL, len(accepted), len(exchanged), len(crafted), len(claimed)))
    return {"accepted": tuple(accepted), "exchanged": tuple(exchanged), "crafted": tuple(crafted),
            "claimed": tuple(claimed), "gained": dict(gains), "kept": tuple(kept)}
