# -*- coding: utf-8 -*-
"""首通（首次通关）记录分类、前置判断与结算边界。

本模块只做本地纯计算：不联网、不创建副本、不提交战斗或结算，也不改写存档。

首通有两种用途：

1. 普通重复刷图：``progress=increase``（胜利结算 win=1）只允许用于已有通关
   记录的关卡；无记录关卡不得用预设胜利结算冒充首通。
2. 显式的首次挑战流程（见 ``lanyue_main_first_clear``）：仅对“已解锁且尚无
   通关记录”的关卡开放。该流程真实创建副本、等待挑战时长、提交胜利结算，
   并用同一账号同一存档回读 ``passNum`` 是否增加；只有回读确认后才算首通。

这里负责把存档里的关卡记录区分为“无记录 / 明确 0 次 / 已通关 / 记录异常”，
并给出主线关卡的解锁前置，避免把未知或损坏的状态默认为可挑战。
"""

from __future__ import annotations

STATES = ("missing", "zero", "cleared", "invalid")

STATE_LABELS = {
    "missing": "无通关记录",
    "zero": "通关记录为 0 次",
    "cleared": "已有通关记录",
    "invalid": "通关记录格式异常",
}

# 默认不再对任何主线关卡做硬性首通保护。第 64 关（穹顶宫）已按要求开放首通；
# 参考工具注释记录过该关首通封禁风险，界面会显示风险提示，由用户确认后执行。
MAIN_FIRST_CLEAR_PROTECTED = ()


def stage_state(dungeon, mid):
    """Classify one stage record without guessing unknown data as playable.

    ``missing``: no key / null entry.
    ``zero``:    entry exists but passNum is 0 (or omitted as zero).
    ``cleared``: passNum > 0.
    ``invalid``: malformed entry; callers must fail closed.
    """
    if not isinstance(dungeon, dict):
        return "invalid"
    key = str(mid)
    if key not in dungeon:
        return "missing"
    row = dungeon.get(key)
    if row is None:
        return "missing"
    if not isinstance(row, dict):
        return "invalid"
    raw = row.get("passNum")
    if raw is None or raw == "":
        # The server omits passNum on a present record that has zero clears.
        return "zero"
    if isinstance(raw, bool):
        return "invalid"
    if isinstance(raw, int):
        if raw < 0:
            return "invalid"
        return "cleared" if raw > 0 else "zero"
    if isinstance(raw, str) and raw.isascii() and raw.isdigit():
        return "cleared" if int(raw) > 0 else "zero"
    return "invalid"


def win_settlement_allowed(state):
    """Only an already recorded clear may use the repeat win settlement."""
    return state == "cleared"


def ensure_win_settlement_allowed(progress, state, mid, *, first_clear=False):
    """Raise before any copy is created when a repeat would fake a first clear.

    An explicit ``first_clear=True`` is the dedicated first-challenge flow and
    is validated separately (record missing/zero, unlocked, not protected).
    """
    if progress == "increase" and not first_clear and not win_settlement_allowed(state):
        raise ValueError(
            "第 %s 关%s，不能用预设胜利结算代替首次战斗；未创建副本。"
            % (mid, STATE_LABELS.get(state, "通关记录不可用"))
        )
    return True


def main_pass_count(info, mid):
    """Return a validated integer ``passNum`` for a main stage, else ``None``.

    Missing records and explicit zero both count as 0; malformed records return
    ``None`` so callers fail closed instead of treating them as challengeable.
    """
    if not isinstance(info, dict):
        return None
    dungeon = info.get("dungeon")
    if not isinstance(dungeon, dict):
        return None
    state = stage_state(dungeon, mid)
    if state in ("missing", "zero"):
        return 0
    if state == "invalid":
        return None
    raw = dungeon[str(mid)].get("passNum")
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return raw
    if isinstance(raw, str) and raw.isascii() and raw.isdigit():
        return int(raw)
    return None


def main_stage_lock(info, mid, *, protected=MAIN_FIRST_CLEAR_PROTECTED, need_level=1):
    """Return ``(code, detail)`` describing whether a main stage may be entered.

    Codes: ``ok`` / ``protected`` / ``invalid`` / ``previous`` / ``level``.
    Only the immediately previous main stage is an unlock prerequisite for
    stages 2..81 (Dungeon.prevId); unknown/damaged records fail closed.
    """
    if protected and mid in protected:
        return "protected", {"mid": mid}
    if not isinstance(info, dict):
        return "invalid", {"mid": mid}
    if isinstance(need_level, int) and not isinstance(need_level, bool) and need_level > 1:
        p1 = info.get("p1") if isinstance(info.get("p1"), dict) else {}
        level = p1.get("level")
        valid = isinstance(level, int) and not isinstance(level, bool)
        if not valid or level < need_level:
            return "level", {"need": need_level, "level": level if valid else None}
    if mid > 1:
        prev = main_pass_count(info, mid - 1)
        if prev is None:
            return "invalid", {"mid": mid - 1}
        if prev <= 0:
            return "previous", {"mid": mid - 1}
    return "ok", {}
