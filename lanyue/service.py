"""懒月工作台业务层：计划编排、设置、本地演练与日志。"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import subprocess
import threading
import uuid
from time import monotonic
from pathlib import Path
from dataclasses import dataclass, field

from .storage import Storage as TabStorage, RETIRED
from . import station, secondary
from .catalog import (
    execution_options,
    DEFAULT_PLAN,
    TASK_IDS,
    TASKS,
    VERSION,
    canonical_key,
    normalize_options,
    public_catalog,
    summarize_options,
)
from .storage import VALID_PACES, Storage, utc_now
from .engine import LegacyEngine, redact_text
from .query_engine import ReadOnlyQueryError, ReadOnlyQueryRunner, DEFINITIONS as QUERY_DEFINITIONS
from .action_engine import ACTION_ID, ControlledActionRunner
from .boat_engine import BoatExchangeRunner
from .inventory_engine import InventoryWriteRunner
from .market_engine import MarketWriteRunner
from .manhuang_team_engine import ManhuangTeamRunner
from .market_terms import completion_receipt, confirmation_terms, expected_box, public_projection, same_projection
from .release_monitor import GameReleaseMonitor, activity_radar
from .activity_intel import ActivityLedger, LEDGER_NOTICE
from .operation_logs import (
    ACCOUNT, BAG_PATH, BOAT_PATH, FARM_PATH, MARKET_PATH, MANHUANG_PATH,
    action_log_label, query_log_label, inventory_log_label, display_log_rows,
)

_QUERY_LOG_LABELS = {row["label"]:query_log_label(row["id"],row["label"]) for row in QUERY_DEFINITIONS}

DEFAULT_PACE_SECONDS = {"fast": 0.45, "standard": 1.0, "slow": 1.8}
_SAVED_PLAN_SELECTION = object()


class WorkbenchError(Exception):
    status = 400
    code = "bad_request"

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class ValidationError(WorkbenchError):
    status = 400
    code = "validation_error"


class ConflictError(WorkbenchError):
    status = 409
    code = "conflict"


class EngineNotReady(WorkbenchError):
    status = 503
    code = "engine_not_ready"


@dataclass
class _ActiveRun:
    record: dict
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    final_report: dict | None = None
    quota_revision: str | None = None
    purchase: dict | None = None


@dataclass
class _ActiveQuery:
    record: dict
    token: str
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None


@dataclass
class _ActiveAction:
    record: dict
    token: str
    vote: dict | None = None
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None


class Workbench:
    def __init__(self, data_dir, pace_seconds=None, engine=None):
        self.storage = Storage(data_dir)
        self.release_monitor = GameReleaseMonitor(self.storage.root)
        self.activity_ledger = ActivityLedger(self.storage.root)
        self._last_config_sync = None
        self.real_only = os.environ.get("LANYUE_REAL_ONLY") == "1"
        if self.real_only:
            self.storage.set_mode("real")
        self._pace_seconds = dict(DEFAULT_PACE_SECONDS)
        if pace_seconds:
            for key, value in pace_seconds.items():
                if key in self._pace_seconds:
                    self._pace_seconds[key] = max(0.01, float(value))
        self._lock = threading.RLock()
        self._active = None
        self.engine = engine if engine is not None else LegacyEngine(data_dir)
        if self.real_only:
            # Migrate saved selections from the former dual-mode workbench.
            # This is deliberately derived from the engine's own reviewed
            # whitelist, never from paid_ui or other UI-only metadata.
            try:
                allowed = set(self.engine.status().get("real_tasks") or [])
                saved = self.storage.snapshot().get("plan") or []
                usable = [canonical_key(key) for key in saved if canonical_key(key) in allowed]
                if usable != saved:
                    self.storage.replace_plan(usable)
            except Exception:
                # A broken environment must surface as not ready, not crash the
                # bootstrap or silently invent a usable plan.
                pass
        self.query_runner = ReadOnlyQueryRunner(self.engine)
        self._query_ctx = None
        self._query_state = None
        self.action_runner = ControlledActionRunner(self.engine)
        self._action_ctx = None
        previous_actions = self.storage.snapshot().get("actions") or []
        self._action_state = copy.deepcopy(previous_actions[0]) if previous_actions else None
        self.boat_runner = BoatExchangeRunner(self.engine)
        # The confirmed Boat actions are a normal product capability.  An
        # explicit environment switch can still turn this channel off.
        self.boat_live_enabled = os.environ.get("LANYUE_BOAT_LIVE_EXCHANGE", "1").strip().lower() not in ("0", "false", "off", "no")
        self._boat_ctx = None
        previous_boat = self.storage.snapshot().get("boat_executions") or []
        self._boat_state = copy.deepcopy(previous_boat[0]) if previous_boat else None
        self.inventory_runner = InventoryWriteRunner(self.engine)
        self.inventory_live_enabled = os.environ.get("LANYUE_INVENTORY_LIVE_WRITE") == "1"
        self._inventory_ctx = None
        previous_inventory = self.storage.snapshot().get("inventory_executions") or []
        self._inventory_state = copy.deepcopy(previous_inventory[0]) if previous_inventory else None
        self.market_runner = MarketWriteRunner(self.engine)
        self.market_live_enabled = os.environ.get("LANYUE_MARKET_LIVE_WRITE") == "1"
        self._market_ctx = None
        previous_market = self.storage.snapshot().get("market_executions") or []
        self._market_state = copy.deepcopy(previous_market[0]) if previous_market else None
        self.manhuang_runner = ManhuangTeamRunner(self.engine, timeout=360.0)
        self.manhuang_live_enabled = os.environ.get("LANYUE_MANHUANG_TEAM_LIVE_WRITE") == "1"
        self._manhuang_ctx = None
        previous_manhuang = self.storage.snapshot().get("manhuang_executions") or []
        self._manhuang_state = copy.deepcopy(previous_manhuang[0]) if previous_manhuang else None
        from .farm import MainFarmRunner
        self.farm = MainFarmRunner(self)
        from .accounts import AccountCenter
        self.accounts = AccountCenter(self.engine)
        from .login_center import LoginCenter
        self.login_center = LoginCenter(self)
        # Only official product entrypoints turn this on. Isolated legacy/demo
        # tools remain independent, but both published platforms start unloaded.
        self._play_session_dir = None
        self._play_session_scope = None
        self._play_session_token = None
        self._play_session_reason = ""
        if self.real_only and os.environ.get("LANYUE_PLAY_SESSION_ENABLED") == "1":
            import tempfile
            self._play_session_dir = Path(tempfile.mkdtemp(prefix="play-session-", dir=self.storage.root))
            os.environ["LANYUE_PLAY_SESSION_DIR"] = str(self._play_session_dir)
            os.environ.pop("LANYUE_PLAY_SESSION_TOKEN", None)
        with self._lock:
            self._sync_plan_scope_locked()

    def _reset_play_session_locked(self, reason=""):
        if self._play_session_dir is None:
            return
        token = self._play_session_token
        if token:
            (self._play_session_dir / ("invalid-" + token)).touch(exist_ok=True)
        self._play_session_token = None
        self._play_session_scope = None
        self._play_session_reason = reason
        os.environ.pop("LANYUE_PLAY_SESSION_TOKEN", None)

    def _play_session_status_locked(self):
        if self._play_session_dir is None:
            return {"enabled": False, "ready": True, "state": "legacy"}
        scope = self.accounts.active_scope()
        token = self._play_session_token
        if token:
            path = self._play_session_dir / ("invalid-" + token)
            if path.exists():
                try:
                    reason = path.read_text(encoding="ascii")
                except OSError:
                    reason = ""
                self._reset_play_session_locked("游戏账号已在其他客户端登录，本次会话已退出。" if reason == "kicked" else "游戏会话已失效，请重新载入。")
                token = None
            elif not scope or self._play_session_scope != scope.split(":")[0]:
                self._reset_play_session_locked()
                token = None
        busy = bool(self._active_public_locked() or self._query_ctx or self._action_ctx or self._boat_ctx or self._inventory_ctx or self._market_ctx or self._manhuang_ctx or self.farm.active)
        if not token:
            return {"enabled": True, "ready": False, "state": "invalid" if self._play_session_reason else "unloaded", "message": self._play_session_reason or "本机账号已保存，尚未载入游戏会话。"}
        # Each worker opens and closes its own short connection. 'working'
        # denotes activity, not a promise that a game socket is connected.
        return {"enabled": True, "ready": True, "state": "working" if busy else "loaded",
                "message": "正在处理游戏任务。" if busy else "已载入本机存档；空闲时不常驻游戏，不自动探测或重新登录。"}

    def play_session_status(self):
        with self._lock:
            return self._play_session_status_locked()

    def require_play_session(self):
        with self._lock:
            status = self._play_session_status_locked()
            if not status["ready"]:
                raise ConflictError(status["message"] + " 请点击账号菜单重新载入。")

    def load_play_session(self, expected_scope):
        """Explicitly load the selected saved account; never a polling path."""
        with self._lock:
            self._account_idle_locked("载入账号")
            scope = self.accounts.active_scope()
            if not isinstance(expected_scope, str) or not scope or scope != expected_scope:
                raise ConflictError("当前账号或存档已变化，请刷新后重新载入。")
            if self._play_session_dir is None:
                return {"workbench": self.bootstrap(), "saves": self._role_snapshot_locked()}
            self._reset_play_session_locked()
            token = uuid.uuid4().hex
            marker = self._play_session_dir / ("pending-" + token)
            marker.write_text(token, encoding="ascii")
            os.replace(marker, self._play_session_dir / "current")
            self._play_session_token = token
            self._play_session_scope = scope.split(":")[0]
            os.environ["LANYUE_PLAY_SESSION_TOKEN"] = token
            try:
                saves = self._role_snapshot_locked()
                if saves.get("active_slot") != int(scope.rsplit(":", 1)[1]):
                    raise ConflictError("服务器存档已变化，请核对后重新载入。")
                self.require_play_session()
            except BaseException:
                if self._play_session_token:
                    self._reset_play_session_locked("游戏会话载入未确认，请重新载入或登录。")
                raise
            return {"workbench": self.bootstrap(), "saves": saves}

    def _sync_plan_scope_locked(self):
        """Track the execution identity independently from the shared plan."""
        scope = self.accounts.active_scope()
        if scope is None or scope == self.storage.current_scope():
            return False
        changed, _ = self.storage.switch_scope(scope)
        return changed

    def _engine_status(self):
        try:
            status = dict(self.engine.status())
            # The compatibility engine knows legacy tasks, but neither a stale
            # favorite nor a saved tab should be able to schedule them again.
            for field in ("real_tasks", "starter_plan"):
                if field in status:
                    status[field] = [k for k in status[field] if k not in RETIRED]
            if self.real_only:
                from .updater import config_status
                status["real_only"] = True
                status["game_config"] = config_status()
            return status
        except Exception as exc:
            return {"id": "lanyue-builtin", "ready": False, "issues": [f"执行环境检查失败：{type(exc).__name__}"], "real_tasks": [], "starter_plan": [], "read_only_tools": []}

    def _active_public_locked(self):
        if self._active is None or self._active.record["status"] != "running":
            return None
        return copy.deepcopy(self._active.record)

    def _inventory_preview(self, status=None, scope=None):
        """Price one known material use; never submits or consumes a quote."""
        status = status if status is not None else self._engine_status()
        scope = scope if scope is not None else self.storage.current_scope()
        result = {
            "action": "use_time_crystal", "label": "使用 1 个时光水晶", "count": 1,
            "available": False, "reason": "", "expected": None, "fingerprint": "",
            "scope": scope, "summary": "只读核对当前水晶与时光能量，再决定是否单独使用 1 个。",
        }
        if not self.real_only:
            result["reason"] = "仅在独立真实产品中可用。"
            return result
        if not status.get("ready"):
            result["reason"] = "真实引擎尚未就绪。"
            return result
        available, issue = self.inventory_runner.available(status)
        if not available:
            result["reason"] = issue or "库存工作进程不可用。"
            return result
        query = copy.deepcopy(self._query_state)
        crystal = query.get("crystal") if isinstance(query, dict) else None
        if (not isinstance(query, dict) or query.get("status") != "done"
                or query.get("id") != "time_crystal" or not isinstance(crystal, dict)):
            result["reason"] = "请先在只读实查完成“时光水晶与能量”，再核对。"
            return result
        if not scope or query.get("scope") != scope:
            result["reason"] = "存档或账号已变化，请重新只读核对。"
            return result
        crystals, energy = crystal.get("crystals"), crystal.get("energy")
        if (type(crystals) is not int or type(energy) is not int or crystals < 0 or energy < 0):
            result["reason"] = "水晶或时光能量读数无效，不能作为确认依据。"
            return result
        if crystals < 1:
            result["reason"] = "背包时光水晶为 0，没有可使用的道具。"
            return result
        expected = {"crystals_before": crystals, "energy_before": energy}
        binding = {"action": "use_time_crystal", "count": 1, "scope": scope, "expected": expected}
        fingerprint = hashlib.sha256(json.dumps(binding, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        result.update(available=True, expected=expected, fingerprint=fingerprint,
                      summary=f"使用「时光水晶」×1：水晶 {crystals} → {crystals - 1}，预计时光能量 {energy} → {energy + 1}。")
        return result

    def _sale_previews(self, status=None, scope=None):
        """Reprice ordinary material sales from the last local read only.

        The persisted query record is not an execution receipt. A candidate
        stays unavailable unless locks, official sale flag, price and wallet
        all pass again for the currently selected account/slot.
        """
        status = status if status is not None else self._engine_status()
        scope = scope if scope is not None else self.storage.current_scope()
        if not self.real_only or not status.get("ready") or not scope:
            return []
        query = self._query_state if isinstance(self._query_state, dict) else {}
        sale = query.get("inventory_sale") if isinstance(query.get("inventory_sale"), dict) else {}
        if query.get("status") != "done" or query.get("id") != "bag_warehouse" or query.get("scope") != scope:
            return []
        from .inventory_sale import quote as sale_quote
        _candidates, eligible = sale_quote(sale.get("rows"), sale.get("props"), sale.get("ticket"), scope)
        from .inventory_sale import potion_quotes,pack_quotes
        eligible.extend(pack_quotes(sale.get("rows"),sale.get("ticket"),scope))
        eligible.extend(potion_quotes(sale.get("rows"),sale.get("ticket"),scope))
        available, _issue = self.inventory_runner.available(status)
        return [dict(item, available=bool(available and self.inventory_live_enabled),
                     reason="" if available and self.inventory_live_enabled else ("真实库存写入默认关闭，仅可本地审价。" if available else "库存工作进程不可用。"))
                for item in eligible]

    @staticmethod
    def _event_windows():
        """Resolve task windows from the installed toolbox tables. Never match on titles."""
        from .activity_intel import PRODUCT_ACTIVITY_RULES
        from .updater import CORE_DIR, config_status, _modules
        keys = set(PRODUCT_ACTIVITY_RULES)
        try:
            _modules()
            from activity_availability import availability_snapshot, rebirth_task_window
            states = availability_snapshot(root=CORE_DIR)
            rebirth_challenge=dict(states.get("RUN_REBIRTH_TRIAL",{}))
            rebirth_reward=dict(states.get("RUN_REBIRTH_REWARD",{}))
            states["RUN_REBIRTH_TRIAL"]=rebirth_task_window(states)
            local = config_status()
        except Exception:
            states, local = {}, {}
            rebirth_challenge,rebirth_reward={},{}
        windows = {}
        for key in keys:
            item = states.get(key, {})
            state = item.get("status", "unknown")
            if (not local.get("ready") or local.get("stale")
                    or item.get("source") != "cg_config_out_" + local.get("version", "")):
                state = "unknown"
            windows[key] = {"state": state, "name": str(item.get("name") or "")[:64],
                            "id": str(item.get("id") or ""), "version": local.get("version", ""),
                            "start": item.get("start", ""), "end": item.get("end", "")}
            if key=="RUN_REBIRTH_TRIAL":
                windows[key]["reward_only"]=item.get("reward_only") is True
                windows[key]["challenge_end"]=item.get("challenge_end","")
                for label,period in (("challenge",rebirth_challenge),("reward",rebirth_reward)):
                    windows[key][label+"_state"]=period.get("status","unknown") if state!="unknown" else "unknown"
                    windows[key][label+"_start"]=period.get("start","")
                    windows[key][label+"_end"]=period.get("end","")
        return windows

    @staticmethod
    def _daily_events(state, windows, allowed):
        """Project a plan without writing on refresh. Never revive closed event tasks."""
        skipped = TabStorage.event_skips(state)
        periods = {}
        plan = []
        for k in state["plan"]:
            if k in RETIRED:
                continue
            if TASKS[k].get("group_id") == "limited-events" and k != "RUN_WISH_POOL_REWARD":
                if k not in allowed or windows.get(k,{}).get("state") != "open":
                    continue
            if k == "RUN_REBIRTH_TRIAL":
                options = state["task_options"].get(k) or {}
                if options.get("mode","run_claim") != "claim_only" and not options.get("target_layer"):
                    continue
            plan.append(k)
        for k, task in TASKS.items():
            window = windows.get(k, {})
            if (k not in allowed or k in RETIRED or task.get("group_id") != "limited-events"
                    or task.get("paid") or window.get("state") != "open" or not window.get("id")):
                continue
            # Do not auto-enable a saved material-consuming recipe.
            options = state["task_options"].get(k) or {}
            # Keep the user's seasonal skip record stable when only the
            # Rebirth reward window remains open; do not re-enable a skipped
            # scheme just because the challenge period ended.
            period = "|".join((str(window.get("id","")),str(window.get("start","")),
                               str(window.get("challenge_end",window.get("end","")))))
            periods[k] = period
            if k=="RUN_ANCIENT_FORMULA" and options.get("mode","claim")!="claim":
                continue
            # No default floor: an unconfigured trial is not runnable and must
            # not auto-select itself or block saving unrelated daily settings.
            if k=="RUN_REBIRTH_TRIAL" and options.get("mode","run_claim")!="claim_only" and not options.get("target_layer"):
                continue
            if k not in plan and skipped.get(k) != period:
                plan.append(k)
        return plan, periods

    def toggle_favorite(self, body):
        from .toolbox_bridge import favorites, move_favorite
        moving = "swap" in body
        if (not isinstance(body.get("key"), str)
                or (moving and set(body) != {"key", "swap", "expected", "revision"})
                or (not moving and type(body.get("on")) is not bool)):
            raise ValidationError("收藏参数无效")
        with self._lock:
            state = self._check_daily_locked(body.get("revision"))
            catalog = public_catalog(set(self._engine_status().get("real_tasks") or []))
            try:
                if moving:
                    keys = move_favorite(self.storage.root, state["scope_key"], catalog,
                                         body["key"], body["swap"], body["expected"])
                else:
                    keys = favorites(self.storage.root, state["scope_key"], catalog, body)
            except ValueError as exc:
                raise ValidationError("收藏列表已变化或任务无法移动，请刷新。") from exc
            except (OSError, ImportError) as exc:
                raise ValidationError("本机收藏暂不可用。") from exc
            return {"favorites": keys}

    @staticmethod
    def ticket_file(scope):
        account = scope.split(":")[0].encode()
        return "prompt-" + hashlib.sha256(account).hexdigest() + ".txt"

    def ticket_enabled(self, scope):
        if not scope or not self.real_only:
            return False
        try:
            return (self.storage.root / self.ticket_file(scope)).read_bytes() == b"on"
        except OSError:
            return False

    def quota_note(self, scope):
        note = getattr(self, "_quota_note", None)
        if scope and note and note["scope"] == scope and monotonic() < note["expires"]:
            return note
        return None

    def bootstrap(self):
        with self._lock:
            self._sync_plan_scope_locked()
            state = self.storage.snapshot()
            active = self._active_public_locked()
            action = copy.deepcopy(self._action_state)
            query = copy.deepcopy(self._query_state)
            native=getattr(self,"_original",None)
            original_job=({k:native[k] for k in ("id","scope","page","message","busy")}
                          if native and native.get("busy") and native["scope"]==state.get("scope_key") else None)
        status = self._engine_status()
        catalog = public_catalog(set(status.get("real_tasks") or [])-RETIRED if self.real_only else None)
        scope = state.get("scope_key")
        if action and (action.get("mode")=="station" or action.get("action_id")=="rebirth_vote") and action.get("scope")!=scope:
            action=None
        farm_catalog = self.farm.catalog() if self.real_only else None
        farm = self.farm.snapshot()
        if farm.get("scope") and farm["scope"] != scope:
            farm = {"status": "idle", "lines": []}
        profile_id, slot = scope.split(":") if scope else (None, None)
        if query and not query.get("local_only") and query.get("scope") != scope:
            query = None
        marks, pins = None, []
        if self.real_only and scope:
            from .toolbox_bridge import favorites, favorite_pins
            try:
                with self._lock:
                    pins = favorite_pins()
                    marks = favorites(self.storage.root, scope, catalog)
            except (OSError, ValueError, ImportError):
                pass
        windows = self._event_windows() if self.real_only else {}
        if self.real_only:
            try:
                from my_daily_catalog import log_task_name
                for task in catalog.get("tasks",()):
                    task["display_name"] = (self._xianjing_title(scope) if task["key"]=="RUN_XIANJING_CLAIM"
                                            else log_task_name(task["key"],task["label"],windows))
            except (ImportError, OSError, RuntimeError):
                pass  # The existing catalog names remain available.
        daily_plan, periods = (self._daily_events(state,windows,set(status.get("real_tasks") or []))
                               if self.real_only and scope else (None,{}))
        radar = activity_radar()
        try:
            activity_ledger = self.activity_ledger.observe(radar)
        except Exception:
            activity_ledger = {"status": "unavailable", "error": "官方活动版本档案暂不可用",
                               "current": None, "history": [], "stored": 0, "limit": 12, "notice": LEDGER_NOTICE}
        return {
            "version": VERSION,
            "catalog": catalog,
            "ticket_prompt": self.ticket_enabled(scope),
            "quota_note": self.quota_note(scope),
            "secondary": secondary.status(self.storage.root,scope) if self.real_only else {},
            "original_job": original_job,
            "favorites": marks,
            "favorite_pinned": pins,
            "plan": [k for k in state["plan"] if k not in RETIRED],
            "daily_plan": daily_plan,
            "event_periods": periods,
            "plan_tabs": TabStorage.plan_tabs(state),
            "daily_revision": self._daily_revision(state),
            "routine_scope": {
                "active": scope is not None,
                "profile_id": profile_id,
                "slot": int(slot) if slot is not None else None,
                "saved_routines": len((TabStorage.plan_tabs(state) or {}).get("items", [])),
            },
            "settings": state["settings"],
            "real_only": self.real_only,
            "task_options": {k:v for k,v in state["task_options"].items() if k not in RETIRED},
            "logs": display_log_rows(state["logs"], state, _QUERY_LOG_LABELS),
            "runs": state["runs"],
            "active_run": active,
            "engine": status,
            "query": query,
            "action": action,
            "actions": [r for r in state.get("actions", []) if (r.get("mode")!="station" and r.get("action_id")!="rebirth_vote") or r.get("scope")==scope],
            "boat_execution": {
                "enabled": self.boat_live_enabled,
                "runner_available": self.boat_runner.available(None, "exchange")[0],
                "runner_available_run": self.boat_runner.available(None, "exchange_run")[0],
                "issue": self.boat_runner.available(None, "exchange")[1],
                "issue_run": self.boat_runner.available(None, "exchange_run")[1],
                "record": copy.deepcopy(self._boat_state),
                "history": state.get("boat_executions", [])[:10],
            },
            "inventory_execution": {
                "enabled": self.inventory_live_enabled,
                "runner_available": self.inventory_runner.available()[0],
                "record": copy.deepcopy(self._inventory_state),
                "history": state.get("inventory_executions", [])[:10],
                "preview": self._inventory_preview(status, scope),
                "sale_previews": self._sale_previews(status, scope),
            },
            "market_execution": {
                "enabled": self.market_live_enabled,
                "runner_available": self.market_runner.available()[0],
                "record": copy.deepcopy(self._market_state),
                "history": state.get("market_executions", [])[:10],
            },
            "manhuang_team": {
                "enabled": self.manhuang_live_enabled,
                "runner_available": self.manhuang_runner.available()[0],
                "record": copy.deepcopy(self._manhuang_state),
                "history": state.get("manhuang_executions", [])[:10],
                "profiles": copy.deepcopy((self.accounts.public() if self.real_only else {}).get("profiles") or []),
                "stages": self._manhuang_stages(),
            },
            "farm": farm,
            "farm_catalog": farm_catalog,
            "farm_preference": self.farm.preference(scope, farm_catalog),
            "clear_execution": self._clear_execution_preview(state, status, scope),
            "accounts": self._named_accounts() if self.real_only else None,
            "play_session": self.play_session_status(),
            "game_release": {
                "monitor": self.release_monitor.snapshot(),
                "local_config": status.get("game_config") or self._local_config_status(),
                "radar": radar,
                "adaptation": __import__("engine.core.version_adaptation",fromlist=["report"]).report(),
                "windows": windows,
                "activity_ledger": activity_ledger,
                "last_config_sync": copy.deepcopy(self._last_config_sync),
            },
        }

    @staticmethod
    def _clear_execution_preview(state, status, scope):
        """Preview the saved elite policy; this never executes or rewrites the plan."""
        key = "RUN_ELITE_FREE"
        task = TASKS[key]
        try:
            options = normalize_options(key, (state.get("task_options") or {}).get(key))
            summary = summarize_options(task, options)
            canonical = json.dumps(options, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
            fingerprint = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        except (TypeError, ValueError, KeyError) as exc:
            return {"key": key, "label": task["label"], "available": False,
                    "reason": f"已保存的精英通关策略无法通过校验：{exc}", "scope": scope}
        reason = None
        if not status.get("ready"):
            reason = "真实执行环境尚未就绪"
        elif key not in (status.get("real_tasks") or []):
            reason = "当前内置引擎未提供该精英通关能力"
        elif not scope:
            reason = "尚未选择真实角色存档"
        return {
            "key": key, "label": task["label"], "summary": summary,
            "mode": options.get("mode"), "method": options.get("method"),
            "options": copy.deepcopy(options), "fingerprint": fingerprint,
            "scope": scope, "available": reason is None, "reason": reason,
        }

    @staticmethod
    def _local_config_status():
        try:
            from .updater import config_status
            return config_status()
        except Exception:
            return {"ready": False, "version": "", "stale": True, "tables": 0, "issue": "游戏配置状态读取失败"}

    def refresh_game_release(self):
        """Check public official pages only; never logs in or writes game data."""
        self.release_monitor.refresh()
        if self.real_only:
            # 版本检测与官方配置核对一起完成：点击“检查版本”后不再需要另点一次才能适配新版本。
            from .updater import sync_config
            self._last_config_sync = sync_config()
        return self.bootstrap()

    def sync_game_config(self):
        """Update only the cache of public official tables, never account state."""
        from .updater import sync_config
        self._last_config_sync = sync_config()
        return self.bootstrap()

    def _named_accounts(self):
        from .accounts import _read_json
        result = self.accounts.public()
        names = _read_json(self.storage.root / "profile-notes.json")
        if isinstance(names, dict):
            for item in result["profiles"]:
                note = names.get(item["id"])
                if isinstance(note, str) and note:
                    item["note"] = note[:24]
        return result

    def set_account_note(self, account_id, note):
        from .accounts import _read_json, _write_atomic
        if not self.real_only or not isinstance(note, str) or len(note.strip()) > 24:
            raise ValidationError("备注最多 24 个字。")
        note = note.strip()
        if not note.isprintable() and note:
            raise ValidationError("备注请使用单行文字。")
        with self._lock:
            if not any(p["id"] == account_id for p in self.accounts.public()["profiles"]):
                raise ValidationError("账号不在当前账号库，请刷新。")
            path = self.storage.root / "profile-notes.json"
            notes = _read_json(path) if path.exists() else {}
            if not isinstance(notes, dict):
                raise ValidationError("原备注文件无法读取，未覆盖。")
            if note:
                notes[account_id] = note
            else:
                notes.pop(account_id, None)
            _write_atomic(path, notes)
            return {"note": note}

    def switch_account(self, account_id):
        """Switch between locally saved sessions; never logs in or sends traffic."""
        if not self.real_only:
            raise ValidationError("账号中心仅在独立真实产品中可用。")
        from .accounts import AccountSwitchError
        with self._lock:
            if self._active_public_locked() is not None:
                raise ConflictError("任务正在执行，暂时不能切换账号。")
            if self._query_ctx is not None:
                raise ConflictError("只读查询正在执行，请等待完成或先停止后再切换账号。")
            if self._action_ctx is not None:
                raise ConflictError("受控操作正在执行，请等待结束或先停止后再切换账号。")
            if self._boat_ctx is not None or getattr(self, "_inventory_ctx", None) is not None:
                raise ConflictError("逐项兑换正在执行，请等待结束或先停止后再切换账号。")
            if getattr(self, "_market_ctx", None) is not None:
                raise ConflictError("受控黑市操作正在执行，请等待结束或先停止后再切换账号。")
            if getattr(self, "_manhuang_ctx", None) is not None:
                raise ConflictError("多人蛮荒组队正在执行，请等待结束或先停止后再操作。")
            if self.farm.active:
                raise ConflictError("主线刷图正在执行，请等待结束或先停止后再切换账号。")
            if self.login_center.busy:
                raise ConflictError("账号登录验证正在进行，请先完成或取消登录。")
            try:
                result = self.accounts.activate(account_id)
            except AccountSwitchError as exc:
                raise ValidationError(str(exc)) from exc
            if not result["already_active"]:
                self._reset_play_session_locked()
                # Never show one saved account's previous query/action panel as
                # though it belonged to the newly activated account.
                self._query_state = None
                self._action_state = None
                self._boat_state = None
                self._inventory_state = None
                self._market_state = None
                self._manhuang_state = None
                with self.farm._lock:
                    self.farm._state = None
                self.storage.append_log("success", f"{ACCOUNT} · 已切换到本机已保存存档 {result['profile']['label']}；未发送游戏请求。", scope=self.storage.current_scope())
        return self.bootstrap()

    def _account_idle_locked(self, verb):
        if self._active_public_locked() is not None:
            raise ConflictError(f"任务正在执行，暂时不能{verb}。")
        if self._query_ctx is not None:
            raise ConflictError(f"只读查询正在执行，请等待完成或先停止后再{verb}。")
        if self._action_ctx is not None:
            raise ConflictError(f"受控操作正在执行，请等待结束或先停止后再{verb}。")
        if self._boat_ctx is not None:
            raise ConflictError(f"逐项兑换正在执行，请等待结束或先停止后再{verb}。")
        if getattr(self, "_inventory_ctx", None) is not None:
            raise ConflictError(f"库存材料操作正在执行，请等待结束或先停止后再{verb}。")
        if getattr(self, "_market_ctx", None) is not None:
            raise ConflictError(f"受控黑市操作正在执行，请等待结束或先停止后再{verb}。")
        if getattr(self, "_manhuang_ctx", None) is not None:
            raise ConflictError("多人蛮荒组队正在执行，请等待结束或先停止后再操作。")
        if self.farm.active:
            raise ConflictError(f"主线刷图正在执行，请等待结束或先停止后再{verb}。")
        if self.login_center.busy:
            raise ConflictError("账号登录验证正在进行，请先完成或取消登录。")

    def _xianjing_title(self, scope):
        return getattr(self, "_xianjing_titles", {}).get(scope, "仙晶任务")

    def _role_snapshot_locked(self):
        runner = getattr(self, "query_runner", None)
        if runner is None:
            raise EngineNotReady("未连接内置只读引擎，无法核对账号存档。")
        try:
            result = runner.run("role_records", "saves-" + uuid.uuid4().hex[:10], threading.Event())
        except ReadOnlyQueryError:
            raise EngineNotReady("无法读取账号的存档槽位，请确认当前会话仍有效后重试；未切换本机槽位。") from None
        data = result.get("structured") if isinstance(result, dict) else None
        slots = data.get("slots") if isinstance(data, dict) else None
        active = data.get("active_slot") if isinstance(data, dict) else None
        if (not isinstance(active, int) or isinstance(active, bool) or not 0 <= active <= 7
                or not isinstance(slots, list) or not 1 <= len(slots) <= 8):
            raise EngineNotReady("账号存档槽位快照格式无效，未切换本机槽位。")
        scope=self.storage.snapshot().get("scope_key")
        if isinstance(scope,str) and ":" in scope:
            owner=scope.rsplit(":",1)[0]
            titles=getattr(self,"_xianjing_titles",{})
            for row in slots:
                if not isinstance(row,dict) or type(row.get("index")) is not int or not 0<=row["index"]<=7:continue
                members=[row.get(k) for k in ("p1","p2") if isinstance(row.get(k),dict)]
                names={m.get("activity_name") or "仙晶任务" for m in members}
                title=next(iter(names)) if row.get("status")==1 and len(names)==1 else "仙晶任务"
                titles[owner+":"+str(row["index"])]=title
            self._xianjing_titles=titles
        return data

    def read_role_saves(self):
        """Read the real eight-slot summary; never enters or changes a save."""
        if not self.real_only:
            raise ValidationError("账号存档功能仅在独立真实产品中可用。")
        with self._lock:
            self._account_idle_locked("读取账号存档")
            self.require_play_session()
            return self._role_snapshot_locked()

    def switch_role_slot(self, slot):
        """Select an existing server-confirmed occupied slot for this account."""
        if not self.real_only:
            raise ValidationError("账号存档功能仅在独立真实产品中可用。")
        if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot <= 7:
            raise ValidationError("请选择 1–8 号存档槽。")
        from .accounts import AccountSwitchError
        with self._lock:
            self._account_idle_locked("切换存档")
            data = self._role_snapshot_locked()
            row = next((item for item in data["slots"] if item["index"] == slot), None)
            if row is None or row.get("status") != 1:
                raise ValidationError("服务器未确认该槽位已有可进入的角色，未切换本机存档；请刷新列表并以游戏内实际状态为准。")
            try:
                changed = self.accounts.set_slot(slot)
            except AccountSwitchError as exc:
                raise ValidationError(str(exc)) from exc
            if not changed["already_selected"]:
                self._query_state = None
                self._action_state = None
                self._boat_state = None
                self._market_state = None
                with self.farm._lock:
                    self.farm._state = None
                from .slot_display import slot_label
                self.storage.append_log("success", f"{ACCOUNT} · 已切换当前账号的角色存档为{slot_label(slot)}；仅更新本机选择，未发送游戏写入。", scope=self.storage.current_scope())
            data["active_slot"] = slot
            return {"already_selected": changed["already_selected"], "workbench": self.bootstrap(), "saves": data}

    def create_role_save(self, slot, role_id, confirm_create=False):
        """Create one role in a confirmed-empty slot, after explicit confirmation."""
        if not self.real_only:
            raise ValidationError("账号存档功能仅在独立真实产品中可用。")
        if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot <= 7:
            raise ValidationError("请选择 1–8 号空存档槽。")
        if isinstance(role_id, bool) or role_id not in (2001, 2002, 2003, 2004, 2005, 2006, 2007, 2008):
            raise ValidationError("请选择游戏支持的八种角色职业之一。")
        if confirm_create is not True:
            raise ValidationError("创建角色是真实写入，需要明确确认后才能发送；本次没有发送请求。")
        from .accounts import AccountSwitchError
        with self._lock:
            self._account_idle_locked("创建角色存档")
            before = self._role_snapshot_locked()
            row = next((item for item in before["slots"] if item["index"] == slot), None)
            if row is None or row.get("status") != 0:
                raise ValidationError("服务器当前没有把这个槽位列为空槽，已拒绝创建；不会覆盖已有角色。")
            core = (self.engine.app_dir / "lanyue_create_role.py").resolve()
            if not core.is_file():
                raise EngineNotReady("内置创建角色模块缺失，未发送创建请求。")
            cmd = [str(self.engine.python_exe), "-X", "utf8", "-u", str(core), "--slot", str(slot), "--role", str(role_id), "--confirm-create"]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=55, creationflags=flags, check=False)
            except (OSError, subprocess.TimeoutExpired):
                raise EngineNotReady("创建请求未获得确认，可能已发出也可能未创建；请刷新存档列表核对，不要立即重复创建。") from None
            lines = [line for line in proc.stdout.splitlines() if line.startswith("__ROLE_CREATE_STATE__")]
            created = None
            if proc.returncode == 0 and len(lines) == 1:
                try:
                    candidate = json.loads(lines[0][len("__ROLE_CREATE_STATE__"):])
                except (ValueError, TypeError):
                    candidate = None
                if isinstance(candidate, dict) and candidate.get("created") is True and candidate.get("slot") == slot and candidate.get("role_id") == role_id:
                    created = candidate
            if created is None:
                raise EngineNotReady("创建请求未获得确认，可能未创建也可能服务器已受理；请刷新存档列表核对，不要立即重复创建。")
            # Creation was acknowledged. Re-read the real list before moving
            # our local pointer, so a mismatch never reports a usable new save.
            try:
                after = self._role_snapshot_locked()
            except EngineNotReady:
                raise EngineNotReady("服务器已确认创建，但刷新列表失败；本机槽位尚未自动切换。请稍后刷新存档列表并手动选择新角色。") from None
            verified = next((item for item in after["slots"] if item["index"] == slot), None)
            if verified is None or verified.get("status") != 1:
                raise EngineNotReady("服务器返回创建成功，但刷新列表尚未确认新角色；本机槽位未自动切换，请稍后刷新核对。")
            previous_slot = after["active_slot"]
            try:
                changed = self.accounts.set_slot(slot)
            except AccountSwitchError:
                raise EngineNotReady("新角色已创建并由列表确认，但保存本机槽位选择失败；请在列表中选择新存档。") from None
            if not changed["already_selected"]:
                self._query_state = None
                self._action_state = None
                self._boat_state = None
                self._market_state = None
                with self.farm._lock:
                    self.farm._state = None
                from .slot_display import slot_label
                self.storage.append_log("success", f"{ACCOUNT} · 已在{slot_label(slot)} 创建 {created['role_name']}；列表确认已有角色，本机当前存档已切换到该槽。未自动进入副本或领取奖励。", scope=self.storage.current_scope())
            from .slot_display import slot_label
            self.storage.append_log("info", f"{ACCOUNT} · 建号前当前存档为{slot_label(previous_slot)}，建号后本机选择为{slot_label(slot)}。", scope=self.storage.current_scope())
            after["active_slot"] = slot
            return {"created": True, "slot": slot, "role_name": created["role_name"], "workbench": self.bootstrap(), "saves": after}

    def import_cookie_session(self, raw_cookie, slot=0):
        """Validate a pasted 4399 Cookie and install that real session."""
        if not self.real_only:
            raise ValidationError("真实账号登录仅在独立真实产品中可用。")
        from .login_center import LoginError
        try:
            return self.login_center.import_cookie(raw_cookie, slot)
        except LoginError as exc:
            raise ValidationError(str(exc)) from exc
        except Exception as exc:
            from .accounts import AccountSwitchError
            if isinstance(exc, AccountSwitchError):
                raise ValidationError(str(exc)) from exc
            raise ValidationError("保存或校验登录会话时发生异常，未报告成功。") from None

    def _login_request(self, operation, *args):
        from .accounts import AccountSwitchError
        from .login_center import LoginError
        if not self.real_only:
            raise ValidationError("真实账号登录仅在独立真实产品中可用。")
        try:
            return operation(*args)
        except LoginError as exc:
            raise ValidationError(str(exc)) from exc
        except AccountSwitchError as exc:
            raise ValidationError(str(exc)) from exc
        except Exception:
            raise ValidationError("账号登录处理出现异常，未保存新会话；请重试或取消。") from None

    def start_password_login(self, username, password, slot=0):
        return self._login_request(self.login_center.start_password_login, username, password, slot)

    def continue_password_login(self, challenge, captcha):
        return self._login_request(self.login_center.continue_password_login, challenge, captcha)

    def cancel_password_login(self, challenge):
        return self._login_request(self.login_center.cancel_password_login, challenge)

    def password_captcha_image(self, challenge):
        return self._login_request(self.login_center.captcha_image, challenge)

    def station_action(self,body):
        return station.request(self,body)

    def game_choice(self, body):
        """Manual single action tied to the last successful query, never a plan."""
        import time
        from .game_panels import send_once
        if (not self.real_only or not isinstance(body,dict)
                or set(body)!={'scope','request_id','index','confirmed','ack'}
                or type(body['index']) is not int or body['confirmed'] is not True
                or type(body['ack']) is not bool):
            raise ValidationError('请从当前名单中选择并确认一项操作。')
        with self._lock:
            self._account_idle_locked('提交本次操作')
            if self.login_center.busy:
                raise ConflictError('请先完成登录。')
            q=self._query_state or {}
            scope=self.accounts.active_scope()
            opts,expires=getattr(self,'_game_options',([],0))
            kind=q.get('id')
            if (not scope or scope!=self.storage.current_scope() or body['scope']!=scope or
                    scope!=q.get('scope') or q.get('request_id')!=body['request_id'] or
                    kind not in ('river_status','cup_status') or q.get('status')!='done'
                    or not 0<=body['index']<len(opts) or time.monotonic()>=expires
                    or q.get('choice_used')):
                raise ConflictError('账号、名单或有效期已变，请重新读取。')
            opt=opts[body['index']]
            if kind=='river_status':
                from .game_panels import river_open
                if not river_open():
                    raise ConflictError('不在报名时段，请在周末 12:00–15:00 重新读取。')
            if opt['type'] not in (('hire','escort','refresh','upgrade','free','spirit_buyer','reward','duo') if kind=='river_status' else ('guess',)):
                raise ValidationError('操作与查询不匹配。')
            previous=next((r for r in self.storage.snapshot().get('actions',[])
                           if r.get('action_id')==kind and r.get('owner')==scope.split(':')[0]),None)
            if previous and previous.get('status')=='unknown' and not body['ack']:
                raise ConflictError('上次提交结果未知。请先在游戏中核对，不能重复提交。')
            q['choice_used']=True
            q['choices']=[]
            self._game_options=([],0)
            token='manual-'+uuid.uuid4().hex
            rec=dict(id=token,action_id=kind,owner=scope.split(':')[0],scope=scope,status='running',
                     label=opt['label'],started_at=utc_now(),ended_at=None,submitted=False,
                     summary='正在核对提交条件。',facts=[],rows=[],note='',message='')
            self.storage.save_action(rec)
            ctx=_ActiveAction(record=rec,token=token)
            self._action_ctx=ctx
            self._action_state=rec
            q['choice_result']='正在重新核对最新状态，请勿重复操作。'
            job=dict(opt,kind=kind,scope=scope,confirmed=True)
        try:
            outcome=send_once(self.engine,job)
        except Exception:
            outcome='unknown'
        with self._lock:
            try:
                text={'done':'已核实提交记录，请重新读取最新状态。',
                      'changed':'条件不满足或状态已变化，未提交。请检查开放时间并重新读取。',
                      'unknown':'结果未知，请先到游戏内核对；不会自动重试。'}[outcome]
                rec.update(status='failed' if outcome=='changed' else outcome,ended_at=utc_now(),
                           summary=text,submitted=outcome!='changed')
                q['choice_result']=opt['label']+' · '+text
                self.storage.save_action(rec)
                self.storage.append_log('info' if outcome=='done' else 'warn',action_log_label(kind,opt['label'])+' · '+q['choice_result'],token, scope=scope,task_kind="other" if outcome=="done" else "failed")
            finally:
                self._action_ctx=None
        return self.bootstrap()


    def start_query(self, query_id, *, expected_scope=None, area=None):
        if area is not None and (query_id!='cup_status' or type(area) is not int or not 0<=area<=16):
            raise ValidationError('请选择分擂台 1–16 区或总擂台。')
        if not isinstance(query_id, str):
            raise ValidationError("请指定要执行的原版只读查询。")
        with self._lock:
            if self._active_public_locked() is not None:
                raise ConflictError("任务正在执行，暂时不能开始只读查询。")
            if self._query_ctx is not None:
                raise ConflictError("已有一项只读查询正在执行，请等待完成或先停止。")
            if self._action_ctx is not None:
                raise ConflictError("受控领奖正在执行，请等待结束或先停止后再查询。")
            if self._boat_ctx is not None or getattr(self, "_inventory_ctx", None) is not None:
                raise ConflictError("逐项兑换正在执行，请等待结束或先停止后再查询。")
            if getattr(self, "_market_ctx", None) is not None:
                raise ConflictError("受控黑市操作正在执行，请等待结束或先停止后再查询。")
            if getattr(self, "_manhuang_ctx", None) is not None:
                raise ConflictError("多人蛮荒组队正在执行，请等待结束或先停止后再操作。")
            if self.farm.active:
                raise ConflictError("主线刷图正在执行，请等待结束或先停止后再查询。")
            if self.login_center.busy:
                raise ConflictError("账号登录验证正在进行，请先完成或取消登录。")
            status = self._engine_status()
            item = next((row for row in status.get("read_only_tools", []) if row.get("id") == query_id), None)
            if item is None:
                raise ValidationError("未知的只读查询。")
            if not item.get("available"):
                raise EngineNotReady(item.get("issue") or "内置引擎缺少这次查询需要的脚本。")
            if not item.get("local_only"):
                self.require_play_session()
                if expected_scope is not None and (not isinstance(expected_scope, str) or not expected_scope or self.accounts.active_scope() != expected_scope
                                                   or self.storage.current_scope() != expected_scope):
                    raise ConflictError("当前账号或存档已变化，请刷新。")
                if not status.get("ready"):
                    reason = "；".join(status.get("issues") or []) or "尚未就绪"
                    raise EngineNotReady(f"真实查询环境尚未就绪：{reason}")
            token = f"query-{uuid.uuid4().hex[:12]}"
            record = {
                "id": query_id, "request_id": token,
                "label": item["label"],
                "status": "running",
                "started_at": utc_now(),
                "ended_at": None,
                "mode": "legacy_read_only",
                "local_only": bool(item.get("local_only")),
                "summary": "正在通过内置引擎查询，请稍候…",
                "facts": [],
                "rows": [],
                "truncated": False,
                "note": "",
                "message": "",
                "scope": self.storage.current_scope(),
            }
            if query_id=='cup_status':
                record['area']=1 if area is None else area
            self._game_options=([],0)
            self._station_options=([],0)
            ctx = _ActiveQuery(record=record, token=token)
            self._query_ctx = ctx
            self._query_state = record
            if item.get("local_only"):
                self.storage.append_log("info", f"{query_log_label(record['id'],record['label'])} · 开始本地日程读取：{item['label']}。不登录账号或发送游戏请求。", token, scope=record["scope"])
            else:
                self.storage.append_log("info", f"{query_log_label(record['id'],record['label'])} · 开始只读查询：{item['label']}。仅调用内置只读适配器。", token, scope=record["scope"])
            worker = threading.Thread(
                target=self._run_query_worker,
                args=(ctx,),
                name=f"lanyue-{token}",
                daemon=True,
            )
            ctx.thread = worker
            worker.start()
        return self.bootstrap()

    def _run_query_worker(self, ctx):
        record = ctx.record
        result = None
        error = None
        try:
            result = self.query_runner.run(record["id"], ctx.token, ctx.cancel,**({"area":record["area"]} if "area" in record else {}))
            if result and "station" in result:
                if (record["id"] not in station.TOOLS or result.get("station_scope")!=record["scope"]
                        or record["scope"]!=self.accounts.active_scope() or record["scope"]!=self.storage.current_scope()):
                    raise ReadOnlyQueryError("读取期间账号或存档变化，未采用本次结果。")
            if result and record["id"] in ("river_status","boss_status","cup_status"):
                if (result.get('panel_scope')!=record.get('scope') or result.get('area')!=record.get('area')
                        or self.accounts.active_scope()!=record.get('scope')):
                    raise ReadOnlyQueryError("账号、槽位或分区不一致，未采用结果。")
        except ReadOnlyQueryError as exc:
            error = str(exc)
        except Exception as exc:
            # 不把可能含原账号上下文的异常文本直接交给前端或写入日志。
            error = f"只读查询适配器异常（{type(exc).__name__}），未返回原始输出。"
        with self._lock:
            record["ended_at"] = utc_now()
            if ctx.cancel.is_set():
                record.update(status="stopped", summary="查询已手动停止。", facts=[], rows=[], truncated=False, message="原查询进程已结束；本次未重试。")
                self.storage.append_log("warn", f"{query_log_label(record['id'],record['label'])} · 已停止：{record['label']}。", ctx.token, scope=record["scope"],task_kind="pending")
            elif (record["id"] == "main_stage_status" and result and record.get("scope")
                  and not record["scope"].endswith(":" + str(result.get("structured", {}).get("slot")))):
                record.update(status="failed", summary="存档不一致，未采用本次结果。", facts=[], rows=[])
                self.storage.append_log("warn", f"{query_log_label(record['id'],record['label'])} · 未完成：{record['label']}｜{record['summary']}", ctx.token, scope=record["scope"],task_kind="failed")
            elif error is not None or result is None:
                record.update(status="failed", summary="本次查询未取得结果。", facts=[], rows=[], truncated=False, message=redact_text(error or "原查询未返回结果。", 240))
                self.storage.append_log("warn", f"{query_log_label(record['id'],record['label'])} · 未完成：{record['label']}｜{record['message']}", ctx.token, scope=record["scope"],task_kind="failed")
            else:
                record.update(status="done", summary=result["summary"], facts=result["facts"], rows=result["rows"], truncated=result.get("truncated", False), note=result["note"], message="")
                if "station" in result:
                    station.attach(self,record,result)
                if record['id'] in ('river_status','cup_status'):
                    import time
                    options=result['choices']
                    if record['id']=='river_status' and any(o['type']=='escort' and 'alternate' not in o for o in options):
                        base=next(o for o in options if o['type']=='escort')
                        for profile in self.accounts.public().get('profiles',[]):
                            if not profile['active']:
                                options.append(dict(base,type='duo',peer=profile['id'],slot=profile['slot'],
                                    label='双账号免费护航 · 与 '+profile['label']+'（高战力发船）'))
                    self._game_options=(options,time.monotonic()+180)
                    record['choices']=[c['label'] for c in options]
                    last=next((r for r in self.storage.snapshot().get('actions',[])
                               if r.get('action_id')==record['id'] and r.get('owner')==record['scope'].split(':')[0]),None)
                    record['previous_unknown']=bool(last and last.get('status')=='unknown')
                if record["id"] == "main_stage_status" and record.get("scope"):
                    if result.get("first_groups"):
                        record["first_groups"]=copy.deepcopy(result["first_groups"])
                    if result.get("first_states"):
                        record["first_states"]=copy.deepcopy(result["first_states"])
                    if result.get("record_states"):
                        record["record_states"]=copy.deepcopy(result["record_states"])
                    # Only normalized stage counts. Do not publish the raw account response.
                    record["passes"] = {str(row["mid"]):row["passNum"]
                                        for row in result.get("structured", {}).get("stages", [])}
                if record["id"] == "main_stage_status" and "manhuang" in result:
                    scope = record.get("scope")
                    slot = result["structured"]["slot"]
                    if scope and scope == self.storage.current_scope() and scope.endswith(f":{slot}"):
                        record["manhuang"] = list(result["manhuang"])
                        record["mh_extra"] = copy.deepcopy(result.get("mh_extra"))
                if record["id"] == "main_stage_status" and "halo" in result:
                    record["halo"] = copy.deepcopy(result["halo"])
                if record["id"] == "time_energy_exchange" and "boat" in result:
                    record["boat"] = dict(result["boat"], scope=self.storage.current_scope(),
                                          snapshot=uuid.uuid4().hex, saved=None)
                if record["id"] == "time_crystal" and isinstance(result.get("crystal"), dict):
                    record["crystal"] = copy.deepcopy(result["crystal"])
                if record["id"] == "rebirth_trial" and isinstance(result.get("rebirth"),dict):
                    record["rebirth"]=copy.deepcopy(result["rebirth"])
                if record["id"] == "bag_warehouse" and isinstance(result.get("inventory_sale"), dict):
                    record["inventory_sale"] = copy.deepcopy(result["inventory_sale"])
                if record["id"] == "black_market_status" and isinstance(result.get("market"), dict):
                    record["market"] = copy.deepcopy(result["market"])
                    # Bind the read-only quote to this account/slot without
                    # exposing account credentials or widening the runner view.
                    scope = self.storage.current_scope()
                    if scope:
                        record["market"]["scope"] = scope
                self.storage.append_log("success", f"{query_log_label(record['id'],record['label'])} · 已完成：{record['label']}｜{record['summary']}", ctx.token, scope=record["scope"])
            if self._query_ctx is ctx:
                self._query_ctx = None

    def save_boat_notes(self, body):
        # This isolated notebook is never read by the execution engine.
        from .boat_notes import store_notes
        with self._lock:
            if getattr(self, "_boat_ctx", None) is not None:
                raise ConflictError("逐项兑换正在处理，暂时不能改写本地预算；请等本批结束并重新只读核对。")
            if getattr(self, "_market_ctx", None) is not None:
                raise ConflictError("受控黑市操作正在处理，暂时不能改写本地预算；请等结束并重新核对。")
            if getattr(self, "_manhuang_ctx", None) is not None:
                raise ConflictError("多人蛮荒组队正在执行，请等待结束或先停止后再操作。")
            query = self._query_state or {}
            boat = query.get("boat") or {}
            if (query.get("status") != "done" or query.get("id") != "time_energy_exchange"
                    or not boat.get("scope") or boat["scope"] != self.storage.current_scope()
                    or self.accounts.active_scope() != boat["scope"] or query.get("scope") != boat["scope"]
                    or body.get("snapshot") != boat.get("snapshot")):
                raise ConflictError("账号、存档或查询结果已变化，请重新核对。")
            try:
                saved = store_notes(self.storage.root, boat, body)
            except (ValueError, OSError) as exc:
                raise ValidationError("预算或选项不符合当前快照，或无法写入本地文件。") from exc
            boat["saved"] = saved
            boat.pop("stale", None)
            return {"saved": copy.deepcopy(saved)}

    def stop_query(self, *, request_id=None):
        with self._lock:
            ctx = self._query_ctx
            if ctx and request_id is not None and ctx.token != request_id:
                raise ConflictError("查询批次已变化，请刷新。")
        if ctx is None:
            return self.bootstrap()
        ctx.cancel.set()
        self.query_runner.stop(ctx.token)
        worker = ctx.thread
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=3.5)
        return self.bootstrap()

    def start_action(self, action_id, acknowledge_unknown=False, vote=None):
        """Start the single audited write action; never retried automatically."""

        if not isinstance(action_id, str):
            raise ValidationError("请指定要执行的受控领奖动作。")
        with self._lock:
            if self._active_public_locked() is not None:
                raise ConflictError("任务正在执行，暂时不能开始受控领奖。")
            if self._query_ctx is not None:
                raise ConflictError("只读查询正在执行，请等待完成或先停止后再开始受控领奖。")
            if self._action_ctx is not None:
                raise ConflictError("已有一项受控领奖正在处理，请勿重复提交。")
            if self._boat_ctx is not None or getattr(self, "_inventory_ctx", None) is not None:
                raise ConflictError("逐项兑换正在执行，请等待结束或先停止。")
            if getattr(self, "_market_ctx", None) is not None:
                raise ConflictError("受控黑市操作正在执行，请等待结束或先停止。")
            if getattr(self, "_manhuang_ctx", None) is not None:
                raise ConflictError("多人蛮荒组队正在执行，请等待结束或先停止后再操作。")
            if self.farm.active:
                raise ConflictError("主线刷图正在执行，请等待结束或先停止后再开始受控领奖。")
            if self.login_center.busy:
                raise ConflictError("账号登录验证正在进行，请先完成或取消登录。")
            status = self._engine_status()
            if not status.get("ready"):
                reason = "；".join(status.get("issues") or []) or "尚未就绪"
                raise EngineNotReady(f"真实执行环境尚未就绪：{reason}")
            vote_job=None
            if action_id=="rebirth_vote":
                q=self._query_state or {};sc=self.accounts.active_scope()
                p=(q.get("rebirth") or {}).get("vote") or {}
                if (not isinstance(vote,dict) or vote.get("confirmed") is not True
                        or not sc or q.get("scope")!=sc or self.storage.current_scope()!=sc
                        or q.get("id")!="rebirth_trial" or q.get("status")!="done"
                        or q.get("request_id")!=vote.get("request_id") or p.get("status")!="ready"
                        or p.get("period")!=vote.get("period") or p.get("fingerprint")!=vote.get("fingerprint")):
                    raise ConflictError("请重新读取当前存档的投票资格并明确确认")
                window=self._event_windows().get("RUN_REBIRTH_TRIAL") or {}
                if window.get("challenge_state")!="open" or str(window.get("id"))!=str(p["period"]):
                    raise ConflictError("当前轮回投票窗口已关闭或期次变化")
                selection=vote.get("selection");names=p.get("names");maximum=p.get("max")
                if (not isinstance(selection,list) or not isinstance(names,list) or type(maximum) is not int
                        or not 1<=len(selection)<=maximum or any(type(i) is not int or not 0<=i<len(names) for i in selection)
                        or len(set(selection))!=len(selection)):
                    raise ValidationError("请选择有效且不重复的妖王")
                vote_job={"period":p["period"],"fingerprint":p["fingerprint"],"selection":list(selection),
                          "slot":int(sc.rsplit(":",1)[-1])}
                item=next((r for r in self.action_runner.definitions(status,include_vote=True) if r["id"]==action_id),None)
            else:
                if vote is not None:raise ValidationError("投票资料与受控动作不匹配")
                item = next((row for row in status.get("controlled_actions", []) if row.get("id") == action_id), None)
            if item is None:
                raise ValidationError("未知的受控领奖动作，未启动。")
            if not item.get("available"):
                raise EngineNotReady(item.get("issue") or "内置引擎缺少这次受控领奖所需的文件。")
            previous = self.storage.snapshot().get("actions") or []
            if vote_job:
                latest=next((row for row in previous if row.get("action_id")==action_id and
                             row.get("scope")==sc and row.get("period")==vote_job["period"] and
                             row.get("status") in ("unknown","done")),None)
                if latest is not None:raise ConflictError("本期投票已提交或结果未知，请在游戏内核对，不重复投票")
            else:
                latest = next((row for row in previous if row.get("action_id") == action_id), None)
            if latest is not None and latest.get("status") == "unknown" and acknowledge_unknown is not True:
                if action_id == "rebirth_reward":
                    where = "轮回试炼阶段奖励标记与点券/元宝余额"
                elif action_id == "wish_prev_reward":
                    where = "上期许愿记录是否出现 reward 结算标记、上期资格与点券/元宝余额"
                else:
                    where = "领取天数与点券/元宝余额"
                raise ConflictError(f"上一次受控领奖的结果仍未知。请先核对游戏内{where}，再明确确认是否重新尝试。")
            token = f"act-{uuid.uuid4().hex[:12]}"
            record = {
                "id": token,
                "action_id": action_id,
                "label": item["label"],
                "status": "running",
                "mode": "legacy_controlled_action",
                "scope": self.storage.current_scope(),
                "started_at": utc_now(),
                "ended_at": None,
                "summary": "正在启动受控领奖，尚未发送提交请求。",
                "facts": [],
                "rows": [],
                "note": "",
                "message": "",
                "submitted": False,
                "acknowledged_unknown": bool(latest is not None and latest.get("status") == "unknown" and acknowledge_unknown is True),
            }
            if vote_job:
                record.update(scope=sc,period=vote_job["period"],summary="正在核对投票资格，尚未提交。")
                self._query_state=None
            ctx = _ActiveAction(record=record, token=token, vote=vote_job)
            self._action_ctx = ctx
            self._action_state = record
            self.storage.save_action(record)
            self.storage.append_log("warn", f"{action_log_label(action_id,item['label'])} · 开始准备单次领奖：{item['label']}。只有到达提交边界才会发送一次请求。", token, scope=record["scope"])
            worker = threading.Thread(
                target=self._run_action_worker,
                args=(ctx,),
                name=f"lanyue-{token}",
                daemon=True,
            )
            ctx.thread = worker
            worker.start()
        return self.bootstrap()

    def _run_action_worker(self, ctx):
        record = ctx.record
        tag = action_log_label(record["action_id"],record["label"])
        outcome = {}

        def emit(event):
            if not isinstance(event, dict):
                return
            kind = event.get("type")
            with self._lock:
                if kind == "log":
                    text = redact_text(event.get("text") or "", 1800).strip()
                    if text:
                        self.storage.append_log("info", f"{tag} · {text}", record["id"])
                elif kind == "stage":
                    stage = event.get("stage")
                    if stage == "connecting":
                        record.update(status="running", summary="正在连接内置引擎账号，尚未提交。")
                        self.storage.append_log("info", f"{tag} · 正在连接账号，读取领奖前状态。", record["id"])
                    elif stage == "checking":
                        if record["action_id"] == "rebirth_vote":
                            checking_summary = "正在核对官方候选、期次和投票资格；尚未提交。"
                        elif record["action_id"] == "rebirth_reward":
                            checking_summary = "正在核对活动窗口、当前层数、奖励标记与余额；尚未提交。"
                        elif record["action_id"] == "wish_prev_reward":
                            checking_summary = "正在核对许愿期次、上期资格、结算预览与余额；尚未提交。"
                        else:
                            checking_summary = "正在核对领取记录、奖励档位与余额；尚未提交。"
                        record.update(status="running", summary=checking_summary)
                        self.storage.append_log("info", f"{tag} · 正在核对领取前状态；尚未提交。", record["id"])
                    elif stage == "submitting":
                        record.update(status="submitting", submitted=True, summary="已到达提交边界：只发送一次投票请求，请勿重复操作。" if ctx.vote else "已到达提交边界：只发送一次领奖请求，请勿重复操作。")
                        self.storage.append_log("warn", f"{tag} · 已到达提交边界：只允许发送一次领奖请求。", record["id"])
                    elif stage == "verifying":
                        if record["action_id"] == "rebirth_vote":
                            verify_summary = "正在回读投票标记、票数与余额。"
                        elif record["action_id"] == "rebirth_reward":
                            verify_summary = "领奖请求已有回包，正在核对阶段标记、活动期次与钱包。"
                        elif record["action_id"] == "wish_prev_reward":
                            verify_summary = "上期结算已有回包，正在核对 reward 记录、期次与钱包。"
                        else:
                            verify_summary = "领奖请求已有回包，正在核对天数、到账与钱包。"
                        record.update(status="verifying", summary=verify_summary)
                        self.storage.append_log("info", f"{tag} · 已有回包，正在核对领取结果。", record["id"])
                    else:
                        return
                    self.storage.save_action(record)

        try:
            outcome = self.action_runner.run(record["action_id"], ctx.token, emit, ctx.cancel, **({"vote":ctx.vote} if ctx.vote else {})) or {}
        except Exception as exc:
            outcome = {
                "terminal": {"type": "error", "message": f"受控领奖适配器异常（{type(exc).__name__}）。"},
                "submitted": bool(record.get("submitted")),
                "cancelled": ctx.cancel.is_set(),
                "timed_out": False,
            }
        with self._lock:
            record["ended_at"] = utc_now()
            record["submitted"] = bool(outcome.get("submitted") or record.get("submitted"))
            terminal = outcome.get("terminal") if isinstance(outcome.get("terminal"), dict) else None
            terminal_kind = terminal.get("type") if terminal else None
            terminal_status = terminal.get("status") if terminal else None
            if terminal_kind == "result" and terminal_status in ("done", "skipped"):
                record.update(status=terminal_status)
                record["summary"] = redact_text(terminal.get("summary") or "", 220)
                record["facts"] = copy.deepcopy(terminal.get("facts") or [])[:12]
                record["rows"] = []
                record["note"] = redact_text(terminal.get("note") or "", 260)
                record["message"] = ""
                if terminal_status == "done":
                    facts = "；".join(redact_text(f"{row['label']}：{row['value']}", 200)
                                     for row in record["facts"] if isinstance(row, dict)
                                     and isinstance(row.get("label"),str) and isinstance(row.get("value"),(str,int)))
                    self.storage.append_log("success", f"{tag} · 已完成：{record['label']}｜{record['summary']}" +
                                            (f"｜{facts}" if facts else ""), record["id"])
                else:
                    self.storage.append_log("info", f"{tag} · 本次无需领取：{record['label']}｜{record['summary']}", record["id"], task_kind="skipped")
            elif record["submitted"]:
                # Once the request boundary was crossed, an error or process
                # termination cannot prove that the server did not apply it.
                if terminal_kind == "error":
                    detail = redact_text(terminal.get("message") or "", 240)
                elif outcome.get("timed_out"):
                    detail = "等待复核结果超时，原受控领奖进程已结束。"
                elif outcome.get("cancelled"):
                    detail = "已请求停止，但请求已到达提交边界。"
                elif terminal_kind == "result":
                    detail = "原脚本返回了无法确认的领奖结果。"
                else:
                    detail = "受控领奖进程在返回可确认结果前结束。"
                if record["action_id"] == "rebirth_vote":
                    verify_where = "轮回试炼投票标记和票数"
                elif record["action_id"] == "rebirth_reward":
                    verify_where = "轮回试炼当前层数、阶段奖励标记与点券/元宝余额"
                elif record["action_id"] == "wish_prev_reward":
                    verify_where = "上期许愿记录是否出现 reward 标记、上期资格与点券/元宝余额"
                else:
                    verify_where = "领取天数与点券/元宝余额"
                record.update(
                    status="unknown",
                    summary="已到达提交边界，但未取得可确认的完成结果。",
                    facts=[], rows=[], note="",
                    message=redact_text(detail + f" 请先在游戏内核对{verify_where}；结果未知时不要连续重试。", 420),
                )
                self.storage.append_log("error", f"{tag} · 结果未知：{record['label']}｜{detail} 不会自动重发。", record["id"], task_kind="failed")
            elif outcome.get("cancelled"):
                record.update(status="stopped", summary="已取消，未到达提交边界。", facts=[], rows=[], note="本次没有发送投票请求。" if ctx.vote else "本次没有发送领奖请求。", message="")
                self.storage.append_log("warn", f"{tag} · 已取消，未提交：{record['label']}。", record["id"], task_kind="pending")
            else:
                if terminal_kind == "error":
                    detail = redact_text(terminal.get("message") or "领取前核对未通过。", 280)
                elif outcome.get("timed_out"):
                    detail = "领取前核对超时，原受控领奖进程已结束。"
                else:
                    detail = "受控领奖适配器未返回可确认的领奖结果。"
                record.update(status="failed", summary="投票前核对未通过，未发送投票请求。" if ctx.vote else "领取前核对未通过，未发送领奖请求。", facts=[], rows=[], note="", message=detail)
                self.storage.append_log("warn", f"{tag} · 未提交：{record['label']}｜{detail}", record["id"], task_kind="failed")
            self.storage.save_action(record)
            self._action_state = record
            if self._action_ctx is ctx:
                self._action_ctx = None

    def start_boat_execution(self, body):
        """Arm one already-priced batch; final submission is per explicit click."""
        if not isinstance(body, dict):
            raise ValidationError("逐项兑换确认内容格式不正确。")
        fields = {"scope", "snapshot", "steps", "spent", "budget", "remaining", "acknowledge_unknown", "mode", "counts"}
        if set(body) - fields:
            raise ValidationError("逐项兑换确认内容包含未知字段。")
        mode = body.get("mode", "exchange")
        if mode not in ("exchange", "exchange_run"):
            raise ValidationError("不支持的时光之舟执行方式。")
        play = mode == "exchange_run"
        if not self.boat_live_enabled:
            raise ValidationError("真实逐项兑换已在环境变量中关闭；本次没有启动或发送请求。")
        if not self.real_only:
            raise ValidationError("逐项兑换仅在独立真实产品中可用。")
        ack = body.get("acknowledge_unknown", False)
        if type(ack) is not bool:
            raise ValidationError("上一次结果未知的确认标记无效。")
        with self._lock:
            self._account_idle_locked("开始逐项兑换")
            if self._boat_ctx is not None or getattr(self, "_inventory_ctx", None) is not None:
                raise ConflictError("已有一批逐项兑换正在处理，请勿重复提交。")
            status = self._engine_status()
            if not status.get("ready"):
                reason = "；".join(status.get("issues") or []) or "尚未就绪"
                raise EngineNotReady(f"真实执行环境尚未就绪：{reason}")
            if play:
                available, issue = self.boat_runner.available(status, mode)
            else:
                available, issue = self.boat_runner.available(status)
            if not available:
                raise EngineNotReady(issue or "逐项兑换工作进程不可用。")
            query = self._query_state or {}
            boat = query.get("boat")
            if query.get("status") != "done" or query.get("id") != "time_energy_exchange" or not isinstance(boat, dict):
                raise ConflictError("请先读取当前存档的时光之舟。")
            source = boat
            direct = "counts" in body
            if direct:
                from .boat_notes import _check
                scope = boat.get("scope")
                if (boat.get("stale") or not scope or self.accounts.active_scope() != scope
                        or scope != self.storage.current_scope() or query.get("scope") != scope
                        or "budget" in body or type(body.get("spent")) is not int):
                    raise ConflictError("本次读取已失效，请刷新时光之舟。")
                try:
                    # The worker may consume only the exact amount for this click.
                    boat = dict(boat, saved=_check(boat, body["spent"], body["counts"]))
                except (ValueError, TypeError, KeyError):
                    raise ValidationError("请核对时光能量、可补次数和本次消耗。") from None
            elif not boat.get("saved") or boat.get("stale"):
                raise ConflictError("没有有效的逐项预算：请刷新时光之舟并重新选择次数。")
            previous = self.storage.snapshot().get("boat_executions") or []
            latest = previous[0] if previous else None
            if latest is not None and latest.get("status") == "unknown" and not ack:
                raise ConflictError("上一次逐项兑换结果仍未知。请先到游戏核对时光能量、各项目周次数与今日消耗；核对后再明确确认是否重新读取和尝试，不要连续提交。")
            try:
                from engine.core import boat_batch as _batch
            except ImportError:
                import boat_batch as _batch
            try:
                summary = _batch.authorization_summary(boat)
            except (ValueError, KeyError, TypeError) as exc:
                raise ConflictError("兑换信息已变化，请刷新：" + str(exc)) from None
            expected = {"scope": summary["scope"], "snapshot": summary["snapshot"], "steps": summary["steps"],
                        "spent": summary["spent"], "budget": summary["budget"], "remaining": summary["remaining"]}
            if direct:
                expected.pop("budget")
            for name, value in expected.items():
                if type(body.get(name)) is not type(value) or body.get(name) != value:
                    raise ConflictError("已确认的兑换明细与当前读取不一致，请重新打开确认面板。")
            if play and (len(summary["projects"]) != 1
                         or type(summary["projects"][0].get("count")) is not int
                         or not 1 <= summary["projects"][0]["count"] <= 15):
                raise ValidationError("兑换并执行每次只支持一个项目、1～15 轮；请调整次数。多项目请分别确认执行，或仅兑换次数。")
            ctx_boat = copy.deepcopy(boat)
            if not direct:
                from .boat_notes import consume_notes
                try:
                    consume_notes(self.storage.root, summary["scope"])
                except OSError as exc:
                    raise ConflictError("无法作废旧预算，未启动兑换。") from exc
            source.update(saved=None, stale=True)
            token = f"boat-{uuid.uuid4().hex[:12]}"
            record = {
                "id": token, "kind": "boat_exchange", "status": "checking",
                "started_at": utc_now(), "ended_at": None,
                "mode": mode, "executed": 0,
                "scope": summary["scope"], "snapshot": summary["snapshot"],
                "summary": (f"已确认 {summary['steps']} 轮兑换并执行，预计消耗 {summary['spent']} 点时光能量；正在启动隔离进程，尚未提交。"
                            if play else f"已确认 {summary['steps']} 笔，预计消耗 {summary['spent']} 点时光能量；正在启动隔离进程，尚未提交。"),
                "facts": [
                    {"label": "确认笔数", "value": f"{summary['steps']} 笔"},
                    {"label": "预计消耗", "value": f"{summary['spent']} 点"},
                    {"label": "读时余额 / 预计剩余", "value": f"{summary['remaining'] + summary['spent']} → {summary['remaining']} 点"},
                ],
                "rows": copy.deepcopy(summary["projects"]), "note": "",
                "message": "", "submitted": False, "attempted": False,
                "confirmed": 0, "spent": 0, "remaining": None,
                "acknowledged_unknown": bool(latest is not None and latest.get("status") == "unknown" and ack),
            }
            ctx = _ActiveAction(record=record, token=token)
            ctx.boat = ctx_boat
            ctx.authorized = copy.deepcopy(summary)
            ctx.mode = mode
            self._boat_ctx = ctx
            self._boat_state = record
            self.storage.save_boat_execution(record)
            if play:
                self.storage.append_log("warn", f"{BOAT_PATH} · 已明确确认 {summary['steps']} 轮兑换并执行，预计消耗 {summary['spent']} 点。启动隔离进程；不会自动重发。", token)
            else:
                self.storage.append_log("warn", f"{BOAT_PATH} · 逐项兑换 · 已明确确认 {summary['steps']} 笔、预计消耗 {summary['spent']} 点。启动隔离进程；兑换不会自动重发。", token)
            worker = threading.Thread(target=self._run_boat_worker, args=(ctx,), name=f"lanyue-{token}", daemon=True)
            ctx.thread = worker
            worker.start()
        return self.bootstrap()

    def _run_boat_worker(self, ctx):
        record, boat = ctx.record, ctx.boat
        play = getattr(ctx, "mode", "exchange") == "exchange_run"
        tag = BOAT_PATH if play else BOAT_PATH+" · 逐项兑换"
        outcome = {}

        def emit(event):
            if not isinstance(event, dict):
                return
            kind = event.get("type")
            with self._lock:
                if kind == "log":
                    text = redact_text(event.get("text") or "", 1800).strip()
                    if text:
                        self.storage.append_log("info", f"{tag} · {text}", record["id"])
                    return
                if kind != "stage":
                    return
                stage = event.get("stage")
                if stage == "connecting":
                    record.update(status="checking", summary=("正在连接已绑定账号，准备兑换并执行；尚未提交。" if play else "正在连接已绑定账号，尚未提交。"))
                elif stage == "checking":
                    record.update(status="checking", summary=("正在核对当前存档、原配置与已确认项目；尚未提交。" if play else "正在核对当前存档与已确认明细，尚未提交。"))
                elif stage == "submitting":
                    first = not record.get("submitted")
                    record.update(status="submitting", submitted=True, attempted=True,
                                  summary=("已到达提交边界：正在逐轮兑换 1 次并按本机原配置执行，未自动重发；核对完成前请勿重复操作。" if play else "已到达提交边界：正在逐笔执行已确认的时光能量兑换；核对完成前请勿重复操作。"))
                    if first:
                        self.storage.append_log("warn", f"{tag} · 已到达提交边界；仅使用明确批准的次数，不重试。", record["id"])
                elif stage == "verifying":
                    record.update(status="verifying", summary=("兑换已有回包，正在核对余额与次数，并等待本轮副本执行返回。" if play else "该项目已有回包，正在核对时光能量、项目周次数、今日次数与钱包。"))
                else:
                    return
                self._boat_state = record
                self.storage.save_boat_execution(record)

        try:
            outcome = self.boat_runner.run(ctx.token, {"slot": int(boat["scope"].split(":")[-1]), "scope": boat["scope"], "boat": boat, "mode": getattr(ctx, "mode", "exchange")}, emit, ctx.cancel) or {}
        except Exception as exc:
            outcome = {"terminal": {"type": "error", "status": "unknown" if record.get("attempted") else "failed",
                                    "message": f"{'兑换并执行' if play else '逐项兑换'}适配器异常（{type(exc).__name__}）。"},
                       "attempted": bool(record.get("attempted")), "cancelled": ctx.cancel.is_set(), "timed_out": False}
        with self._lock:
            tried = bool(outcome.get("attempted") or record.get("attempted") or record.get("submitted"))
            record["ended_at"] = utc_now()
            record["attempted"] = tried
            record["submitted"] = tried
            terminal = outcome.get("terminal") if isinstance(outcome.get("terminal"), dict) else None
            terminal_kind = terminal.get("type") if terminal else None
            if terminal_kind == "result" and terminal.get("status") == "done" and tried:
                done, spent, left = terminal.get("confirmed"), terminal.get("spent"), terminal.get("remaining")
                approved = ctx.authorized
                if (all(type(value) is int for value in (done, spent, left))
                        and (done, spent, left) == (approved["steps"], approved["spent"], approved["remaining"])
                        and (not play or terminal.get("executed") == done)):
                    executed = done if play else 0
                    if play:
                        record.update(status="done", confirmed=done, executed=executed, spent=spent, remaining=left,
                                      summary=f"已执行并核对 {done} 轮：每轮兑换 1 次、使用 1 次，共消耗 {spent} 点时光能量。",
                                      facts=[
                                          {"label": "完成轮次", "value": f"{done} 轮"},
                                          {"label": "逐轮兑换", "value": f"{done} 次"},
                                          {"label": "消耗时光能量", "value": f"{spent} 点"},
                                          {"label": "读取到的剩余能量", "value": f"{left} 点"},
                                      ], rows=copy.deepcopy(approved["projects"]),
                                      note="复用已有工具箱的兑换与副本执行路径，每轮兑换 1 次后按本机原配置执行 1 次，并核对次数回读。实际奖励与到账以游戏内为准；中途异常不会自动重发。", message="")
                        self.storage.append_log("success", f"{BOAT_PATH} · 已完成并核对 {done} 轮兑换与执行，消耗 {spent} 点时光能量。", record["id"])
                    else:
                        record.update(status="done", confirmed=done, executed=getattr(ctx, "executed", 0), spent=spent, remaining=left,
                                      summary=f"已逐笔核对 {done} 笔兑换的状态变化，共消耗 {spent} 点时光能量。",
                                      facts=[
                                          {"label": "确认完成", "value": f"{done} 笔"},
                                          {"label": "消耗时光能量", "value": f"{spent} 点"},
                                          {"label": "逐笔回读余额", "value": f"{left} 点"},
                                          {"label": "钱包复核", "value": "点券与元宝未变"},
                                      ], rows=copy.deepcopy(approved["projects"]),
                                      note="逐笔调用游戏原有兑换路径，提交前后核对余额、周次数与今日次数；不双倍、不点券补买、不自动重发。实际资源以游戏内为准。", message="")
                        self.storage.append_log("success", f"{BOAT_PATH} · 逐项兑换 · 已逐笔核对完成 {done} 笔，消耗 {spent} 点时光能量。", record["id"])
                else:
                    terminal_kind = "invalid_result"
            if record["status"] != "done" and tried:
                if terminal_kind == "error":
                    detail = redact_text(terminal.get("message") or "", 260)
                elif outcome.get("timed_out"):
                    detail = ("等待副本执行与逐轮核对超时，原隔离工作进程已结束。" if play else "等待逐笔核对超时，原隔离工作进程已结束。")
                elif outcome.get("cancelled"):
                    detail = "已请求停止，但之前已经到达过提交边界。"
                else:
                    detail = "工作进程未返回可确认的完整核对结果。"
                record.update(status="unknown", summary="已到达提交边界，但未取得整批完成确认。",
                              facts=[], rows=[], note="",
                              message=redact_text(detail + (" 可能已有部分兑换或副本执行成功。请先到游戏核对时光能量、各项目周次数、今日消耗及副本奖励；结果未知时不要连续重试。" if play else " 可能已有部分项目兑换成功。请先到游戏核对时光能量、各项目周次数与今日消耗；结果未知时不要连续重试。"), 440))
                self.storage.append_log("error", f"{tag} · 结果未完全确认：{detail} 不会自动重发。", record["id"], task_kind="failed")
            elif record["status"] != "done" and outcome.get("cancelled"):
                record.update(status="stopped", summary="已取消，未到达提交边界。", facts=[], rows=[], note="本次没有发送兑换或执行请求；需要重新只读读取并确认后才能再次尝试。", message="")
                self.storage.append_log("warn", f"{tag} · 已取消，未到提交边界。", record["id"], task_kind="pending")
            elif record["status"] != "done":
                if terminal_kind == "error":
                    detail = redact_text(terminal.get("message") or ("兑换或执行前核对未通过。" if play else "兑换前核对未通过。"), 280)
                elif outcome.get("timed_out"):
                    detail = ("提交前读取或核对超时，未开始副本执行，原隔离工作进程已结束。" if play else "提交前读取或核对超时，原隔离工作进程已结束。")
                else:
                    detail = ("工作进程在提交边界之前结束，没有执行兑换或副本。" if play else "工作进程在提交边界之前结束，没有执行兑换。")
                record.update(status="failed", summary=("未到达提交边界，本次没有执行兑换或副本。" if play else "未到达提交边界，本次没有执行兑换。"), facts=[], rows=[], note="", message=detail)
                self.storage.append_log("warn", f"{tag} · 未提交：{detail}", record["id"], task_kind="failed")
            self.storage.save_boat_execution(record)
            self._boat_state = record
            if self._boat_ctx is ctx:
                self._boat_ctx = None

    def stop_boat_execution(self):
        with self._lock:
            ctx = self._boat_ctx
        if ctx is None:
            return self.bootstrap()
        ctx.cancel.set()
        self.boat_runner.stop(ctx.token)
        worker = ctx.thread
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=4.0)
        return self.bootstrap()

    def start_inventory_execution(self, body):
        """Arm exactly one confirmed material use; disabled by default."""
        if type(body) is not dict:
            raise ValidationError("库存材料确认内容格式不正确。")
        fields = {"scope", "action", "fingerprint", "confirm"}
        if body.get("action") in ("use_potion","use_pack","sell_material") and "quantity" in body:
            fields.add("quantity")
        if set(body) != fields:
            raise ValidationError("库存材料确认必须包含存档、动作、指纹和明确确认。")
        if not self.inventory_live_enabled:
            raise ValidationError("真实库存材料写入默认关闭，尚未启用单次确认通道；本次没有启动或发送请求。")
        if not self.real_only:
            raise ValidationError("库存材料操作仅在独立真实产品中可用。")
        if body.get("confirm") is not True or body.get("action") not in ("use_time_crystal", "sell_material","use_potion","use_pack"):
            raise ValidationError("只支持已核对且明确确认的库存使用或出售。")
        if type(body.get("scope")) is not str or type(body.get("fingerprint")) is not str:
            raise ValidationError("库存确认缺少有效的存档或只读快照指纹。")
        with self._lock:
            self._account_idle_locked("使用库存材料")
            if getattr(self, "_inventory_ctx", None) is not None:
                raise ConflictError("已有一项库存材料操作正在处理，请勿重复提交。")
            status = self._engine_status()
            if not status.get("ready"):
                reason = "；".join(status.get("issues") or []) or "尚未就绪"
                raise EngineNotReady(f"真实执行环境尚未就绪：{reason}")
            available, issue = self.inventory_runner.available(status)
            if not available:
                raise EngineNotReady(issue or "库存材料工作进程不可用。")
            if body["action"] == "use_time_crystal":
                preview = self._inventory_preview(status, self.storage.current_scope())
            else:
                # No id comes from the request: choose only from the quoted,
                # explicitly unlocked ordinary materials in this snapshot.
                matches = [p for p in self._sale_previews(status, self.storage.current_scope())
                           if p.get("fingerprint") == body.get("fingerprint") and p["action"]==body["action"]]
                preview = matches[0] if len(matches) == 1 else {"available": False, "reason": "材料、数量、锁定状态、售价或点券余额不符合已核对的只读快照。"}
            if not preview.get("available"):
                raise ConflictError(preview.get("reason") or "库存材料尚未核对。")
            if body["scope"] != preview["scope"] or body["fingerprint"] != preview["fingerprint"]:
                raise ConflictError("当前存档、水晶数量或时光能量已与确认快照不一致，请重新只读核对。")
            if body["scope"] != self.storage.current_scope():
                raise ConflictError("当前角色存档已切换，请重新核对。")
            pin = secondary.for_action(self, preview["scope"])
            if preview["action"] in ("use_pack","use_potion","sell_material"):
                from .inventory_sale import with_quantity
                try:
                    preview=with_quantity(preview,body.get("quantity",1))
                except ValueError as err:
                    raise ValidationError(str(err)) from err
            ctx_inventory = copy.deepcopy(preview)
            # One quote, one submission. Clear it before spawning; any failed
            # or ambiguous child still requires a fresh read.
            if preview["action"] == "use_time_crystal":
                self._query_state["crystal"] = None
            else:
                self._query_state["inventory_sale"] = None
            token = f"inv-{uuid.uuid4().hex[:12]}"
            expected = ctx_inventory["expected"]
            action = ctx_inventory["action"]
            item_name = ctx_inventory["label"].removeprefix("出售 1 个")
            detail_action = "使用 1 个时光水晶" if action == "use_time_crystal" else ctx_inventory["label"]
            detail_facts = ([{"label":"礼包","value":preview["summary"]}] if action=="use_pack" else [{"label": "水晶", "value": f"{expected['crystals_before']} → {expected['crystals_before'] - 1}"},
                             {"label": "预计时光能量", "value": f"{expected['energy_before']} → {expected['energy_before'] + 1}"}]
                            if action == "use_time_crystal" else
                            [{"label": "目标材料", "value": f"{item_name}：{expected['bag_before']} → {expected['bag_before'] - expected['count']}"},
                             {"label": "预计获得", "value": f"{ctx_inventory['price']*expected['count']} 灵魂，以实际到账为准"}])
            record = {
                "id": token, "kind": action, "status": "checking",
                "started_at": utc_now(), "ended_at": None, "scope": ctx_inventory["scope"],
                "summary": preview["summary"] + " 正在启动隔离进程，尚未提交。",
                "facts": [
                    {"label": "确认动作", "value": detail_action},
                ] + detail_facts,
                "note": "", "message": "", "submitted": False, "attempted": False,
            }
            ctx = _ActiveAction(record=record, token=token)
            ctx.inventory = ctx_inventory
            ctx.secondary_value = pin
            self._inventory_ctx = ctx
            self._inventory_state = record
            self.storage.save_inventory_execution(record)
            start_detail = (preview["summary"] if action=="use_pack" else f"读时水晶 {expected['crystals_before']}、能量 {expected['energy_before']}" if action == "use_time_crystal"
                            else f"读时目标材料 {expected['bag_before']}、点券 {expected['ticket_before']}、预计灵魂 {ctx_inventory['price']*expected['count']}")
            self.storage.append_log("warn", f"{inventory_log_label(action)} · 已明确确认{detail_action}，{start_detail}。启动隔离进程；不自动重发。", token)
            worker = threading.Thread(target=self._run_inventory_worker, args=(ctx,), name=f"lanyue-{token}", daemon=True)
            ctx.thread = worker
            worker.start()
        return self.bootstrap()

    def _run_inventory_worker(self, ctx):
        record, approved = ctx.record, ctx.inventory
        tag = inventory_log_label(approved["action"])
        outcome = {}

        def emit(event):
            if not isinstance(event, dict):
                return
            kind = event.get("type")
            with self._lock:
                if kind == "log":
                    text = redact_text(event.get("text") or "", 1800).strip()
                    if text:
                        self.storage.append_log("info", f"{tag} · {text}", record["id"])
                    return
                if kind != "stage":
                    return
                stage = event.get("stage")
                if stage == "connecting":
                    record.update(status="checking", summary="正在连接已绑定账号，尚未提交。")
                elif stage == "checking":
                    record.update(status="checking", summary=("当前水晶与能量符合确认快照，尚未提交。" if approved["action"] == "use_time_crystal" else "当前材料、锁定、售价与钱包符合确认快照，尚未提交。"))
                elif stage == "submitting":
                    first = not record.get("submitted")
                    record.update(status="submitting", submitted=True, attempted=True,
                                  summary=("已到达提交边界：正在提交已确认的一个时光水晶；不重发。" if approved["action"] == "use_time_crystal" else "已到达提交边界：正在执行已确认数量的库存操作；不重发。"))
                    if first:
                        self.storage.append_log("warn", f"{tag} · 已到达提交边界；仅处理已确认的物品及数量，不重试。", record["id"])
                elif stage == "verifying":
                    record.update(status="verifying", summary=("使用请求已有回包，正在逐项核对水晶、能量与其他货币。" if approved["action"] == "use_time_crystal" else "正在核对礼包、获得的物品和余额。" if approved["action"]=="use_pack" else "正在核对目标物品、其他物品和灵魂到账。"))
                else:
                    return
                self._inventory_state = record
                self.storage.save_inventory_execution(record)

        try:
            job = {"action": approved["action"], "scope": approved["scope"], "expected": approved["expected"]}
            if approved["action"] in ("sell_material","use_potion"):
                job.update(item_id=approved["expected"]["item_id"], price=approved["price"])
            elif approved["action"]=="use_pack":
                job.update(item_id=approved["expected"]["item_id"])
            outcome = self.inventory_runner.run(
                ctx.token, {"slot": int(approved["scope"].split(":")[-1]), "scope": approved["scope"], "job": job,
                            **({"_secondary": ctx.secondary_value} if ctx.secondary_value else {})},
                emit, ctx.cancel) or {}
        except Exception as exc:
            outcome = {"terminal": {"type": "error", "status": "unknown" if record.get("attempted") else "failed",
                                    "message": f"库存材料适配器异常（{type(exc).__name__}）。"},
                       "attempted": bool(record.get("attempted")), "cancelled": ctx.cancel.is_set(), "timed_out": False}
        with self._lock:
            tried = bool(outcome.get("attempted") or record.get("attempted") or record.get("submitted"))
            record["ended_at"] = utc_now()
            record["attempted"] = tried
            record["submitted"] = tried
            terminal = outcome.get("terminal") if isinstance(outcome.get("terminal"), dict) else None
            terminal_kind = terminal.get("type") if terminal else None
            exp = approved["expected"]
            before = terminal.get("before") if terminal else None
            after = terminal.get("after") if terminal else None
            if terminal_kind == "result" and terminal.get("status") == "done" and tried:
                if approved["action"]=="use_pack":
                    from .inventory_sale import reward_matches
                    if (isinstance(before,dict) and isinstance(after,dict)
                            and before.get("ticket")==after.get("ticket")==exp["ticket_before"]
                            and before.get("count")==exp["bag_before"] and after.get("count")==exp["bag_before"]-exp["count"]
                            and reward_matches(exp["pack"],after.get("gained"),exp["count"])):
                        facts=[dict(label=exp["pack"]["drops"][k]["name"],value=f"+{v}") for k,v in after["gained"].items()]
                        record.update(status="done",summary="已核对"+approved["label"]+"，点券未变。",facts=facts,note="",message="")
                        self.storage.append_log("success",BAG_PATH+" · "+record["summary"]+"、".join(x["label"]+x["value"] for x in facts),record["id"])
                    else:
                        terminal_kind="invalid_result"
                elif approved["action"] in ("sell_material","use_potion"):
                    verb="出售" if approved["action"]=="sell_material" else "使用"
                    ok=(isinstance(before,dict) and isinstance(after,dict)
                        and all(type(row.get(k)) is int and row[k]>=0 for row in (before,after) for k in ("count","ticket","spirit"))
                        and before["count"]==exp["bag_before"] and after["count"]==before["count"]-exp["count"]
                        and before["ticket"]==after["ticket"]==exp["ticket_before"]
                        and after["spirit"]==before["spirit"]+approved["price"]*exp["count"])
                    if ok:
                        record.update(status="done",summary="已核对"+approved["label"]+"，点券未变。",
                            facts=[{"label":"背包数量","value":f"{before['count']} → {after['count']}"},
                                   {"label":"灵魂到账","value":f"+{approved['price']*exp['count']}"}],
                            note="按确认数量操作，未重复提交。",message="")
                        self.storage.append_log("success",BAG_PATH+" · "+record["summary"]+"｜"+"；".join(
                            f"{row['label']} {row['value']}" for row in record["facts"]),record["id"])
                    else:
                        terminal_kind="invalid_result"
                else:
                    valid_before = isinstance(before, dict) and before.get("crystals") == exp["crystals_before"] and before.get("energy") == exp["energy_before"]
                    valid_after = isinstance(after, dict) and after.get("crystals") == exp["crystals_before"] - 1 and after.get("energy") == exp["energy_before"] + 1
                    stable = isinstance(before, dict) and isinstance(after, dict) and all(before.get(k) == after.get(k) for k in ("ticket", "yuanbao", "spirit", "sweepEnergy"))
                    if valid_before and valid_after and stable:
                        record.update(status="done", summary="已核对使用 1 个时光水晶：水晶减少 1，时光能量增加 1，其他钱包未变。",
                                      facts=[
                                          {"label": "已使用", "value": "1 个时光水晶"},
                                          {"label": "水晶数量", "value": f"{exp['crystals_before']} → {exp['crystals_before'] - 1}"},
                                          {"label": "时光能量", "value": f"{exp['energy_before']} → {exp['energy_before'] + 1}"},
                                          {"label": "其他钱包", "value": "逐项回读未变"},
                                      ], note="只使用 1 个持有的时光水晶，不购买、不自动追加。实际资源以游戏内为准。", message="")
                        self.storage.append_log("success", f"{tag} · 已核对使用 1 个时光水晶，时光能量增加 1。", record["id"])
                    else:
                        terminal_kind = "invalid_result"
            if record["status"] != "done" and tried:
                if terminal_kind == "error" and terminal.get("status") == "failed":
                    detail = redact_text(terminal.get("message") or "", 260)
                    record.update(status="failed", summary="服务器拒绝了本次库存操作，未确认发生资源变化。", facts=[], note="", message=detail)
                    self.storage.append_log("warn", f"{tag} · 操作被拒绝且未确认资源变化：{detail} 未重发。", record["id"], task_kind="failed")
                else:
                    detail = redact_text((terminal or {}).get("message") or "", 260)
                    if outcome.get("timed_out"):
                        detail = "等待提交后的严格核对超时，原隔离工作进程已结束。"
                    elif outcome.get("cancelled"):
                        detail = "已请求停止，但之前已经到达过提交边界。"
                    elif not detail:
                        detail = "工作进程未返回可确认的完整核对结果。"
                    record.update(status="unknown", summary="已到达提交边界，但未取得核验完成结果。", facts=[], note="",
                                  message=redact_text(detail + (" 请先到游戏核对材料数量和点券；结果未知时不要连续重试。" if record["kind"]=="sell_material" else " 请先到游戏核对背包与余额；结果未知时不要连续重试。"), 440))
                    self.storage.append_log("error", f"{tag} · 结果未确认：{detail} 不会自动重发。", record["id"], task_kind="failed")
            elif record["status"] != "done" and outcome.get("cancelled"):
                record.update(status="stopped", summary="已取消，未到达提交边界。", facts=[], note="本次没有发送使用请求；需要重新只读核对后才能再次尝试。", message="")
                self.storage.append_log("warn", f"{tag} · 已取消，未到提交边界。", record["id"], task_kind="pending")
            elif record["status"] != "done":
                if terminal_kind == "error":
                    detail = redact_text(terminal.get("message") or "使用前核对未通过。", 280)
                elif outcome.get("timed_out"):
                    detail = "提交前读取或核对超时，原隔离工作进程已结束。"
                else:
                    detail = "工作进程在提交边界之前结束，没有执行使用。"
                record.update(status="failed", summary=("本次尚未提交出售请求。" if record["kind"]=="sell_material" else "尚未提交使用请求。"), facts=[], note="", message=detail)
                self.storage.append_log("warn", f"{tag} · 未提交：{detail}", record["id"], task_kind="failed")
            self.storage.save_inventory_execution(record)
            self._inventory_state = record
            if self._inventory_ctx is ctx:
                self._inventory_ctx = None

    def stop_inventory_execution(self):
        with self._lock:
            ctx = getattr(self, "_inventory_ctx", None)
        if ctx is None:
            return self.bootstrap()
        ctx.cancel.set()
        self.inventory_runner.stop(ctx.token)
        worker = ctx.thread
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=4.0)
        return self.bootstrap()

    @staticmethod
    def _manhuang_stages():
        names = "九江穴 瑶碧山 太山 鹿吴之山 谯明之河 小次之山 极渊 北极柜山 荒域 圭阝山 钩吾山谷 洪蒙金山 北冥".split()
        return [{"mid": 1400100 + i, "name": name} for i, name in enumerate(names, 1)]

    def start_manhuang_team(self, body):
        """Arm selected 2/3 local sessions for one confirmed multiplayer reward run."""
        if type(body) is not dict:
            raise ValidationError("多人蛮荒确认格式不正确。")
        fields = {"mid", "rounds", "profiles", "confirm", "acknowledge_unknown"}
        if set(body) != fields:
            raise ValidationError("多人蛮荒确认内容必须完整且不能包含未知字段。")
        if not self.manhuang_live_enabled:
            raise ValidationError("真实多人蛮荒写入默认关闭，本次没有启动或发送请求。")
        if not self.real_only:
            raise ValidationError("多人蛮荒仅在独立真实产品中可用。")
        if body.get("confirm") is not True:
            raise ValidationError("多人组队与领奖会真实写入多个账号，必须勾选一次性确认。")
        ack = body.get("acknowledge_unknown")
        if type(ack) is not bool:
            raise ValidationError("上一次结果未知的确认标记无效。")
        stages = {row["mid"]: row["name"] for row in self._manhuang_stages()}
        mid = body.get("mid")
        if type(mid) is not int or mid not in stages:
            raise ValidationError("请选择一个官方已开放的蛮荒多人关卡。")
        rounds = body.get("rounds")
        if type(rounds) is not int or not 1 <= rounds <= 5:
            raise ValidationError("本次最多执行轮数只能是1至5的整数。")
        selection = body.get("profiles")
        if not isinstance(selection, list) or not 2 <= len(selection) <= 3:
            raise ValidationError("多人蛮荒请选择两个或三个不同的本机已保存存档。")
        ids = []
        for item in selection:
            if (not isinstance(item, dict) or set(item) != {"profile_id"}
                    or type(item.get("profile_id")) is not str
                    or not re.fullmatch(r"[0-9a-f]{16}", item["profile_id"])):
                raise ValidationError("所选账号列表格式无效。")
            ids.append(item["profile_id"])
        if len(set(ids)) != len(ids):
            raise ValidationError("同一个本机存档不能重复加入队伍。")
        with self._lock:
            self._account_idle_locked("开始多人蛮荒组队")
            if getattr(self, "_manhuang_ctx", None) is not None:
                raise ConflictError("已有一项多人蛮荒组队正在处理，请勿重复提交。")
            status = self._engine_status()
            if not status.get("ready"):
                reason = "；".join(status.get("issues") or []) or "尚未就绪"
                raise EngineNotReady(f"真实执行环境尚未就绪：{reason}")
            available, issue = self.manhuang_runner.available(status)
            if not available:
                raise EngineNotReady(issue or "多人蛮荒工作进程不可用。")
            accounts = self.accounts.public()
            if not accounts.get("available"):
                raise ConflictError(accounts.get("reason") or "尚未读取到本机已保存存档。")
            known = {row["id"]: row["label"] for row in accounts.get("profiles") or []}
            if any(profile_id not in known for profile_id in ids):
                raise ConflictError("所选本机存档或槽位已变化，请重新打开确认面板。")
            previous = self.storage.snapshot().get("manhuang_executions") or []
            latest = previous[0] if previous else None
            unknown_before = bool(latest is not None and latest.get("status") == "unknown")
            if unknown_before and not ack:
                raise ConflictError("上一次多人蛮荒结果仍未知。请先分别核对每个成员的共享宝箱次数和背包，核对后再明确确认重新尝试。")
            token = f"mh-{uuid.uuid4().hex[:12]}"
            members = len(ids)
            record = {
                "id": token, "kind": "manhuang_team", "status": "checking", "scope": self.storage.current_scope(),
                "started_at": utc_now(), "ended_at": None, "mid": mid,
                "stage_name": stages[mid], "rounds": rounds, "members": members,
                "summary": f"已确认以 {members} 人队伍挑战「{stages[mid]}」，本次最多 {rounds} 轮，每位成员分别领取共享宝箱。正在启动隔离进程，尚未建房或提交。",
                "facts": [
                    {"label": "操作", "value": "多人蛮荒 · 逐轮共同结算并分别领奖"},
                    {"label": "所选关卡", "value": stages[mid]},
                    {"label": "队伍人数", "value": f"{members} 位已保存的不同本机账号"},
                    {"label": "最多轮数", "value": f"{rounds} 轮（不会超过成员中最低的剩余次数）"},
                    {"label": "成员与边界", "value": "仅使用所选存档；不切换账号，不自动出售或购买次数"},
                ],
                "note": "", "message": "", "submitted": False, "attempted": False,
                "acknowledged_unknown": bool(unknown_before and ack is True),
            }
            ctx = _ActiveAction(record=record, token=token)
            ctx.request = {"profiles": [{"profile_id": item} for item in ids], "mid": mid, "rounds": rounds}
            self._manhuang_ctx = ctx
            self._manhuang_state = record
            self.storage.save_manhuang_execution(record)
            self.storage.append_log("warn", f"{MANHUANG_PATH} · 已确认 {members} 人挑战「{stages[mid]}」，最多 {rounds} 轮。仅执行一次计划；异常即停，不自动重发。", token)
            worker = threading.Thread(target=self._run_manhuang_worker, args=(ctx,), name=f"lanyue-{token}", daemon=True)
            ctx.thread = worker
            worker.start()
        return self.bootstrap()

    def _run_manhuang_worker(self, ctx):
        record, token = ctx.record, ctx.token
        outcome = {}

        def emit(event):
            if not isinstance(event, dict):
                return
            kind = event.get("type")
            with self._lock:
                if kind == "log":
                    text = redact_text(event.get("text") or "", 800).strip()
                    if text:
                        self.storage.append_log("info", f"{MANHUANG_PATH} · {text}", token)
                    return
                if kind != "stage":
                    return
                stage = event.get("stage")
                if stage == "connecting":
                    record.update(status="checking", summary="正在隔离进程中连接所选本机存档，尚未建房或写任何游戏数据。")
                elif stage == "checking":
                    record.update(status="checking", summary="正在只读核对每位成员所选关通关记录、共享次数、钱包与背包空位；尚未建房。")
                elif stage == "submitting":
                    first = not record.get("submitted")
                    record.update(status="submitting", submitted=True, attempted=True,
                                  summary="已通过提交前核对，正在创建多人房间并执行已确认计划；不会自动重试，请勿重复操作。")
                    if first:
                        self.storage.append_log("warn", f"{MANHUANG_PATH} · 已到达提交边界；只执行本次确认计划，任何异常均停止并保留未知记录。", token)
                elif stage == "verifying":
                    record.update(status="verifying", summary="正在逐位成员核对回包、共享次数恰减1、材料实际入包及钱包不变。")
                else:
                    return
                self._manhuang_state = record
                self.storage.save_manhuang_execution(record)

        try:
            outcome = self.manhuang_runner.run(token, ctx.request, emit, ctx.cancel) or {}
        except Exception as exc:
            outcome = {"terminal": {"type": "error", "status": "unknown" if record.get("attempted") else "failed",
                                    "message": f"多人蛮荒适配器异常（{type(exc).__name__}）。"},
                       "attempted": bool(record.get("attempted")), "cancelled": ctx.cancel.is_set(), "timed_out": False}
        with self._lock:
            tried = bool(outcome.get("attempted") or record.get("attempted") or record.get("submitted"))
            record.update(ended_at=utc_now(), attempted=tried, submitted=tried)
            terminal = outcome.get("terminal") if isinstance(outcome.get("terminal"), dict) else None
            terminal_kind = terminal.get("type") if terminal else None
            receipt = terminal.get("receipt") if isinstance(terminal, dict) else None
            valid_receipt = False
            if terminal_kind == "result" and terminal.get("status") == "done" and tried and isinstance(receipt, dict):
                planned = receipt.get("planned")
                valid_receipt = (
                    type(receipt.get("mid")) is int and receipt["mid"] == record["mid"]
                    and type(receipt.get("members")) is int and receipt["members"] == record["members"]
                    and type(receipt.get("requested")) is int and receipt["requested"] == record["rounds"]
                    and type(planned) is int and 1 <= planned <= record["rounds"]
                    and type(receipt.get("completed")) is int and receipt["completed"] == planned
                    and type(receipt.get("reward_pieces")) is int and receipt["reward_pieces"] > 0
                    and set(receipt) == {"mid", "members", "requested", "planned", "completed", "reward_pieces"}
                )
            if valid_receipt:
                clean = redact_text(record["stage_name"], 60)
                record.update(status="done",
                              summary=f"已回读核对「{clean}」多人共享宝箱：{receipt['members']} 位成员完成 {receipt['completed']} 轮，各自共享次数恰减对应轮数，共核对 {receipt['reward_pieces']} 件材料入包；钱包未变。",
                              facts=[{"label": "已核对完成", "value": f"{receipt['completed']} / {receipt['planned']} 轮"},
                                     {"label": "参与成员", "value": f"{receipt['members']} 位；各自领取"},
                                     {"label": "已核对材料", "value": f"共 {receipt['reward_pieces']} 件入包"},
                                     {"label": "次数与钱包", "value": "每位成员共享次数每轮恰减1；点券与元宝未变"}],
                              note="仅通过本次确认的隔离进程逐轮回读核对。结果以游戏内为准；不自动重试、不自动出售或合并。", message="")
                self.storage.append_log("success", f"{MANHUANG_PATH} · {record['summary']}", token)
            if record["status"] != "done" and tried:
                if isinstance(terminal, dict) and terminal_kind == "error":
                    detail = redact_text(terminal.get("message") or "", 280)
                elif outcome.get("timed_out"):
                    detail = "等待多人流程回读核对超时，隔离工作进程已结束。"
                elif outcome.get("cancelled"):
                    detail = "已请求停止，但流程已到提交边界，可能已执行部分或全部轮次。"
                else:
                    detail = "工作进程未返回可核对的完成凭据。"
                record.update(status="unknown", summary="已开始真实多人蛮荒流程，但未取得可确认的完整完成结果。", facts=[],
                              message=redact_text(detail + " 请先分别到游戏核对每位成员的共享宝箱次数、背包材料与钱包；未知结果不要连续重试。", 480), note="")
                self.storage.append_log("error", f"{MANHUANG_PATH} · 结果未确认：{detail} 不会自动重发。", token, task_kind="failed")
            elif record["status"] != "done" and outcome.get("cancelled"):
                record.update(status="stopped", summary="已取消，未到达建房提交边界。", facts=[], note="本次没有建房或领取宝箱；需要重新确认后才能再次尝试。", message="")
                self.storage.append_log("warn", f"{MANHUANG_PATH} · 已取消，未到提交边界。", token, task_kind="pending")
            elif record["status"] != "done":
                if terminal_kind == "error":
                    detail = redact_text(terminal.get("message") or "多人蛮荒提交前核对未通过。", 320)
                elif outcome.get("timed_out"):
                    detail = "提交前连接或只读核对超时，隔离工作进程已结束。"
                else:
                    detail = "工作进程在提交边界前结束，没有建房或写游戏数据。"
                record.update(status="failed", summary="提交前只读核对未通过，本次没有建房或领奖。", facts=[], note="", message=detail)
                self.storage.append_log("warn", f"{MANHUANG_PATH} · 未提交：{detail}", token, task_kind="failed")
            self.storage.save_manhuang_execution(record)
            self._manhuang_state = record
            if self._manhuang_ctx is ctx:
                self._manhuang_ctx = None

    def stop_manhuang_team(self):
        with self._lock:
            ctx = getattr(self, "_manhuang_ctx", None)
        if ctx is None:
            return self.bootstrap()
        ctx.cancel.set()
        self.manhuang_runner.stop(ctx.token)
        worker = ctx.thread
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=4.0)
        return self.bootstrap()

    def start_market_execution(self, body):
        """Arm exactly one confirmed strict market action; disabled by default."""
        if type(body) is not dict:
            raise ValidationError("黑市确认内容格式不正确。")
        fields = {"scope", "action", "shop_id", "policy_id", "observed_at", "confirm", "acknowledge_unknown"}
        if set(body) != fields:
            raise ValidationError("黑市确认内容必须完整且不能包含未知字段。")
        if not self.market_live_enabled:
            raise ValidationError("真实黑市写入默认关闭，尚未启用确认通道；本次没有启动或发送请求。")
        if not self.real_only:
            raise ValidationError("受控黑市操作仅在独立真实产品中可用。")
        if body.get("confirm") is not True:
            raise ValidationError("购买或免费刷新是不可逆的真实写入，必须明确勾选一次性确认。")
        ack = body.get("acknowledge_unknown")
        if type(ack) is not bool:
            raise ValidationError("上一次结果未知的确认标记无效。")
        if type(body.get("scope")) is not str or type(body.get("observed_at")) is not str:
            raise ValidationError("黑市确认缺少存档范围或查询观察时间。")
        action = body.get("action")
        if type(action) is not str or action not in ("buy", "free_refresh"):
            raise ValidationError("受控黑市只支持购买一件灵魂标价商品或使用一次免费刷新。")
        shop_id = body.get("shop_id")
        if action == "buy" and type(shop_id) is not str:
            raise ValidationError("购买确认必须指定一件本次查询中的商品编号。")
        if action == "free_refresh" and shop_id is not None:
            raise ValidationError("免费刷新确认不能携带商品编号。")
        if type(body.get("policy_id")) is not str:
            raise ValidationError("黑市确认缺少官方配置指纹。")
        with self._lock:
            self._account_idle_locked("开始受控黑市操作")
            if getattr(self, "_market_ctx", None) is not None:
                raise ConflictError("已有一项受控黑市操作正在处理，请勿重复提交。")
            if getattr(self, "_manhuang_ctx", None) is not None:
                raise ConflictError("多人蛮荒组队正在执行，请等待结束或先停止后再操作。")
            status = self._engine_status()
            if not status.get("ready"):
                reason = "；".join(status.get("issues") or []) or "尚未就绪"
                raise EngineNotReady(f"真实执行环境尚未就绪：{reason}")
            available, issue = self.market_runner.available(status)
            if not available:
                raise EngineNotReady(issue or "受控黑市工作进程不可用。")
            query = self._query_state or {}
            market = query.get("market")
            if query.get("status") != "done" or query.get("id") != "black_market_status" or not isinstance(market, dict):
                raise ConflictError("请先在只读实查中读取当前账号的黑市行情、余额与今日刷新额度。")
            if market.get("consumed"):
                raise ConflictError("这份黑市查询快照已经提交过一次确认，不能重复使用；请重新只读查询后再决定。")
            scope = self.storage.current_scope()
            if not scope or body["scope"] != scope:
                raise ConflictError("当前账号或存档范围与黑市确认不一致，请重新只读查询。")
            if (type(market.get("policy_id")) is not str or body["policy_id"] != market["policy_id"]
                    or type(market.get("observed_at")) is not str or body["observed_at"] != market["observed_at"]):
                raise ConflictError("官方黑市配置或查询快照已变化，请重新只读查询并确认。")
            previous = self.storage.snapshot().get("market_executions") or []
            latest = previous[0] if previous else None
            unknown_before = bool(latest is not None and latest.get("status") == "unknown")
            if unknown_before and not ack:
                raise ConflictError("上一次黑市操作结果仍未知。请先到游戏核对灵魂、已购标记、对应背包库存或今日免费刷新次数；核对后再明确确认重新尝试。")
            try:
                terms = confirmation_terms(market, action, shop_id)
            except (ValueError, KeyError, TypeError) as exc:
                raise ConflictError("当前只读快照不满足这一笔确认条件：" + str(exc)) from None
            if (terms["action"] != action or terms["shop_id"] != shop_id
                    or terms["policy_id"] != body["policy_id"]
                    or not same_projection(terms["expected"], public_projection(market))):
                raise ConflictError("已确认的黑市内容与当前查询不一致，请重新打开确认面板。")
            # Consume the read-only authorization before spawning anything; a
            # double click or replay of this snapshot can never reach a worker.
            market["consumed"] = True
            token = f"market-{uuid.uuid4().hex[:12]}"
            if action == "buy":
                summary = f"已确认购买一件「{terms['name']}」，灵魂标价 {terms['price']} 点，获得 {terms['count']} 个；正在启动隔离进程，尚未提交。"
                facts = [
                    {"label": "操作", "value": "购买一件灵魂标价商品"},
                    {"label": "商品", "value": terms["name"]},
                    {"label": "灵魂标价", "value": f"{terms['price']} 点"},
                    {"label": "获得数量", "value": f"{terms['count']} 个"},
                    {"label": "读时灵魂", "value": f"{terms['spirit_before']} 点"},
                ]
                rows = [{"name": terms["name"], "detail": f"{terms['price']} 灵魂，获得 {terms['count']} 个；当前对应库存 {terms['inventory_before']}"}]
            else:
                summary = f"已确认使用一次 VIP 免费刷新，读时今日已用 {terms['free_used_before']} / {terms['free_limit']}，可用 {terms['free_remaining_before']} 次；尚未提交。"
                facts = [
                    {"label": "操作", "value": "使用一次 VIP 免费刷新"},
                    {"label": "今日已用 / 上限", "value": f"{terms['free_used_before']} / {terms['free_limit']}"},
                    {"label": "读时剩余", "value": f"{terms['free_remaining_before']} 次"},
                    {"label": "钱包", "value": "不扣灵魂、点券或元宝"},
                ]
                rows = [{"name": "免费刷新一次", "detail": f"今日已用 {terms['free_used_before']} / {terms['free_limit']}，读时可用 {terms['free_remaining_before']} 次"}]
            record = {
                "id": token, "kind": "market_write", "status": "checking",
                "started_at": utc_now(), "ended_at": None,
                "scope": scope, "action": action, "shop_id": shop_id,
                "policy_id": terms["policy_id"], "observed_at": market["observed_at"],
                "summary": summary, "facts": facts, "rows": rows, "note": "", "message": "",
                "submitted": False, "attempted": False,
                "acknowledged_unknown": bool(unknown_before and ack is True),
            }
            ctx = _ActiveAction(record=record, token=token)
            ctx.scope = scope
            ctx.terms = copy.deepcopy(terms)
            self._market_ctx = ctx
            self._market_state = record
            self.storage.save_market_execution(record)
            what = f"购买「{terms['name']}」，灵魂标价 {terms['price']} 点" if action == "buy" else f"使用一次 VIP 免费刷新（读时可用 {terms['free_remaining_before']} 次）"
            self.storage.append_log("warn", f"{MARKET_PATH} · 已明确确认{what}。启动隔离进程；仅提交一次，不会自动重发。", token)
            worker = threading.Thread(target=self._run_market_worker, args=(ctx,), name=f"lanyue-{token}", daemon=True)
            ctx.thread = worker
            worker.start()
        return self.bootstrap()

    def _run_market_worker(self, ctx):
        record, terms, scope = ctx.record, ctx.terms, ctx.scope
        outcome = {}

        def emit(event):
            if not isinstance(event, dict):
                return
            kind = event.get("type")
            with self._lock:
                if kind == "log":
                    text = redact_text(event.get("text") or "", 1800).strip()
                    if text:
                        self.storage.append_log("info", f"{MARKET_PATH} · {text}", record["id"])
                    return
                if kind != "stage":
                    return
                stage = event.get("stage")
                if stage == "connecting":
                    record.update(status="checking", summary="正在连接已绑定账号，尚未提交黑市请求。")
                elif stage == "checking":
                    record.update(status="checking", summary="正在核对当前黑市行情、钱包、背包与配额；尚未提交。")
                elif stage == "submitting":
                    first = not record.get("submitted")
                    record.update(status="submitting", submitted=True, attempted=True,
                                  summary="已到达提交边界：正在提交唯一一笔已确认的黑市请求；核对完成前请勿重复操作。")
                    if first:
                        self.storage.append_log("warn", f"{MARKET_PATH} · 已到达提交边界；只发送一次，不重试、不改用点券。", record["id"])
                elif stage == "verifying":
                    record.update(status="verifying", summary="唯一请求已有回包，正在核对实际扣费、库存或免费刷新次数。")
                else:
                    return
                self._market_state = record
                self.storage.save_market_execution(record)

        request = {**expected_box(terms), "slot": int(scope.rsplit(":", 1)[-1]), "scope": scope}
        try:
            outcome = self.market_runner.run(ctx.token, request, emit, ctx.cancel) or {}
        except Exception as exc:
            outcome = {"terminal": {"type": "error", "status": "unknown" if record.get("attempted") else "failed",
                                    "message": f"受控黑市适配器异常（{type(exc).__name__}）。"},
                       "attempted": bool(record.get("attempted")), "cancelled": ctx.cancel.is_set(), "timed_out": False}
        with self._lock:
            tried = bool(outcome.get("attempted") or record.get("attempted") or record.get("submitted"))
            record["ended_at"] = utc_now()
            record["attempted"] = tried
            record["submitted"] = tried
            terminal = outcome.get("terminal") if isinstance(outcome.get("terminal"), dict) else None
            terminal_kind = terminal.get("type") if terminal else None
            approved = completion_receipt(terms)
            if terminal_kind == "result" and terminal.get("status") == "done" and tried:
                if same_projection(terminal.get("receipt"), approved):
                    if terms["action"] == "buy":
                        clean_name = redact_text(terms["name"], 80)
                        summary = f"已核对一件「{clean_name}」的购买结果：灵魂 {approved['spirit_before']} → {approved['spirit_after']}，对应库存 {approved['inventory_before']} → {approved['inventory_after']}；点券与元宝未变。"
                        facts = [
                            {"label": "已确认完成", "value": "1 件灵魂标价商品"},
                            {"label": "商品", "value": clean_name},
                            {"label": "灵魂变化", "value": f"{approved['spirit_before']} → {approved['spirit_after']}（−{terms['price']}）"},
                            {"label": "对应库存", "value": f"{approved['inventory_before']} → {approved['inventory_after']}（+{terms['count']}）"},
                            {"label": "其他钱包", "value": "点券与元宝未变"},
                        ]
                    else:
                        summary = f"已核对一次免费刷新：今日已用 {approved['free_used_before']} → {approved['free_used_after']} 次，剩余 {approved['free_remaining']} 次；灵魂、点券与元宝未变。"
                        facts = [
                            {"label": "已确认完成", "value": "1 次 VIP 免费刷新"},
                            {"label": "今日已用", "value": f"{approved['free_used_before']} → {approved['free_used_after']} / {approved['free_limit']}"},
                            {"label": "刷新后剩余", "value": f"{approved['free_remaining']} 次"},
                            {"label": "钱包复核", "value": "灵魂、点券与元宝未变"},
                        ]
                    record.update(status="done", summary=summary, facts=facts, rows=copy.deepcopy(record.get("rows") or []),
                                  note="仅通过游戏原有单笔路径提交一次；核对实际扣费、背包数量或免费刷新计数。实际资源与商品以游戏内为准；不自动重发、不使用点券刷新。",
                                  message="")
                    self.storage.append_log("success", f"{MARKET_PATH} · 已完成并回读核对：{summary}", record["id"])
                else:
                    terminal_kind = "invalid_result"
            if record["status"] != "done" and tried:
                if terminal_kind == "error":
                    detail = redact_text(terminal.get("message") or "", 260)
                elif outcome.get("timed_out"):
                    detail = "等待黑市回读核对超时，原隔离工作进程已结束。"
                elif outcome.get("cancelled"):
                    detail = "已请求停止，但之前已经到达过提交边界。"
                else:
                    detail = "工作进程未返回与已确认内容一致的核对结果。"
                if terms["action"] == "buy":
                    where = "灵魂余额、该商品本次已购标记与对应背包库存"
                else:
                    where = "今日免费刷新的已用与剩余次数、灵魂、点券和元宝余额"
                record.update(status="unknown", summary="已到达黑市提交边界，但未取得可确认的完成结果。",
                              facts=[], rows=[], note="",
                              message=redact_text(detail + f" 请先到游戏核对{where}；结果未知时不要连续重试。", 460))
                self.storage.append_log("error", f"{MARKET_PATH} · 结果未确认：{detail} 不会自动重发。", record["id"], task_kind="failed")
            elif record["status"] != "done" and outcome.get("cancelled"):
                record.update(status="stopped", summary="已取消，未到达黑市提交边界。", facts=[], rows=[], note="本次没有发送黑市请求；需要重新只读查询并确认后才能再次尝试。", message="")
                self.storage.append_log("warn", f"{MARKET_PATH} · 已取消，未到提交边界。", record["id"], task_kind="pending")
            elif record["status"] != "done":
                if terminal_kind == "error":
                    detail = redact_text(terminal.get("message") or "黑市提交前核对未通过。", 300)
                elif outcome.get("timed_out"):
                    detail = "提交前读取或核对超时，原隔离工作进程已结束。"
                else:
                    detail = "工作进程在提交边界之前结束，没有执行黑市写入。"
                record.update(status="failed", summary="未到达提交边界，本次没有购买或刷新。", facts=[], rows=[], note="", message=detail)
                self.storage.append_log("warn", f"{MARKET_PATH} · 未提交：{detail}", record["id"], task_kind="failed")
            self.storage.save_market_execution(record)
            self._market_state = record
            if self._market_ctx is ctx:
                self._market_ctx = None

    def stop_market_execution(self):
        with self._lock:
            ctx = getattr(self, "_market_ctx", None)
        if ctx is None:
            return self.bootstrap()
        ctx.cancel.set()
        self.market_runner.stop(ctx.token)
        worker = ctx.thread
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=4.0)
        return self.bootstrap()

    def stop_action(self):
        with self._lock:
            ctx = self._action_ctx
            if ctx and ctx.token.startswith("original-"):
                ctx.cancel.set()
                if getattr(ctx,"process",None) and ctx.process.poll() is None:
                    ctx.process.terminate()
                return self.bootstrap()
            if ctx and (ctx.record.get('mode')=='station' or ctx.record.get('action_id') in ('river_status','cup_status')):
                raise ConflictError('单次确认正在处理，请等待本次核对完成。')
        if ctx is None:
            return self.bootstrap()
        ctx.cancel.set()
        self.action_runner.stop(ctx.token)
        worker = ctx.thread
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=4.0)
        return self.bootstrap()

    @staticmethod
    def _daily_revision(state):
        content = [state.get("scope_key"), state["plan"], state["task_options"], TabStorage.plan_tabs(state), TabStorage.event_skips(state)]
        return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()

    def _check_daily_locked(self, revision):
        state = self.storage.snapshot()
        if (not self.real_only or not state.get("scope_key")
                or self.accounts.active_scope() != state["scope_key"]
                or revision != self._daily_revision(state)):
            raise ConflictError("账号、存档或方案已变化，请刷新后重新核对。")
        if self.login_center.busy:
            raise ConflictError("请先完成登录。")
        return state

    def edit_plan_tabs(self,body):
        if isinstance(body,dict) and body.get("action") in ("export","import"):
            return self._share_plan_tabs(body)
        if not isinstance(body,dict) or set(body)!={"action","id","name","revision"}:
            raise ValidationError("请刷新后重新操作方案。")
        with self._lock:
            self._account_idle_locked("切换方案")
            self._check_daily_locked(body["revision"])
            try:
                self.storage.edit_tabs(body["action"],body["id"],body["name"])
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
        return self.bootstrap()

    def _share_plan_tabs(self,body):
        from .plan_share import export_plan, import_plan
        action=body["action"]
        fields={"action","id","revision"} if action=="export" else {"action","code","name","revision"}
        if set(body)!=fields:
            raise ValidationError("分享码请求字段无效。")
        with self._lock:
            self._account_idle_locked("导入或分享方案")
            self._check_daily_locked(body["revision"])
            allowed=set(self._engine_status().get("real_tasks") or [])-RETIRED
            try:
                if action=="export":
                    if not isinstance(body["id"],str):
                        raise ValueError("方案编号无效。")
                    snapshot=self.storage.export_tabs(body["id"])
                    return export_plan(snapshot["plan"],snapshot["task_options"],allowed)
                payload=import_plan(body["code"],allowed)
                options=payload["task_options"]
                for key, values in options.items():
                    # Validate all imported selections even when not currently
                    # checked. This does not launch or schedule a game task.
                    if key=="RUN_REBIRTH_TRIAL" and key not in payload["plan"] and values.get("mode")!="claim_only" and not values.get("target_layer"):
                        # The normalized unselected draft is valid storage, not execution.
                        continue
                    self.engine.validate([key],{key:execution_options(key,values)})
                if payload["plan"]:
                    self.engine.validate(payload["plan"],{
                        key:execution_options(key,options[key])
                        for key in payload["plan"]})
                receipt=self.storage.import_tabs(body["name"],payload)
            except (ValueError,TypeError,KeyError) as exc:
                raise ValidationError(str(exc)) from exc
        result=self.bootstrap()
        result["plan_import"]={**receipt,"review":payload["review"]}
        return result

    def set_plan(self, plan, *, daily=None):
        if not isinstance(plan, list) or not all(isinstance(key, str) for key in plan):
            raise ValidationError("任务计划必须是任务编号列表。")
        if len(set(plan)) != len(plan):
            raise ValidationError("任务计划中有重复项目。")
        plan = [canonical_key(key) for key in plan]
        if len(set(plan)) != len(plan):
            raise ValidationError("任务计划中有重复项目。")
        unknown = [key for key in plan if key not in TASK_IDS or key in RETIRED]
        if unknown:
                raise ValidationError(f"任务计划中包含未知项目：{unknown[0]}")
        with self._lock:
            if self._active_public_locked() is not None:
                raise ConflictError("任务正在执行，暂时不能修改任务计划。")
            if self._action_ctx is not None:
                raise ConflictError("受控领奖正在执行，暂时不能修改任务计划。")
            if self._boat_ctx is not None or getattr(self, "_inventory_ctx", None) is not None:
                raise ConflictError("逐项兑换正在执行，暂时不能修改任务计划。")
            if getattr(self, "_market_ctx", None) is not None:
                raise ConflictError("受控黑市操作正在执行，暂时不能修改任务计划。")
            if getattr(self, "_manhuang_ctx", None) is not None:
                raise ConflictError("多人蛮荒组队正在执行，请等待结束或先停止后再操作。")
            if daily is None:
                self.storage.replace_plan(plan)
            else:
                state = self._check_daily_locked(daily.get("revision"))
                changes = daily.get("changes")
                allowed = set(self._engine_status().get("real_tasks") or [])
                if not isinstance(changes, dict) or (set(plan) | set(changes)) - (allowed-RETIRED):
                    raise ValidationError("包含未接入的任务或无效选项。")
                normalized = {}
                try:
                    for key, values in changes.items():
                        if not isinstance(values, dict):
                            raise ValueError("任务选项格式错误。")
                        normalized[key] = normalize_options(key, values)
                        if normalized[key] != values:
                            raise ValueError("选项已变更，请刷新后重选。")
                        if key=="RUN_REBIRTH_TRIAL" and key not in plan and normalized[key].get("mode")!="claim_only" and not normalized[key].get("target_layer"):
                            continue
                        self.engine.validate([key], {key: execution_options(key,normalized[key])})
                    if plan:
                        merged = {**state["task_options"], **normalized}
                        self.engine.validate(plan, {k: execution_options(k,normalize_options(k,merged.get(k))) for k in plan})
                except ValueError as exc:
                    raise ValidationError(str(exc)) from exc
                periods = None
                if "event_periods" in daily:
                    projected, periods = self._daily_events(state,self._event_windows(),allowed)
                    if periods != daily["event_periods"]:
                        raise ConflictError("活动排期已变化，请刷新后确认。")
                if daily.get("preserve_saved_plan") is True:
                    if periods is None:
                        raise ValidationError("缺少当前活动排期，请刷新后保存。")
                    # The UI shows the projected plan: it contains temporarily
                    # auto-enabled events and hides closed activities. An option
                    # edit must not rewrite this view as the user's saved scheme.
                    removed = (set(projected) & allowed)-set(plan)
                    added = [k for k in plan if k not in projected]
                    stored = [k for k in state["plan"] if k not in removed and k not in RETIRED]
                    stored.extend(k for k in added if k not in stored)
                    explicit = removed | set(added)
                    self.storage.save_daily(stored,normalized,
                        event_periods={k:v for k,v in periods.items() if k in explicit},event_selection=plan)
                else:
                    self.storage.save_daily(plan, normalized, event_periods=periods)
        return self.bootstrap()

    def update_settings(self, payload):
        if not isinstance(payload, dict):
            raise ValidationError("设置内容格式不正确。")
        unknown = set(payload) - {"pace", "mode"}
        if unknown:
            raise ValidationError(f"暂不支持设置项：{sorted(unknown)[0]}")
        if "pace" in payload and payload["pace"] not in VALID_PACES:
            raise ValidationError("演练节奏只能是 fast、standard 或 slow。")
        if "mode" in payload and payload["mode"] not in ("demo", "real"):
            raise ValidationError("执行模式只能是 demo 或 real。")
        if self.real_only and "mode" in payload and payload["mode"] != "real":
            raise ValidationError("本产品只服务真实账号，不提供本地演练模式。")
        with self._lock:
            if self._active_public_locked() is not None:
                raise ConflictError("任务正在执行，暂时不能修改设置。")
            if self._action_ctx is not None:
                raise ConflictError("受控领奖正在执行，暂时不能修改设置。")
            if self._boat_ctx is not None or getattr(self, "_inventory_ctx", None) is not None:
                raise ConflictError("逐项兑换正在执行，暂时不能修改设置。")
            if getattr(self, "_market_ctx", None) is not None:
                raise ConflictError("受控黑市操作正在执行，暂时不能修改设置。")
            if getattr(self, "_manhuang_ctx", None) is not None:
                raise ConflictError("多人蛮荒组队正在执行，请等待结束或先停止后再操作。")
            if payload.get("mode") == "real":
                status = self._engine_status()
                if not status.get("ready"):
                    reason = "；".join(status.get("issues") or []) or "尚未就绪"
                    raise EngineNotReady(f"无法切换到真实模式：{reason}")
            if "pace" in payload:
                self.storage.set_pace(payload["pace"])
            if "mode" in payload:
                self.storage.set_mode(payload["mode"])
        return self.bootstrap()

    def set_task_options(self, task_key, options):
        task_key = canonical_key(task_key) if isinstance(task_key, str) else task_key
        if not isinstance(task_key, str) or task_key not in TASK_IDS or task_key in RETIRED:
            raise ValidationError("未知的任务编号。")
        try:
            normalized = normalize_options(task_key, options)
            if self.real_only and task_key == "RUN_ELITE_FREE" and normalized.get("sweep_list"):
                # Reject invalid lists and budgets before replacing the saved strategy.
                self.engine.validate([task_key], {task_key: execution_options(task_key,normalized)})
            # Match the existing real engine before persisting a draft; never widen an old plan.
            if self.real_only and task_key == "RUN_FOREST":
                if normalized["mode"] == "sweep" and normalized.get("sweep_use_all") is not True:
                    raise ValueError("神兽森林：请在计划次数中填 1，不使用旧版单次开关。未更改原方案。")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        with self._lock:
            if self._active_public_locked() is not None:
                raise ConflictError("任务正在执行，暂时不能修改任务选项。")
            if self._action_ctx is not None:
                raise ConflictError("受控领奖正在执行，暂时不能修改任务选项。")
            if self._boat_ctx is not None or getattr(self, "_inventory_ctx", None) is not None:
                raise ConflictError("逐项兑换正在执行，暂时不能修改任务选项。")
            if getattr(self, "_market_ctx", None) is not None:
                raise ConflictError("受控黑市操作正在执行，暂时不能修改任务选项。")
            if getattr(self, "_manhuang_ctx", None) is not None:
                raise ConflictError("多人蛮荒组队正在执行，请等待结束或先停止后再操作。")
            self.storage.set_task_options(task_key, normalized)
        return self.bootstrap()

    def start_run(self, task_keys=_SAVED_PLAN_SELECTION, *, daily=None, favorites_only=False):
        """Run the saved plan, or only the explicitly requested selected tasks.

        A single-task request is a one-run subset; it never edits the saved plan.
        """
        with self._lock:
            if self._active_public_locked() is not None:
                raise ConflictError("已有一轮任务正在执行。")
            if self._query_ctx is not None:
                raise ConflictError("只读查询仍在执行，请等待完成或停止后再启动任务。")
            if self._action_ctx is not None:
                raise ConflictError("受控领奖仍在执行，请等待结束或停止后再启动任务。")
            if self._boat_ctx is not None or getattr(self, "_inventory_ctx", None) is not None:
                raise ConflictError("逐项兑换仍在执行，请等待结束或停止后再启动任务。")
            if getattr(self, "_market_ctx", None) is not None:
                raise ConflictError("受控黑市操作仍在执行，请等待结束或停止后再启动任务。")
            if getattr(self, "_manhuang_ctx", None) is not None:
                raise ConflictError("多人蛮荒组队正在执行，请等待结束或先停止后再操作。")
            if self.farm.active:
                raise ConflictError("主线刷图仍在执行，请等待结束或停止后再启动每日任务。")
            if self.login_center.busy:
                raise ConflictError("账号登录验证正在进行，请先完成或取消登录。")
            self.require_play_session()
            state = self.storage.snapshot()
            if daily is not None:
                state = self._check_daily_locked(daily.get("revision"))
                state["plan"]=[k for k in state["plan"] if k not in RETIRED]
                if daily.get("include_events") is True or favorites_only:
                    allowed=set(self._engine_status().get("real_tasks") or [])
                    state["plan"], _ = self._daily_events(state,self._event_windows(),allowed)
                if favorites_only:
                    from .toolbox_bridge import favorite_batch
                    if task_keys is not _SAVED_PLAN_SELECTION or not self.real_only:
                        raise ValidationError("收藏执行不能与其他批次混用。")
                    catalog = public_catalog(set(self._engine_status().get("real_tasks") or []))
                    try:
                        state["plan"] = favorite_batch(self.storage.root, state["scope_key"],
                                                       catalog, state["plan"], TASKS, daily)
                    except (OSError, ValueError, ImportError) as exc:
                        raise ValidationError("收藏或勾选已变化，请刷新并重新确认。") from exc
                    if self.engine.execution_order(state["plan"]) != state["plan"]:
                        raise ValidationError("执行顺序与确认不符，请重新选择。")
                if daily.get("routine_only") is True:
                    if task_keys is not _SAVED_PLAN_SELECTION:
                        raise ValidationError("单项执行不能同时指定日常批次。")
                    # The compact desk excludes growth tasks. Derive the exact
                    # same list server-side; never run hidden growth selections.
                    state["plan"] = [k for k in state["plan"] if TASKS[k].get("group_id") != "growth-tasks"]
                if daily.get("whole_plan") is True:
                    if favorites_only or task_keys is not _SAVED_PLAN_SELECTION or daily.get("routine_only") or daily.get("include_events") is not True:
                        raise ValidationError("请使用完整方案入口。")
                    windows=self._event_windows()
                    state["plan"]=[k for k in state["plan"] if k not in windows or windows[k]["state"]=="open"]
                    if any(TASKS[k].get("paid") for k in state["plan"]):
                        raise ValidationError("需要付费确认的项目不能一键执行。")
                expected = state["plan"] if task_keys is _SAVED_PLAN_SELECTION else task_keys
                if (daily.get("confirmed") != expected or not expected or
                        (task_keys is not _SAVED_PLAN_SELECTION and
                         (not isinstance(expected, list) or len(expected) != 1))):
                    raise ValidationError("实际任务与确认列表不一致。")
                if "task_options" in daily:
                    snapshot=daily["task_options"]
                    if not isinstance(snapshot,dict) or set(snapshot)!=set(expected):
                        raise ValidationError("确认的选项与任务不一致。")
                    for key, fields in snapshot.items():
                        if key not in TASKS or not isinstance(fields,dict):
                            raise ValidationError("确认选项格式无效。")
                        try:
                            normalized=normalize_options(key,fields)
                            saved=normalize_options(key,state["task_options"].get(key))
                        except ValueError as exc:
                            raise ValidationError("确认选项无效。") from exc
                        if fields!=normalized or normalized!=saved:
                            raise ConflictError("任务设置已变化，请重新核对后执行。")
            if favorites_only and daily is None:
                raise ValidationError("缺少收藏确认列表。")
            saved_plan = [k for k in state["plan"] if k not in RETIRED]
            standalone=(daily is not None and daily.get("standalone") is True
                        and task_keys is not _SAVED_PLAN_SELECTION and len(task_keys)==1
                        and isinstance(task_keys[0],str) and task_keys[0] in TASK_IDS
                        and task_keys[0] in self._engine_status().get("real_tasks",[])
                        and task_keys[0] not in RETIRED and not TASKS[task_keys[0]].get("paid"))
            if not saved_plan and not standalone:
                raise ValidationError("还没有选择任务，请先勾选至少一项。")
            single_selection = task_keys is not _SAVED_PLAN_SELECTION
            if single_selection:
                if not isinstance(task_keys, list) or not task_keys:
                    raise ValidationError("请指定本次要单独执行的一项任务。")
                if any(not isinstance(key, str) or not key.strip() for key in task_keys):
                    raise ValidationError("单项执行的任务标识无效。")
                plan = [canonical_key(key) for key in task_keys]
                if any(key in RETIRED for key in plan):
                    raise ValidationError("该独立任务已下线，请刷新工作台并重新选择。")
                if len(set(plan)) != len(plan):
                    raise ValidationError("单项执行不能重复指定同一项任务。")
                if not standalone and any(key not in saved_plan for key in plan):
                    raise ValidationError("只能单独执行已保存在今日计划中的任务，请先勾选该任务。")
            else:
                plan = saved_plan
            if daily is not None:
                if not isinstance(daily.get("windows", {}), dict):
                    raise ValidationError("活动信息无效。")
                windows = self._event_windows()
                for key in plan:
                    if key not in windows:
                        continue
                    if windows[key]["state"] != "open":
                        raise ConflictError("限时任务当前未开放或配置待核对，请刷新方案。")
                    if (daily.get("windows") or {}).get(key) != windows[key]:
                        raise ConflictError("限时活动已变化，请刷新并重新确认。")
            pace = state["settings"]["pace"]
            mode = "real" if self.real_only else state["settings"].get("mode", "demo")
            run_id = f"run-{uuid.uuid4().hex[:12]}"
            # 真实执行按原执行器的固定前置组展示和处理；保存的计划本身不被偷偷改写。
            ordered_plan = self.engine.execution_order(plan) if mode == "real" else plan
            purchase = None
            resume = None
            if daily and "resume_quota" in daily:
                note = self.quota_note(state.get("scope_key"))
                if (not note or note["id"] != daily["resume_quota"] or note["revision"] != daily["revision"]
                        or not self.ticket_enabled(note["scope"]) or not standalone or len(plan) != 1):
                    raise ValidationError("续跑信息已变更，请重新选择任务。")
                resume = next((q for q in note["items"] if q["key"] == plan[0]), None)
                if not resume or plan[0] not in {"RUN_NIGHTMARE_FREE","RUN_MANHUANG","RUN_DEMON_TOWER2","RUN_WANXIANG","RUN_FOREST","RUN_NIGHTMARE_SKY","RUN_HALO_SOLO","RUN_FAIRY_REWARD"}:
                    raise ValidationError("此任务暂不支持续跑。")
                approval = daily.get("purchase")
                if (not isinstance(approval,dict) or approval.get("confirmed") is not True
                        or set(approval)!={"confirmed","qty","total"} or not resume.get("actor")
                        or not resume.get("stamp") or not resume.get("price") or type(resume.get("balance")) is not int):
                    raise ValidationError("请重新核对购买金额并确认。")
                qty, total = approval["qty"], approval["total"]
                if (type(qty) is not int or not 1<=qty<=min(resume["missing"],99 if plan[0]=="RUN_NIGHTMARE_FREE" else 5)
                        or type(total) is not int or total!=qty*resume["price"] or total<=0 or total>resume["balance"]):
                    raise ValidationError("点券不足或购买数量、总价不符。")
                purchase = dict(resume,qty=qty,total=total,slot=int(note["scope"].split(":")[1]),expires=note["expires"])
            task_specs = []
            tasks = []
            display_name = lambda key, label, windows: label
            if mode == "real":
                if daily is None:
                    try:
                        windows = self._event_windows()
                    except Exception:
                        windows = {}
                try:
                    from .updater import _modules
                    _modules()
                    from my_daily_catalog import log_task_name
                    display_name = log_task_name
                except (ImportError, OSError, RuntimeError):
                    pass
            else:
                windows = {}
            for key in ordered_plan:
                task = TASKS[key]
                options = normalize_options(key, state["task_options"].get(key))
                if resume:
                    field = "times" if key in ("RUN_NIGHTMARE_FREE","RUN_WANXIANG") else "rounds"
                    if key=="RUN_FOREST":
                        field={"manual":"manual_limit","sweep":"sweep_limit"}[options["mode"]]
                    elif key=="RUN_NIGHTMARE_SKY":
                        field="times"
                    elif key=="RUN_HALO_SOLO":
                        field="attempts"
                    if key=="RUN_FAIRY_REWARD":
                        if resume["missing"]!=1 or purchase["qty"]!=1:
                            raise ValidationError("一次只能补一次派遣")
                    elif not 1 <= resume["missing"] <= int(options[field]):
                        raise ValidationError("剩余次数异常，请重新选择。")
                    if key!="RUN_FAIRY_REWARD":
                        options[field] = purchase["qty"] if key=="RUN_FOREST" else str(purchase["qty"])
                    options = normalize_options(key, options)
                summary = summarize_options(task, options)
                task_specs.append({
                    "key": key, "label": task["label"],
                    "summary": summary, "options": copy.deepcopy(options),
                })
                tasks.append({
                    "key": key, "label": (self._xianjing_title(state.get("scope_key")) if key=="RUN_XIANJING_CLAIM"
                                           else display_name(key, task["label"], windows)),
                    "summary": summary, "options": copy.deepcopy(options),
                    "status": "pending",
                })
            if mode == "real":
                status = self._engine_status()
                if not status.get("ready"):
                    reason = "；".join(status.get("issues") or []) or "尚未就绪"
                    raise EngineNotReady(f"真实执行环境尚未就绪：{reason}")
                real_options = {spec["key"]: execution_options(spec["key"], copy.deepcopy(spec["options"])) for spec in task_specs}
                try:
                    self.engine.validate(ordered_plan, real_options)
                except ValueError as exc:
                    raise ValidationError(str(exc)) from exc
            record = {
                "id": run_id,
                "started_at": utc_now(),
                "ended_at": None,
                "status": "running",
                "mode": "legacy_real" if mode == "real" else "local_demo",
                "selection": "favorites" if favorites_only else "single" if single_selection else "plan",
                "routine_scope": state.get("scope_key"),
                "pace": pace,
                "total": len(plan),
                "completed": 0,
                "current_index": None,
                "tasks": tasks,
                "result": None,
            }
            self._quota_note = None
            active = _ActiveRun(record=record)
            active.purchase = purchase
            active.quota_revision = (daily or {}).get("revision")
            self._active = active
            if mode == "real":
                if single_selection:
                    scope_note = f"本次仅执行单项：{tasks[0]['label']}；今日计划中的其他项目不会运行，已保存的勾选与策略保持不变。"
                else:
                    scope_note = (f"仅执行本页收藏，共 {len(plan)} 项。" if favorites_only else f"开始真实执行，共 {len(plan)} 项。")
                self.storage.append_log("warn", f"[真实] {scope_note}将登录真实账号并发送游戏请求，请勿同时操作同一账号。", run_id)
                target = self._run_real_worker
                task_args = (active, tuple(ordered_plan), real_options)
            else:
                if single_selection:
                    scope_note = f"本次仅演练单项：{tasks[0]['label']}；今日计划中的其他项目不会运行。"
                else:
                    scope_note = f"开始本地演练，共 {len(plan)} 项。"
                self.storage.append_log("info", f"[演练] {scope_note}", run_id)
                target = self._run_worker
                task_args = (active, tuple(task_specs), self._pace_seconds[pace])
            worker = threading.Thread(
                target=target,
                args=task_args,
                name=f"lanyue-{run_id}",
                daemon=True,
            )
            active.thread = worker
            worker.start()
        return self.bootstrap()

    def start_elite_clear(self, body):
        """Start one explicitly confirmed real elite-clear run without editing the saved plan."""
        base = {"scope", "fingerprint", "confirm"}
        if not isinstance(body, dict) or set(body) not in (base, base | {"stone_rounds"}):
            raise ValidationError("精英通关请求格式无效。")
        rounds = body.get("stone_rounds")
        if "stone_rounds" in body and (type(rounds) is not int or not 1 <= rounds <= 4):
            raise ValidationError("万能强化石每次最多选择 1 至 4 轮。")
        if body.get("confirm") is not True:
            raise ValidationError("请明确确认本次真实精英通关。")
        scope = body.get("scope")
        fingerprint = body.get("fingerprint")
        if not isinstance(scope, str) or not scope:
            raise ValidationError("缺少当前角色存档范围，请刷新后重试。")
        if not isinstance(fingerprint, str) or len(fingerprint) != 64 or any(c not in "0123456789abcdef" for c in fingerprint):
            raise ValidationError("精英通关策略指纹无效，请刷新后重试。")
        with self._lock:
            if not self.real_only:
                raise ConflictError("一键通关只在内置真实引擎下开放，本地演练不会伪装成真实通关。")
            if self._active_public_locked() is not None:
                raise ConflictError("已有一轮任务正在执行。")
            if self._query_ctx is not None:
                raise ConflictError("只读查询仍在执行，请等待完成或停止后再启动通关。")
            if self._action_ctx is not None:
                raise ConflictError("受控领奖仍在执行，请等待结束或停止后再启动通关。")
            if self._boat_ctx is not None or getattr(self, "_inventory_ctx", None) is not None:
                raise ConflictError("逐项兑换仍在执行，请等待结束或停止后再启动通关。")
            if getattr(self, "_market_ctx", None) is not None:
                raise ConflictError("受控黑市操作仍在执行，请等待结束或停止后再启动通关。")
            if getattr(self, "_manhuang_ctx", None) is not None:
                raise ConflictError("多人蛮荒组队正在执行，请等待结束或先停止后再操作。")
            if self.farm.active:
                raise ConflictError("主线刷图仍在执行，请等待结束或停止后再启动通关。")
            if self.login_center.busy:
                raise ConflictError("账号登录验证正在进行，请先完成或取消登录。")
            state = self.storage.snapshot()
            if self.storage.current_scope() != scope or self.accounts.active_scope() != scope:
                raise ConflictError("当前角色存档已切换，请重新核对精英策略后再确认。")
            status = self._engine_status()
            preview = self._clear_execution_preview(state, status, scope)
            if not preview.get("available"):
                raise ValidationError(preview.get("reason") or "精英通关暂不可用。")
            if fingerprint != preview["fingerprint"]:
                raise ConflictError("精英通关策略已更改，请重新核对摘要后再确认。")
            key = preview["key"]
            task = TASKS[key]
            options = normalize_options(key, state["task_options"].get(key))
            summary = preview["summary"]
            if rounds is not None:
                options = {"mode": "universal", "rounds": rounds}
                summary = f"万能强化石 · 最多免费首翻 {rounds} 次 · 服务器今日上限 4 次"
                pace_note = "自动选已通关且有额度的精英关，不拾取场景物品，不出售，不续翻。"
            elif options["mode"] == "stone":
                pace_note = "场景只捡强化石，首张免费牌奖励全留，不出售。"
            elif options["mode"] == "sweep":
                pace_note = "速通能量扫荡；逐轮核对能量与每日免费额度，不购买次数、不翻牌。"
            elif options["mode"] == "card":
                pace_note = "协议通关并仅翻首张免费牌；异常或正消耗立即停止，不购买翻牌。"
            else:
                pace_note = "仅协议通关、不翻牌；不领取额外收费奖励。"
            run_id = f"clear-{uuid.uuid4().hex[:12]}"
            real_options = {key: execution_options(key,copy.deepcopy(options))}
            try:
                self.engine.validate([key], real_options)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
            record = {
                "id": run_id, "started_at": utc_now(), "ended_at": None,
                "status": "running", "mode": "legacy_real", "oneclick": "elite", "routine_scope": scope,
                "pace": state["settings"]["pace"], "total": 1, "completed": 0,
                "current_index": None,
                "tasks": [{"key": key, "label": task["label"], "summary": summary,
                           "options": copy.deepcopy(options), "status": "pending"}],
                "result": None,
            }
            active = _ActiveRun(record=record)
            self._active = active
            self.storage.append_log("warn", f"{FARM_PATH} · 一键通关 · 开始真实精英通关：{summary}。{pace_note} 本次不改写已选任务计划。", run_id)
            worker = threading.Thread(target=self._run_real_worker, args=(active, (key,), real_options),
                                      name=f"lanyue-{run_id}", daemon=True)
            active.thread = worker
            worker.start()
        return self.bootstrap()

    def _apply_engine_report_locked(self, active, report, final=False):
        record = active.record
        if final:
            active.final_report = copy.deepcopy(report)
        by_key = {}
        for row in record["tasks"]:
            by_key[row["key"]] = row
        for item in report.get("tasks") or []:
            key = item.get("key")
            row = by_key.get(key)
            if row is None:
                continue
            status = item.get("status")
            message = str(item.get("message") or "").strip()[:400]
            mapped = {"running": "active", "complete": "done", "skipped": "skipped", "failed": "failed", "fatal": "failed", "pending": "pending", "stopped": "stopped"}.get(status)
            if mapped is None or mapped == row["status"]:
                if message and message != row.get("message"):
                    row["message"] = message
                continue
            row["status"] = mapped
            if message:
                row["message"] = message
            label = row["label"]
            run_id = record["id"]
            if mapped == "active":
                self.storage.append_log("info", f"[真实] 正在执行：{label}｜{row['summary']}", run_id)
            elif mapped == "done":
                self.storage.append_log("success", f"[真实] 已完成：{label}", run_id)
            elif mapped == "skipped":
                suffix = f"（{message}）" if message else ""
                self.storage.append_log("info", f"[真实] 已跳过：{label}{suffix}", run_id)
            elif mapped == "stopped":
                suffix = f"：{message}" if message else ""
                self.storage.append_log("warn", f"[真实] 已手动停止：{label}{suffix}", run_id)
            elif mapped == "failed":
                prefix = "已中止" if status == "fatal" else "失败"
                suffix = f"：{message}" if message else ""
                self.storage.append_log("error" if prefix == "失败" else "warn", f"[真实] {prefix}：{label}{suffix}", run_id)
        record["completed"] = sum(1 for row in record["tasks"] if row["status"] in ("done", "skipped", "failed"))
        running = [index for index, row in enumerate(record["tasks"]) if row["status"] == "active"]
        if running:
            record["current_index"] = running[0]

    def _run_real_worker(self, active, plan, task_options):
        record = active.record
        run_id = record["id"]
        total = len(plan)
        failed_event = None

        shortages = {}
        def emit(event):
            nonlocal failed_event
            if not isinstance(event, dict):
                return
            kind = event.get("type")
            with self._lock:
                if kind == "xianjing_title" and event.get("title") in ("斗战胜佛","旃檀功德佛","瞬影天龙","显圣真君","净坛使者","金身罗汉","八部天龙","九尾圣狐","仙晶任务"):
                    scope=record.get("routine_scope")
                    if scope:
                        titles=getattr(self,"_xianjing_titles",{})
                        titles[scope]=event["title"]
                        self._xianjing_titles=titles
                        for row in record.get("tasks",[]):
                            if row.get("key")=="RUN_XIANJING_CLAIM":row["label"]=event["title"]
                elif kind == "quota" and event.get("key") in plan:
                    shortages[event["key"]] = event
                elif kind == "log":
                    text = str(event.get("text") or "").strip()
                    if text:
                        self.storage.append_log("info", f"[真实] {text[:4000]}", run_id)
                elif kind == "report":
                    self._apply_engine_report_locked(active, event.get("report") or {})
                elif kind == "finished":
                    self._apply_engine_report_locked(active, event.get("report") or {}, final=True)
                elif kind == "failed":
                    failed_event = {
                        "code": str(event.get("code") or "engine_failed")[:80],
                        "message": str(event.get("message") or "执行器意外结束").strip()[:500],
                    }

        try:
            kwargs = {"purchase": active.purchase} if active.purchase else {}
            # Only these approved purchase commands are protected by the current
            # official SecondPassword table. No other task opens the vault.
            if active.purchase and active.purchase.get("key") in {
                    "RUN_FOREST", "RUN_DEMON_TOWER2", "RUN_WANXIANG",
                    "RUN_NIGHTMARE_FREE", "RUN_MANHUANG"}:
                pin = secondary.for_action(self, record.get("routine_scope"))
                if pin:
                    kwargs["secondary_password"] = pin
            self.engine.run(run_id, list(plan), task_options, emit, active.cancel, **kwargs)
        except Exception as exc:
            failed_event = {"code": "worker_exception", "message": f"{type(exc).__name__}: {exc}"[:500]}
        report = active.final_report
        with self._lock:
            record["current_index"] = None
            record["ended_at"] = utc_now()
            for row in record["tasks"]:
                if row["status"] == "active":
                    row["status"] = "stopped"
            if active.cancel.is_set():
                record["status"] = "stopped"
                record["result"] = "cancelled"
                for row in record["tasks"]:
                    if row["status"] == "pending":
                        row["status"] = "stopped"
                        row["message"] = "手动停止后未执行"
                        self.storage.append_log("warn", f"[真实] - {row['label']}（未执行）：手动停止后未执行", run_id)
                    elif row["status"] == "stopped" and not row.get("message"):
                        row["message"] = "已手动停止；如已发送请求，请核对游戏进度后再运行。"
                if failed_event:
                    record["error"]=failed_event["message"]
                    self.storage.append_log("warn", "[真实] "+failed_event["message"], run_id)
                self.storage.append_log("warn", f"[真实] 已手动停止，处理 {record['completed']} / {total} 项。原进程已结束。", run_id)
            elif failed_event is not None:
                record["status"] = "failed"
                record["result"] = "failed"
                record["error"] = failed_event["message"]
                self.storage.append_log("error", f"[真实] 执行器未能正常完成：{failed_event['message']}", run_id)
            elif report is None:
                record["status"] = "failed"
                record["result"] = "failed"
                record["error"] = "执行器没有返回结果汇总。"
                self.storage.append_log("error", "[真实] 执行器没有返回结果汇总。", run_id)
            elif report.get("status") == "stopped":
                record["status"] = "stopped"
                record["result"] = "blocked"
                for row in record["tasks"]:
                    if row["status"] == "pending":
                        row["status"] = "stopped"
                self.storage.append_log("warn", f"[真实] 原执行器安全中止：处理 {record['completed']} / {total} 项，详情见上方。", run_id)
            else:
                failed_count = sum(1 for row in record["tasks"] if row["status"] == "failed")
                record["status"] = "completed"
                record["result"] = "completed_with_issues" if failed_count else "completed"
                if failed_count:
                    self.storage.append_log("warn", f"[真实] 本轮结束：{total} 项中 {failed_count} 项失败或中止，请核对逐项结果。", run_id)
                else:
                    self.storage.append_log("success", f"[真实] 本轮结束，共处理 {total} 项。", run_id)
            if (shortages and not active.purchase and record["result"] == "completed"
                    and getattr(active,"quota_revision",None) and self.ticket_enabled(record.get("routine_scope"))):
                for row in record["tasks"]:
                    if row["key"] in shortages:
                        row.update(status="stopped", message="次数不足，已停止此项。")
                record["result"] = "completed_with_issues"
                self.storage.append_log("warn", "次数不足，已停止：" + "、".join(r["label"] for r in record["tasks"] if r["key"] in shortages), run_id)
                self._quota_note = dict(id=run_id,scope=record["routine_scope"],revision=active.quota_revision,
                                        expires=monotonic()+600, items=list(shortages.values()))
            self.storage.save_run(record)
            self._active = None

    def _run_worker(self, active, task_specs, step_seconds):
        record = active.record
        run_id = record["id"]
        total = len(task_specs)
        cancelled = False

        for index, spec in enumerate(task_specs):
            if active.cancel.is_set():
                cancelled = True
                break
            label = spec["label"]
            with self._lock:
                record["current_index"] = index
                record["tasks"][index]["status"] = "active"
                self.storage.append_log(
                    "info",
                    f"[演练] 正在执行：{label}｜{spec['summary']}",
                    run_id,
                )

            if active.cancel.wait(step_seconds):
                cancelled = True
                with self._lock:
                    record["tasks"][index]["status"] = "stopped"
                break

            with self._lock:
                record["tasks"][index]["status"] = "done"
                record["completed"] = index + 1
                self.storage.append_log(
                    "success",
                    f"[演练] 已完成：{label}（{spec['summary']}）",
                    run_id,
                )

        with self._lock:
            record["ended_at"] = utc_now()
            record["current_index"] = None
            if cancelled or active.cancel.is_set():
                record["status"] = "stopped"
                self.storage.append_log(
                    "warn",
                    f"[演练] 已手动停止，完成 {record['completed']} / {total} 项。",
                    run_id,
                )
            else:
                record["status"] = "completed"
                self.storage.append_log(
                    "success",
                    f"[演练] 本地演练完成：{total} 项全部走完。",
                    run_id,
                )
            self.storage.save_run(record)
            self._active = None

    def stop_run(self, *, expected_id=None):
        with self._lock:
            active = self._active
            if expected_id is not None and active and active.record["id"] != expected_id:
                raise ConflictError("运行批次已变化，请刷新。")
            if active is None:
                return self.bootstrap()
            if not active.cancel.is_set():
                active.record["stop_requested"] = True
                active.cancel.set()
                self.storage.append_log("warn", "已请求停止；禁止继续提交后续请求，正在结束本轮。", active.record["id"])
            worker = active.thread
        if (active.record.get("mode")=="legacy_real" and worker and worker.is_alive()
                and callable(getattr(self.engine,"request_stop",None))):
            try:
                if self.engine.request_stop(active.record["id"]):
                    return self.bootstrap()
            except OSError:
                pass
        if worker is not None and worker is not threading.current_thread():
            # 真实模式先给执行进程一个短宽限；引擎本身会终止并回收自己的子进程。
            graceful = 0.2 if active.record.get("mode") == "legacy_real" else 2.5
            worker.join(timeout=graceful)
            if worker.is_alive() and active.record.get("mode") == "legacy_real":
                try:
                    self.engine.stop(active.record["id"])
                except Exception:
                    pass
            if worker is not None and worker.is_alive():
                worker.join(timeout=3.5)
        return self.bootstrap()

    def current_logs(self):
        """Lightweight local-only polling; independent task pages need no bootstrap or game request."""
        with self._lock:
            scope = self.storage.current_scope()
            farm = self.farm.snapshot()
            if farm.get("scope") != scope or farm.get("logs_persisted"):
                farm = None
            else:
                farm = {k: farm.get(k) for k in ("id","scope","status","lines","summary","error","ended_at","logs_cleared")}
            busy = bool(self._active_public_locked() or self._query_ctx or self._action_ctx
                        or self._boat_ctx or getattr(self, "_inventory_ctx", None)
                        or getattr(self, "_market_ctx", None) or getattr(self, "_manhuang_ctx", None)
                        or self.farm.active)
            return {"scope": scope, "logs": display_log_rows(self.storage.logs_for_scope(scope), self.storage.log_receipts(), _QUERY_LOG_LABELS), "busy": busy, "farm": farm}

    def clear_scope_logs(self, expected_scope):
        """Remove only the logs displayed for the current save, not its run history."""
        with self._lock:
            self._sync_plan_scope_locked()
            scope = self.storage.current_scope()
            if not scope or not isinstance(expected_scope, str) or expected_scope != scope:
                raise ConflictError("当前存档已变化，请刷新后再清空日志。")
            self._account_idle_locked("清空日志")
            self.storage.clear_logs(scope=scope)
            with self.farm._lock:
                if self.farm._state and self.farm._state.get("scope") == scope:
                    # Keep the farm receipt and progress; omit it from the log dock.
                    self.farm._state["logs_cleared"] = True
        return self.bootstrap()

    def clear_logs(self):
        with self._lock:
            if self._active_public_locked() is not None:
                raise ConflictError("任务正在执行，暂时不能清空日志。")
            if self._action_ctx is not None:
                raise ConflictError("受控领奖正在执行，暂时不能清空日志。")
            if self._boat_ctx is not None or getattr(self, "_inventory_ctx", None) is not None:
                raise ConflictError("逐项兑换正在执行，暂时不能清空日志。")
            if getattr(self, "_market_ctx", None) is not None:
                raise ConflictError("受控黑市操作正在执行，暂时不能清空日志。")
            if getattr(self, "_manhuang_ctx", None) is not None:
                raise ConflictError("多人蛮荒组队正在执行，请等待结束或先停止后再操作。")
            self.storage.clear_logs()
        return self.bootstrap()

    def clear_runs(self):
        with self._lock:
            if self._active_public_locked() is not None:
                raise ConflictError("任务正在执行，暂时不能清空执行记录。")
            if self._action_ctx is not None:
                raise ConflictError("受控领奖正在执行，暂时不能清空执行记录。")
            if self._boat_ctx is not None or getattr(self, "_inventory_ctx", None) is not None:
                raise ConflictError("逐项兑换正在执行，暂时不能清空执行记录。")
            if getattr(self, "_market_ctx", None) is not None:
                raise ConflictError("受控黑市操作正在执行，暂时不能清空执行记录。")
            if getattr(self, "_manhuang_ctx", None) is not None:
                raise ConflictError("多人蛮荒组队正在执行，请等待结束或先停止后再操作。")
            self.storage.clear_runs()
        return self.bootstrap()
