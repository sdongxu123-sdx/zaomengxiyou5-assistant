"""Pure, transport-free terms for one confirmed strict black-market action.

Only the read-only projection stored by the workbench is accepted here.  A
worker separately compares the fresh official-snapshot projection with these
terms before crossing the single-write boundary.
"""

from __future__ import annotations

import json
import re


PUBLIC_FIELDS = (
    "policy_id", "config_version", "activity", "spirit", "ticket", "yuanbao",
    "vip_level", "free_known", "free_used", "free_limit", "free_remaining",
    "bag_limits", "offers",
)


def _integer(value, *, minimum=0):
    return type(value) is int and minimum <= value <= 10 ** 15


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def public_projection(market):
    """Return exactly the typed fields observable in the live --status report."""
    if type(market) is not dict:
        raise ValueError("黑市确认缺少只读行情快照。")
    try:
        projected = {key: market[key] for key in PUBLIC_FIELDS}
    except KeyError:
        raise ValueError("黑市只读行情字段不完整，请重新查询。") from None
    return projected


def same_projection(left, right):
    """JSON-canonical equality; unlike dict equality, true and 1 differ."""
    try:
        return _canonical(left) == _canonical(right)
    except (TypeError, ValueError):
        return False


def confirmation_terms(market, action, shop_id=None):
    """Derive strictly one buy or free-refresh proposal, or reject with no write."""
    if type(action) is not str or action not in ("buy", "free_refresh"):
        raise ValueError("只支持购买一项灵魂商品或使用一次免费刷新。")
    if (type(market) is not dict
            or not isinstance(market.get("policy_id"), str)
            or re.fullmatch(r"[0-9a-f]{16}", market["policy_id"]) is None):
        raise ValueError("缺少有效的黑市只读快照。")
    expected = public_projection(market)
    spirit, ticket, yuanbao = (market.get(key) for key in ("spirit", "ticket", "yuanbao"))
    if not all(_integer(value) for value in (spirit, ticket, yuanbao)):
        raise ValueError("黑市钱包快照无效，请重新查询。")
    if action == "buy":
        if type(shop_id) is not str or re.fullmatch(r"[0-9]{1,30}", shop_id) is None:
            raise ValueError("请指定本次查询中一件灵魂标价商品。")
        offer = next((row for row in market.get("offers") or [] if row.get("id") == shop_id), None)
        if offer is None:
            raise ValueError("该商品不在本次只读快照中，请重新查询。")
        if (offer.get("currency") != "灵魂" or offer.get("buyable") is not True
                or offer.get("four_fold_ticket") is not False):
            raise ValueError("只允许购买灵魂标价商品；点券和折扣商品仅展示。")
        if offer.get("bought") is not False:
            raise ValueError("该商品本次黑市已经购买。")
        if offer.get("eligible_now") is not True or offer.get("affordable") is not True:
            raise ValueError("该商品当前不满足余额、格位或可购条件。")
        if offer.get("has_slot_room") is not True:
            raise ValueError("背包没有该商品可确认的格位。")
        count, price, held = (offer.get(key) for key in ("count", "price", "inventory"))
        name, product_id = offer.get("name"), offer.get("product_id")
        if (not all(_integer(value, minimum=1) for value in (count, price))
                or not _integer(held)
                or not isinstance(name, str) or not name.strip()
                or not isinstance(product_id, str) or re.fullmatch(r"[0-9]{1,30}", product_id) is None):
            raise ValueError("商品报价或库存字段无效。")
        if spirit < price:
            raise ValueError("当前灵魂余额不足。")
        return {
            "action": "buy", "shop_id": shop_id, "name": name, "count": count,
            "price": price, "currency": "灵魂", "spirit_before": spirit,
            "inventory_before": held, "ticket_before": ticket, "yuanbao_before": yuanbao,
            "policy_id": market["policy_id"], "expected": expected,
        }
    if shop_id is not None:
        raise ValueError("免费刷新不接受商品编号。")
    used, limit, remaining = (market.get(key) for key in ("free_used", "free_limit", "free_remaining"))
    if (market.get("free_known") is not True or not _integer(limit) or not _integer(used)
            or not _integer(remaining) or limit <= 0 or remaining <= 0 or used >= limit
            or remaining != max(0, limit - used)):
        raise ValueError("本次查询未确认有剩余免费刷新次数；不推断、不使用点券刷新。")
    return {
        "action": "free_refresh", "shop_id": None, "spirit_before": spirit,
        "ticket_before": ticket, "yuanbao_before": yuanbao,
        "free_used_before": used, "free_remaining_before": remaining,
        "free_limit": limit, "policy_id": market["policy_id"], "expected": expected,
    }


def expected_box(terms):
    """Keep only public comparison values in the cross-process request."""
    return {
        "policy_id": terms["policy_id"], "action": terms["action"],
        "shop_id": terms["shop_id"], "expected": terms["expected"],
    }


def completion_receipt(terms):
    """Expected, sanitized receipt for a verified single action (not raw RPC)."""
    if terms["action"] == "buy":
        return {
            "action": "buy", "status": "completed", "shop_id": terms["shop_id"],
            "name": terms["name"], "count": terms["count"], "price": terms["price"],
            "spirit_before": terms["spirit_before"],
            "spirit_after": terms["spirit_before"] - terms["price"],
            "inventory_before": terms["inventory_before"],
            "inventory_after": terms["inventory_before"] + terms["count"],
            "policy_id": terms["policy_id"],
        }
    if terms["action"] == "free_refresh":
        return {
            "action": "free_refresh", "status": "completed",
            "free_used_before": terms["free_used_before"],
            "free_used_after": terms["free_used_before"] + 1,
            "free_limit": terms["free_limit"],
            "free_remaining": terms["free_remaining_before"] - 1,
            "policy_id": terms["policy_id"],
        }
    raise ValueError("未知的受控黑市动作。")
