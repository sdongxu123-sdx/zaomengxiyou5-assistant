# -*- coding: utf-8 -*-
"""乱斗商店周兑换：雪绒 / 三仙果 / 灵气材料礼包，乱斗币支付。

协议：scene.shopHandler.buy {shopId, count}（与客户端 ShopProxy.buy 同路由）。
周限购读存档 everyWeekSetting.shopBuyCount[shopId]，上限读 Shop.weekPurchaseMaxNum。
每个商品只发一次购买请求；全部买完后重进档一次核对余额/限购/背包，不自动重发。
默认不选任何商品（不自动购买）；点券余额全程核对，发生变化即报异常。
"""

import argparse
import json
from pathlib import Path

import os
import sys
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

R_BUY = "scene.shopHandler.buy"
TARGET_IDS = (42842, 42838, 42843)  # 雪绒 / 三仙果 / 灵气材料礼包
REJECT_HINTS = ("已购买", "已购完", "已售罄", "次数不足", "次数已用", "达到上限",
                "超过上限", "重复购买", "限购", "不足")


def _say(log, text):
    line = "[乱斗商店] " + text
    if log is None:
        print(line, flush=True)
    else:
        log(line)


def products():
    from game_config import table
    rows = table("Shop")
    rows = rows.values() if isinstance(rows, dict) else rows
    by_id = {int(r["id"]): r for r in rows if str(r.get("id")).isdigit()}
    out = []
    for shop_id in TARGET_IDS:
        row = by_id.get(shop_id)
        if row is None or row.get("consume_subType") != "petBtlMoney":
            continue
        out.append({"shopId": shop_id, "name": str(row.get("name") or shop_id),
                    "price": int(row.get("consume_count") or 0),
                    "weekMax": int(row.get("weekPurchaseMaxNum") or 0),
                    "itemId": str(row.get("sell_subType"))})
    return out


def _count_value(row):
    if isinstance(row, dict):
        row = row.get("buyCount", row.get("count"))
    if isinstance(row, bool):
        return int(row)
    if isinstance(row, (int, float)):
        return int(row)
    if isinstance(row, str) and row.lstrip("-").isdigit():
        return int(row)
    return None


def week_used(info, shop_id):
    table_ = ((info or {}).get("everyWeekSetting") or {}).get("shopBuyCount")
    if not isinstance(table_, dict):
        return None
    return _count_value(table_.get(str(shop_id))) or 0


def bag_count(info, item_id):
    total = 0
    for _tab, items in ((info or {}).get("bag") or {}).items():
        if not isinstance(items, dict):
            continue
        for key, item in items.items():
            if isinstance(item, dict) and str(item.get("id", key)) == str(item_id):
                count = item.get("count", 1)
                if isinstance(count, (int, float)):
                    total += int(count)
    return total


def plan(info, picks, rows):
    """picks: {shopId: 想要数量}。返回 (购买计划, 跳过说明列表)，纯函数。"""
    buys, skips = [], []
    balance = (info or {}).get("petBtlM")
    balance_left = balance if isinstance(balance, (int, float)) else None
    for product in rows:
        want = int(picks.get(product["shopId"]) or picks.get(str(product["shopId"])) or 0)
        if want <= 0:
            continue
        used = week_used(info, product["shopId"])
        if used is None:
            skips.append("%s：未读取到周购记录，不购买" % product["name"])
            continue
        remaining = max(0, product["weekMax"] - used)
        count = min(want, remaining)
        if count <= 0:
            skips.append("%s：本周已购 %d/%d，跳过"
                         % (product["name"], used, product["weekMax"]))
            continue
        cost = product["price"] * count
        if balance_left is None or balance_left < cost:
            skips.append("%s：乱斗币 %s 不够 %d（需 %d），跳过"
                         % (product["name"], balance, count, cost))
            continue
        balance_left -= cost
        buys.append(dict(product, count=count, cost=cost))
    return buys, skips


def _snapshot(info, rows):
    return {"balance": (info or {}).get("petBtlM"),
            "ticket": (info or {}).get("ticket"),
            "used": {p["shopId"]: week_used(info, p["shopId"]) for p in rows},
            "bag": {p["itemId"]: bag_count(info, p["itemId"]) for p in rows}}


def run(flow, info, picks, reread, log=None, rows=None):
    """按计划每商品发一次购买，结束后重进档一次核对。返回汇总 dict。"""
    rows = products() if rows is None else rows
    buys, skips = plan(info, picks, rows)
    for text in skips:
        _say(log, text)
    summary = {"bought": [], "skipped": list(skips), "problems": []}
    if not buys:
        _say(log, "没有可购买的商品，未发送请求")
        return summary
    before = _snapshot(info, rows)
    for item in buys:
        reply = flow.request(R_BUY, {"shopId": item["shopId"], "count": item["count"]})
        if not isinstance(reply, dict) or reply.get("code") != 200 or reply.get("error"):
            detail = str((reply or {}).get("error") or (reply or {}).get("code"))
            if any(hint in detail for hint in REJECT_HINTS):
                _say(log, "%s 服务器拒绝（%s），跳过，不重发" % (item["name"], detail))
                summary["skipped"].append("%s：%s" % (item["name"], detail))
                continue
            raise RuntimeError("购买 %s 失败：%s" % (item["name"], detail))
        summary["bought"].append({"shopId": item["shopId"], "name": item["name"],
                                  "itemId": item["itemId"],
                                  "count": item["count"], "cost": item["cost"]})
        _say(log, "已购买 %s×%d（乱斗币 -%d），待核对"
             % (item["name"], item["count"], item["cost"]))
    if not summary["bought"]:
        return summary
    after_info = reread()
    after = _snapshot(after_info, rows)
    problems = []
    if isinstance(before["balance"], (int, float)) and isinstance(after["balance"], (int, float)):
        expected = -sum(i["cost"] for i in summary["bought"])
        delta = after["balance"] - before["balance"]
        if delta != expected:
            problems.append("乱斗币变化 %+d，期望 %+d" % (delta, expected))
    else:
        problems.append("乱斗币前后值缺失，无法核对")
    if before["ticket"] != after["ticket"]:
        problems.append("点券余额发生变化（%s→%s），本任务不应消耗点券"
                        % (before["ticket"], after["ticket"]))
    for item in summary["bought"]:
        used_b = before["used"].get(item["shopId"])
        used_a = after["used"].get(item["shopId"])
        if used_b is None or used_a is None or used_a != used_b + item["count"]:
            problems.append("%s 周购计数 %s→%s，期望 +%d"
                            % (item["name"], used_b, used_a, item["count"]))
        bag_b = before["bag"].get(item["itemId"], 0)
        bag_a = after["bag"].get(item["itemId"], 0)
        if bag_a - bag_b != item["count"]:
            problems.append("%s 背包 %+d，期望 +%d"
                            % (item["name"], bag_a - bag_b, item["count"]))
    summary["problems"] = problems
    if problems:
        _say(log, "核对异常：%s（不重发请求）" % "；".join(problems))
    else:
        _say(log, "核对通过：乱斗币 %s→%s，共购 %d 件"
             % (before["balance"], after["balance"],
                sum(i["count"] for i in summary["bought"])))
    return summary


def main():
    parser = argparse.ArgumentParser(description="乱斗商店周兑换（默认只查询，不购买）")
    parser.add_argument("--xuerong", type=int, default=0, help="雪绒数量（周限 1）")
    parser.add_argument("--sanxian", type=int, default=0, help="三仙果数量（周限 5）")
    parser.add_argument("--lingqi", type=int, default=0, help="灵气材料礼包数量（周限 200）")
    args = parser.parse_args()
    picks = {42842: args.xuerong, 42838: args.sanxian, 42843: args.lingqi}
    flow = None
    try:
        from runtime_paths import config_path
        from teacher_trial import connect, enter
        path = Path(config_path("account.local.json"))
        with path.open(encoding="utf-8") as stream:
            account = json.load(stream)
        slot = int(account.get("record_index", 0))
        flow, info = connect(account, slot)
        rows = products()
        print("[乱斗商店] 乱斗币余额 %s" % info.get("petBtlM"), flush=True)
        for product in rows:
            used = week_used(info, product["shopId"])
            print("[乱斗商店] %s：单价 %d，周购 %s/%d"
                  % (product["name"], product["price"],
                     used if used is not None else "未知", product["weekMax"]), flush=True)
        if not any(v > 0 for v in picks.values()):
            print("[乱斗商店] 未选择商品，仅查询，未发送请求", flush=True)
            return 0
        summary = run(flow, info, picks, reread=lambda: enter(flow, slot), rows=rows)
        return 0 if not summary["problems"] else 1
    except RuntimeError as exc:
        print("[乱斗商店] %s" % exc, flush=True)
        return 1
    finally:
        if flow:
            flow.disconnect()


if __name__ == "__main__":
    raise SystemExit(main())