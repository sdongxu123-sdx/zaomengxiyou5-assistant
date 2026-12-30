"""Read-only inventory facts for the workbench.

This module never authorizes a sale, merge, move or item use.  Missing lock
fields stay unknown: they are counted separately and never treated as safe.
Only the already-normalized, sanitised rows returned by the read-only bag
query are accepted.
"""
from __future__ import annotations

LOCATIONS = ("bag", "warehouse", "super")


def summarize_stacks(rows):
    """Count valid stacks by category and lock certainty.

    Returned values are descriptive only.  ``sell_eligible`` is deliberately
    absent: a known-unlocked stack is necessary but not sufficient for a
    future sale policy (price, item type, preservation and reply checks also
    need server evidence).
    """
    if not isinstance(rows, list):
        raise ValueError("库存明细须为列表")
    result = {
        "stacks": 0,
        "pieces": 0,
        "kinds": {"材料": {"stacks": 0, "pieces": 0}, "消耗品": {"stacks": 0, "pieces": 0}, "道具": {"stacks": 0, "pieces": 0}},
        "locations": {key: {"stacks": 0, "pieces": 0} for key in LOCATIONS},
        "locks": {"locked": 0, "unlocked": 0, "unknown": 0},
    }
    for row in rows:
        if not isinstance(row, dict):
            continue
        location = row.get("location")
        count = row.get("count")
        if location not in result["locations"] or type(count) is not int or count <= 0:
            continue
        kind = row.get("kind")
        if kind not in result["kinds"]:
            kind = "道具"
        lock = row.get("locked")
        lock_key = "locked" if lock is True else ("unlocked" if lock is False else "unknown")
        result["stacks"] += 1
        result["pieces"] += count
        for bucket in (result["kinds"][kind], result["locations"][location]):
            bucket["stacks"] += 1
            bucket["pieces"] += count
        result["locks"][lock_key] += 1
    return result


def inventory_facts(rows):
    """Produce concise audit facts for display, never write authorisation."""
    summary = summarize_stacks(rows)
    if not summary["stacks"]:
        return []
    kinds = summary["kinds"]
    locks = summary["locks"]
    return [
        {"label": "持有分类", "value": f"材料 {kinds['材料']['pieces']} 件 · 消耗品 {kinds['消耗品']['pieces']} 件 · 类型未知 {kinds['道具']['pieces']} 件"},
        {"label": "锁定可核对堆叠", "value": f"明确已锁 {locks['locked']} · 明确未锁 {locks['unlocked']} · 未知 {locks['unknown']}"},
    ]
