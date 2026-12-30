# -*- coding: utf-8 -*-
"""诸星封印抓宠 + 【资质/天赋/星级/性别 区间】筛选 + 自动放生 + 可选自动补葫芦。

== 已实测确认 ==
抓宠: scene.petHandler.capture {"itemId": <葫芦道具id>, "petId": <宠物id>}
      * itemId 是葫芦【道具id】(101017001 木灵) 不是技能id(9003)；填技能id 报"道具和宠物不匹配"
      * 回包 {code:200, success:0/1, consume, give:[{type:"pet",subType,data:{...}}]}
放生: scene.petHandler.free {"entityId": <宠物entityId>}
购买: scene.shopHandler.buy  {"shopId": <商店行id>, "count": n}

== 筛选字段（每项【上下限】均可设）==
资质:
  hp    hpQualification    生命资质
  atk   atkQualification   攻击资质
  def   defQualification   防御资质
  rehp  reHpQualification  回血资质
天赋（你说的"天赋词条"）:
  phy   physical           体质   }
  bone  bone               根骨   }
  cap   capacity           潜力   }
其它:
  star  quality            星级   (1~3，Pet.quality)
  sex   sex                性别   (1=公 2=母)

空着的上下限不再用固定值，而是按 --stage 选中的宠物和 --star 的星级，
从 feature_config/Pet.json 的同名字段 "a;b" 取基础区间；多星取并集。
白虎/熊猫没有 1 星（捕捉结果 2 星，15% 升 3 星），天马/灵花是 1 星起、可升 2 星。

== 自动补葫芦 ==
只对「灵魂购买、不限购、不要求联盟等级」的葫芦生效（当前是木灵葫芦，2000 灵魂/个）。
--max-buy-gourds 是本次最多购买数量；脚本先看背包库存，缺多少买多少，一次请求买够
本次剩余尝试上限所需，受钱包余额截断。买多了会留在背包下次用，不会在副本里再补。
葫芦与选中宠物不匹配时直接不买，避免把钱花在会被服务器拒绝的道具上。
点券/元宝/材料渠道的葫芦（火灵、紫金、灵金、青篁）只展示价格，不代买。

== 用法 ==
  python pet_catch_filter.py                       # 只读预演
  python pet_catch_filter.py --apply --stage 10003 --star 2 3 \
      --gourd 101017004 --max-attempts 20 --keep-total 1 \
      --auto-buy-gourd --max-buy-gourds 20
  # 空筛选值： --stage 10001 --star 2  -> 天马 2 星基础区间
  # 只给下限（上限保持默认）： --star 2
  # 某性别只要一种：        --sex 2 2
"""
import os
import random
import sys
import time

_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path


HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)
TOOLBOX = HERE
sys.path.insert(0, TOOLBOX)

import feature_account as ta  # noqa: E402
import pet_catch_data as pcd  # noqa: E402
import reply as replies  # noqa: E402
from runtime_paths import log_path  # noqa: E402

OUT = log_path("pet_catch_filter_out.txt")
lines = []

ROUTE_CAPTURE = "scene.petHandler.capture"
ROUTE_FREE = "scene.petHandler.free"
ROUTE_BUY = "scene.shopHandler.buy"

STAGES = pcd.STAGES
GOURD = 101017001
GOURD_NAME = pcd.gourd_name(GOURD)

SEX_NAME = {1: "公", 2: "母"}

# (键, 宠物字段, 中文名, 值格式化)
FIELDS = [
    ("hp", "hpQualification", "生命资质", None),
    ("atk", "atkQualification", "攻击资质", None),
    ("def", "defQualification", "防御资质", None),
    ("rehp", "reHpQualification", "回血资质", None),
    ("phy", "physical", "体质", None),
    ("bone", "bone", "根骨", None),
    ("cap", "capacity", "潜力", None),
    ("star", "quality", "星级", None),
    ("sex", "sex", "性别", lambda v: "%s(%s)" % (v, SEX_NAME.get(v, "?"))),
]


def log(s=""):
    lines.append(str(s))
    print(s)


def icount(info, iid):
    items = ((info.get("bag") or {}).get("item")) or {}
    n = items.get(str(iid))
    return n.get("count", 0) if isinstance(n, dict) else 0


def pets(info):
    return ((info.get("bag") or {}).get("pet")) or {}


def pet_max(info):
    return ((info.get("bag") or {}).get("petMaxNum")) or 0


def pet_summary(p):
    s = {"entityId": p.get("entityId"), "name": p.get("name"),
         "fightPower": p.get("fightPower")}
    for key, field, _, _ in FIELDS:
        s[key] = p.get(field)
    s["passivity"] = list(((p.get("skill") or {}).get("passivity") or {}).keys())
    return s


def fv(key, v):
    for k, _, _, fmt in FIELDS:
        if k == key:
            return fmt(v) if fmt else v
    return v


def pass_filter(s, ranges):
    """逐项检查区间。返回 (ok, 越界原因列表)。"""
    fails = []
    for key, _, cname, fmt in FIELDS:
        lo, hi = ranges.get(key, (None, None))
        v = s.get(key)
        if v is None:
            fails.append("%s缺失" % cname)
            continue
        show = fmt(v) if fmt else v
        if lo is not None and v < lo:
            fails.append("%s%s<%s" % (cname, show, lo))
        if hi is not None and v > hi:
            fails.append("%s%s>%s" % (cname, show, hi))
    return (not fails), fails


def _numbers_after(argv, flag):
    if flag not in argv:
        return []
    values = []
    index = argv.index(flag) + 1
    while index < len(argv) and not str(argv[index]).startswith("--"):
        try:
            values.append(float(argv[index]))
        except (TypeError, ValueError):
            break
        index += 1
    return values


def parse_range(argv, key, default):
    values = _numbers_after(argv, "--" + key)
    if not values:
        return default
    low = int(values[0])
    high = int(values[1]) if len(values) >= 2 else default[1]
    if high is not None and low > high:
        raise ValueError("%s 的下限不能大于上限" % key)
    return (low, high)


def parse_star_range(argv, pet_metas):
    available = sorted({star for pet in pet_metas for star in pet["availableStars"]})
    if not available:
        available = [1, 2]
    default = (min(available), max(available))
    low, high = parse_range(argv, "star", default)
    selected = [star for star in available if low <= star <= high]
    if not selected:
        names = "、".join("%d 星" % star for star in available)
        raise ValueError("所选宠物只有 %s，请调整 --star" % names)
    return (low, high)


def base_ranges_for(pet_metas, low, high):
    merged = {}
    for pet in pet_metas:
        for key, (lo, hi) in pcd.default_ranges(pet, low, high).items():
            if key in merged:
                merged[key] = (min(merged[key][0], lo), max(merged[key][1], hi))
            else:
                merged[key] = (lo, hi)
    return merged


def release(flow, entity_id):
    r = flow.request(ROUTE_FREE, {"entityId": entity_id})
    ok = isinstance(r, dict) and r.get("code") == 200 and not r.get("error")
    return ok, r


def brief(s):
    return ("资%4s/%4s/%4s/%4s 天%s/%s/%s %s星%s 战力%s"
            % (s["hp"], s["atk"], s["def"], s["rehp"],
               s["phy"], s["bone"], s["cap"], s["star"],
               SEX_NAME.get(s["sex"], "?"), s["fightPower"]))


def buy_gourds(flow, info, want, state):
    """买够本次剩余尝试所需的葫芦；一次请求，受用户上限与灵魂余额约束。"""
    if not state or state.get("disabled") or not state.get("plan"):
        return info
    left = state["max"] - state["bought"]
    if left <= 0:
        return info
    stock = icount(info, GOURD)
    gap = max(0, want - stock)
    if gap <= 0:
        return info

    plan = state["plan"]
    cost = int(plan.get("cost") or 0)
    wallet = int(info.get("spirit") or 0)
    affordable = wallet // cost if cost > 0 else 0
    count = min(gap, left, affordable)
    if count <= 0:
        reason = "灵魂不足" if affordable <= 0 else "已达本次购买上限"
        log("  [自动补货] %s：需要 %d 个，%s（灵魂 %s，单价 %d），继续用库存"
            % (GOURD_NAME, gap, reason, "{:,}".format(wallet), cost))
        state["disabled"] = True
        return info

    try:
        result = flow.request(ROUTE_BUY, {"shopId": int(plan["shopId"]),
                                          "count": int(count)})
    except Exception as exc:  # 网络/会话异常：不重发，继续用剩余葫芦
        log("  [自动补货] 请求异常：%s；停止自动购买" % str(exc)[:120])
        state["disabled"] = True
        return info
    if not replies.ok(result):
        log("  [自动补货] 服务器拒绝：%s；停止自动购买，继续用库存"
            % str(replies.detail(result))[:120])
        state["disabled"] = True
        return info

    state["bought"] += count
    try:
        latest = ta.entry(flow, ta.ACCT)
    except Exception as exc:
        log("  [自动补货] 已购买 %d 个，复核失败：%s；按已买计数"
            % (count, str(exc)[:80]))
        return info

    after = icount(latest, GOURD)
    log("  [自动补货] 灵魂 %s → 买 %d 个（%d/个），库存 %d→%d，本次已购 %d/%d"
        % ("{:,}".format(wallet), count, cost, stock, after,
           state["bought"], state["max"]))
    if after <= stock:
        log("  [自动补货] 购买后库存没有增加，停止自动购买")
        state["disabled"] = True
    return latest


def main():
    global GOURD, GOURD_NAME
    argv = sys.argv[1:]
    stages = list(STAGES[:2])
    if "--stage" in argv:
        selected = int(argv[argv.index("--stage") + 1])
        stages = [s for s in STAGES if s[1] == selected]
        if not stages:
            raise ValueError("未知抓宠关卡")

    all_meta = pcd.meta()
    gourds = {gourd["id"]: gourd["name"] for gourd in all_meta["gourds"]}
    if "--gourd" in argv:
        GOURD = int(argv[argv.index("--gourd") + 1])
        if GOURD not in gourds:
            raise ValueError("未知葫芦")
        GOURD_NAME = gourds[GOURD]

    apply_ = "--apply" in argv
    total = int(argv[argv.index("--total") + 1]) if "--total" in argv else 20
    max_attempts = int(argv[argv.index("--max-attempts") + 1]) \
        if "--max-attempts" in argv else None
    keep_total = int(argv[argv.index("--keep-total") + 1]) \
        if "--keep-total" in argv else None
    if total < 1 or (max_attempts is not None and max_attempts < 1) \
            or (keep_total is not None and keep_total < 1):
        raise ValueError("抓宠数量和尝试上限必须为正整数")
    per_stage = (int(argv[argv.index("--per-stage") + 1])
                 if "--per-stage" in argv else max(1, total // len(stages)))
    include_existing = "--include-existing" in argv

    auto_buy = "--auto-buy-gourd" in argv
    max_buy = int(argv[argv.index("--max-buy-gourds") + 1]) \
        if "--max-buy-gourds" in argv else 0
    if auto_buy and max_buy < 1:
        raise ValueError("自动补葫芦需要 --max-buy-gourds ≥ 1")

    pet_metas = [pcd.pet_by_mid(stage[1]) for stage in stages]
    if any(pet is None for pet in pet_metas):
        raise ValueError("抓宠关卡缺少配置")
    if auto_buy and not all(GOURD in (pet.get("gourds") or []) for pet in pet_metas):
        log("自动补葫芦：%s 与 %s 不匹配，本次不购买"
            % (GOURD_NAME, "、".join(pet["name"] for pet in pet_metas)))
        auto_buy = False
        max_buy = 0
    star_low, star_high = parse_star_range(argv, pet_metas)
    defaults = base_ranges_for(pet_metas, star_low, star_high)
    defaults["star"] = (star_low, star_high)
    defaults["sex"] = (1, 2)
    ranges = {key: parse_range(argv, key, defaults.get(key, (None, None)))
              for key, _, _, _ in FIELDS}

    buy_plan = pcd.auto_buy_plan(GOURD) if auto_buy else None
    buy_state = {"max": max_buy, "bought": 0, "disabled": False,
                 "plan": buy_plan} if auto_buy else None

    if auto_buy and buy_plan:
        log("自动补葫芦：%s（灵魂 %d/个），本次最多买 %d 个；"
            "先看背包库存，缺多少买多少，剩余留背包下次用"
            % (GOURD_NAME, buy_plan["cost"], max_buy))
    elif auto_buy:
        log("自动补葫芦：%s 没有灵魂购买渠道，本次只使用背包库存" % GOURD_NAME)

    flow = ta.connect(ta.ACCT)
    try:
        info = ta.entry(flow, ta.ACCT)
        cur = pets(info)
        existing_ids = set(cur)
        log("角色: %s" % info.get("name"))
        log("宠物背包: %d / %s       %s 库存 = %d      灵魂 = %s"
            % (len(cur), pet_max(info), GOURD_NAME, icount(info, GOURD),
               "{:,}".format(int(info.get("spirit") or 0))))

        log("\n=== 筛选区间（区间内才保留）===")
        log("  默认区间来自 %s 的 %s"
            % ("、".join(pet["name"] for pet in pet_metas),
               "%d 星" % star_low if star_low == star_high
               else "%d~%d 星" % (star_low, star_high)))
        for key, _, cname, _ in FIELDS:
            lo, hi = ranges[key]
            log("  %-8s %-10s %s~%s" % (cname, "(%s)" % key,
                                        "-" if lo is None else lo,
                                        "-" if hi is None else hi))

        log("\n=== 现有宠物按此区间判定（仅展示）===")
        keep = drop = n = 0
        for eid, p in cur.items():
            if not isinstance(p, dict):
                continue
            n += 1
            s = pet_summary(p)
            ok, fails = pass_filter(s, ranges)
            keep, drop = (keep + 1, drop) if ok else (keep, drop + 1)
            if n <= 10:
                log("  %-20s %-5s %s -> %s %s"
                    % (eid, s["name"], brief(s), "保留" if ok else "放生",
                       "" if ok else "(" + "、".join(fails) + ")"))
        log("  ... 共 %d 只：区间内 %d，越界 %d" % (n, keep, drop))
        log("  %s" % ("已指定 --include-existing" if include_existing
                      else "未指定 --include-existing：现有宠物不会被放生"))

        if not apply_:
            log("\n【预演】加 --apply 会：逐关抓宠 -> 按区间判定 -> 越界立即放生")
            log("  目标共抓 %d 只（每关 %d 只），每抓 1 次扣 1 个 %s"
                % (total, per_stage, GOURD_NAME))
            if keep_total is not None:
                log("  保留目标 %d 只；最大尝试 %s 次" % (keep_total, max_attempts))
            if auto_buy and buy_plan:
                log("  自动补葫芦最多 %d 个（%d 灵魂/个，约 %s 灵魂）"
                    % (max_buy, buy_plan["cost"],
                       "{:,}".format(max_buy * buy_plan["cost"])))
            return

        stats = {"caught": 0, "kept": 0, "released": 0, "attempts": 0,
                 "keptList": [], "releasedList": []}

        if include_existing:
            info = ta.entry(flow, ta.ACCT)
            for eid, p in list(pets(info).items()):
                if not isinstance(p, dict):
                    continue
                s = pet_summary(p)
                ok, fails = pass_filter(s, ranges)
                if not ok:
                    rok, _ = release(flow, eid)
                    if rok:
                        stats["released"] += 1
                        log("  放生现有 %s %s (%s)" % (eid, s["name"], "、".join(fails)))

        for sname, mid, pname, pid in stages:
            if stats["caught"] >= total:
                break
            need = min(per_stage, total - stats["caught"])
            log("\n" + "=" * 68)
            log("【%s】抓 %s，目标 %d 只" % (sname, pname, need))
            log("=" * 68)

            info = ta.entry(flow, ta.ACCT)
            mx = pet_max(info)
            if len(pets(info)) >= mx - 1:
                log("  背包将满(%d/%s)，仅检查允许清理的宠物..." % (len(pets(info)), mx))
                for eid, p in list(pets(info).items()):
                    if eid in existing_ids and not include_existing:
                        continue
                    if not isinstance(p, dict):
                        continue
                    s = pet_summary(p)
                    ok, fails = pass_filter(s, ranges)
                    if not ok:
                        rok, _ = release(flow, eid)
                        if rok:
                            stats["released"] += 1
                            log("    放生旧宠 %s %s (%s)"
                                % (eid, s["name"], "、".join(fails)))
                            info = ta.entry(flow, ta.ACCT)
                            if len(pets(info)) < mx - 3:
                                break
                log("  清理后 %d/%s"
                    % (len(pets(ta.entry(flow, ta.ACCT))), mx))

            info = ta.entry(flow, ta.ACCT)
            if len(pets(info)) >= pet_max(info) - 1:
                log("  背包空间不足，停止；不放生已有宠物。")
                break

            if buy_state:
                remaining = (max_attempts - stats["attempts"]
                             if max_attempts is not None else total)
                info = buy_gourds(flow, info, max(0, remaining), buy_state)
            if icount(info, GOURD) <= 0:
                log("  %s 库存为 0，跳过本关" % GOURD_NAME)
                continue

            my_rnd = random.randint(0, 9999)
            r1 = flow.request("scene.copyHandler.createSinglePlayerCopy",
                              {"mid": mid, "rnd": my_rnd})
            if not isinstance(r1, dict) or r1.get("code") != 200 or r1.get("error"):
                log("  进入失败: %s" % str((r1 or {}).get("error"))[:120])
                continue
            log("  进入成功 ✅")

            here = 0
            guard = 0
            while here < need and guard < need * 8:
                if keep_total is not None and stats["kept"] >= keep_total:
                    log("  已达到目标保留数量，停止捕捉")
                    break
                if max_attempts is not None and stats["attempts"] >= max_attempts:
                    log("  已达到最大尝试次数，停止捕捉")
                    break
                guard += 1
                if icount(info, GOURD) <= 0:
                    log("  %s 用完，停止" % GOURD_NAME)
                    break
                c = flow.request(ROUTE_CAPTURE, {"itemId": GOURD, "petId": pid})
                stats["attempts"] += 1
                if (c or {}).get("code") != 200:
                    log("  抓宠失败: %s" % (c or {}).get("error"))
                    break
                if c.get("success") != 1:
                    time.sleep(0.35)
                    continue
                here += 1
                stats["caught"] += 1
                data = ((c.get("give") or [{}])[0]).get("data") or {}
                s = pet_summary(data)
                ok, fails = pass_filter(s, ranges)
                log("  抓到 #%d %s: %s -> %s%s"
                    % (stats["caught"], s["name"], brief(s),
                       "保留 ✅" if ok else "放生 ❌",
                       "" if ok else "  (" + "、".join(fails) + ")"))
                if ok:
                    stats["kept"] += 1
                    stats["keptList"].append(s)
                else:
                    eid = data.get("entityId")
                    rok, rr = release(flow, eid)
                    if rok:
                        stats["released"] += 1
                        stats["releasedList"].append((s, "、".join(fails)))
                        log("     已放生 %s" % eid)
                    else:
                        log("     ⚠️ 放生失败: %s" % str((rr or {}).get("error"))[:100])
                info = ta.entry(flow, ta.ACCT)
                time.sleep(0.45)

            from daily_auto import combat_stats
            finish_args = {"win": 1, "rnd": (r1.get("rnd") or 0) ^ my_rnd, "star": 3}
            # 抓宠只对着服务器选中的目标出手，击杀数按本关实际交手次数报
            finish_args.update(combat_stats(mid, kills=max(1, here)))
            fin = flow.request("scene.copyHandler.finishSingleCopy", finish_args)
            log("  本关抓到 %d 只，结算 code=%s" % (here, (fin or {}).get("code")))
            time.sleep(1.2)

        log("\n" + "=" * 68)
        log("汇总")
        log("=" * 68)
        log("  尝试 %d 次，抓到 %d 只，保留 %d，放生 %d"
            % (stats["attempts"], stats["caught"], stats["kept"], stats["released"]))
        if buy_state and buy_plan:
            log("  自动补葫芦：购买 %d 个，按单价 %d 计 %s 灵魂"
                % (buy_state["bought"], buy_plan["cost"],
                   "{:,}".format(buy_state["bought"] * buy_plan["cost"])))
        log("\n保留:")
        for s in stats["keptList"]:
            log("  %-20s %-5s %s" % (s["entityId"], s["name"], brief(s)))
        log("\n放生:")
        for s, why in stats["releasedList"]:
            log("  %-20s %-5s %s  (%s)" % (s["entityId"], s["name"], brief(s), why))
        info = ta.entry(flow, ta.ACCT)
        log("\n结束: 背包 %d/%s，%s %d，灵魂 %s"
            % (len(pets(info)), pet_max(info), GOURD_NAME, icount(info, GOURD),
               "{:,}".format(int(info.get("spirit") or 0))))
    finally:
        flow.disconnect()
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("\ndone ->", OUT)


if __name__ == "__main__":
    main()
