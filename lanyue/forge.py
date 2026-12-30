"""当前存档的灵宠携带、装备打造。仅服务于一次确认，不重试写操作。"""
import hashlib
import json
import re
import time

ATTR = dict(hpMax="生命", mpMax="魔法", atk="攻击", phyDef="防御", critical="暴击",
            guardian="守护", hit="命中", dodge="闪避", reHP="回血", reMP="回魔",
            lucky="幸运", toughness="韧性")
PARTS = ("weapon", "helmet", "armor")
MAX = 50


def require(ok, message="资料有变化，请重新读取后核对。"):
    if not ok:
        raise ValueError(message)


def tag(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def equip(info, role, part):
    return ((info.get("p%d" % (role + 1)) or {}).get("equipments") or {}).get(part) or {}


def pet_info(info):
    # 兼容单个对象、单元素数组及 _id；不从斗宠队伍推断角色携带。
    result = dict(info)
    for key in ("p1", "p2"):
        p = info.get(key)
        if not isinstance(p, dict):
            continue
        eq = p.get("equipments") or {}
        pet = eq.get("pet")
        if isinstance(pet, (list, tuple)):
            items = [x for x in pet if x]
            require(len(items) <= 1, "同一角色有多个携带记录，请先在游戏核对。")
            pet = items[0] if items else {}
        if not pet or pet in (-1, "-1"):
            pet = {}
        require(isinstance(pet, dict), "无法识别角色宠物栏，请重新读取。")
        if pet and (pet.get("entityId") or pet.get("_id")):
            pet = dict(pet, entityId=str(pet.get("entityId") or pet["_id"]))
        result[key] = dict(p, equipments=dict(eq, pet=pet))
    return result


def roles(info):
    return [{"index": i, "name": p["name"], "pet": str(equip(info, i, "pet").get("entityId") or "")}
            for i, key in enumerate(("p1", "p2")) if (p := info.get(key) or {}).get("name")]


def pets(info, mod):
    import pet_collect_data as pc
    result = {}
    for x in mod.pet_rows(info):
        eid = x["entityId"]
        busy = pc.pet_busy_pos(info, -1, eid) is not None
        result[eid] = dict(busy=busy, stamp=tag([eid, x["id"], x["carried"], busy, roles(info)]))
    return result


def costs(g, cfg, own):
    if not cfg or cfg.get("consume_type") != "item":
        return []
    ids = str(cfg.get("consume_subType")).split(",")
    nums = str(cfg.get("consume_count")).split(",")
    if len(ids) != len(nums) or len(set(ids)) != len(ids) or not all(
            x.isdigit() and int(x) > 0 for x in ids + nums):
        return []
    return [dict(id=k, name=g.item_labels.name_of(k) or k, need=int(n), own=own.get(k, 0))
            for k, n in zip(ids, nums)]


def attributes(g, node):
    cfg = g.table("Equipment").get(str(node.get("id")), {})
    power = g.table("PowerAttribute").get("1", {})
    fields = []
    for k, title in ATTR.items():
        span = str(cfg.get(k, "")).split(";")
        if len(span) != 2 or not all(x.isdigit() for x in span):
            continue
        lo, hi = map(int, span)
        if hi <= 0:
            continue
        value = g._int(node.get(k))
        fields.append(dict(key=k, name=title, low=lo, high=hi, value=value, weight=power.get(k)))
    return fields


def exchange_round(g, available, mats):
    """同木/矿/布或同部位 BOSS 材料。先扣本轮现货，再从最近的高阶补。"""
    catalog = g.table("PropExchange")
    pool = available.copy()
    changes = []
    for m in mats:
        pool[m["id"]] = pool.get(m["id"], 0) - m["need"]
    for m in mats:
        dest = m["id"]
        if pool[dest] >= 0:
            continue
        target = catalog.get(dest, {})
        kind = target.get("type")
        level = g._int(target.get("level"))
        if kind not in (2, 3, 4, 5, 6, 7) or level is None:
            return None
        sources = sorted((g._int(c["level"]), key) for key, n in pool.items()
                         if n > 0 and (c := catalog.get(key)) and c.get("type") == kind
                         and g._int(c.get("level"), -1) > level and key.isdigit())
        for _, src in sources:
            take = min(pool[src], -pool[dest], 9999)
            changes.append(dict(source=src, target=dest, count=take,
                                sourceName=catalog[src]["name"], targetName=m["name"]))
            pool[src] -= take
            pool[dest] += take
            if not pool[dest]:
                break
        if pool[dest] < 0:
            return None
    available.update(pool)
    return changes


def plan_costs(g, own, wash, steps):
    # 洗练只使用配方指定的现货，同一材料的需求合并计算。
    needs = {}
    for m in wash:
        needs[m["id"]] = needs.get(m["id"], 0) + m["need"]
    limit = min((own.get(k, 0) // n for k, n in needs.items()), default=0)
    pool = own.copy()
    valid = True
    for step in steps:
        step["changes"] = exchange_round(g, pool, step["mats"]) if valid else None
        valid = step["changes"] is not None
    return min(MAX, limit)


def trade(g, info, changes, flow, send, read, progress, role, part):
    def tickets():
        reply = flow.request("connector.roleHandler.getUserInfo", {})
        require(isinstance(reply, dict) and reply.get("code") == 200 and not reply.get("error")
                and (reply.get("user") or {}).get("ticket") is not None, "未能核对点券余额。")
        return reply["user"]["ticket"]

    for change in changes:
        src, dst, n = change["source"], change["target"], change["count"]
        before = g.bag_counts(info)
        require(before.get(src, 0) >= n and info.get("spirit") is not None, "材料或灵魂余额未核实。")
        if not before.get(dst):
            bag = info["bag"]
            props = g.table("Prop")
            def consumable(key, entry):
                return str(entry.get("isConsume", props.get(str(key), {}).get("isConsume", 0))).lower() in ("1", "true")
            kind = consumable(dst, {})
            used = sum(1 for k, v in bag["item"].items() if isinstance(v, dict)
                       and g._int(v.get("count"), 0)>0 and consumable(v.get("id", k), v)==kind)
            require(used < g._int(bag.get("consumablesBagMax" if kind else "itemBagMax"), 0),
                    "置换需要空位，背包已满或未读到容量。")
        ticket = tickets()
        progress("高换低 · %s → %s ×%d" % (change["sourceName"],change["targetName"],n))
        reply = send("scene.itemHandler.propExchange", dict(sId=int(src), tId=int(dst), num=n))
        require(reply.get("code") == 200, "材料兑换未确认。")
        fresh = read()
        after = g.bag_counts(fresh)
        require(after.get(src, 0) == before[src]-n and after.get(dst, 0) == before.get(dst,0)+n
                and tickets() == ticket and fresh.get("spirit") == info["spirit"]
                and equip(fresh,role,part) == equip(info,role,part),
                "高换低数量、余额或装备未核实，停止后续操作。")
        check_wallet(info, fresh)
        info = fresh
    return info


def forge(info, g, role, part):
    node = equip(info, role, part)
    item = str(node.get("id"))
    own = g.bag_counts(info)
    table = g.table("Equipment")
    cfg = table.get(item, {})
    if not node.get("entityId") or cfg.get("part") != part:
        return {}
    fields = attributes(g, node)
    wash = costs(g, g.table("EquReset").get(item), own) if g._int(cfg.get("isReset"),0)>0 else []
    steps, total, seen = [], {}, set()
    current = item
    while current not in seen and len(steps) < 20 and g._int(table.get(current, {}).get("isAdvance"),0)>0:
        seen.add(current)
        raw = g.table("EquAdvance").get(current)
        adv = g._advance_row(current)
        mats = costs(g, raw, own)
        target = (adv or {}).get("targetId")
        if not mats or not target or target in seen or table.get(target, {}).get("part") != part:
            break
        for m in mats:
            total.setdefault(m["id"], dict(m, need=0))["need"] += m["need"]
        steps.append(dict(target=target, name=table[target]["name"], mats=mats,
                          total=[dict(m) for m in total.values()]))
        current = target
    limit = plan_costs(g, own, wash, steps)
    data = dict(fields=fields, wash=wash, steps=steps, washLimit=limit)
    data["stamp"] = tag([role, part, item, node["entityId"], node.get("level"), data])
    return data


def feathers(mod, info):
    rows = mod.feather_items(info)
    for x in rows:
        if (not x["locked"] and x["entityId"] and 1 <= x["quality"] <= 2
                and x["resolve_num"] > 0 and sum(t["entityId"] == x["entityId"] for t in rows) == 1):
            x["stamp"] = tag(x)
    return {"rows": rows}


def discard(mod, info, slot, p, flow, gate, refresh):
    row = next((x for x in feathers(mod, info)["rows"] if x["entityId"] == p["entityId"]), None)
    require(row and row.get("stamp") == p["stamp"], "羽毛已变化、已锁定或品质受保护。")
    latest = []

    def reload_info():
        new = refresh(flow, slot)
        require(isinstance((new.get("bag") or {}).get("feather"), dict))
        latest.append(new)
        return new

    gate["sent"] = True
    result = mod.discard_feather(flow, info, slot, row["entityId"], reload_info=reload_info)
    gains = result.get("item_gains") or []
    require(result.get("verified") and len(latest) == 1 and len(gains) == 1
            and gains[0]["id"] == "101026002" and gains[0]["matched"]
            and gains[0]["count"] == row["resolve_num"], "分解或羽枝到账未核实。")
    check_wallet(info, latest[0])
    return dict(ok=True, confirmed=True, state=feathers(mod, latest[0]),
                message="已核对单根羽毛移除，羽枝 +%d。" % row["resolve_num"])


def state(feature, mod, info, slot):
    if feature == "featherBag":
        return feathers(mod, info)
    if feature == "petOverview":
        info = pet_info(info)
    out = mod.state(info, slot)
    if feature == "petOverview":
        out["roles"] = roles(info)
        status = pets(info, mod)
        for x in out["plan"]["pets"]:
            x.update(status.get(x["entityId"], {}))
    else:
        for r in out["roles"]:
            for x in r["parts"]:
                if not x["empty"]:
                    x["forge"] = forge(info, mod, r["index"], x["part"])
    return out


def validate(feature, p):
    keys = {"action", "role", "entityId", "stamp"}
    action = p.get("action")
    if feature != "featherBag":
        require(type(p.get("role")) is int and p["role"] in (0, 1), "角色无效")
    require(isinstance(p.get("entityId"), str) and re.fullmatch(r"[\w:-]{1,96}", p["entityId"]))
    require(isinstance(p.get("stamp"), str) and re.fullmatch("[0-9a-f]{64}", p["stamp"]))
    if feature == "featherBag":
        keys.remove("role")
        require(action == "discard")
    elif feature == "petOverview":
        require(action in ("fight", "rest"))
    else:
        require(feature == "gearAdvance" and action in ("wash", "advance"))
        keys.update(("part", "count"))
        if action == "advance" and "exchange" in p:
            keys.add("exchange")
            require(type(p["exchange"]) is bool, "置换选项无效。")
        require(p.get("part") in PARTS)
        require(type(p.get("count")) is int and 1 <= p["count"] <= (MAX if action == "wash" else 20))
        if action == "wash":
            keys.update(("goals", "power"))
            require(type(p.get("power")) is bool and isinstance(p.get("goals"), dict))
            require(all(k in ATTR and type(v) is int and 0 < v < 100000000
                        for k, v in p["goals"].items()))
            require(p["power"] or p["goals"], "至少设置一项目标，或启用按战力保留。")
        else:
            keys.add("password")
            require(isinstance(p.get("password"), str) and len(p["password"]) <= 128)
    require(set(p) == keys, "操作参数不匹配")
    return dict(p)


def check_items(g, old, new, mats):
    a, b = g.bag_counts(old), g.bag_counts(new)
    require(isinstance((new.get("bag") or {}).get("item"), dict)
            and all(a.get(m["id"], 0) - b.get(m["id"], 0) == m["need"] for m in mats),
            "材料扣除与预计不符，已停止。")
    check_wallet(old, new)


def check_wallet(old, new):
    require(all(new.get(k) == old.get(k) for k in ("ticket", "yuanbao")), "付费余额发生变化，已停止。")


def run(feature, mod, info, slot, p, flow, gate, refresh, progress):
    validate(feature, p)
    if feature == "featherBag":
        return discard(mod, info, slot, p, flow, gate, refresh)
    if feature == "petOverview":
        info = pet_info(info)
    role, eid, action = p["role"], p["entityId"], p["action"]
    require(any(r["index"] == role for r in roles(info)))

    def send(route, body):
        gate["sent"] = True
        reply = flow.request(route, body)
        require(isinstance(reply, dict) and not reply.get("error") and reply.get("code", 200) == 200,
                "游戏未确认本次操作，请回游戏核对。")
        return reply

    def read():
        fresh = refresh(flow, slot)
        if feature == "petOverview" and isinstance(fresh, dict):
            fresh = pet_info(fresh)
        require(isinstance(fresh, dict) and roles(fresh) and isinstance(fresh.get("bag"), dict))
        return fresh

    if feature == "petOverview":
        import pet_collect_data as pc
        pet = pets(info, mod).get(eid)
        require(pet and pet["stamp"] == p["stamp"] and not pet["busy"], "灵宠状态变化或正在采集。")
        on = action == "fight"
        current = equip(info, role, "pet")
        require((on and not current and eid not in mod._carried(info)) or
                (not on and str(current.get("entityId")) == eid), "请先休息原灵宠，再安排出战。")
        body = dict(type="pet", index=role)
        if on:
            body["entityId"] = eid
        else:
            body["part"] = "pet"
        send("scene.characterHandler." + ("putOnEquip" if on else "takeOffEquip"), body)
        fresh = read()
        require([r["index"] for r in roles(info)] == [r["index"] for r in roles(fresh)])
        require(equip(info, 1-role, "pet").get("entityId") == equip(fresh, 1-role, "pet").get("entityId"))
        require(eid in pc.pets_map(fresh) and (str(equip(fresh, role, "pet").get("entityId")) == eid
                if on else not equip(fresh, role, "pet") and eid not in mod._carried(fresh)),
                "未能核实宠物位置。")
        check_wallet(info, fresh)
        info, msg = fresh, ("灵宠已出战" if on else "灵宠已休息并回到背包") + "，已回读核对。"
    else:
        part, count = p["part"], p["count"]
        node = equip(info, role, part)
        cfg = forge(info, mod, role, part)
        require(cfg and str(node.get("entityId")) == eid and cfg["stamp"] == p["stamp"])
        args = dict(entityId=eid, index=role + 1)
        if action == "advance":
            steps = cfg["steps"][:count]
            require(len(steps) == count and all(t["changes"] is not None for t in steps)
                    and (p.get("exchange") or not any(t["changes"] for t in steps)),
                    "目标超出可进阶范围或材料不足。")
            for i, step in enumerate(steps):
                info = trade(mod, info, step["changes"], flow, send, read, progress, role, part)
                progress("进阶 %d / %d · %s" % (i+1, count, step["name"]))
                row = mod._part_row(info, mod.bag_counts(info), "p%d" % (role+1), part)
                require(row["canAdvance"] and row["targetId"] == step["target"] and row["entityId"] == args["entityId"])
                reply = send("scene.equipHandler.advance", dict(args, password=p["password"]))
                got = reply.get("equip") or {}
                require(str(got.get("id")) == step["target"], "进阶产物未确认。")
                fresh = read()
                node = equip(fresh, role, part)
                require(str(node.get("id")) == step["target"] and node.get("entityId")
                        and str(node["entityId"]) == str(got.get("entityId") or args["entityId"]))
                check_items(mod, info, fresh, step["mats"])
                args["entityId"] = str(node["entityId"])
                info = fresh
                if i+1 < count:
                    time.sleep(2)
            msg = "已进阶 %d 次至%s，逐次核对产物及材料。" % (count, steps[-1]["name"])
        else:
            fields, mats, goals = cfg["fields"], cfg["wash"], p["goals"]
            require(fields and mats and count <= cfg["washLimit"],
                    "洗练指定材料不足或配置不完整。")
            require(set(goals) <= {x["key"] for x in fields})
            require(all(goals.get(x["key"], 0) <= x["high"] for x in fields), "目标超出属性上限。")
            def values(obj):
                d = {x["key"]: mod._int(obj.get(x["key"])) for x in fields}
                require(all(d[x["key"]] is not None and x["low"] <= d[x["key"]] <= x["high"]
                            for x in fields), "基础属性不全或超出配表范围。")
                return d

            def hit(d):
                return bool(goals) and all(d[k] >= n for k, n in goals.items())

            def score(d):
                return sum(x["weight"] * d[x["key"]] for x in fields)

            if p["power"]:
                require(all(type(x["weight"]) in (int, float) and x["weight"] > 0 for x in fields))
            old = values(node)
            require(not all(old[x["key"]] == x["high"] for x in fields), "属性已达上限。")
            require(not hit(old), "当前装备已达标，无需洗练。")
            changed = 0
            for i in range(count):
                require(all(mod.bag_counts(info).get(m["id"], 0) >= m["need"] for m in mats),
                        "普通材料不足，不继续洗练。")
                progress("普通材料洗练 %d / %d · 已替换 %d 次" % (i+1, count, changed))
                reply = send("scene.equipHandler.reset", dict(args, type=0))
                require(isinstance(reply.get("attr"), dict), "未取得候选属性。")
                candidate = values(reply["attr"])
                if "consume" in reply:
                    consumed = reply["consume"]
                    require(isinstance(consumed, list) and len(consumed) == len(mats)
                            and all(isinstance(m, dict) and m.get("type") == "item" for m in consumed)
                            and {str(m.get("subType") or m.get("id")): mod._int(m.get("count"))
                                 for m in consumed} == {m["id"]: m["need"] for m in mats},
                            "返回消耗不符，不确认替换，请进游戏核对。")
                better = score(candidate) > score(old) if p["power"] else hit(candidate)
                send("scene.equipHandler.confirmReset", dict(args, sure=int(better)))
                fresh = read()
                result = equip(fresh, role, part)
                expected = candidate if better else old
                require(str(result.get("entityId")) == eid and result.get("id") == node.get("id")
                        and values(result) == expected, "回读属性与保留策略不符。")
                check_items(mod, info, fresh, mats)
                info, old = fresh, expected
                changed += int(better)
                if hit(old) or all(old[x["key"]] == x["high"] for x in fields):
                    break
                if i+1 < count:
                    time.sleep(1)
            msg = "已核对 %d 次洗练，替换 %d 次。%s" % (i+1, changed,
                    ("已达标。" if hit(old) else "未达目标。") if goals else "只保留估算战力提升的结果。")
    return dict(ok=True, confirmed=True, message=msg, state=state(feature, mod, info, slot))

