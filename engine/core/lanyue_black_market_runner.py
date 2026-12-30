"""懒月工作台 · 黑市严格读取内核，以及仅供受控执行器调用的单次写入原语。

`--status` 只进入当前存档、读取钱包与黑市列表后断开，不发送购买或刷新。
`run_buy` 只接受本存档当前未购买的灵魂标价商品，且一次仅一份商品；
`run_refresh` 只接受 VIP 配表允许、存档明确返回剩余次数的免费刷新。
两者都要求外部传入显式确认回调，写前重新读取，写后核对钱包、商品状态、
背包和其它余额；异常时抛出 BlackMarketUncertain，绝不自动重发。
本模块没有付费刷新、点券购买、出售、使用、领取或循环自动选购入口。
"""
import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

LABEL = "[懒月黑市]"
MARKER = "__LANYUE_BLACK_MARKET__"
BEIJING = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent
MAX_SAFE_INT = 10**15
TICKET_GOODS = {
    "天清气": 200, "地浊气": 200, "风灵参": 100,
    "火灵参": 100, "水灵参": 100, "土灵参": 100,
}


class BlackMarketError(RuntimeError):
    """写前预检不满足，尚未发送写入。"""


class BlackMarketUncertain(BlackMarketError):
    """写入可能已到达服务器，但无法按确认明细核清；不要重试。"""

    attempted = True


def _fail(message):
    raise BlackMarketError(LABEL + " " + message)


def _int(value, *, low=0, high=MAX_SAFE_INT):
    return type(value) is int and low <= value <= high


def _digits(value, limit=30):
    return type(value) is str and 0 < len(value) <= limit and value.isascii() and value.isdigit()


def _config_int(value, *, positive=False, low=0, high=MAX_SAFE_INT):
    if type(value) is int:
        number = value
    elif _digits(value):
        number = int(value)
    else:
        raise ValueError("not a canonical integer")
    if number < low or number > high or (positive and number <= 0):
        raise ValueError("integer outside bounds")
    return number


def _flag(value):
    if type(value) is bool:
        return value
    if type(value) is int and value in (0, 1):
        return bool(value)
    raise ValueError("not a boolean flag")


def _name(value):
    if not isinstance(value, str):
        raise ValueError("name is not text")
    cleaned = re.sub(r"<[^>]*>", "", value)
    cleaned = re.sub(r"[\x00-\x1f\x7f<>&]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned or len(cleaned) > 40 or re.search(r"(?i)\b(token|password|cookie)\s*[=:]", cleaned):
        raise ValueError("unsafe name")
    return cleaned


def _beijing_now(now=None):
    if callable(now):
        now = now()
    now = now or datetime.now(BEIJING)
    if not isinstance(now, datetime):
        raise ValueError("clock must return a datetime")
    return now.astimezone(BEIJING) if now.tzinfo is not None else now.replace(tzinfo=BEIJING)


def policy_from_tables(common, activity, base_market, activity_market, props, vips, now, version="fixture"):
    """Validate the official rows used by the shop. Inputs are plain JSON tables."""
    if not all(isinstance(table, dict) for table in (common, activity, base_market, activity_market, props, vips)):
        _fail("官方黑市配置结构异常")
    try:
        common_row = common["1"]
        if not isinstance(common_row, dict):
            raise ValueError("common row")
        activity_id = _config_int(common_row["blackMarketActivityId"], positive=True)
        activity_row = activity[str(activity_id)]
        if not isinstance(activity_row, dict):
            raise ValueError("activity row")
        parse = lambda text: datetime.strptime(text, "%Y/%m/%d-%H:%M:%S").replace(tzinfo=BEIJING)
        starts, ends = parse(activity_row["shelfTime"]), parse(activity_row["underTime"])
        if starts > ends:
            raise ValueError("reversed activity window")
        stamp = _beijing_now(now)
        active = starts <= stamp <= ends
        suffix = "_activity" if active else ""
        market = activity_market if active else base_market
        if not market:
            raise ValueError("empty market")
        goods = {}
        wanted_props = {}
        for key, row in market.items():
            if not _digits(key) or not isinstance(row, dict):
                raise ValueError("market row")
            if row.get("consume_type") != "coin" or row.get("consume_subType") not in ("spirit", "ticket"):
                continue
            currency = "灵魂" if row["consume_subType"] == "spirit" else "点券"
            price = _config_int(row["consume_count"], positive=True)
            count = _config_int(row["sell_count"], positive=True, high=100000)
            pid = str(row["sell_subType"])
            if not _digits(pid):
                raise ValueError("product id")
            name = _name(row["name"])
            prop = props.get(pid)
            if currency == "灵魂":
                # Soul purchases are the only executable rows here, so their
                # inventory classification must be configured and consistent.
                if not isinstance(prop, dict) or str(prop.get("id")) != pid:
                    raise ValueError("prop identity")
                prop_name = _name(prop.get("name"))
                if prop_name != name:
                    raise ValueError("prop name mismatch")
                is_consume = _flag(prop.get("isConsume", 0))
                wanted_props[pid] = {"name": prop_name, "is_consume": is_consume}
            else:
                # Ticket rows are shown for information only. Some are
                # equipment and live in a different official table.
                is_consume = (_flag(prop.get("isConsume", 0))
                              if isinstance(prop, dict) and str(prop.get("id")) == pid else False)
            discount = row.get("discount", "-1")
            if type(discount) is int:
                discount = str(discount)
            if not isinstance(discount, str) or not re.fullmatch(r"-?\d{1,3}", discount):
                raise ValueError("discount")
            goods[key] = {
                "id": key, "name": name, "price": price, "count": count,
                "product_id": pid, "product_name": name, "currency": currency,
                "is_consume": is_consume,
                "four_fold_ticket": (currency == "点券" and name in TICKET_GOODS
                                     and discount == "4" and price == TICKET_GOODS[name]),
            }
        if not any(g["currency"] == "灵魂" for g in goods.values()):
            raise ValueError("no soul goods")
        limits = {}
        if set(vips) != {str(i) for i in range(9)}:
            raise ValueError("VIP levels")
        for level in range(9):
            row = vips[str(level)]
            if not isinstance(row, dict):
                raise ValueError("VIP row")
            limits[str(level)] = _config_int(row["freeblackMarketNum"], low=0, high=2)
    except (KeyError, TypeError, ValueError, OverflowError):
        _fail("官方黑市、活动、道具或 VIP 配置缺失或格式异常")
    material = {
        "market": goods, "vip_limits": limits, "props": wanted_props,
        "active": active, "activity_id": activity_id, "suffix": suffix,
        "activity_window": [starts.isoformat(timespec="seconds"), ends.isoformat(timespec="seconds")],
    }
    fingerprint = hashlib.sha256(json.dumps(material, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
    return {**material, "version": version, "fingerprint": fingerprint}


def load_policy(core_dir=None, now=None):
    """Load the newest complete local cg1 folder without contacting the network."""
    import game_version
    root = Path(core_dir) if core_dir is not None else ROOT
    stamp = _beijing_now(now)
    folder = game_version.latest_config_folder(root, now=stamp)
    names = ("Common", "Activity", "BlackMarket", "BlackMarket_activity", "Prop", "VIP")
    try:
        if folder is None or not all((folder / (name + ".json")).is_file() for name in names):
            raise OSError("incomplete")
        tables = [json.loads((folder / (name + ".json")).read_text(encoding="utf-8-sig")) for name in names]
    except (OSError, UnicodeError, json.JSONDecodeError):
        _fail("本机缺少完整的官方黑市配置，请先检查或更新官方配置")
    return policy_from_tables(*tables, now=stamp, version=folder.name)


def _entry_kind(entry, pid, policy):
    if "isConsume" in entry:
        try:
            return _flag(entry["isConsume"])
        except ValueError:
            _fail("背包道具的消耗品标记异常")
    prop = policy["props"].get(pid)
    if prop is not None:
        return prop["is_consume"]
    _fail("背包存在无法分类的道具")


def _bag_view(info, policy):
    bag = info.get("bag")
    if not isinstance(bag, dict) or not isinstance(bag.get("item"), dict):
        _fail("存档背包结构异常")
    item_max, consume_max = bag.get("itemBagMax"), bag.get("consumablesBagMax")
    if not _int(item_max, low=1, high=100000) or not _int(consume_max, low=0, high=100000):
        _fail("背包容量字段异常")
    counts = {}
    used = {"材料": 0, "消耗品": 0}
    for key, entry in bag["item"].items():
        if not isinstance(entry, dict):
            _fail("背包道具条目异常")
        pid = str(entry.get("id", key))
        count = entry.get("count")
        if not _digits(pid) or not _int(count, low=0):
            _fail("背包道具编号或数量异常")
        if count == 0:
            continue
        consume = _entry_kind(entry, pid, policy)
        used["消耗品" if consume else "材料"] += 1
        counts[pid] = counts.get(pid, 0) + count
    return counts, used, {"材料": item_max, "消耗品": consume_max}


def _market(flow, policy):
    import lanyue_taskbook_runner as taskbook
    try:
        reply = taskbook._read(flow, "scene.shopHandler.getBlackMarket" + policy["suffix"], {}, "读取黑市")
    except Exception:
        _fail("读取黑市失败或回包格式异常")
    market = reply.get("blackMarket")
    if not isinstance(market, dict) or not _int(market.get("time"), low=1):
        _fail("黑市数据缺失或时间戳异常")
    raw = market.get("data")
    if not isinstance(raw, dict):
        _fail("黑市商品列表缺失")
    rows = {}
    for key, value in raw.items():
        if not isinstance(key, str) or key not in policy["market"] or type(value) is not int or value not in (0, 1):
            _fail("黑市返回了配置外商品或无法识别的购买标记")
        rows[key] = bool(value)
    return rows


def _state(info, wallet, market, policy):
    ticket, yuanbao = wallet
    if not _int(ticket) or not _int(yuanbao):
        _fail("点券或元宝余额异常")
    spirit = info.get("spirit")
    if not _int(spirit):
        _fail("灵魂余额异常")
    vip = info.get("vip")
    if not isinstance(vip, dict) or not _int(vip.get("level"), low=0, high=8):
        _fail("VIP 等级缺失或格式异常")
    level = vip["level"]
    limit = policy["vip_limits"][str(level)]
    daily = info.get("everyDaySetting")
    if not isinstance(daily, dict) or not _int(daily.get("resetTime"), low=1):
        _fail("每日次数或重置时间缺失")
    field = "freeblackMarketNum" + policy["suffix"]
    known = field in daily
    free_used = daily.get(field) if known else None
    if known and not _int(free_used, high=1000000):
        _fail("免费刷新计数格式异常")
    counts, used, limits = _bag_view(info, policy)
    offers = []
    for sid in sorted(market, key=int):
        product = policy["market"][sid]
        bought = market[sid]
        kind = "消耗品" if product["is_consume"] else "材料"
        held = counts.get(product["product_id"], 0)
        needs_slot = held == 0
        room = (not needs_slot) or used[kind] < limits[kind]
        soul = product["currency"] == "灵魂"
        enough = soul and spirit >= product["price"]
        offers.append({
            "id": sid, "product_id": product["product_id"], "name": product["name"], "count": product["count"],
            "price": product["price"], "currency": product["currency"],
            "bought": bought, "buyable": soul, "affordable": enough if soul else None,
            "four_fold_ticket": product["four_fold_ticket"],
            "inventory": held, "inventory_kind": kind, "new_slot_needed": needs_slot,
            "has_slot_room": room,
            "eligible_now": bool(soul and not bought and enough and room),
        })
    return {
        "policy_id": policy["fingerprint"][:16], "config_version": policy["version"],
        "activity": policy["active"], "suffix": policy["suffix"],
        "spirit": spirit, "ticket": ticket, "yuanbao": yuanbao, "vip_level": level,
        "free_known": known, "free_used": free_used, "free_limit": limit,
        "free_remaining": max(0, limit - free_used) if known else None,
        "daily_reset": daily["resetTime"], "bag_counts": counts,
        "bag_used": used, "bag_limits": limits, "market": market, "offers": offers,
    }


def _refresh(flow, slot):
    import teacher_trial
    try:
        info = teacher_trial.enter(flow, slot)
    except Exception:
        _fail("刷新当前存档失败")
    if not isinstance(info, dict) or not info.get("uid"):
        _fail("刷新后的存档身份缺失")
    return info


def read_state(flow, info, slot, policy, *, initial=False):
    """Return only typed, sanitized snapshot fields; no raw reply or identity."""
    import lanyue_taskbook_runner as taskbook
    try:
        fresh = info if initial else _refresh(flow, slot)
    except BlackMarketError:
        raise
    except Exception:
        _fail("读取存档失败")
    if not isinstance(fresh, dict) or not fresh.get("uid"):
        _fail("当前存档身份缺失")
    try:
        wallet = taskbook._wallet(flow)
    except Exception:
        _fail("读取钱包余额失败")
    market = _market(flow, policy)
    return _state(fresh, wallet, market, policy)


def public_status(snapshot, observed_at=None):
    """The JSON emitted by --status. It never includes wallet credentials."""
    return {
        "schema": 1, "observed_at": _beijing_now(observed_at).isoformat(timespec="seconds"),
        "policy_id": snapshot["policy_id"], "config_version": snapshot["config_version"],
        "activity": snapshot["activity"], "spirit": snapshot["spirit"],
        "ticket": snapshot["ticket"], "yuanbao": snapshot["yuanbao"],
        "vip_level": snapshot["vip_level"], "free_known": snapshot["free_known"],
        "free_used": snapshot["free_used"], "free_limit": snapshot["free_limit"],
        "free_remaining": snapshot["free_remaining"],
        "bag_limits": snapshot["bag_limits"], "offers": snapshot["offers"],
    }


def authorize_buy(snapshot, shop_id):
    sid = str(shop_id)
    product = next((row for row in snapshot["offers"] if row["id"] == sid), None)
    if product is None:
        _fail("该商品不在本次读取到的黑市列表中")
    if product["currency"] != "灵魂" or not product["buyable"]:
        _fail("只允许购买灵魂标价商品，点券商品仅展示")
    if product["bought"]:
        _fail("该商品本次黑市已购买")
    if not product["affordable"]:
        _fail("灵魂余额不足")
    if not product["has_slot_room"]:
        _fail("对应类型背包没有可确认的空位")
    if product["price"] <= 0 or product["count"] <= 0:
        _fail("商品价格或数量无效")
    return {"action": "buy", "shop_id": sid, "name": product["name"], "count": product["count"],
            "price": product["price"], "spirit": snapshot["spirit"],
            "ticket": snapshot["ticket"], "yuanbao": snapshot["yuanbao"]}


def authorize_refresh(snapshot):
    if snapshot["free_limit"] <= 0:
        _fail("当前 VIP 等级没有配表免费刷新次数")
    if not snapshot["free_known"]:
        _fail("存档未返回免费刷新计数，无法确认免费次数，不调用刷新")
    if snapshot["free_remaining"] <= 0 or snapshot["free_used"] >= snapshot["free_limit"]:
        _fail("免费刷新次数已用完，不调用刷新")
    return {"action": "free_refresh", "free_used": snapshot["free_used"],
            "free_limit": snapshot["free_limit"], "spirit": snapshot["spirit"],
            "ticket": snapshot["ticket"], "yuanbao": snapshot["yuanbao"]}


def _pause(sleep, seconds=1.0):
    if sleep is not None:
        sleep(seconds)


def _send(flow, route, params):
    try:
        reply = flow.request(route, params)
    except Exception:
        raise BlackMarketUncertain(LABEL + " 请求可能已发送，但回包中断；结果未知，不重试。") from None
    if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
        raise BlackMarketUncertain(LABEL + " 请求可能已被服务器处理，但回包未确认成功；结果未知，不重试。")


def _verify_buy(before, after, proposal):
    if after["market"].keys() != before["market"].keys():
        raise ValueError("market keys changed")
    sid = proposal["shop_id"]
    for key, value in before["market"].items():
        if key == sid:
            if value or not after["market"].get(key):
                raise ValueError("target purchase marker mismatch")
        elif after["market"].get(key) != value:
            raise ValueError("another offer changed")
    if after["spirit"] != before["spirit"] - proposal["price"]:
        raise ValueError("spirit delta")
    expected = dict(before["bag_counts"])
    pid = next(p["product_id"] for p in before["offers"] if p["id"] == sid)
    expected[pid] = expected.get(pid, 0) + proposal["count"]
    if after["bag_counts"] != expected:
        raise ValueError("bag delta")
    for field in ("ticket", "yuanbao", "vip_level", "free_known", "free_used", "daily_reset", "bag_limits"):
        if after[field] != before[field]:
            raise ValueError("unrelated wallet or quota change")


def run_buy(flow, info, slot, policy, shop_id, *, confirm=None, sleep=time.sleep):
    """Buy exactly one currently offered soul-priced stack after explicit confirmation."""
    if not callable(confirm):
        raise PermissionError("缺少显式确认回调，未购买")
    before = read_state(flow, info, slot, policy)
    proposal = authorize_buy(before, shop_id)
    if confirm(policy["fingerprint"], slot, before, proposal) is not True:
        raise PermissionError("确认回调未明确同意，未购买")
    _send(flow, "scene.shopHandler.buyBlackMarket" + policy["suffix"], {"shopId": int(proposal["shop_id"])})
    try:
        _pause(sleep)
        after = read_state(flow, info, slot, policy)
        _verify_buy(before, after, proposal)
    except Exception:
        raise BlackMarketUncertain(LABEL + " 购买已提交，但到账、扣费或其它状态核对失败；结果未知，不重试，请刷新游戏核对。") from None
    return {
        "action": "buy", "status": "completed", "shop_id": proposal["shop_id"],
        "name": proposal["name"], "count": proposal["count"], "price": proposal["price"],
        "spirit_before": before["spirit"], "spirit_after": after["spirit"],
        "inventory_before": before["bag_counts"].get(next(p["product_id"] for p in before["offers"] if p["id"] == proposal["shop_id"]), 0),
        "inventory_after": after["bag_counts"].get(next(p["product_id"] for p in before["offers"] if p["id"] == proposal["shop_id"]), 0),
        "policy_id": before["policy_id"], "ticket_unchanged": True, "yuanbao_unchanged": True,
        "snapshot": public_status(after),
    }


def _verify_refresh(before, after):
    if after["free_used"] != before["free_used"] + 1 or after["free_used"] > before["free_limit"]:
        raise ValueError("free refresh counter mismatch")
    for field in ("ticket", "yuanbao", "spirit", "vip_level", "daily_reset", "bag_counts", "bag_limits"):
        if after[field] != before[field]:
            raise ValueError("unrelated wallet, bag or quota change")


def run_refresh(flow, info, slot, policy, *, confirm=None, sleep=time.sleep):
    """Use exactly one configured VIP free refresh; never falls back to a paid refresh."""
    if not callable(confirm):
        raise PermissionError("缺少显式确认回调，未刷新")
    before = read_state(flow, info, slot, policy)
    proposal = authorize_refresh(before)
    if confirm(policy["fingerprint"], slot, before, proposal) is not True:
        raise PermissionError("确认回调未明确同意，未刷新")
    _send(flow, "scene.shopHandler.freeForceRefreshBlackMarket" + policy["suffix"], {})
    try:
        _pause(sleep)
        after = read_state(flow, info, slot, policy)
        _verify_refresh(before, after)
    except Exception:
        raise BlackMarketUncertain(LABEL + " 免费刷新已提交，但次数、余额、背包或商城状态核对失败；结果未知，不重试，请刷新游戏核对。") from None
    return {
        "action": "free_refresh", "status": "completed",
        "free_used_before": before["free_used"], "free_used_after": after["free_used"],
        "free_limit": before["free_limit"], "free_remaining": after["free_remaining"],
        "policy_id": before["policy_id"], "ticket_unchanged": True, "yuanbao_unchanged": True,
        "spirit_unchanged": True, "snapshot": public_status(after),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="懒月工作台黑市只读查询；不提供游戏写入参数。")
    parser.add_argument("--status", action="store_true", required=True)
    parser.add_argument("--slot", type=int)
    args = parser.parse_args(argv)
    flow = None
    try:
        import teacher_trial
        account = json.loads((ROOT / "account.local.json").read_text(encoding="utf-8-sig"))
        if not isinstance(account, dict) or not str(account.get("uid") or ""):
            raise ValueError("account")
        recorded = account.get("record_index", 0)
        if type(recorded) is not int or not 0 <= recorded <= 7:
            raise ValueError("slot")
        slot = recorded if args.slot is None else args.slot
        if type(slot) is not int or slot != recorded or not 0 <= slot <= 7:
            raise ValueError("slot")
        policy = load_policy()
        flow, info = teacher_trial.connect(account, slot)
        snapshot = read_state(flow, info, slot, policy, initial=True)
        report = public_status(snapshot)
        report["ok"] = True
    except Exception as exc:
        message = str(exc) if isinstance(exc, BlackMarketError) else "黑市只读查询失败；未发送任何写入"
        message = re.sub(r"[\x00-\x1f\x7f]+", " ", message)[:240]
        report = {"ok": False, "error": message if message.startswith(LABEL) else LABEL + " " + message}
    finally:
        if flow is not None:
            try:
                flow.disconnect()
            except Exception:
                pass
    print(MARKER + json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
