"""Fail-closed policy for an explicitly confirmed quantity of one ordinary item.

The legacy sale adapter treats a missing ``lock`` field as unlocked.  This
policy never does.  A real quote is possible only while every returned stack
of the selected material explicitly says it is not locked.  No I/O here.
"""
from __future__ import annotations

import hashlib


def fingerprint(binding):
    return hashlib.sha256(
        __import__("json").dumps(binding, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _totals(rows, location="bag"):
    result, usable = {}, True
    for row in rows:
        if not isinstance(row, dict) or row.get("location") != location:
            continue
        pid, count, kind = row.get("id"), row.get("count"), row.get("kind")
        if not isinstance(pid, str) or not pid.isdigit() or type(count) is not int or count <= 0 or kind not in ("材料", "消耗品"):
            usable = False
            continue
        result[pid] = result.get(pid, 0) + count
    return result, usable


def quote(rows, props, ticket, scope):
    """Return public candidates and bound previews; unknown locks always block."""
    raw_rows = [r for r in rows if isinstance(r, dict) and r.get("location") == "bag"] if isinstance(rows, list) else []
    totals, usable = _totals(raw_rows)
    candidates, eligible = [], []
    ids = sorted({str(r.get("id")) for r in raw_rows if r.get("kind") in ("材料","消耗品") and str(r.get("id", "")).isdigit()})
    for pid in ids:
        cfg = props.get(pid) if isinstance(props, dict) else None
        name = cfg.get("name") if isinstance(cfg, dict) and isinstance(cfg.get("name"), str) and cfg["name"] else "未命名材料"
        stacks = [r for r in raw_rows if str(r.get("id")) == pid and r.get("kind") in ("材料","消耗品")]
        total = sum(r["count"] for r in stacks if type(r.get("count")) is int and r["count"] > 0)
        reasons = []
        if not isinstance(cfg, dict) or str(cfg.get("isSell")) != "1":
            reasons.append("官方配置未标记为可出售")
        price = cfg.get("price") if isinstance(cfg, dict) else None
        if type(price) is not int or price <= 0:
            reasons.append("官方售价不是明确正整数")
        if any(r.get("locked") is None for r in stacks):
            reasons.append("至少一叠未返回明确锁定状态")
        if any(r.get("locked") is True for r in stacks):
            reasons.append("存在已锁定堆叠")
        if any(r.get("locked") is not False for r in stacks):
            reasons.append("锁定状态不是明确未锁定")
        if not total or not all(type(r.get("count")) is int and r["count"] > 0 for r in stacks):
            reasons.append("持有数量不明确")
        if type(ticket) is not int or ticket < 0:
            reasons.append("点券余额不明确")
        if not usable or any(r.get("extracted") is True or r.get("bound") is True for r in stacks):
            reasons.append("存在无法排除的已提炼或绑定状态")
        row = {"id": pid, "name": name, "count": total, "stacks": len(stacks), "price": price if type(price) is int else None,
               "sellable": not reasons, "reason": "；".join(reasons) if reasons else "可核对指定数量并出售；回收以服务器回读为准"}
        candidates.append(row)
        if not reasons:
            expected = {"item_id": pid, "count": 1, "bag_before": total, "ticket_before": ticket}
            binding = {"action": "sell_material", "price": price, "expected": expected, "scope": scope, "limit": min(total,2147483647)}
            eligible.append({"action": "sell_material", "id": pid, "label": f"出售 1 个{name}", "expected": expected, "price": price,
                              "fingerprint": fingerprint(binding), "scope": scope, "limit": binding["limit"], "summary": f"出售「{name}」×1：背包 {total} → {total - 1}，预计获得 {price} 灵魂，以实际到账为准。"})
    return candidates, eligible


def verify_sale(before_rows, after_rows, expected, wallet_before, wallet_after, price, *, potion=False):
    """Accept only exact confirmed decrement, unchanged others, exact proceeds."""
    if not isinstance(before_rows, list) or not isinstance(after_rows, list) or not isinstance(wallet_before, dict) or not isinstance(wallet_after, dict):
        return False
    before, ok_before = _totals(before_rows)
    after, ok_after = _totals(after_rows)
    if not ok_before or not ok_after or type(price) is not int or price <= 0 or type(expected.get("count")) is not int or not 1<=expected["count"]<=expected.get("bag_before",0):
        return False
    pid = expected.get("item_id")
    if expected["count"]>2147483647 or (potion and pid not in POTIONS):return False
    if before.get(pid) != expected.get("bag_before") or before.get(pid, 0) < 1 or after.get(pid,0) != before[pid] - expected["count"]:
        return False
    if any(after.get(k, 0) != v for k, v in before.items() if k != pid):
        return False
    # A sale cannot create another bag material or alter warehouse contents.
    if any(k not in before for k in after):
        return False
    for location in ("warehouse", "super"):
        b = [r for r in before_rows if isinstance(r, dict) and r.get("location") == location]
        a = [r for r in after_rows if isinstance(r, dict) and r.get("location") == location]
        if b != a:
            return False
    tb, ta = wallet_before.get("ticket"), wallet_after.get("ticket")
    if type(tb) is not int or tb < 0 or tb != expected.get("ticket_before") or type(ta) is not int or ta != tb:
        return False
    spirit=wallet_before.get("spirit")
    if type(spirit) is not int or spirit<0 or type(wallet_after.get("spirit")) is not int or wallet_after["spirit"]!=spirit+price*expected["count"]:
        return False
    for key in ("yuanbao", "sweepEnergy"):
        if wallet_before.get(key) != wallet_after.get(key):
            return False
    return True


POTIONS=frozenset(("101012001","101012002","101012003","101012004"))

def potion_quotes(rows,ticket,scope):
    if not isinstance(rows,list) or type(ticket) is not int or ticket<0:
        return []
    totals,ok=_totals(rows)
    if not ok:
        return []
    offers=[]
    for pid in sorted(POTIONS):
        stacks=[x for x in rows if x.get("location")=="bag" and x.get("id")==pid]
        if not stacks or any(x.get("kind")!="消耗品" or x.get("locked") is not False or x.get("bound") or x.get("extracted") for x in stacks):
            continue
        gain=stacks[0].get("spirit_gain")
        if type(gain) is not int or gain<=0 or any(x.get("spirit_gain")!=gain for x in stacks):
            continue
        expected=dict(item_id=pid,count=1,bag_before=totals[pid],ticket_before=ticket)
        binding=dict(action="use_potion",price=gain,expected=expected,scope=scope)
        binding["limit"]=totals[pid] if len(stacks)==1 and stacks[0].get("batch") is True else 1
        offers.append(dict(binding,id=pid,label="使用 1 个"+stacks[0]["name"],fingerprint=fingerprint(binding),
                           summary=f"背包 {totals[pid]} → {totals[pid]-1}，预计获得 {gain} 灵魂。"))
    return offers


def pack_quotes(rows,ticket,scope):
    if not isinstance(rows,list) or type(ticket) is not int or ticket<0:
        return []
    totals,ok=_totals(rows)
    if not ok:
        return []
    offers=[]
    for pid in totals:
        group=[x for x in rows if x.get("location")=="bag" and x.get("id")==pid]
        terms=group[0].get("pack")
        if not terms or any(x.get("kind")!="消耗品" or x.get("locked") is not False
                            or x.get("extracted") or x.get("bound") or x.get("pack")!=terms for x in group):
            continue
        drops=terms["drops"]
        if terms["mode"]=="weight":
            text="随机获得其中一组："+"、".join(x["name"]+(" × "+"/".join(map(str,x["sizes"])) if "sizes" in x else "") for x in drops.values())
        else:
            text="获得："+"、".join(f"{x['name']} × {x['qty']}" for x in drops.values())
        expected=dict(item_id=pid,count=1,bag_before=totals[pid],ticket_before=ticket,pack=terms)
        binding=dict(action="use_pack",expected=expected,scope=scope)
        binding["limit"]=totals[pid] if len(group)==1 and group[0].get("batch") is True else 1
        offers.append(dict(binding,id=pid,label="使用 1 个"+group[0]["name"],fingerprint=fingerprint(binding),
                           summary=f"背包 {totals[pid]} → {totals[pid]-1}。"+text))
    return offers


def check_pack_room(state,terms,count=1):
    for kind in ("材料","消耗品"):
        # Reserve a slot per possible stack; don't assume a full stack can absorb more.
        needed=sum(x["kind"]==kind for x in terms["drops"].values())
        if not needed:continue
        if terms["mode"]=="weight":needed=min(count,needed)
        cell=state["capacity"]["bag"][kind]
        if type(cell["max"]) is not int or cell["max"]-cell["used"]<needed:
            raise ValueError(kind+"栏空位不足或容量未知，未使用礼包。")


def pack_receipt(before,after,expected,wb,wa,delta=None):
    old,ok=_totals(before)
    new,valid=_totals(after)
    pid=expected["item_id"]
    if (not ok or not valid or wb!=wa or wb.get("ticket")!=expected["ticket_before"]
            or old.get(pid)!=expected["bag_before"] or new.get(pid,0)!=old[pid]-expected["count"]):
        return None
    for loc in ("warehouse","super"):
        if [x for x in before if x.get("location")==loc]!=[x for x in after if x.get("location")==loc]:
            return None
    terms=expected["pack"]
    diff={k:new.get(k,0)-old.get(k,0) for k in set(old)|set(new) if k!=pid and new.get(k,0)!=old.get(k,0)}
    if terms.get("currency"):
        if diff:return None
        key=terms["currency"]
        diff={key:delta}
    if not reward_matches(terms,diff,expected["count"]):
        return None
    return diff


def reward_matches(terms,diff,count=1):
    if not isinstance(diff,dict) or not diff or any(type(q) is not int or q<1 for q in diff.values()):
        return False
    drops=terms["drops"]
    if terms["mode"]=="direct":
        return diff=={k:v["qty"]*count for k,v in drops.items()}
    if terms["mode"]!="weight" or not set(diff)<=set(drops):return False
    fixed=0
    variable=None
    for key,qty in diff.items():
        sizes=drops[key].get("sizes",[1])
        if sorted(sizes)==[1,5]:
            if variable is not None:return False
            variable=qty
        else:
            if qty%sizes[0]:return False
            fixed+=qty//sizes[0]
    if variable is None:return fixed==count
    remaining=count-fixed
    return 0<remaining<=variable<=5*remaining and (variable-remaining)%4==0


def with_quantity(offer,n):
    if type(n) is not int or not 1<=n<=min(offer.get("limit",1),offer["expected"]["bag_before"],2147483647):
        raise ValueError("数量无效，或此物品不支持批量操作。")
    if n==1:return offer
    if offer["action"] not in ("use_pack","use_potion","sell_material"):
        raise ValueError("此操作只支持单件。")
    exp=dict(offer["expected"],count=n)
    terms=exp.get("pack")
    if not terms:reward=str(n*offer["price"])+" 灵魂"
    elif terms["mode"]=="weight":reward=f"随机奖励共 {n} 组"
    else:reward="、".join(f"{x['name']} × {x['qty']*n}" for x in terms["drops"].values())
    current=exp["bag_before"]
    verb="出售" if offer["action"]=="sell_material" else "使用"
    return dict(offer,expected=exp,label=offer["label"].replace(f"{verb} 1 个",f"{verb} {n} 个",1),
                summary=f"背包 {current} → {current-n}。预计获得：{reward}。")


def currency_check(terms,count,info,user,after=None,wallet=None):
    key=terms.get("currency")
    if not key:return
    sources=[i for i,d in enumerate((info,user)) if key in d]
    if not sources or any(type((info,user)[i][key]) is not int or (info,user)[i][key]<0 for i in sources):
        raise ValueError("无法核实资源余额，未提交。")
    if after is None:return
    delta=count*terms["drops"][key]["qty"]
    for i in sources:
        v=(after,wallet)[i].get(key)
        if type(v) is not int or v!=(info,user)[i][key]+delta:
            raise RuntimeError("资源到账与预期不符，未重复提交。")
    return delta
