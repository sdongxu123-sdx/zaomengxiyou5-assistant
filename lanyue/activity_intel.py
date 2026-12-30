"""Local-only official activity intelligence for Lanyue.

Two deliberately separate facts are reported here:

* product activity links say which official entry is wired to a real task that
  the workbench can already configure;
* a versioned snapshot records what the latest public configuration said.

Neither is account eligibility, a reward receipt, or permission to execute a
task.  This module never imports an account/socket and never writes to a game.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path

from .release_monitor import _activity_date, _activity_name, _now, _stamp

LEDGER_FILE = "game-activity-ledger.json"
MAX_ACTIVITIES = 2000
MAX_SNAPSHOTS = 12
LEDGER_NOTICE = "仅记录官方配置观察，不代表账号资格、奖励到账或任务已执行。"

# 与工作台真实任务及官方配置字段共用一份映射：
# 只纳入同时满足「REAL_TASK_KEYS 中的真实任务」且「engine/core/activity_availability.py
# 有官方关联规则」的项；标签直接取目录任务标签，避免两处手写漂移。
# 官方活动名/编号每周可能轮换，这里不写死活动编号或名称。
CORE_DIR = Path(__file__).resolve().parent.parent / "engine" / "core"


def _availability_module():
    import sys
    if str(CORE_DIR) not in sys.path:
        sys.path.insert(0, str(CORE_DIR))
    import activity_availability
    return activity_availability


def _product_rules():
    from .catalog import TASKS
    from .engine import REAL_TASK_KEYS
    rules_module = _availability_module().RULES
    result = {}
    for key in REAL_TASK_KEYS:
        if key in rules_module and key in TASKS:
            result[key] = {"label": TASKS[key]["label"]}
    return result


PRODUCT_ACTIVITY_RULES = _product_rules()

_LINKED_NOTE = "官方配置字段已关联到本工作台真实任务入口；只覆盖该任务声明的范围，不保证当前账号可参与。"
_UNREVIEWED_NOTE = "尚未发现与已接入真实任务的已核验官方关联；仅展示官方窗口，不代表活动不可用，也不会被工作台自动接取。"
_UNKNOWN_NOTE = "本次暂时无法核对任务关联；仅展示官方窗口，不据此判断支持或不支持。"
_BENEFIT_NOTE = "官方礼包、签到或充值类日程，不属于工作台可自动执行的玩法任务；不会自动领取、充值时也不会提交任何付费请求。"
_OVERVIEW_NOTE = "官方总览/汇总型日程，没有独立可执行入口；具体玩法以对应活动或任务为准。"
_FOLDER_RE = re.compile(r"cg_config_out_cg1_[0-9]{8}_[0-9]+")
_ID_RE = re.compile(r"[0-9]{1,20}")
_FINGERPRINT_RE = re.compile(r"[0-9a-f]{64}")


def _table(folder, name):
    path = folder / (name + ".json")
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return None
    return value if isinstance(value, dict) else None


def _ids(value):
    if value is None or not isinstance(value, (str, int)):
        return ()
    return tuple(part.strip() for part in str(value).split(";")
                 if part.strip() not in ("", "-1"))


def _activity_rows_by_id(folder, activity):
    return {str(row.get("id")): row for row in activity.values()
            if isinstance(row, dict) and _ID_RE.fullmatch(str(row.get("id", "")))}


def _related_child_links(activity, links):
    """把同一期大活动的子日程关联到主活动已接入的任务。

    仅当父活动已有真实任务关联、父名称长度足够、子日程名称以父名称开头且
    起止时间完全落在父活动窗口内时建立关联；不按模糊相似词匹配。
    """
    parents = []
    for parent_id in list(links):
        row = activity.get(parent_id)
        if not isinstance(row, dict):
            continue
        name = _activity_name(row.get("name"))
        start, end = _activity_date(row.get("shelfTime")), _activity_date(row.get("underTime"))
        if len(name) >= 4 and start is not None and end is not None:
            parents.append((len(name), parent_id, name, start, end))
    if not parents:
        return
    parents.sort(key=lambda item: (-item[0], int(item[1])))
    for row_id, row in activity.items():
        if row_id in links or not isinstance(row, dict):
            continue
        name = _activity_name(row.get("name"))
        if not name:
            continue
        start, end = _activity_date(row.get("shelfTime")), _activity_date(row.get("underTime"))
        if start is None or end is None:
            continue
        for _length, parent_id, parent_name, parent_start, parent_end in parents:
            if (name != parent_name and name.startswith(parent_name)
                    and parent_start <= start and end <= parent_end):
                links[row_id] = list(links[parent_id])
                break


def product_activity_links(folder):
    """Return official activity id -> implemented product tasks, plus failed keys.

    直接按最新官方配置和 activity_availability 的字段规则计算全部匹配，
    因此轮换后的新活动编号/新首领名称也会自动绑定，不依赖固定活动 ID。
    """
    folder = Path(folder)
    activity = _table(folder, "Activity")
    if not activity:
        return {}, sorted(PRODUCT_ACTIVITY_RULES)
    known_ids = set(_activity_rows_by_id(folder, activity))
    try:
        raw_links, failed_all = _availability_module().activity_matches(folder)
    except Exception:
        return {}, sorted(PRODUCT_ACTIVITY_RULES)
    allowed = set(PRODUCT_ACTIVITY_RULES)
    links = {}
    for activity_id, keys in raw_links.items():
        if activity_id not in known_ids:
            continue
        matched = sorted({key for key in keys if key in allowed})
        if matched:
            links[activity_id] = matched
    failed = sorted({key for key in failed_all if key in allowed})
    _related_child_links(_activity_rows_by_id(folder, activity), links)
    return links, failed


def _unlinked_kind(row):
    """给没有执行入口的活动一个不误导的类别，而不是统称“仅查询”。"""
    name = _activity_name(row.get("name"))
    pos = str(row.get("posName") or "").lower()
    if (row.get("type") == 0 or any(word in name for word in (
            "礼包", "签到", "充值", "回馈", "聚宝盆", "返利", "月卡", "基金", "首充"))
            or "recharge" in pos or "pay" in pos):
        return "benefit", "礼包/充值", _BENEFIT_NOTE
    if "总活动" in name or "speeddevelop" in pos:
        return "overview", "活动总览", _OVERVIEW_NOTE
    return "unreviewed", "未接入自动执行", _UNREVIEWED_NOTE


def annotate_activities(rows, folder):
    """Attach bounded coverage facts to copied radar rows.

    Returns (rows, linked_count, unreviewed_count, failed_rule_keys).
    """
    folder = Path(folder)
    links, failed = product_activity_links(folder)
    activity = _table(folder, "Activity") or {}
    by_id = _activity_rows_by_id(folder, activity)
    result, linked, unreviewed = [], 0, 0
    for original in rows:
        row = copy.deepcopy(original)
        activity_id = str(row.get("id"))
        task_keys = links.get(activity_id, [])
        if task_keys:
            state, note = "linked", _LINKED_NOTE
            category, badge = "task", "可执行"
            linked += 1
        else:
            category, badge, note = _unlinked_kind(by_id.get(activity_id, {}))
            state = "unreviewed"
            unreviewed += 1
        row["capability"] = {
            "state": state,
            "category": category,
            "badge": badge,
            "task_keys": list(task_keys),
            "task_labels": [PRODUCT_ACTIVITY_RULES[key]["label"] for key in task_keys],
            "note": note,
        }
        result.append(row)
    return result, linked, unreviewed, sorted(set(failed))


def _unknown_annotations(rows):
    result = []
    for original in rows:
        row = copy.deepcopy(original)
        row["capability"] = {"state": "unknown", "task_keys": [], "task_labels": [], "note": _UNKNOWN_NOTE}
        result.append(row)
    return result


def _snapshot_rows(folder, current):
    raw = json.loads((folder / "Activity.json").read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict) or len(raw) > 5000:
        raise ValueError("activity table")
    rows, seen = [], set()
    for raw_row in raw.values():
        if not isinstance(raw_row, dict):
            continue
        name = _activity_name(raw_row.get("name"))
        start, end = _activity_date(raw_row.get("shelfTime")), _activity_date(raw_row.get("underTime"))
        if not name or start is None or end is None or start > end or end.year >= 2100:
            continue
        raw_id = str(raw_row.get("id", ""))
        if not _ID_RE.fullmatch(raw_id):
            continue
        if raw_id in seen:
            raise ValueError("duplicate activity id")
        seen.add(raw_id)
        weekdays = sorted({int(part) for part in str(raw_row.get("weekDay", "0;1;2;3;4;5;6")).split(";")
                           if re.fullmatch(r"[0-6]", part.strip())})
        rows.append({"id": raw_id, "name": name, "start": _stamp(start), "end": _stamp(end),
                     "weekdays": weekdays})
        if len(rows) > MAX_ACTIVITIES:
            raise ValueError("activity snapshot limit")
    if not rows:
        raise ValueError("empty limited activity table")
    rows.sort(key=lambda row: (int(row["id"]), row["id"]))
    counts = {"open": 0, "upcoming": 0, "weekday_closed": 0, "expired": 0}
    for row in rows:
        start, end = datetime.fromisoformat(row["start"]), datetime.fromisoformat(row["end"])
        if end < current:
            state = "expired"
        elif start > current:
            state = "upcoming"
        elif row["weekdays"] and ((current.weekday() + 1) % 7) not in row["weekdays"]:
            state = "weekday_closed"
        else:
            state = "open"
        counts[state] += 1
    canonical = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return rows, counts, hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _change(old, new):
    before = {row["id"]: row for row in old["activities"]}
    after = {row["id"]: row for row in new["activities"]}
    added = [copy.deepcopy(after[key]) for key in sorted(after.keys() - before.keys(), key=lambda v: (int(v), v))]
    removed = [copy.deepcopy(before[key]) for key in sorted(before.keys() - after.keys(), key=lambda v: (int(v), v))]
    changed = []
    fields = ("name", "start", "end", "weekdays")
    for key in sorted(before.keys() & after.keys(), key=lambda v: (int(v), v)):
        if any(before[key].get(field) != after[key].get(field) for field in fields):
            changed.append({"id": key, "name": after[key]["name"],
                            "before": {field: before[key][field] for field in fields},
                            "after": {field: after[key][field] for field in fields}})
    return {"kind": "changed", "added": added, "removed": removed, "changed": changed,
            "counts": {"added": len(added), "removed": len(removed), "changed": len(changed)}}


class ActivityLedger:
    """Bounded append-on-change ledger keyed by official config content digest.

    It records time-bound official rows (including historical rows the live
    radar hides). A new snapshot is written only for a previously unseen digest,
    never on every page poll. Error observations leave the last file untouched.
    """

    def __init__(self, root, *, core_dir=None, clock=None):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / LEDGER_FILE
        self.core = Path(core_dir) if core_dir is not None else Path(__file__).resolve().parent.parent / "engine" / "core"
        self._clock = clock
        self._lock = threading.RLock()
        self._state = self._load()

    @staticmethod
    def _empty():
        return {"schema": 1, "snapshots": []}

    def _load(self):
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if (not isinstance(raw, dict) or raw.get("schema") != 1 or
                    not isinstance(raw.get("snapshots"), list) or len(raw["snapshots"]) > MAX_SNAPSHOTS):
                return self._empty()
            for row in raw["snapshots"]:
                if (not isinstance(row, dict) or not isinstance(row.get("version"), str) or
                        not isinstance(row.get("fingerprint"), str) or not _FINGERPRINT_RE.fullmatch(row["fingerprint"]) or
                        not isinstance(row.get("activities"), list) or not isinstance(row.get("change"), dict)):
                    return self._empty()
            return raw
        except (OSError, ValueError, TypeError, KeyError):
            return self._empty()

    def _persist_locked(self):
        temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        temporary.write_text(json.dumps(self._state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, self.path)

    @staticmethod
    def _public(row):
        if not isinstance(row, dict):
            return None
        result = {key: copy.deepcopy(row.get(key)) for key in
                  ("version", "source", "fingerprint", "recorded_at", "total_limited", "status_counts", "change")}
        change = result.get("change") or {}
        for key in ("added", "removed", "changed"):
            values = change.get(key) if isinstance(change.get(key), list) else []
            change[key] = copy.deepcopy(values[:6])
        change["preview_limit"] = 6
        return result

    def _view_locked(self, status, *, error=""):
        snapshots = self._state.get("snapshots", [])
        current = snapshots[0] if snapshots else None
        # A restored earlier digest is the current observation but need not move
        # to the top of the append-only history.
        if status in ("same", "baseline", "changed"):
            current = self._last_current
        return {"status": status, "error": error, "current": self._public(current),
                "history": [self._public(row) for row in snapshots[:MAX_SNAPSHOTS]],
                "stored": len(snapshots), "limit": MAX_SNAPSHOTS, "notice": LEDGER_NOTICE}

    def observe(self, radar):
        """Observe one already-computed official local radar; never uses network."""
        with self._lock:
            existing = list(self._state.get("snapshots", []))
            self._last_current = existing[0] if existing else None
            if not isinstance(radar, dict) or radar.get("error") or not isinstance(radar.get("source"), str):
                reason = radar.get("error") if isinstance(radar, dict) and isinstance(radar.get("error"), str) else ""
                return self._view_locked("unavailable", error=reason or "官方活动配置暂不可用")
            source = radar["source"]
            if not _FOLDER_RE.fullmatch(source) or not isinstance(radar.get("version"), str) or not radar["version"]:
                return self._view_locked("unavailable", error="官方活动配置版本格式异常，未写入版本档案")
            current = _now(self._clock)
            try:
                rows, counts, fingerprint = _snapshot_rows(self.core / source, current)
                old = next((row for row in existing if row.get("fingerprint") == fingerprint), None)
                if old is not None:
                    self._last_current = old
                    return self._view_locked("same")
                snapshot = {"version": radar["version"], "source": source, "fingerprint": fingerprint,
                            "recorded_at": _stamp(current), "total_limited": len(rows), "status_counts": counts,
                            "activities": rows}
                if existing:
                    snapshot["change"] = _change(existing[0], snapshot)
                    status = "changed"
                else:
                    snapshot["change"] = {"kind": "baseline", "added": [], "removed": [], "changed": [],
                                          "counts": {"added": 0, "removed": 0, "changed": 0}}
                    status = "baseline"
                self._last_current = snapshot
                self._state["snapshots"].insert(0, snapshot)
                del self._state["snapshots"][MAX_SNAPSHOTS:]
                try:
                    self._persist_locked()
                except OSError:
                    self._state["snapshots"] = existing
                    self._last_current = existing[0] if existing else None
                    raise
                return self._view_locked(status)
            except (OSError, ValueError, TypeError, KeyError):
                return self._view_locked("unavailable", error="官方活动表暂时无法生成版本档案，未覆盖已有记录")
