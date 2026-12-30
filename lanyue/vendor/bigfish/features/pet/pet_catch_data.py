# -*- coding: utf-8 -*-
"""抓宠元数据（只读配置表）：星级基础区间、可用葫芦、成功率与购买渠道。

数据源：
  PetCatch.json  每个捕捉目标的 catchTargetId / UpQualityTargetId / catchPropId / 成功率
  Pet.json       星级 quality 与资质/天赋基础区间 "a;b"
  Prop.json      葫芦与材料名
  Shop.json      商店（灵魂 / 材料）
  Mall.json      商城（点券 / 元宝）

白虎、熊猫的 catchTargetId 本身就是 2 星，没有 1 星；UpQualityTargetId 是 3 星。
天马、灵花是 1 星起，UpQualityTargetId 是 2 星。
"""
from game_config import table

STAGES = (
    ("御马监", 10001, "天马", 170111101),
    ("御花园", 10002, "灵花", 170511101),
    ("阆风幽境", 10003, "白虎", 170611101),
    ("翠竹径", 10004, "熊猫", 171711101),
)

FIELD_DEFS = (
    ("hp", "hpQualification", "生命资质"),
    ("atk", "atkQualification", "攻击资质"),
    ("def", "defQualification", "防御资质"),
    ("rehp", "reHpQualification", "回血资质"),
    ("phy", "physical", "体质"),
    ("bone", "bone", "根骨"),
    ("cap", "capacity", "潜力"),
)

GOURD_IDS = (101017001, 101017002, 101017003, 101017004, 101017005)
CURRENCY_LABELS = {"spirit": "灵魂", "ticket": "点券", "yuanbao": "元宝"}

# Shop.json / Mall.json 不在 feature_config 里，打包版读不到；这里留一份
# 20261026 快照的葫芦价格。运行期能读到配置表时以配置表为准（按 source+id 覆盖）。
PURCHASE_FALLBACK = {
    101017001: [{"source": "商店", "id": 1, "currencyKey": "spirit",
                 "currency": "灵魂", "cost": 2000, "limit": -1, "unionLevel": -1}],
    101017002: [
        {"source": "商城", "id": 12, "currencyKey": "ticket",
         "currency": "点券", "cost": 80, "limit": -1, "unionLevel": -1},
        {"source": "商城", "id": 100012, "currencyKey": "yuanbao",
         "currency": "元宝", "cost": 100, "limit": -1, "unionLevel": -1},
    ],
    101017003: [
        {"source": "商城", "id": 92, "currencyKey": "ticket",
         "currency": "点券", "cost": 400, "limit": -1, "unionLevel": -1},
        {"source": "商城", "id": 100092, "currencyKey": "yuanbao",
         "currency": "元宝", "cost": 500, "limit": -1, "unionLevel": -1},
    ],
    101017004: [{"source": "商店", "id": 1019, "currencyKey": "item",
                 "currency": "狮翁鬃毛", "cost": 200, "limit": 1, "unionLevel": 4}],
    101017005: [{"source": "商店", "id": 1081, "currencyKey": "item",
                 "currency": "狮翁鬃毛", "cost": 200, "limit": 1, "unionLevel": 4}],
}


def _span(raw):
    parts = str(raw or "").split(";")
    if len(parts) < 2:
        return None
    try:
        return [int(parts[0]), int(parts[1])]
    except (TypeError, ValueError):
        return None


def _rate_list(raw):
    values = []
    for part in str(raw or "").split(";"):
        try:
            values.append(float(part))
        except (TypeError, ValueError):
            values.append(None)
    return values


def _prop_name(item_id):
    row = table("Prop").get(str(item_id)) or {}
    return row.get("name") or str(item_id)


def _gourds():
    purchases = {gid: [dict(row) for row in rows]
                 for gid, rows in PURCHASE_FALLBACK.items()}
    for table_name, source in (("Shop", "商店"), ("Mall", "商城")):
        for key, row in table(table_name).items():
            if str(row.get("sell_type") or "") != "item":
                continue
            gid = str(row.get("sell_subType") or "")
            if not gid.isdigit() or int(gid) not in GOURD_IDS:
                continue
            consume_type = str(row.get("consume_type") or "")
            sub_type = str(row.get("consume_subType") or "")
            cost = int(row.get("consume_count") or 0)
            if consume_type == "coin":
                currency_key = sub_type
                currency = CURRENCY_LABELS.get(sub_type, sub_type)
            else:
                currency_key = "item"
                currency = _prop_name(sub_type)
            entry = {
                "source": source,
                "id": int(row.get("id") or key),
                "currencyKey": currency_key,
                "currency": currency,
                "cost": cost,
                "limit": int(row.get("purchaseMaxNum") or -1),
                "unionLevel": int(row.get("unionLevel") or -1),
            }
            rows = purchases.setdefault(int(gid), [])
            # 同一商品可能同时由快照和配置表提供，按 source+id 覆盖
            for index, old in enumerate(rows):
                if old["source"] == entry["source"] and old["id"] == entry["id"]:
                    rows[index] = entry
                    break
            else:
                rows.append(entry)

    rows = []
    for gid in GOURD_IDS:
        options = purchases.get(gid, [])
        # 自动补货只认「灵魂 + 不限购 + 不要求联盟等级」的价格；
        # 点券/元宝/材料渠道只展示，脚本不代买。
        auto = next((p for p in options
                     if p["currencyKey"] == "spirit" and p["cost"] > 0
                     and p["limit"] <= 0 and p["unionLevel"] <= 0), None)
        options.sort(key=lambda p: (p["currencyKey"] != "spirit",
                                    p["currencyKey"] == "item", p["cost"]))
        rows.append({
            "id": gid,
            "name": _prop_name(gid),
            "purchases": options,
            "autoBuy": ({"shopId": auto["id"], "cost": auto["cost"],
                         "source": auto["source"]} if auto else None),
        })
    return rows


def meta():
    """返回页面与脚本共用的抓宠元数据；配置缺失时返回空列表，不抛错。"""
    pet_catch = table("PetCatch")
    pets_table = table("Pet")
    pets = []
    for stage_name, mid, fallback_name, catch_id in STAGES:
        cfg = pet_catch.get(str(catch_id)) or {}
        target_ids = []
        base_id = cfg.get("catchTargetId") or catch_id
        for pid in (base_id, cfg.get("UpQualityTargetId")):
            if pid and str(pid) not in target_ids:
                target_ids.append(str(pid))

        stars = {}
        for pid in target_ids:
            row = pets_table.get(pid)
            if not row:
                continue
            quality = int(row.get("quality") or 0)
            if quality not in (1, 2, 3):
                continue
            ranges = {}
            for key, field, _label in FIELD_DEFS:
                span = _span(row.get(field))
                if span:
                    ranges[key] = span
            stars[str(quality)] = {
                "quality": quality,
                "name": row.get("name") or fallback_name,
                "ranges": ranges,
                "sex": _span(row.get("sexProbability")),
            }

        prop_ids = [int(x) for x in str(cfg.get("catchPropId") or "").split(";")
                    if x.strip().isdigit()]
        success = _rate_list(cfg.get("catchSuccRate"))
        upgrade = _rate_list(cfg.get("catchUpQualityRate"))
        rates = {}
        for index, gid in enumerate(prop_ids):
            rates[str(gid)] = {
                "success": success[index] if index < len(success) else None,
                "upgrade": upgrade[index] if index < len(upgrade) else None,
            }

        pets.append({
            "mid": mid,
            "stage": stage_name,
            "name": (pets_table.get(str(base_id)) or {}).get("name") or fallback_name,
            "catchId": catch_id,
            "stars": {key: stars[key] for key in sorted(stars, key=int)},
            "availableStars": sorted(int(key) for key in stars),
            "gourds": prop_ids,
            "rates": rates,
        })

    return {
        "pets": pets,
        "fields": [{"key": key, "label": label} for key, _field, label in FIELD_DEFS],
        "gourds": _gourds(),
    }


def pet_by_mid(mid):
    for pet in meta()["pets"]:
        if int(pet["mid"]) == int(mid):
            return pet
    return None


def default_ranges(pet, star_low, star_high):
    """所选星级的基础区间；多星取并集，供空输入框当默认筛选用。"""
    if not pet:
        return {}
    stars = [s for s in pet["availableStars"] if star_low <= s <= star_high]
    ranges = {}
    for key, _field, _label in FIELD_DEFS:
        spans = [pet["stars"][str(s)]["ranges"].get(key) for s in stars]
        spans = [span for span in spans if span]
        if spans:
            ranges[key] = (min(span[0] for span in spans),
                           max(span[1] for span in spans))
    return ranges


def auto_buy_plan(gourd_id):
    for gourd in _gourds():
        if gourd["id"] == int(gourd_id):
            return gourd.get("autoBuy")
    return None


def gourd_name(gourd_id):
    for gourd in _gourds():
        if gourd["id"] == int(gourd_id):
            return gourd["name"]
    return str(gourd_id)
