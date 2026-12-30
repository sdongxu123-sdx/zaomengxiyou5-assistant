"""本机已保存存档的账号切换。

只在本机游戏会话文件之间原子切换，不登录、不刷新令牌、不发游戏请求。
对外只暴露不可逆的短标识和掩码账号，不暴露 uid、登录名、Cookie 或路径。
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import threading
import uuid
from pathlib import Path

from .engine import _mask_uid
from .slot_display import slot_label

REQUIRED_COOKIES = ("USESSIONID", "Uauth", "Pauth", "Xauth")
PROFILE_ID = re.compile(r"^[0-9a-f]{16}$")


class AccountSwitchError(Exception):
    pass


def _normalise(raw):
    """Return a private, validated copy of one saved session, or None."""
    if not isinstance(raw, dict):
        return None
    uid = raw.get("uid")
    if isinstance(uid, bool) or not isinstance(uid, (str, int)) or not str(uid).strip():
        return None
    username = raw.get("username")
    if not isinstance(username, str) or not username:
        return None
    cookies = raw.get("cookies")
    if not isinstance(cookies, dict) or any(not cookies.get(key) for key in REQUIRED_COOKIES):
        return None
    slot = raw.get("record_index", 0)
    if isinstance(slot, bool):
        return None
    try:
        slot = int(slot)
    except (TypeError, ValueError):
        return None
    if not 0 <= slot <= 7:
        return None
    result = copy.deepcopy(raw)
    result["record_index"] = slot
    return result


def _public(raw):
    uid = str(raw["uid"])
    return {
        "id": hashlib.sha256(uid.encode("utf-8")).hexdigest()[:16],
        "label": f"{_mask_uid(uid)} · {slot_label(raw['record_index'])}",
        "slot": raw["record_index"],
    }


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None


def _write_atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    payload = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
    try:
        descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        try:
            temp.unlink()
        except FileNotFoundError:
            pass


class AccountCenter:
    def __init__(self, engine):
        self.engine = engine
        self._lock = threading.RLock()

    def _paths(self):
        app_dir = getattr(self.engine, "app_dir", None)
        if app_dir is None:
            return None, None, None
        root = Path(app_dir)
        return root / "account.local.json", root / "account.enc", root / "accounts"

    def _scan(self):
        local, encrypted, folder = self._paths()
        if local is None:
            return False, "未找到可用的本机账号目录。", []
        if encrypted.exists():
            return False, "本机启用了加密账号文件，当前不提供离线切换。", []
        if not local.is_file():
            return False, "尚未保存本机账号。", []
        current = _normalise(_read_json(local))
        if current is None:
            return False, "当前账号会话不完整，请先重新登录。", []
        current_uid = str(current["uid"])
        found = {}
        if folder.is_dir():
            try:
                paths = sorted(folder.glob("*.json"))
            except OSError:
                paths = []
            for path in paths:
                raw = _normalise(_read_json(path))
                if raw is None:
                    continue
                item = _public(raw)
                if item["id"] in found:
                    continue
                item["active"] = str(raw["uid"]) == current_uid
                found[item["id"]] = (item, raw)
        entries = sorted(found.values(), key=lambda pair: (not pair[0]["active"], pair[0]["label"], pair[0]["id"]))
        return True, "", entries

    def public(self):
        with self._lock:
            available, reason, entries = self._scan()
            result = {"available": available, "profiles": [item for item, _ in entries], "count": len(entries)}
            if not available:
                result["reason"] = reason
            return result

    def active_scope(self):
        """Return the public, hashed account id plus active slot, if any."""
        with self._lock:
            available, _, entries = self._scan()
            if not available:
                return None
            current = next((item for item, _ in entries if item["active"]), None)
            if current is None:
                return None
            return f"{current['id']}:{current['slot']}"

    def activate(self, profile_id):
        if not isinstance(profile_id, str) or PROFILE_ID.fullmatch(profile_id) is None:
            raise AccountSwitchError("请选择已保存的本机账号。")
        with self._lock:
            available, reason, entries = self._scan()
            if not available:
                raise AccountSwitchError(reason)
            selected = next(((item, raw) for item, raw in entries if item["id"] == profile_id), None)
            if selected is None:
                raise AccountSwitchError("没有找到这个已保存的本机账号。")
            item, raw = selected
            if item["active"]:
                return {"already_active": True, "profile": item}
            local, _, _ = self._paths()
            previous = _read_json(local)
            _write_atomic(local, raw)
            try:
                saved = _read_json(local)
                if not isinstance(saved, dict) or str(saved.get("uid")) != str(raw["uid"]) or _normalise(saved) is None:
                    raise AccountSwitchError("本机账号切换校验未通过，未报告成功。")
            except Exception:
                if isinstance(previous, dict):
                    _write_atomic(local, previous)
                raise
            return {"already_active": False, "profile": item}

    def install_session(self, raw):
        """Save a freshly verified login as the active account and keep the old one.

        This is intentionally separate from ``activate``: only verified login
        results may be installed, while offline switching never manufactures a
        session or refreshes a token. Nothing returned here contains credentials.
        """
        clean = _normalise(raw)
        if clean is None:
            raise AccountSwitchError("登录结果不完整，未保存任何会话。")
        with self._lock:
            local, encrypted, folder = self._paths()
            if local is None:
                raise AccountSwitchError("未找到可用的内置账号目录。")
            if encrypted.exists():
                raise AccountSwitchError("检测到旧版加密账号文件，暂不自动覆盖；请先保留备份。")
            available, _, entries = self._scan()
            previous = _read_json(local) if local.is_file() else None
            previous_exists = local.is_file()
            public = _public(clean)
            already_active = available and any(item["active"] and item["id"] == public["id"] for item, _ in entries)
            target = folder / f"{public['id']}.json"
            target_previous = _read_json(target) if target.is_file() else None
            target_existed = target.is_file()
            try:
                # Never lose the session that was active before this login.
                if isinstance(previous, dict):
                    old = _normalise(previous)
                    if old is not None:
                        old_id = _public(old)["id"]
                        if not any(item["id"] == old_id for item, _ in entries):
                            old_target = folder / f"{old_id}.json"
                            if not old_target.exists():
                                _write_atomic(old_target, previous)
                _write_atomic(target, clean)
                saved_profile = _normalise(_read_json(target))
                if saved_profile is None or _public(saved_profile)["id"] != public["id"] or saved_profile["cookies"] != clean["cookies"]:
                    raise AccountSwitchError("新账号存档回读校验未通过，本次未报告登录成功。")
                _write_atomic(local, clean)
                saved_local = _normalise(_read_json(local))
                if saved_local is None or str(saved_local["uid"]) != str(clean["uid"]) or saved_local["cookies"] != clean["cookies"]:
                    raise AccountSwitchError("当前账号回读校验未通过，已尝试恢复原会话。")
            except Exception as exc:
                try:
                    if previous_exists and isinstance(previous, dict):
                        _write_atomic(local, previous)
                    elif not previous_exists:
                        local.unlink(missing_ok=True)
                    if target_existed and isinstance(target_previous, dict):
                        _write_atomic(target, target_previous)
                    elif not target_existed:
                        target.unlink(missing_ok=True)
                except OSError:
                    pass
                if isinstance(exc, AccountSwitchError):
                    raise
                raise AccountSwitchError("保存登录会话失败，原会话保持不变。") from None
            return {"profile": {**public, "active": True}, "already_active": bool(already_active), "saved": True}

    def set_slot(self, slot):
        """Update the role slot of the *active* account on this computer only.

        The caller must first establish from a fresh server snapshot that the
        target slot is occupied. This method never invents a session, edits a
        different account, logs in, or sends any game request.
        """
        if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot <= 7:
            raise AccountSwitchError("请选择 1–8 号存档槽。")
        with self._lock:
            available, reason, entries = self._scan()
            if not available:
                raise AccountSwitchError(reason)
            active = next(((item, raw) for item, raw in entries if item["active"]), None)
            if active is None:
                raise AccountSwitchError("没有找到当前生效的本机账号。")
            item, selected = active
            if selected["record_index"] == slot:
                return {"already_selected": True, "profile": item}
            local, _, folder = self._paths()
            previous_local = _read_json(local)
            target = folder / f"{item['id']}.json"
            previous_target_exists = target.is_file()
            previous_target = _read_json(target) if previous_target_exists else None
            updated = copy.deepcopy(selected)
            updated["record_index"] = slot
            try:
                _write_atomic(target, updated)
                _write_atomic(local, updated)
                saved_local = _normalise(_read_json(local))
                saved_target = _normalise(_read_json(target))
                if (saved_local is None or saved_target is None
                        or str(saved_local["uid"]) != str(selected["uid"])
                        or saved_local["cookies"] != selected["cookies"]
                        or saved_target["record_index"] != slot or saved_local["record_index"] != slot):
                    raise AccountSwitchError("本机存档槽位回读校验未通过，未报告切换成功。")
            except Exception as exc:
                try:
                    if isinstance(previous_local, dict):
                        _write_atomic(local, previous_local)
                    if previous_target_exists and isinstance(previous_target, dict):
                        _write_atomic(target, previous_target)
                    elif not previous_target_exists:
                        target.unlink(missing_ok=True)
                except OSError:
                    pass
                if isinstance(exc, AccountSwitchError):
                    raise
                raise AccountSwitchError("更新本机存档槽位失败，原选择保持不变。") from None
            return {"already_selected": False, "profile": {**_public(updated), "active": True}}
