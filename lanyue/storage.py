"""本机 JSON 持久化：任务计划、日志与演练记录。"""

from __future__ import annotations

import copy
import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .catalog import (
    DEFAULT_PLAN,
    TASK_IDS,
    TASKS,
    canonical_key,
    default_options,
    normalize_options,
    numeric_daily_options,
)

RETIRED = frozenset(("RUN_FUN_CAVE_PUBLISH","RUN_WHITE_DRAGON","RUN_LANDING_NEW","RUN_ELITE_STONE",
    "RUN_GROWTH_DUNGEON","RUN_GROWTH_MANHUANG","RUN_GROWTH_HALO","RUN_GROWTH_DAN","RUN_GROWTH_POINT","RUN_GROWTH_CLAIM_ONLY","RUN_PET_PVE_FIRST",
    "RUN_TIME_ENERGY","RUN_GROWTH_ACCEPTALL"))

def _migrate_pet_plan(plan,options):
    old,new="RUN_PET_PVE_FIRST","RUN_PET_PVE_DAILY"
    if old not in plan:return plan
    both=new in plan
    opt=dict(options.get(new) or default_options(new))
    opt["mode"]=("first_then_sweep" if opt.get("mode")=="sweep" else "first_then_manual") if both else "first"
    options[new]=normalize_options(new,opt)
    return list(dict.fromkeys(new if k==old else k for k in plan))
MAX_LOGS = 1200
MAX_LOG_MESSAGE = 4000
MAX_RUNS = 20
MAX_ACTIONS = 50
MAX_BOAT_EXECUTIONS = 20
MAX_MARKET_EXECUTIONS = 20
MAX_INVENTORY_EXECUTIONS = 20
MAX_MANHUANG_EXECUTIONS = 20
VALID_PACES = ("fast", "standard", "slow")
VALID_MODES = ("demo", "real")
VALID_LEVELS = ("info", "success", "warn", "error")
ACTION_STATUSES = (
    "running", "submitting", "verifying", "done", "skipped",
    "failed", "stopped", "unknown",
)
GLOBAL_BOOK = "global"
SCOPE_KEY = re.compile(r"[0-9a-f]{16}:[0-7]\Z")
_AUTO_SCOPE = object()
LOG_TASK_KINDS = frozenset(("other", "failed", "skipped", "pending"))


def utc_now():
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


class Storage:
    """单文件状态存储。

    所有写操作都在锁内完成，并通过同目录临时文件原子替换，避免写到一半时
    留下损坏的 state.json。读取方拿到的是副本，不能直接修改内部状态。
    """

    def __init__(self, data_dir):
        self.root = Path(data_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "state.json"
        self._lock = threading.RLock()
        self._state = self._load()

    @staticmethod
    def _defaults():
        task_options = {}
        for key in TASKS:
            task_options[key] = default_options(key)
        return {
            "schema": 4,
            "quota_mode_version": 1,
            "plan": list(DEFAULT_PLAN),
            "scope_key": None,
            "schemes": {},
            "plan_books": {GLOBAL_BOOK: Storage._blank_book()},
            "settings": {"pace": "standard", "mode": "demo"},
            "pvp_preferences": {},
            "task_options": task_options,
            "logs": [],
            "runs": [],
            "actions": [],
            "boat_executions": [],
            "market_executions": [],
            "inventory_executions": [],
            "manhuang_executions": [],
        }

    @staticmethod
    def _clean_scheme(raw):
        if not isinstance(raw, dict) or not isinstance(raw.get("plan"), list):
            return None
        plan = list(dict.fromkeys(
            mapped for key in raw["plan"] if isinstance(key, str)
            for mapped in (canonical_key(key),) if mapped in TASK_IDS
        ))
        options = {key: default_options(key) for key in TASKS}
        stored = raw.get("task_options")
        if isinstance(stored, dict):
            for key, value in stored.items():
                key = canonical_key(key)
                if key not in TASKS:
                    continue
                try:
                    options[key] = default_options(key) if value == default_options(key) else normalize_options(key, value)
                except ValueError:
                    pass
        return {"plan": _migrate_pet_plan(plan,options), "task_options": options}

    @staticmethod
    def _clean_logs(value):
        if not isinstance(value, list):
            return []
        cleaned = []
        for item in value[-MAX_LOGS:]:
            if not isinstance(item, dict):
                continue
            ts = item.get("ts")
            message = item.get("message")
            if not isinstance(ts, str) or not isinstance(message, str):
                continue
            level = item.get("level") if item.get("level") in VALID_LEVELS else "info"
            cleaned.append(
                {
                    "id": str(item.get("id") or uuid.uuid4().hex),
                    "ts": ts,
                    "level": level,
                    "message": message[:MAX_LOG_MESSAGE],
                    "scope": item.get("scope") if isinstance(item.get("scope"), str) and SCOPE_KEY.fullmatch(item["scope"]) else None,
                    "task_kind": item.get("task_kind") if isinstance(item.get("task_kind"), str) and item["task_kind"] in LOG_TASK_KINDS else None,
                    "run_id": item.get("run_id")
                    if isinstance(item.get("run_id"), str)
                    else None,
                }
            )
        return cleaned

    @staticmethod
    def _clean_runs(value):
        if not isinstance(value, list):
            return []
        return [copy.deepcopy(item) for item in value[:MAX_RUNS] if isinstance(item, dict)]

    @staticmethod
    def _clean_actions(value):
        if not isinstance(value, list):
            return []
        rows = []
        for item in value[:MAX_ACTIONS]:
            if not isinstance(item, dict):
                continue
            record = copy.deepcopy(item)
            if record.get("status") in ("running", "submitting", "verifying"):
                # A dead process cannot be resumed safely. Even if it had not
                # reached the boundary, only the prior process could know that.
                # Present the conservative outcome and require explicit review.
                record["status"] = "unknown"
                record["ended_at"] = record.get("ended_at") or utc_now()
                record["submitted"] = True
                record["summary"] = "上次受控操作在结束前中断，结果未确认。" if record.get("action_id") in ("river_status","cup_status") else "上次受控领奖在结束前中断，结果未确认。"
                record["message"] = (
                    "工作台在受控领奖结束前退出。无法确认是否已领取，请先在游戏内核对天数与余额，"
                    "再决定是否重新尝试；工作台不会自动重试。"
                )
                if record.get("mode")=="station":
                    record["summary"]="操作中断，结果未核实。"
                    record["message"]="请先在游戏内核对物品、次数与余额，不要重复提交。"
                if record.get("action_id") in ("river_status","cup_status"):
                    record["message"]="请先在游戏内核对报名或竞猜记录，不要重复提交。"
                if record.get("action_id")=="rebirth_vote":
                    record["summary"]="上次投票在结束前中断，结果未确认。"
                    record["message"]="请在游戏内核对已投票标记；本期不会重复提交。"
                record["facts"] = []
                record["rows"] = []
                record["note"] = ""
            if record.get("status") not in ACTION_STATUSES:
                continue
            rows.append(record)
        return rows

    def _load(self):
        state = self._defaults()
        if not self.path.exists():
            return state
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return state
        if not isinstance(raw, dict):
            return state

        plan = raw.get("plan")
        if isinstance(plan, list):
            # v0.1 may contain retired demo keys (e.g. 竞技场). Keep every
            # still-valid selection instead of discarding the whole plan.
            cleaned_plan = list(dict.fromkeys(
                mapped for key in plan if isinstance(key, str)
                for mapped in (canonical_key(key),) if mapped in TASK_IDS
            ))
            if plan or not cleaned_plan:
                state["plan"] = cleaned_plan

        state["plan_books"] = self._read_books(raw.get("plan_books"))
        scope_key = raw.get("scope_key")
        if isinstance(scope_key, str) and SCOPE_KEY.fullmatch(scope_key):
            state["scope_key"] = scope_key
        stored_schemes = raw.get("schemes")
        if isinstance(stored_schemes, dict):
            for key, value in list(stored_schemes.items())[:128]:
                if not isinstance(key, str) or SCOPE_KEY.fullmatch(key) is None:
                    continue
                clean = self._clean_scheme(value)
                if clean is not None:
                    state["schemes"][key] = clean

        # A legacy account/slot book is migrated once. The working plan and
        # its active tab remain authoritative; other scoped copies stay archived.
        if GLOBAL_BOOK not in state["plan_books"]:
            book = copy.deepcopy(state["plan_books"].get(state["scope_key"]) or self._blank_book())
            names = {x["name"].casefold() for x in book["items"]}
            ids = {x["id"] for x in book["items"]}
            for scope, old in state["plan_books"].items():
                if scope == state["scope_key"]:
                    continue
                for row in old["items"]:
                    if len(book["items"]) >= 20 or row["name"].casefold() in names:
                        continue
                    payload = state["schemes"].get(scope) if row["id"] == old["active"] else row.get("saved")
                    if payload is None:
                        continue
                    item = copy.deepcopy(row)
                    if item["id"] in ids:
                        item["id"] = uuid.uuid5(uuid.NAMESPACE_OID, scope + ":" + item["id"]).hex
                    item["saved"] = self._compact_plan(payload)
                    names.add(item["name"].casefold())
                    ids.add(item["id"])
                    book["items"].append(item)
            state["plan_books"][GLOBAL_BOOK] = book

        settings = raw.get("settings")
        if isinstance(settings, dict):
            if settings.get("pace") in VALID_PACES:
                state["settings"]["pace"] = settings["pace"]
            if settings.get("mode") in VALID_MODES:
                state["settings"]["mode"] = settings["mode"]

        pvp_preferences=raw.get("pvp_preferences")
        if isinstance(pvp_preferences,dict):
            from .pvp import KINDS,build_job
            from .service import ValidationError
            for scope,kinds in pvp_preferences.items():
                if not isinstance(scope,str) or not SCOPE_KEY.fullmatch(scope) or not isinstance(kinds,dict):continue
                for kind,params in kinds.items():
                    try:
                        if kind not in KINDS:continue
                        _,normalized=build_job(kind,params)
                    except (ValueError,TypeError,ValidationError):
                        # Invalid local preferences must not corrupt other settings.
                        continue
                    state["pvp_preferences"].setdefault(scope,{})[kind]=normalized

        stored_options = raw.get("task_options")
        if isinstance(stored_options, dict):
            for stored_key, stored_value in stored_options.items():
                key = canonical_key(stored_key)
                if key not in TASKS:
                    continue
                try:
                    state["task_options"][key] = (default_options(key) if stored_value == default_options(key)
                                                  else normalize_options(key, stored_value))
                except ValueError:
                    # Ignore only the malformed task entry, never the plan,
                    # logs or other tasks' settings.
                    pass

        state["plan"]=_migrate_pet_plan(state["plan"],state["task_options"])
        restore_full = raw.get("quota_mode_version") != 1
        if state["scope_key"]:
            self._numeric_daily(state, restore_previous_full=restore_full)
        for row in state["plan_books"][GLOBAL_BOOK]["items"]:
            if isinstance(row.get("saved"), dict):
                self._numeric_daily(row["saved"], restore_previous_full=restore_full)
        state["logs"] = self._clean_logs(raw.get("logs"))
        state["runs"] = self._clean_runs(raw.get("runs"))
        state["actions"] = self._clean_actions(raw.get("actions"))
        stored_boat = raw.get("boat_executions")
        if isinstance(stored_boat, list):
            for item in stored_boat[:MAX_BOAT_EXECUTIONS]:
                if not isinstance(item, dict):
                    continue
                record = copy.deepcopy(item)
                if record.get("status") in ("running", "checking", "submitting", "verifying"):
                    # The old child cannot be observed after a restart. Never
                    # turn an interrupted real exchange into a confirmed success
                    # or silently authorize a replay.
                    record.update(status="unknown", ended_at=record.get("ended_at") or utc_now(),
                                  submitted=True, summary="上次逐项兑换在结束前中断，结果未确认。",
                                  message="工作台上次未取得可确认的终态。请先到游戏核对速通能量、项目周次数与今日消耗；核对前不要重复兑换。")
                if record.get("status") in ACTION_STATUSES:
                    state["boat_executions"].append(record)
        stored_market = raw.get("market_executions")
        if isinstance(stored_market, list):
            for item in stored_market[:MAX_MARKET_EXECUTIONS]:
                if not isinstance(item, dict):
                    continue
                record = copy.deepcopy(item)
                if record.get("status") in ("checking", "submitting", "verifying"):
                    # The child is gone after a restart. This is a single
                    # purchase or free refresh, so an unknown journal entry
                    # must never be counted as confirmed or replayed.
                    record.update(status="unknown", ended_at=record.get("ended_at") or utc_now(),
                                  submitted=True,
                                  summary="上次黑市受控操作在结束前中断，结果未确认。",
                                  message="工作台上次未取得可确认的终态。请先到游戏核对灵魂、免费刷新次数、已购标记和背包；核对前不要重复购买或刷新。")
                if record.get("status") in ACTION_STATUSES:
                    state["market_executions"].append(record)
        stored_inventory = raw.get("inventory_executions")
        if isinstance(stored_inventory, list):
            for item in stored_inventory[:MAX_INVENTORY_EXECUTIONS]:
                if not isinstance(item, dict):
                    continue
                record = copy.deepcopy(item)
                if record.get("status") in ("running", "checking", "submitting", "verifying"):
                    record.update(status="unknown", ended_at=record.get("ended_at") or utc_now(), submitted=True,
                                  summary="上次库存材料操作在结束前中断，结果未确认。",
                                  message="工作台未取得可确认的终态。请先到游戏核对时光水晶、时光能量与背包；核对前不要重复使用。")
                if record.get("status") in ACTION_STATUSES:
                    state["inventory_executions"].append(record)
        stored_manhuang = raw.get("manhuang_executions")
        if isinstance(stored_manhuang, list):
            for item in stored_manhuang[:MAX_MANHUANG_EXECUTIONS]:
                if not isinstance(item, dict):
                    continue
                record = copy.deepcopy(item)
                if record.get("status") in ("checking", "submitting", "verifying"):
                    record.update(status="unknown", ended_at=record.get("ended_at") or utc_now(), submitted=True,
                                  summary="上次多人蛮荒在结束前中断，结果未确认。",
                                  message="工作台未取得可确认的终态。请先到游戏分别核对各成员共享宝箱剩余次数及背包，核对前不要重复组队。")
                if record.get("status") in ACTION_STATUSES:
                    state["manhuang_executions"].append(record)
        # Safely recover the save of historical logs only when their receipt has
        # a matching run ID; never guess which save an unbound legacy line belongs to.
        owners = self._log_owners(state)
        for entry in state["logs"]:
            if not entry.get("scope"):
                entry["scope"] = owners.get(entry.get("run_id"))
        return state

    @staticmethod
    def _log_owners(state):
        owners = {}
        for group in ("runs", "actions", "boat_executions", "inventory_executions",
                      "market_executions", "manhuang_executions"):
            for row in state.get(group, ()):
                token = row.get("id")
                owner = row.get("routine_scope") or row.get("scope")
                if isinstance(token, str) and isinstance(owner, str) and SCOPE_KEY.fullmatch(owner):
                    if token in owners and owners[token] != owner:
                        owners[token] = None
                    else:
                        owners[token] = owner
        return owners

    @staticmethod
    def _log_scope(entry, owners):
        return entry.get("scope") or owners.get(entry.get("run_id"))

    def log_receipts(self):
        with self._lock:
            return {key: copy.deepcopy(self._state[key]) for key in ("actions", "inventory_executions")}

    def logs_for_scope(self, scope):
        if not isinstance(scope, str) or not SCOPE_KEY.fullmatch(scope):
            return []
        with self._lock:
            owners = self._log_owners(self._state)
            return copy.deepcopy([{**entry, "scope": scope} for entry in self._state["logs"]
                                  if self._log_scope(entry, owners) == scope])

    def _write_locked(self):
        self.root.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(
            f"{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
        )
        payload = json.dumps(self._state, ensure_ascii=False, indent=2)
        try:
            temp.write_text(payload, encoding="utf-8")
            # Windows 上杀毒/索引器可能短暂占用刚生成的 state.json；
            # 对共享冲突做有限重试，避免一次偶发占用打断整轮演练。
            for attempt in range(8):
                try:
                    os.replace(temp, self.path)
                    break
                except PermissionError:
                    if attempt == 7:
                        raise
                    time.sleep(0.01 * (attempt + 1))
        finally:
            if temp.exists():
                try:
                    temp.unlink()
                except OSError:
                    pass

    def snapshot(self):
        with self._lock:
            return copy.deepcopy(self._state)

    def current_scope(self):
        with self._lock:
            return self._state.get("scope_key")

    @staticmethod
    def _numeric_daily(state, *, restore_previous_full=False):
        options = state["task_options"]
        for key, values in options.items():
            options[key] = numeric_daily_options(key, values, restore_previous_full=restore_previous_full)

    def switch_scope(self, scope_key, default_plan=()):
        """Change execution identity, never the shared daily plan."""
        if not isinstance(scope_key, str) or SCOPE_KEY.fullmatch(scope_key) is None:
            return False, False
        with self._lock:
            previous = self._state.get("scope_key")
            if previous == scope_key:
                return False, True
            old_options = copy.deepcopy(self._state["task_options"])
            self._state["scope_key"] = scope_key
            self._numeric_daily(self._state)
            try:
                self._write_locked()
            except Exception:
                self._state["scope_key"] = previous
                self._state["task_options"] = old_options
                raise
        return True, True

    @staticmethod
    def _blank_book():
        return {"active":"default","version":"","items":[{"id":"default","name":"默认方案"}]}

    @classmethod
    def _read_books(cls, raw):
        books = {}
        if not isinstance(raw, dict):
            return books
        for scope, book in raw.items():
            if ((scope != GLOBAL_BOOK and not SCOPE_KEY.fullmatch(scope)) or not isinstance(book,dict)
                    or not isinstance(book.get("items"),list)):
                continue
            items, ids = [], set()
            for row in book["items"][:20]:
                if not isinstance(row,dict):
                    continue
                key,name=row.get("id"),row.get("name")
                if (not isinstance(key,str) or not re.fullmatch("default|[a-f0-9]{32}",key)
                        or key in ids or not isinstance(name,str) or not 1<=len(name.strip())<=20):
                    continue
                item=dict(id=key,name=name.strip())
                skips=row.get("event_skips")
                if isinstance(skips,dict):
                    item["event_skips"]={k:v for k,v in skips.items()
                                         if k in TASKS and isinstance(v,str) and len(v)<=180}
                if key!=book.get("active"):
                    saved=cls._clean_scheme(row.get("saved"))
                    if saved is None:
                        continue
                    item["saved"]=cls._compact_plan(saved)
                ids.add(key)
                items.append(item)
            if isinstance(book.get("active"),str) and book["active"] in ids:
                books[scope]=dict(active=book["active"],items=items,version=str(book.get("version",""))[:32])
        return books

    @staticmethod
    def _compact_plan(state):
        # Never retain conditionally hidden controls in a saved snapshot. The
        # live form may still hold their defaults; inactive tabs are normalized
        # on load, so comparing raw values here would make export/import change
        # the saved tab (for example RUN_PET_PVE_DAILY's sweep-only wait).
        options = {}
        for key, value in state["task_options"].items():
            if key in RETIRED:
                continue
            normalized = normalize_options(key, value)
            if normalized != normalize_options(key):
                options[key] = normalized
        return {"plan":[k for k in state["plan"] if k not in RETIRED], "task_options":options}

    @classmethod
    def plan_tabs(cls,state):
        scope=state.get("scope_key")
        if not scope:
            return None
        book=state.get("plan_books",{}).get(GLOBAL_BOOK) or cls._blank_book()
        return dict(active=book["active"],version=book["version"],
                    items=[dict(id=x["id"],name=x["name"]) for x in book["items"]])

    def edit_tabs(self,action,key,name):
        """Only inactive plans carry payloads. Working selection remains the legacy source of truth."""
        with self._lock:
            scope=self._state.get("scope_key")
            if not scope or action not in ("create","copy","rename","delete","switch"):
                raise ValueError("方案操作无效。")
            book=copy.deepcopy(self._state.get("plan_books",{}).get(GLOBAL_BOOK) or self._blank_book())
            items=book["items"]
            current=next(x for x in items if x["id"]==book["active"])
            target=next((x for x in items if x["id"]==key),None)
            if target is None:
                raise ValueError("方案已变化，请刷新。")
            if action in ("create","copy","rename"):
                name=name.strip() if isinstance(name,str) else ""
                if not 1<=len(name)<=20 or not name.isprintable():
                    raise ValueError("方案名请填写 1–20 个可见字符。")
                if any(x["name"].casefold()==name.casefold() and
                       (action!="rename" or x!=target) for x in items):
                    raise ValueError("已经有同名方案，请换个名字。")
            if action in ("create","copy"):
                if len(items)>=20 or target!=current:
                    raise ValueError("最多可保存 20 个方案，请确认当前方案。")
                new_data=self._compact_plan(self._state) if action=="copy" else dict(plan=[],task_options={})
                target=dict(id=uuid.uuid4().hex,name=name,saved=new_data)
                if action=="copy":
                    target["event_skips"]=dict(current.get("event_skips",{}))
                items.append(target)
            elif action=="delete":
                if len(items)==1:
                    raise ValueError("请至少保留一个方案。")
                pos=items.index(target)
                items.remove(target)
                target=items[min(pos,len(items)-1)] if target==current else current
            elif action=="rename":
                target["name"]=name
                target=current
            before=copy.deepcopy(self._state)
            try:
                if target!=current:
                    if current in items:
                        current["saved"]=self._compact_plan(self._state)
                    payload=self._clean_scheme(target.pop("saved"))
                    if payload is None:
                        raise ValueError("无法读取此方案。")
                    self._state.update(payload)
                    self._numeric_daily(self._state)
                    book["active"]=target["id"]
                book["version"]=uuid.uuid4().hex
                self._state.setdefault("plan_books",{})[GLOBAL_BOOK]=book
                self._write_locked()
            except Exception:
                self._state=before
                raise


    def export_tabs(self, key):
        """Snapshot a stored scheme, not account-specific projected events."""
        with self._lock:
            book=self._state.get("plan_books",{}).get(GLOBAL_BOOK) or self._blank_book()
            item=next((x for x in book["items"] if x["id"]==key),None)
            if item is None:
                raise ValueError("方案已变化，请刷新。")
            if key==book["active"]:
                return self._compact_plan(self._state)
            saved=self._clean_scheme(item.get("saved"))
            if saved is None:
                raise ValueError("无法读取此方案。")
            return self._compact_plan(saved)

    def import_tabs(self, name, payload):
        """Create and switch to a uniquely named independent plan atomically."""
        with self._lock:
            if not self._state.get("scope_key"):
                raise ValueError("当前方案状态无效。")
            book=copy.deepcopy(self._state.get("plan_books",{}).get(GLOBAL_BOOK) or self._blank_book())
            items=book["items"]
            if len(items)>=20:
                raise ValueError("最多可保存 20 个方案，导入没有覆盖任何现有方案。")
            if not isinstance(name,str):
                raise ValueError("方案名称格式无效。")
            clean=name.strip() or "导入方案"
            if not 1<=len(clean)<=20 or not clean.isprintable():
                raise ValueError("方案名请填写 1–20 个可见字符。")
            used={x["name"].casefold() for x in items}
            actual=clean
            number=2
            while actual.casefold() in used:
                suffix="（%d）"%number
                actual=clean[:20-len(suffix)]+suffix
                number+=1
            data=self._clean_scheme(payload)
            if data is None:
                raise ValueError("导入方案内容无效。")
            current=next(x for x in items if x["id"]==book["active"])
            new_id=uuid.uuid4().hex
            before=copy.deepcopy(self._state)
            try:
                current["saved"]=self._compact_plan(self._state)
                items.append({"id":new_id,"name":actual})
                book["active"]=new_id
                book["version"]=uuid.uuid4().hex
                self._state.update(data)
                self._numeric_daily(self._state)
                self._state.setdefault("plan_books",{})[GLOBAL_BOOK]=book
                self._write_locked()
            except Exception:
                self._state=before
                raise
            return {"id":new_id,"name":actual}

    @classmethod
    def event_skips(cls,state):
        book=state.get("plan_books",{}).get(GLOBAL_BOOK) or cls._blank_book()
        return next(x for x in book["items"] if x["id"]==book["active"]).get("event_skips",{})

    def save_daily(self, plan, changes, *, event_periods=None, event_selection=None):
        """Persist global selection and edits in one disk transaction."""
        with self._lock:
            previous = copy.deepcopy(self._state)
            try:
                if event_periods:
                    book=self._state["plan_books"].setdefault(GLOBAL_BOOK,self._blank_book())
                    current=next(x for x in book["items"] if x["id"]==book["active"])
                    skips=current.setdefault("event_skips",{})
                    for k,period in event_periods.items():
                        if k in (plan if event_selection is None else event_selection):
                            skips.pop(k,None)
                        else:
                            skips[k]=period
                self._state["task_options"].update(copy.deepcopy(changes))
                if self._state.get("scope_key"):
                    self._numeric_daily(self._state)
                self.replace_plan(plan)
            except Exception:
                self._state = previous
                raise

    def replace_plan(self, plan):
        with self._lock:
            self._state["plan"] = list(plan)
            self._write_locked()

    def pvp_preferences(self,scope):
        with self._lock:
            if not isinstance(scope,str) or scope!=self._state.get("scope_key"):
                return {}
            return copy.deepcopy(self._state["pvp_preferences"].get(scope,{}))

    def save_pvp_preferences(self,scope,kind,params):
        from .pvp import build_job
        from .service import ConflictError
        _,normalized=build_job(kind,params)
        with self._lock:
            if not isinstance(scope,str) or not SCOPE_KEY.fullmatch(scope) or scope!=self._state.get("scope_key"):
                raise ConflictError("当前存档已变化，未保存挂机设置。")
            previous=copy.deepcopy(self._state["pvp_preferences"])
            self._state["pvp_preferences"].setdefault(scope,{})[kind]=normalized
            try:self._write_locked()
            except Exception:
                self._state["pvp_preferences"]=previous
                raise

    def set_pace(self, pace):
        with self._lock:
            self._state["settings"]["pace"] = pace
            self._write_locked()

    def set_mode(self, mode):
        with self._lock:
            self._state["settings"]["mode"] = mode
            self._write_locked()

    def set_task_options(self, task_key, options):
        with self._lock:
            self._state["task_options"][task_key] = copy.deepcopy(numeric_daily_options(task_key, options) if self._state.get("scope_key") else options)
            self._write_locked()

    def clear_logs(self, *, scope=None):
        with self._lock:
            previous = self._state["logs"]
            if scope is None:
                self._state["logs"] = []
            else:
                owners = self._log_owners(self._state)
                self._state["logs"] = [entry for entry in previous
                                       if self._log_scope(entry, owners) != scope]
            try:
                self._write_locked()
            except Exception:
                self._state["logs"] = previous
                raise

    def clear_runs(self):
        with self._lock:
            self._state["runs"] = []
            self._write_locked()

    def append_log(self, level, message, run_id=None, *, scope=_AUTO_SCOPE, task_kind=None):
        # Binding persists even when a receipt ages out of the short history.
        # Generic service messages without a run ID remain global/unbound.
        with self._lock:
            if scope is _AUTO_SCOPE:
                owners = self._log_owners(self._state)
                scope = owners.get(run_id, self._state.get("scope_key")) if isinstance(run_id, str) else None
            entry = {
                "id": uuid.uuid4().hex,
                "ts": utc_now(),
                "level": level if level in VALID_LEVELS else "info",
                "message": str(message)[:MAX_LOG_MESSAGE],
                "run_id": run_id,
                "scope": scope if isinstance(scope, str) and SCOPE_KEY.fullmatch(scope) else None,
                "task_kind": task_kind if isinstance(task_kind, str) and task_kind in LOG_TASK_KINDS else None,
            }
            logs = self._state["logs"]
            logs.append(entry)
            if len(logs) > MAX_LOGS:
                del logs[:-MAX_LOGS]
            self._write_locked()
        return copy.deepcopy(entry)

    def save_run(self, run):
        record = copy.deepcopy(run)
        with self._lock:
            runs = self._state["runs"]
            runs.insert(0, record)
            del runs[MAX_RUNS:]
            self._write_locked()

    def save_action(self, action):
        """Insert or update one controlled-action journal record."""

        record = copy.deepcopy(action)
        with self._lock:
            rows = self._state["actions"]
            for index, existing in enumerate(rows):
                if existing.get("id") == record.get("id"):
                    rows[index] = record
                    break
            else:
                rows.insert(0, record)
                del rows[MAX_ACTIONS:]
            self._write_locked()

    def save_boat_execution(self, record):
        """Persist only the sanitized journal of a controlled Boat exchange."""
        clean = copy.deepcopy(record)
        with self._lock:
            rows = self._state["boat_executions"]
            for index, existing in enumerate(rows):
                if existing.get("id") == clean.get("id"):
                    rows[index] = clean
                    break
            else:
                rows.insert(0, clean)
                del rows[MAX_BOAT_EXECUTIONS:]
            self._write_locked()

    def save_market_execution(self, record):
        """Persist only the sanitized journal of one controlled market write."""
        clean = copy.deepcopy(record)
        with self._lock:
            rows = self._state["market_executions"]
            for index, existing in enumerate(rows):
                if existing.get("id") == clean.get("id"):
                    rows[index] = clean
                    break
            else:
                rows.insert(0, clean)
                del rows[MAX_MARKET_EXECUTIONS:]
            self._write_locked()

    def save_inventory_execution(self, record):
        """Persist only the sanitized journal of one controlled material use."""
        clean = copy.deepcopy(record)
        with self._lock:
            rows = self._state["inventory_executions"]
            for index, existing in enumerate(rows):
                if existing.get("id") == clean.get("id"):
                    rows[index] = clean
                    break
            else:
                rows.insert(0, clean)
                del rows[MAX_INVENTORY_EXECUTIONS:]
            self._write_locked()

    def save_manhuang_execution(self, record):
        """Persist only sanitized team-run facts; never credentials or member ids."""
        clean = copy.deepcopy(record)
        with self._lock:
            rows = self._state["manhuang_executions"]
            for index, existing in enumerate(rows):
                if existing.get("id") == clean.get("id"):
                    rows[index] = clean
                    break
            else:
                rows.insert(0, clean)
            del rows[MAX_MANHUANG_EXECUTIONS:]
            self._write_locked()
