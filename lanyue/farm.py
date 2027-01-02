"""受控的一键刷图：仅启动项目内置 main_farm.py，不接受任意命令。

每次批次只由固定选项构造 argv。输出只保留以 [一键刷图] 开头的脱敏摘要；
即使已跑了一部分，也不会把失败或停止误报为全部完成。
"""

from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import threading
import time
import uuid
from pathlib import Path

from .engine import LegacyEngine, redact_text
from .operation_logs import log_operation
from .service import ConflictError, EngineNotReady, ValidationError

LOOTS = (
    ("small", "仅小材料", "不进入 Boss 房"),
    ("boss", "小材料 + 普通 Boss 材料", "进入普通 Boss 房"),
    ("hidden", "小材料 + 隐藏 Boss 掉落", "只适用于有隐藏 Boss 房的关卡"),
    ("currency", "仅要角色/宠物经验和灵魂", "不拾取材料，不进入 Boss 房"),
    ("spiritPet", "仅要灵魂 + 宠物经验", "不拾取角色经验和材料，不进入 Boss 房"),
)
PROGRESS = {
    "increase": ("通关结算 · passNum 增加", "对已通关关卡重复挑战，或对无记录且已解锁的关卡勾选「首次挑战（首通）」后执行。首通单独计 1 场，不计入重复次数。"),
    "keep": ("失败结算 · passNum 不增加", "提交失败结算；不增加通关次数，但仍会战斗、拾取并改变背包。"),
}
_PROGRESS_LINE = re.compile(r"^\[一键刷图\]\s*(\d+)/(\d+)\s+完成[：:]")
_FC_PREFIX = "[首通]"
# 首通状态：子进程通过 “[首通] 标签：说明” 行报告阶段，父进程只做分类，不臆测成功。
FIRST_CLEAR_LABELS = {
    "not_applicable": "",
    "pending": "待开始",
    "challenging": "挑战中",
    "awaiting_sync": "已获胜，等待记录同步",
    "confirmed": "首通已确认",
    "failed": "挑战失败",
    "unverified": "结果待核实",
    "skipped": "已有通关记录，跳过首通",
    "stopped": "已停止",
}
_FC_EVENTS = (
    ("已获胜，等待记录同步", "awaiting_sync"),
    ("首通已确认", "confirmed"),
    ("挑战失败", "failed"),
    ("结果待核实", "unverified"),
    ("挑战中", "challenging"),
    ("已跳过首通", "skipped"),
)


def _parse_first_clear(line):
    """Parse one child status line into ``(state, detail)`` or ``None``."""
    if not isinstance(line, str) or not line.startswith(_FC_PREFIX):
        return None
    body = line[len(_FC_PREFIX):].lstrip()
    if body.startswith("："):
        body = body[1:].lstrip()
    for label, state in _FC_EVENTS:
        if body.startswith(label):
            return state, body[len(label):].lstrip("：: ").strip()
    return None


def _plan_text(config, first_games):
    times = config["times"]
    if config["first_clear"]:
        if first_games:
            return "首通 1 场 + 重复 %d 场" % times if times else "仅首通 1 场（不重复）"
        return ("重复 %d 场（已有通关记录，跳过首通）" % times) if times else "已有通关记录，无需首通"
    return "重复 %d 场" % times
_CONFIG_DIR_RE = re.compile(r"cg_config_out_cg1_(\d{8})_(\d+)")
_MAP_TOKEN_RE = re.compile(r"^No_(\d+)-\d+")
_MAP_DEFINITIONS = Path(__file__).with_name("main_story_maps.json")


def _read_json(path, fallback):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def _main_story_map_definitions():
    """Bundled display groups, matched against official mapURL numbers.

    These definitions never authorize a stage. Unknown/new map numbers are
    deliberately left in an explicit "other" group instead of being guessed.
    """
    raw = _read_json(_MAP_DEFINITIONS, {})
    result = []
    for item in raw.get("regions", []) if isinstance(raw, dict) else []:
        try:
            region_id, label = str(item["id"]), str(item["label"])
            first, last = int(item["first_map"]), int(item["last_map"])
        except (KeyError, TypeError, ValueError):
            continue
        if region_id and label and 0 < first <= last:
            result.append({"id": region_id, "label": label, "first_map": first, "last_map": last})
    return result


def _official_map_tokens(core):
    """Read mapURL -> No_N from the newest installed official Dungeon table.

    Returns a version and {mid: map_number}. A missing or malformed table is
    non-fatal: the catalog stays available and groups all rows as uncategorized.
    """
    candidates = []
    try:
        folders = list(core.iterdir()) if core else []
    except OSError:
        folders = []
    for folder in folders:
        match = _CONFIG_DIR_RE.fullmatch(folder.name)
        if not match or not folder.is_dir():
            continue
        table = folder / "Dungeon.json"
        if table.is_file():
            candidates.append(((match.group(1), int(match.group(2))), folder.name, table))
    for _, version, table in sorted(candidates, reverse=True):
        try:
            rows = json.loads(table.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, TypeError):
            continue
        if not isinstance(rows, dict):
            continue
        tokens = {}
        for key, row in rows.items():
            if not isinstance(row, dict):
                continue
            match = _MAP_TOKEN_RE.match(str(row.get("mapURL", "")))
            if match:
                try:
                    tokens[int(key)] = int(match.group(1))
                except (TypeError, ValueError):
                    continue
        return version, tokens
    return "", {}


class MainFarmRunner:
    def __init__(self, workbench):
        self.workbench = workbench
        self._lock = threading.RLock()
        self._ctx = None
        self._state = None
        self._starting = False

    @property
    def active(self):
        with self._lock:
            return self._starting or self._ctx is not None

    def snapshot(self):
        with self._lock:
            if self._state is None:
                return {"id": None, "status": "idle", "completed": 0, "total": 0, "times": 0, "lines": [], "partial": False, "summary": "", "error": ""}
            return copy.deepcopy(self._state)

    def catalog(self):
        engine = self.workbench.engine
        core_value = getattr(engine, "app_dir", None)
        core = Path(core_value) if core_value else None
        stages, routes = [], {}
        if core:
            try:
                from engine.core.lanyue_main_catalog import load_catalog
                stages, routes = load_catalog(core)
            except (ImportError, OSError, ValueError, TypeError):
                stages = _read_json(core / "main_custom_stages.json", [])
                routes = _read_json(core / "main_boss_routes.json", {})
        definitions = _main_story_map_definitions()
        map_version, map_tokens = _official_map_tokens(core)
        buckets = {item["id"]: {**item, "count": 0, "normal_boss_count": 0, "hidden_boss_count": 0} for item in definitions}
        other = {"id": "other", "label": "其他主线关卡", "count": 0, "normal_boss_count": 0, "hidden_boss_count": 0}
        rows = []
        for row in stages if isinstance(stages, list) else []:
            try:
                mid, name = int(row["mid"]), str(row["name"])
            except (KeyError, TypeError, ValueError):
                continue
            route = routes.get(str(mid)) if isinstance(routes, dict) else None
            token = map_tokens.get(mid)
            region = next((item for item in definitions if token is not None and item["first_map"] <= token <= item["last_map"]), None)
            stage = {
                "mid": mid, "name": name,
                "normal_boss": bool(isinstance(route, dict) and route.get("normal")),
                "hidden_boss": bool(isinstance(route, dict) and route.get("hidden")),
                "first_clear_blocked": False,
                "map_id": region["id"] if region else other["id"],
                "map_name": region["label"] if region else other["label"],
            }
            rows.append(stage)
            bucket = buckets.get(stage["map_id"], other)
            bucket["count"] += 1
            bucket["normal_boss_count"] += int(stage["normal_boss"])
            bucket["hidden_boss_count"] += int(stage["hidden_boss"])
        rows.sort(key=lambda row: row["mid"])
        maps = [buckets[item["id"]] for item in definitions if buckets[item["id"]]["count"]]
        if other["count"]:
            maps.append(other)
        return {
            "available": bool(rows) and bool(core) and core.is_dir(),
            "stages": rows,
            "maps": maps,
            "map_source": map_version,
            "pickup_items": {str(k):v["name"] for k,v in (_read_json(core/map_version/"Prop.json",{}) if core and map_version else {}).items()
                             if str(k).isdigit() and isinstance(v,dict) and isinstance(v.get("name"),str)},
            "loots": [{"id": key, "label": label, "help": help_text} for key, label, help_text in LOOTS],
            "progress": [{"id": key, "label": label, "help": help_text} for key, (label, help_text) in PROGRESS.items()],
            "defaults": {"mid": 1, "times": 1, "progress": "keep", "loot": "small",
                         "base_seconds": 40, "boss_seconds": 10, "round_seconds": 5,
                         "allow_supplies": False},
            "note": "等待间隔可在主线刷图页展开设置，默认主图 40 秒、Boss 房 10 秒、每回合之间 5 秒；实际掉落与到账以服务器结果为准。刷图会真实创建副本、拾取掉落并提交结算，可能改变进度和背包。",
            "first_clear": {
                "supported": True,
                "scope": "main",
                "label": "首次挑战（首通）",
                "reason": "无通关记录且已解锁的主线关卡（含第 64 关穹顶宫）可先执行首次挑战：真实创建副本、等待挑战时长、提交胜利结算，并回读同一账号同一存档的通关记录；只有回读确认 passNum 增加后才继续重复挑战。第 64 关界面会显示封禁风险提示，由用户确认后执行。",
            },
            "dungeon_first_clear": {
                "supported": True,
                "label": "副本首通",
                "reason": "目录中已载入的精英、绝煞、噩梦、上古蛮荒、神兽森林、天树王、万象古树、万兽秘境可由工作台发起首次挑战并回读通关记录；也可设置重复次数逐场挑战。官方配置提供经结构核验的浩劫类关卡时自动入目录（当前本地快照未提供该类关卡）。每次创建前只读核对额度，不领掉落/宝箱/翻牌、不购买次数；配置推荐战力不作门槛。",
            },
            "dungeon_kinds": (_read_json(core / "lanyue_dungeon_catalog.json", {}) if core else {}).get("kinds", []),
        }

    def _validate_dungeon(self, payload, catalog):
        kind_key = payload.get("dungeon_kind")
        kinds = {k["key"]: k for k in catalog.get("dungeon_kinds", []) if isinstance(k, dict) and "key" in k}
        kind = kinds.get(kind_key) if isinstance(kind_key, str) else None
        if kind is None:
            raise ValidationError("副本首通类型无效，请重新选择。")
        mid = payload.get("mid")
        if isinstance(mid, bool) or not isinstance(mid, int):
            raise ValidationError("请选择有效的副本关卡。")
        stage = next((s for s in kind.get("stages", []) if s.get("mid") == mid), None)
        if stage is None:
            raise ValidationError("所选关卡不在该副本目录中。")
        first_clear = payload.get("first_clear", True)
        if type(first_clear) is not bool:
            raise ValidationError("首次挑战选项须为布尔值。")
        times = payload.get("times", 0)
        if isinstance(times, bool) or not isinstance(times, int) or not 0 <= times <= 9999:
            raise ValidationError("副本重复次数须为 0 到 9999 的整数。")
        if not first_clear and times < 1:
            raise ValidationError("请至少选择首次挑战，或设置至少 1 次重复挑战。")
        if payload.get("progress") not in (None, "increase"):
            raise ValidationError("副本刷图使用通关结算。")
        wait = payload.get("base_seconds", kind.get("wait_seconds", 20))
        if isinstance(wait, bool) or not isinstance(wait, (int, float)) or not 0 <= float(wait) <= 300:
            raise ValidationError("挑战等待须在 0–300 秒。")
        return {"dungeon_kind": kind_key, "mid": mid, "times": times, "progress": "increase",
                "loot": "none", "allow_supplies": False, "first_clear": first_clear,
                "base_seconds": float(wait), "boss_seconds": 0.0, "round_seconds": 0.0}

    def validate(self, payload, *, catalog=None):
        if not isinstance(payload, dict):
            raise ValidationError("刷图设置格式无效。")
        if payload.get("confirm") is not True:
            raise ValidationError("请先确认理解真实刷图会改变游戏进度与背包。")
        catalog = catalog or self.catalog()
        if "dungeon_kind" in payload:
            return self._validate_dungeon(payload, catalog)
        default = catalog["defaults"]
        def integer(key, low, high):
            value = payload.get(key, default[key])
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise ValidationError(f"参数 {key} 须为 {low} 到 {high} 的整数。")
            return value
        mid = integer("mid", 1, 10_000)
        if mid not in {row["mid"] for row in catalog["stages"]}:
            raise ValidationError("所选主线关卡不在内置地图中。")
        first_clear = payload.get("first_clear", False)
        if type(first_clear) is not bool:
            raise ValidationError("首次挑战选项须为布尔值。")
        times = integer("times", 0 if first_clear else 1, 2_147_483_647)
        progress = payload.get("progress", default["progress"])
        if not isinstance(progress, str) or progress not in PROGRESS:
            raise ValidationError("无效的结算方式。")
        loot = payload.get("loot", default["loot"])
        if not isinstance(loot, str) or loot not in dict((key, label) for key, label, _ in LOOTS):
            raise ValidationError("无效的拾取范围。")
        if first_clear and progress != "increase":
            raise ValidationError("首次挑战按通关结算执行：首通获胜并回读确认后才继续重复挑战；若只想失败结算，请不要勾选首次挑战。")
        route = next(row for row in catalog["stages"] if row["mid"] == mid)
        if loot == "boss" and not route["normal_boss"]:
            raise ValidationError("所选关卡没有配置普通 Boss 房。")
        if loot == "hidden" and not route["hidden_boss"]:
            raise ValidationError("所选关卡没有配置隐藏 Boss 房。")
        waits = {}
        for key in ("base_seconds", "boss_seconds", "round_seconds"):
            value = payload.get(key, default[key])
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= float(value) <= 300:
                raise ValidationError(f"等待参数 {key} 须在 0–300 秒。")
            waits[key] = float(value)
        supplies = payload.get("allow_supplies", default["allow_supplies"])
        if not isinstance(supplies, bool):
                raise ValidationError("拾取萝卜、蟠桃、蓝瓶、蓝壶的选项须为布尔值。")
        extra={}
        if "pickup" in payload:
            rule=payload["pickup"]
            flags={"base","hero","pet","spirit","drops"}
            if (not isinstance(rule,dict) or set(rule)!=flags|{"mode","ids"}
                    or any(type(rule[k]) is not bool for k in flags)
                    or rule["mode"] not in ("all","event","only") or not isinstance(rule["ids"],list)
                    or len(rule["ids"])>80 or any(not isinstance(v,str) or not re.fullmatch(r"[0-9]{1,12}",v) for v in rule["ids"])):
                raise ValidationError("拾取设置无效，请重新选择。")
            if not rule["base"] and loot not in ("boss","hidden"):
                raise ValidationError("请至少选择小怪关或 Boss 关。")
            if rule["drops"] and rule["mode"]=="only" and not rule["ids"]:
                raise ValidationError("请先选择指定物品。")
            extra["pickup"]=copy.deepcopy(rule)
        return {"mid": mid, "times": times, "progress": progress, "loot": loot,
                "allow_supplies": supplies, "first_clear": first_clear, **waits, **extra}

    # A preference is local: no account login, resource use or battle request.
    _wait_keys = ("base_seconds", "boss_seconds", "round_seconds")
    _legacy_preference_keys = frozenset({"mid", "times", "loot", "progress", "allow_supplies"})
    _preference_keys = _legacy_preference_keys | frozenset(_wait_keys)
    _preference_keys_v2 = _preference_keys | frozenset({"first_clear"})
    _preference_shapes = (
        _legacy_preference_keys, _preference_keys, _preference_keys | {"pickup"},
        _preference_keys_v2, _preference_keys_v2 | {"pickup"},
    )

    def _preference_path(self, scope):
        from .storage import SCOPE_KEY
        if not isinstance(scope, str) or not SCOPE_KEY.fullmatch(scope):
            raise ValidationError("请先选择存档。")
        return Path(self.workbench.storage.root) / "brush" / (scope.replace(":", "-") + ".json")

    def preference(self, scope, catalog):
        if not scope or not catalog or not catalog.get("available"):
            return None
        data = _read_json(self._preference_path(scope), None)
        if not isinstance(data, dict) or set(data) not in self._preference_shapes:
            return None
        try:
            result = self.validate({**data, "confirm": True}, catalog=catalog)
        except (TypeError, ValueError, ValidationError):
            return None
        # Keep older five-field files readable while the new UI saves all eight
        # fields.  The frontend fills missing waits from the bundled defaults.
        return {k: result[k] for k in sorted(data)}

    def _check_scope(self, scope):
        wb = self.workbench
        if not scope or wb.storage.current_scope() != scope or wb.accounts.active_scope() != scope:
            raise ConflictError("当前账号或存档已变化，请刷新后重新确认。")

    def save_preference(self, body):
        wb = self.workbench
        if not isinstance(body, dict) or set(body) != {"scope", "settings"}:
            raise ValidationError("刷图方案格式无效。")
        scope, raw = body["scope"], body["settings"]
        if isinstance(raw, dict) and "dungeon_kind" in raw:
            raise ValidationError("副本首通不使用主线刷图方案。")
        if not isinstance(raw, dict) or set(raw) not in self._preference_shapes:
            raise ValidationError("请选择关卡、次数、拾取范围、结算方式及有效的等待间隔。")
        config = self.validate({**raw, "confirm": True})
        path = self._preference_path(scope)
        with wb._lock:
            self._check_scope(scope)
            if self.active or wb.login_center.busy:
                raise ConflictError("请等待登录或刷图结束。")
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
            try:
                tmp.write_text(json.dumps({k: config[k] for k in sorted(raw)}), encoding="utf-8")
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
        return wb.bootstrap()

    def start(self, payload, *, expected_scope=None):
        config = self.validate(payload)
        wb = self.workbench
        # Always acquire the workbench before the runner (also used by switching).
        with wb._lock, self._lock:
            if expected_scope is not None:
                self._check_scope(expected_scope)
            if self.active:
                raise ConflictError("已有一批真实主线刷图在执行，请等待结束或先停止。")
            if getattr(wb, "_inventory_ctx", None) is not None or getattr(wb, "_manhuang_ctx", None) is not None:
                raise ConflictError("请等待库存或组队操作结束。")
            if wb._active_public_locked() is not None:
                raise ConflictError("每日任务正在执行，不能同时启动主线刷图。")
            if wb._query_ctx is not None:
                raise ConflictError("只读查询正在执行，请等待完成后再启动主线刷图。")
            if wb._action_ctx is not None:
                raise ConflictError("受控动作正在处理，请等待结束后再启动主线刷图。")
            if getattr(wb, "_boat_ctx", None) is not None:
                raise ConflictError("逐项兑换正在执行，请等待结束或先停止后再启动主线刷图。")
            if getattr(wb, "_market_ctx", None) is not None:
                raise ConflictError("受控黑市操作正在执行，请等待结束或先停止后再启动主线刷图。")
            if getattr(wb, "login_center", None) is not None and wb.login_center.busy:
                raise ConflictError("账号登录验证正在进行，请先完成或取消登录再启动主线刷图。")
            status = wb._engine_status()
            if not status.get("ready") or not self.catalog()["available"]:
                raise EngineNotReady("内置真实引擎尚未就绪，不能启动主线刷图。")
            # Reserve this runner while the read-only progress check runs
            # outside the workbench lock. Other real operations must see
            # the pending farm as active and stay out of the account.
            self._starting = True
        try:
            snapshot = None
            if config.get("dungeon_kind"):
                # 副本首通：前置条件（记录/前置关/等级/每日次数/共享宝箱）由引擎进程
                # 在创建任何副本之前只读核对；这里只复核作用域未变化。
                if expected_scope is not None:
                    with wb._lock:
                        self._check_scope(expected_scope)
            else:
                snapshot = self._read_progress(config)
                if snapshot is not None:
                    self._check_progress(snapshot, config)
                    if expected_scope is not None and (type(snapshot.get("slot")) is not int
                            or not expected_scope.endswith(":" + str(snapshot["slot"]))):
                        raise ConflictError("进度对应的存档与确认时不同，未启动刷图。")
                elif expected_scope is not None:
                    raise EngineNotReady("未读取到当前存档进度，未启动刷图。")
        except Exception:
            with self._lock:
                self._starting = False
            raise
        with wb._lock, self._lock:
            try:
                if expected_scope is not None:
                    self._check_scope(expected_scope)
                if getattr(wb, "_inventory_ctx", None) is not None or getattr(wb, "_manhuang_ctx", None) is not None:
                    raise ConflictError("有其他操作正在执行，未启动刷图。")
                if (wb._active_public_locked() is not None or wb._query_ctx is not None or wb._action_ctx is not None or getattr(wb, "_boat_ctx", None) is not None or getattr(wb, "_market_ctx", None) is not None
                        or (getattr(wb, "login_center", None) is not None and wb.login_center.busy)):
                    raise ConflictError("有其它真实操作刚开始执行，当前刷图未启动，请重新确认。")
                status = wb._engine_status()
                if not status.get("ready") or not self.catalog()["available"]:
                    raise EngineNotReady("内置真实引擎尚未就绪，不能启动主线刷图。")
                token = "farm-" + uuid.uuid4().hex[:12]
                cat = self.catalog()
                dungeon = None
                if config.get("dungeon_kind"):
                    kind = next(k for k in cat.get("dungeon_kinds", []) if k["key"] == config["dungeon_kind"])
                    st = next(s for s in kind["stages"] if s["mid"] == config["mid"])
                    stage = {"mid": st["mid"], "name": f"{kind['label']}·{st['name']}"}
                    first_games = 1 if config["first_clear"] else 0
                    if config["first_clear"]:
                        plan = ("首通 1 场 + 重复 %d 场" % config["times"]) if config["times"] else "仅首通 1 场（不重复）"
                    else:
                        plan = "重复 %d 场（先只读核对已有通关记录，不执行首通）" % config["times"]
                    fc_state, fc_detail = ("pending", "") if config["first_clear"] else ("not_applicable", "")
                    dungeon = {"kind": kind["key"], "label": kind["label"], "stage_name": st["name"]}
                    start_summary = ("正在启动副本首次挑战，尚未进入副本。" if config["first_clear"]
                                     else "正在启动副本重复挑战，尚未进入副本。")
                else:
                    stage = next(row for row in cat["stages"] if row["mid"] == config["mid"])
                    first_games = 0
                    if config["first_clear"]:
                        if snapshot is not None:
                            passes = {row["mid"]: row["passNum"] for row in snapshot["stages"]}
                            first_games = 1 if (passes.get(config["mid"]) or 0) <= 0 else 0
                        else:
                            first_games = 1
                    plan = _plan_text(config, first_games)
                    fc_state = "pending" if config["first_clear"] else "not_applicable"
                    fc_detail = "本关已有通关记录，将跳过首通" if (config["first_clear"] and not first_games) else ""
                    start_summary = ("正在启动首次挑战，尚未进入副本。" if config["first_clear"]
                                     else "正在启动内置主线刷图，尚未进入副本。")
                record = {"id": token, "scope": expected_scope, "status": "running", "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                          "ended_at": None, "stage": {"mid": stage["mid"], "name": stage["name"]}, "config": config,
                          "dungeon": dungeon,
                          "total": config["times"], "completed": 0,
                          "plan": {"first_clear_games": first_games, "repeat_games": config["times"], "text": plan},
                          "first_clear": {"enabled": bool(config["first_clear"]), "state": fc_state,
                                          "label": FIRST_CLEAR_LABELS[fc_state], "detail": fc_detail},
                          "summary": start_summary,
                          "lines": [], "partial": False, "logs_persisted": True}
                ctx = {"record": record, "cancel": threading.Event(), "process": None}
                log_operation(wb.storage, record, "[真实·刷图]", f"准备执行 {stage['name']}（{stage['mid']}）· {plan}；将创建副本并提交结算。", level="warn")
                thread = threading.Thread(target=self._worker, args=(ctx,), name="lanyue-" + token, daemon=True)
                self._state, self._ctx = record, ctx
                try:
                    thread.start()
                except Exception:
                    self._ctx = None
                    record.update(status="failed", summary="无法启动本地工作线程，未进入副本。")
                    log_operation(wb.storage, record, "[真实·刷图]", record["summary"], level="warn", task_kind="pending")
                    raise
            finally:
                self._starting = False
        return wb.bootstrap()

    def _read_progress(self, config):
        """Use the existing audited read-only runner before any farm process.

        A test workbench without a query runner uses its injected worker path.
        In the real product the snapshot is mandatory: if current progress
        cannot be read, no write-capable farm process is started.
        """
        runner = getattr(self.workbench, "query_runner", None)
        if runner is None:
            return None
        from .query_engine import ReadOnlyQueryError
        try:
            result = runner.run("main_stage_status", "farm-check-" + uuid.uuid4().hex[:10], threading.Event())
        except ReadOnlyQueryError:
            raise EngineNotReady("启动前无法读取当前存档的主线进度，未启动刷图进程；请等账号状态可读取后重试。") from None
        data = result.get("structured") if isinstance(result, dict) else None
        expected = {r["mid"] for r in self.catalog()["stages"]}
        stages = data.get("stages") if isinstance(data, dict) else None
        if (not isinstance(data, dict) or not isinstance(stages, list) or not expected or len(stages) != len(expected)
                or any(not isinstance(row, dict) or not isinstance(row.get("mid"), int)
                       or isinstance(row.get("mid"), bool) or not isinstance(row.get("passNum"), int)
                       or isinstance(row.get("passNum"), bool) or row["passNum"] < 0 for row in stages)):
            raise EngineNotReady("启动前的关卡进度快照格式无效，未启动刷图进程；请重试或仅查看关卡进度。")
        if {row["mid"] for row in stages} != expected:
            raise EngineNotReady("进度包含重复或缺失的关卡，未启动刷图。")
        return data

    @staticmethod
    def _check_progress(snapshot, config):
        mid, progress = config["mid"], config["progress"]
        first = bool(config.get("first_clear"))
        status = snapshot.get("slot_status")
        if type(status) is not int or status != 1:
            raise ValidationError("当前存档状态不是可进入主线副本的状态（或服务器未返回有效状态），未启动刷图进程；请先查看游戏内角色状态。")
        by_mid = {row["mid"]: row["passNum"] for row in snapshot["stages"]}
        if first:
            states = snapshot.get("record_states")
            if isinstance(states, dict) and states.get(str(mid)) == "invalid":
                raise ValidationError(f"启动前只读检查：第 {mid} 关通关记录格式异常，无法确认是否已首通，已拒绝启动；本次未创建副本。")
            if (by_mid.get(mid) or 0) > 0 and config["times"] == 0:
                raise ValidationError(f"第 {mid} 关已有通关记录，将跳过首通；未设置重复次数，本次没有需要执行的内容，未启动刷图进程。")
            if mid > 1 and mid - 1 in by_mid and (by_mid.get(mid - 1) or 0) <= 0:
                raise ValidationError(f"启动前只读检查：前置第 {mid - 1} 关尚无通关记录，第 {mid} 关首通前置未满足，已拒绝启动；本次未创建副本。")
            return
        if progress == "increase" and (by_mid.get(mid) or 0) <= 0:
            raise ValidationError(
                f"启动前只读检查：第 {mid} 关尚无通关记录。工作台不提交预设胜利结算；"
                "请先勾选「首次挑战（首通）」或在游戏客户端内完成首次挑战，再读取进度后重复刷图。本次未创建副本。"
            )
        if mid > 1 and (by_mid.get(mid - 1) or 0) <= 0 and mid - 1 in by_mid:
            raise ValidationError(f"启动前只读检查：第 {mid - 1} 关尚无通关记录，内置主线刷图的解锁前置未满足，已拒绝启动；当前检查只获取了账号状态，没有创建副本或提交战斗结算。")

    def _command(self, config):
        engine = self.workbench.engine
        core = Path(engine.app_dir)
        if config.get("dungeon_kind"):
            if config["times"] > 0 or not config.get("first_clear"):
                cmd = [str(engine.python_exe), "-u", str(core / "lanyue_dungeon_farm.py"),
                       "--kind", config["dungeon_kind"], "--mid", str(config["mid"]),
                       "--times", str(config["times"]),
                       "--wait-seconds", str(config.get("base_seconds", 20))]
                if not config.get("first_clear"):
                    cmd.append("--no-first-clear")
                return cmd
            return [str(engine.python_exe), "-u", str(core / "lanyue_dungeon_first_clear.py"),
                    "--kind", config["dungeon_kind"], "--mid", str(config["mid"]),
                    "--wait-seconds", str(config.get("base_seconds", 20))]
        cmd = [str(engine.python_exe), "-u", str(core / "main_farm.py"),
               "--mid", str(config["mid"]), "--times", str(config["times"]),
               "--progress", config["progress"], "--loot", config["loot"],
               "--base-seconds", str(config["base_seconds"]), "--boss-seconds", str(config["boss_seconds"]),
               "--round-seconds", str(config["round_seconds"])]
        if config.get("first_clear"):
            cmd.append("--first-clear")
        if "pickup" in config:
            cmd.extend(["--pickup",json.dumps(config["pickup"],separators=(",",":"))])
        if not config["allow_supplies"]:
            cmd.append("--skip-supplies")
        return cmd

    def _worker(self, ctx):
        record = ctx["record"]
        wb = self.workbench
        completed = False
        launched = False
        progress_anomaly = False
        failure = ""
        proc = None
        try:
            engine = wb.engine
            runtime = Path(engine.root)
            runtime.mkdir(parents=True, exist_ok=True)
            # 工作台载入账号后，把已校验的会话交给刷图子进程；session_guard
            # 只认这两个内部变量。不能因为变量名里有 TOKEN 就一并清掉，
            # 否则子进程每次都会以“会话已失效”结束，既不能首通也不能多轮。
            play_session = {"LANYUE_PLAY_SESSION_DIR", "LANYUE_PLAY_SESSION_TOKEN"}
            env = {key: value for key, value in os.environ.items()
                   if key.upper() in play_session
                   or (not key.upper().startswith("ZM5_") and key.upper() not in {"ACCOUNT_PASSWORD"}
                       and not any(word in key.upper() for word in ("TOKEN", "COOKIE", "SECRET")))}
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env["PYTHONPATH"] = str(Path(engine.app_dir)) + os.pathsep + str(Path(engine.deps_dir))
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            with self._lock:
                if ctx["cancel"].is_set():
                    record.update(status="stopped", partial=False, summary="已在启动前停止，没有创建副本。")
                    return
                proc = subprocess.Popen(self._command(record["config"]), cwd=str(runtime), env=env,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                        encoding="utf-8", errors="replace", creationflags=flags)
                ctx["process"] = proc
                launched = True
                if record["config"].get("first_clear"):
                    record["summary"] = f"正在首次挑战 {record['stage']['name']} · {record['plan']['text']}。"
                else:
                    record["summary"] = f"正在刷 {record['stage']['name']} · 已确认 0 / {record['total']} 次。"
            for raw in proc.stdout:
                line = redact_text(raw, 500).strip()
                if not (line.startswith("[一键刷图]") or line.startswith(_FC_PREFIX)):
                    continue
                with self._lock:
                    if line not in record["lines"] and len(record["lines"]) < 260:
                        record["lines"].append(line)
                        log_operation(wb.storage, record, "[真实·刷图]", line)
                    event = _parse_first_clear(line)
                    if event is not None:
                        fc_state, fc_detail = event
                        fc = record["first_clear"]
                        fc.update(state=fc_state, label=FIRST_CLEAR_LABELS.get(fc_state, fc_state), detail=fc_detail)
                        name = record["stage"]["name"]
                        if fc_state == "challenging":
                            record["summary"] = f"首次挑战中：{name} · 正在创建副本并等待挑战时长，尚未确认通关记录。"
                        elif fc_state == "awaiting_sync":
                            record["summary"] = f"已获胜，等待记录同步：{name} · 正在只读回读同一存档的通关记录；确认前不会继续重复挑战。"
                        elif fc_state == "confirmed":
                            record["summary"] = ("首通已确认；" + (f"继续重复挑战 {name} · 0 / {record['total']} 次。" if record["total"] else "未设置重复次数，即将结束。"))
                        elif fc_state == "skipped":
                            record["summary"] = f"本关已有通关记录，跳过首通；继续重复挑战 {name} · 0 / {record['total']} 次。"
                        elif fc_state == "failed":
                            record["summary"] = f"首次挑战失败：{fc_detail or '服务器未确认获胜'}；未继续重复挑战。"
                        elif fc_state == "unverified":
                            record["summary"] = f"首次挑战结果待核实：{fc_detail or '记录未同步或回包不明'}；未继续重复挑战。"
                        continue
                    match = _PROGRESS_LINE.match(line)
                    if match:
                        done_count, declared_total = int(match.group(1)), int(match.group(2))
                        if declared_total == record["config"]["times"] and 0 <= done_count <= declared_total:
                            record["completed"] = max(record["completed"], done_count)
                            record["summary"] = f"正在刷 {record['stage']['name']} · 已确认 {record['completed']} / {record['total']} 次。"
                        else:
                            progress_anomaly = True
                    elif "本批完成" in line:
                        completed = True
            code = proc.wait()
            with self._lock:
                fc_cfg = bool(record["config"].get("first_clear"))
                fc_state = record["first_clear"]["state"]
                fc_ok = (not fc_cfg) or fc_state in ("confirmed", "skipped")
                if ctx["cancel"].is_set():
                    if fc_cfg and fc_state in ("pending", "challenging", "awaiting_sync"):
                        record["first_clear"].update(state="stopped", label=FIRST_CLEAR_LABELS["stopped"],
                                                     detail="首通确认前已停止；未继续重复挑战")
                    record.update(status="stopped", partial=launched,
                                  summary=(f"已请求停止；首通尚未确认，未继续重复挑战；退出前确认提交 {record['completed']} / {record['total']} 次重复。执行进程已启动，角色、背包和关卡状态均可能已改变。"
                                           if fc_cfg else
                                           f"已请求停止，退出前确认提交 {record['completed']} / {record['total']} 次；执行进程已启动，角色、背包和关卡状态均可能已改变。"))
                elif code == 0 and completed and not progress_anomaly and record["completed"] == record["total"] == record["config"]["times"] and fc_ok:
                    if fc_cfg and fc_state == "skipped" and record["config"]["times"] == 0:
                        record.update(status="done", summary=f"{record['stage']['name']} 已有通关记录，已跳过首通；未额外重复挑战。")
                    elif fc_cfg and fc_state == "confirmed" and record["config"]["times"] == 0:
                        record.update(status="done", summary=f"首通已确认：{record['stage']['name']}；本次仅首通 1 场，未额外重复挑战。")
                    elif fc_cfg and fc_state == "confirmed":
                        record.update(status="done", summary=f"首通已确认，随后重复挑战完成 {record['completed']} / {record['total']} 次；请以游戏内结果为准。")
                    else:
                        record.update(status="done", summary=f"本批完成：已确认提交 {record['completed']} / {record['total']} 次；请以游戏内结果为准。")
                else:
                    failure = next((x for x in reversed(record["lines"]) if "已停止" in x), "")
                    if progress_anomaly:
                        record["error"] = "执行进度与本批参数不一致，未计为成功；请进游戏核对。"
                    if fc_cfg and not fc_ok:
                        if fc_state == "failed":
                            record.update(status="failed", partial=True,
                                          summary=f"首次挑战失败；未继续重复挑战。原因：{record['first_clear'].get('detail') or failure or '服务器未确认获胜'}")
                        elif fc_state == "unverified":
                            record.update(status="failed", partial=True,
                                          summary="首次挑战结果待核实（记录未同步或回包不明）；未继续重复挑战，请稍后读取进度核对，不要重复提交。")
                        else:
                            record.update(status="failed", partial=launched, summary="首次挑战未取得确认状态；未继续重复挑战。")
                    else:
                        record.update(status="failed", partial=launched,
                                      summary=(f"批次失败；退出前确认提交 {record['completed']} / {record['total']} 次，请先核对游戏。" if record["completed"] else "批次失败；退出前未确认完成任何次数，但执行进程已启动，账号或背包仍可能已改变。"))
        except Exception as exc:
            with self._lock:
                fc = record["first_clear"]
                if ctx["cancel"].is_set():
                    if fc.get("enabled") and fc.get("state") in ("pending", "challenging", "awaiting_sync"):
                        fc.update(state="stopped", label=FIRST_CLEAR_LABELS["stopped"], detail="首通确认前已停止；未继续重复挑战")
                    record.update(status="stopped",partial=launched,summary=f"已手动停止；退出前确认提交 {record['completed']} / {record['total']} 次；已发送请求可能仍生效，请核对游戏。")
                else:
                    if fc.get("enabled") and fc.get("state") in ("pending", "challenging", "awaiting_sync"):
                        fc.update(state="unverified", label=FIRST_CLEAR_LABELS["unverified"], detail="本地执行进程异常，结果待核实")
                    record.update(status="failed", partial=launched or record["completed"] > 0,
                                  summary=f"刷图进程异常（{type(exc).__name__}）；退出前确认提交 {record['completed']} / {record['total']} 次，请先核对游戏。")
                    record["error"] = f"执行进程异常：{type(exc).__name__}；未自动重试。"
        finally:
            if proc is not None:
                try:
                    if proc.poll() is None:
                        wb.engine._terminate(proc)
                finally:
                    close = getattr(proc.stdout, "close", None)
                    if close is not None:
                        try:
                            close()
                        except OSError:
                            pass
            with self._lock:
                record["ended_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                if failure:
                    record["error"] = failure
                ctx["process"] = None
                self._ctx = None
                msg = record["summary"]
                reason = redact_text(str(record.get("error") or ""), 180) if record["status"] not in ("done", "running") else ""
            log_line = msg + (f"｜可核对原因：{reason}" if reason else "")
            kind = ("skipped" if record["status"]=="done" and record["first_clear"]["state"]=="skipped" and record["total"]==0
                    else "other" if record["status"]=="done" else "pending" if not launched else "failed")
            log_operation(wb.storage, record, "[真实·刷图]", log_line,
                          level="info" if record["status"]=="done" else "warn", task_kind=kind)

    def stop(self, *, expected_id=None):
        with self.workbench._lock, self._lock:
            ctx = self._ctx
            if expected_id is not None and (ctx is None or ctx["record"]["id"] != expected_id):
                raise ConflictError("这批刷图已结束或已更换，请刷新核对。")
            if ctx is None:
                return self.workbench.bootstrap()
            if not ctx["cancel"].is_set():
                ctx["cancel"].set()
                ctx["record"]["stop_requested"] = True
                ctx["record"]["summary"] = "已请求停止，正在等待内置刷图进程收尾。"
                proc = ctx["process"]
                if proc is not None and proc.poll() is None:
                    threading.Thread(target=LegacyEngine._terminate,args=(proc,),daemon=True).start()
        return self.workbench.bootstrap()
