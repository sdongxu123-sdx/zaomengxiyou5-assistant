"""Independent game-table updater.

All code and data live under this project's ``engine/core`` directory. The
updater follows the official public client chain (entry page -> versioned
loader -> current SWF -> resource manifest -> cg1 config) and verifies the
downloaded tables before switching the active snapshot.
"""
from __future__ import annotations

import importlib
import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent.parent / "engine" / "core"
_LOCK = threading.Lock()
POLL_SECONDS = 600
RETRY_SECONDS = 300


def _modules():
    if not (CORE_DIR / "game_config_sync.py").is_file() or not (CORE_DIR / "game_version.py").is_file():
        raise RuntimeError("内置游戏配置更新模块不完整")
    with _LOCK:
        if str(CORE_DIR) not in sys.path:
            sys.path.insert(0, str(CORE_DIR))
        version = importlib.import_module("game_version")
        sync = importlib.import_module("game_config_sync")
    return version, sync


def _clean_issue(exc):
    text = " ".join(str(exc).split()) or type(exc).__name__
    return text[:180]


def config_status():
    """Return non-sensitive local version facts; no network access."""
    try:
        version, sync = _modules()
        folder = version.latest_config_folder(CORE_DIR)
        if folder is None:
            return {"ready": False, "version": "", "stale": True, "tables": 0,
                    "issue": "没有完整的游戏配置表", "official": {}}
        official = {}
        try:
            state = sync.read_state(CORE_DIR)
        except Exception:
            state = {}
        if isinstance(state, dict) and state.get("installed_folder") == folder.name:
            official = {"release": str(state.get("release") or ""),
                        "manifest": str(state.get("manifest") or ""),
                        "config_name": str(state.get("config_name") or ""),
                        "checked_at": str(state.get("checked_at") or ""),
                        "source": str(state.get("source") or ""),
                        "sha256": str(state.get("config_sha256") or "")[:16]}
        return {
            "ready": True,
            "version": folder.name.removeprefix("cg_config_out_"),
            "date": version.config_folder_date(folder).isoformat(),
            "stale": bool(version.config_is_stale(folder)),
            "tables": sum(1 for _ in folder.glob("*.json")),
            "issue": "",
            "official": official,
        }
    except Exception:
        return {"ready": False, "version": "", "stale": True, "tables": 0,
                "issue": "游戏配置状态读取失败", "official": {}}


def extend_story(folder, core):
    """Only append consecutive ordinary stages confirmed by both links. Never infer boss routes."""
    path = core / "main_custom_stages.json"
    stages = json.loads(path.read_text(encoding="utf-8-sig"))
    rows = json.loads((folder / "Dungeon.json").read_text(encoding="utf-8-sig"))
    if not stages or [x["mid"] for x in stages] != list(range(1, len(stages) + 1)):
        raise ValueError("invalid local story")
    before = len(stages)
    while len(stages) < before + 30:
        mid = len(stages) + 1
        prev, row = rows.get(str(mid - 1)), rows.get(str(mid))
        if not isinstance(prev, dict) or not isinstance(row, dict):
            break
        name = row.get("name")
        if (prev.get("name") != stages[-1]["name"] or prev.get("nextId") != mid
                or row.get("id") != mid or str(row.get("prevId")) != str(mid - 1)
                or not isinstance(name, str) or not re.fullmatch(r"[一-鿿A-Za-z0-9·－（）]{1,40}", name)
                or not re.fullmatch(r"No_[0-9]+-[0-9]+(?:_[A-Za-z0-9]+)?", str(row.get("mapURL")))
                or row.get("activityId") != -1 or row.get("sceneId") != 1):
            break
        stages.append({"mid": mid, "name": name})
    if len(stages) > before:
        with tempfile.NamedTemporaryFile("w", encoding="utf8", dir=core, delete=False) as out:
            json.dump(stages, out, ensure_ascii=False, indent=2)
        try:
            os.replace(out.name, path)
        finally:
            Path(out.name).unlink(missing_ok=True)
    return len(stages) - before


def _build_dungeon_catalog(folder):
    """Rebuild the first-clear dungeon catalog from one complete official snapshot."""
    folder = Path(folder)
    try:
        dungeon = json.loads((folder / "Dungeon.json").read_text(encoding="utf-8-sig"))
        pet = json.loads((folder / "PetBattleDungeonPve.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(dungeon, dict) or not isinstance(pet, dict):
        return None

    def tokens(raw):
        out = []
        for part in str(raw or "").replace(",", ";").split(";"):
            part = part.strip()
            if part and part != "-1" and part.isdigit():
                out.append(int(part))
        return out

    names = {int(k): str(v.get("name")) for k, v in dungeon.items()
             if str(k).isdigit() and isinstance(v, dict) and v.get("name")}

    def stage(mid, extra=None):
        row = dungeon.get(str(mid))
        if not isinstance(row, dict):
            return None
        prev = [[p, names.get(p, str(p))] for p in tokens(row.get("prevId"))]
        item = {"mid": int(mid), "name": names.get(int(mid), str(mid)), "prev": prev,
                "need_level": int(row.get("needLevel") or 1)}
        if extra:
            item.update(extra)
        return item

    def stages(rows):
        return [row for row in rows if row is not None]

    from engine.core.version_adaptation import scan
    try:
        classified=scan(folder)
    except (OSError,ValueError,TypeError,KeyError):
        # Incomplete derived configuration must never erase our last good catalog.
        return None
    elite=stages(stage(r["mid"]) for r in classified["elite"])
    advanced=stages(stage(r["mid"],{"power_min":r["battle_power"]}) for r in classified["advanced"])
    haojie=stages(stage(r["mid"],{"power_min":r["battle_power"]}) for r in classified.get("haojie",[]))
    nightmare=stages(stage(r["mid"]) for r in classified["nightmare"])
    manhuang = stages(stage(m, {"create_mid": m + 10000}) for m in range(1400101, 1400114))
    forest = stages(stage(m) for m in range(300101, 300113))
    sky = stages(stage(m, {"boss_mid": m + 1}) for m in (700101, 700201, 700301))
    wanxiang = stages([stage(300113)])
    pet_rows = sorted((v for v in pet.values() if isinstance(v, dict) and str(v.get("layerId")) == "1"),
                      key=lambda v: int(v["id"]))
    pet_names = {int(v["id"]): str(v["name"]) for v in pet_rows}
    pet_stages = []
    for v in pet_rows:
        prev_id = int(v.get("prevId") or 0)
        prev = [] if prev_id == 1 else [[prev_id, pet_names.get(prev_id, str(prev_id))]]
        pet_stages.append({"mid": int(v["id"]), "name": str(v["name"]), "prev": prev,
                           "prev_id": prev_id, "need_level": 1})
    kinds = [
            {"key": "elite", "label": "精英副本", "group_label": "精英", "protocol": "single_copy",
             "record": "passNum", "wait_seconds": 20, "daily_max": 2, "daily_scope": "stage",
             "note": "需先通关该关前置主线/精英关；每关每日免费 2 次；首通不翻牌、不领场景掉落。", "stages": elite},
            {"key": "advanced", "label": "绝煞副本", "group_label": "绝煞", "protocol": "single_copy",
             "record":"passNum","wait_seconds":25,"treasure_id":1400700,
             "note":"按官方配置核对前置关卡及共享免费宝箱；战力仅为推荐展示，不拦角色。不额外购买或翻牌。","stages":advanced},
            {"key": "nightmare", "label": "噩梦副本", "group_label": "噩梦", "protocol": "single_copy",
             "record": "passNum", "wait_seconds": 20, "treasure_id": 1400200,
             "note": "需先通关该关前置主线/精英/噩梦关，且噩梦共享宝箱剩余次数大于 0；首通不领宝箱奖励、不翻牌。", "stages": nightmare},
            {"key": "manhuang", "label": "上古蛮荒", "group_label": "上古蛮荒", "protocol": "single_copy",
             "record": "passNum", "wait_seconds": 20, "treasure_id": 1400100,
             "note": "按单人版协议创建（服务端关卡号为入口+10000）；需先通关前置关卡且共享宝箱剩余次数大于 0；首通不领宝箱奖励。", "stages": manhuang},
            {"key": "forest", "label": "神兽森林", "group_label": "神兽森林", "protocol": "forest",
             "record": "passNum", "wait_seconds": 20, "daily_max": 4, "daily_scope": "kind",
             "note": "需角色等级达到该关要求；神兽森林每日共享免费 4 次；创建带 costGem=0，首通不拾取场景掉落。", "stages": forest},
            {"key": "sky", "label": "天树王", "group_label": "天树王", "protocol": "sky",
             "record": "passNum", "wait_seconds": 20, "daily_max": 2, "daily_scope": "kind",
             "note": "需先通关前置天树王并达到等级要求；每日共享免费 2 次；需进入首领房并在首领房结算，入口关由服务端记账；首通不拾取物品。", "stages": sky},
            {"key": "wanxiang", "label": "万象古树", "group_label": "万象古树", "protocol": "single_copy",
             "record": "passNum", "wait_seconds": 20, "treasure_id": 1400600,
             "note": "丹熏山：需角色等级 ≥ 130 且万象古树共享宝箱剩余次数大于 0；首通不领宝箱奖励。", "stages": wanxiang},
            {"key": "pet_pve", "label": "万兽秘境", "group_label": "万兽秘境", "protocol": "pet_pve",
             "record": "pet_copy", "wait_seconds": 3,
             "note": "按层首通：需前一层已通关；免费首通不占每日次数；沿用既有 enterPveWait→startPveBattle→endPveBattle 预设结果参数（btlResult=5、hps）。", "stages": pet_stages},
    ]
    if haojie:
        # Never publish an empty, apparently usable category. Real rows come
        # only from a complete, structurally validated official snapshot.
        kinds.insert(2, {
            "key": "haojie", "label": "浩劫副本", "group_label": "浩劫", "protocol": "single_copy",
            "record": "passNum", "wait_seconds": 25, "treasure_id": 1400700,
            "note": "由官方配置 advancedChallenge=3 识别的浩劫类关卡；前置、共享免费额度与钱包先核对，推荐战力仅展示、不拦角色。是否可进以服务端回包为准；本入口不购买次数或翻牌。",
            "stages": haojie,
        })
    return {"source": folder.name, "kinds": kinds}


def refresh_dungeon_catalog(folder, core):
    """Write only when contents change, including same-name hotfixes or adapter upgrades."""
    path = Path(core) / "lanyue_dungeon_catalog.json"
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    catalog = _build_dungeon_catalog(folder)
    if not catalog or old==catalog:
        return False
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(catalog, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temp, path)
    return True


def sync_config():
    """Check the official game client's current config and update local tables.

    Blocking; callers should run this in a background thread. Only a small
    whitelisted result is returned. Errors are deliberately summarized.
    """
    try:
        _, sync = _modules()
        with _LOCK:
            raw = sync.sync(dest_root=CORE_DIR, log=lambda _message: None)
            folder = Path(raw["folder"])
            added = extend_story(folder, CORE_DIR) if (folder / "Dungeon.json").is_file() and (CORE_DIR / "main_custom_stages.json").is_file() else 0
            catalog_updated = refresh_dungeon_catalog(folder, CORE_DIR)
        up_to_date = bool(raw.get("up_to_date"))
        tables = int(raw.get("tables") or 0)
        if up_to_date and not tables:
            tables = int(config_status().get("tables") or 0)
        changed = (not up_to_date) or bool(added) or bool(catalog_updated)
        version = Path(raw.get("folder", "")).name.removeprefix("cg_config_out_")
        release = str(raw.get("release") or "")
        manifest = str(raw.get("manifest") or "")
        if changed:
            message = f"已同步到官方最新配置：{version}" + (f"（游戏 v{release}）" if release else "")
        else:
            message = f"已核对官方最新配置：{version} 与游戏 v{release or '当前版本'} 一致"
        return {
            "ok": True,
            "updated": changed,
            "changed": not up_to_date,
            "up_to_date": up_to_date and not changed,
            "story_added": added,
            "catalog_updated": bool(catalog_updated),
            "verified": bool(raw.get("verified")),
            "version": version,
            "tables": tables,
            "release": release,
            "manifest": manifest,
            "source": str(raw.get("source") or ""),
            "checked_at": str(raw.get("checked_at") or ""),
            "message": message,
            "paused_until": str(raw.get("paused_until") or ""),
        }
    except Exception as exc:
        return {"ok": False, "updated": False, "version": "", "tables": 0,
                "issue": type(exc).__name__, "message": _clean_issue(exc)}


def poll_delay(result):
    """Seconds until the next automatic check; changed/errors retry sooner."""
    if not result or not result.get("ok"):
        return RETRY_SECONDS
    if result.get("updated"):
        return 60
    return POLL_SECONDS


def ensure_in_background(poll_seconds=None):
    """Non-blocking startup hook.

    Polls the cheap official entry/loader/manifest chain periodically so a
    Tuesday release is picked up without restarting the workbench. Existing
    valid tables stay usable offline; failures retry later.
    """
    def work():
        while True:
            try:
                result = sync_config()
            except Exception:
                result = {"ok": False}
            threading.Event().wait(poll_seconds or poll_delay(result))
    thread = threading.Thread(target=work, name="lanyue-config-sync", daemon=True)
    thread.start()
    return thread
