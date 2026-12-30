# -*- coding: utf-8 -*-
"""主线关卡进度：给「一键刷图」截取「已通关的关卡 + 后面三关」。

纯只读，只解析存档里的 `info.dungeon[mid].passNum`，一条请求都不发。
主线是顺序解锁的（`main_farm` 里也有「前一关未通关就不打」的同一口径），
所以正常情况下已通关的是一段从第 1 关开始的前缀。
"""
import os
import sys

_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path

from toolbox_core import _MAIN_CUSTOM_STAGES  # noqa: E402

MIDS = sorted(int(row["mid"]) for row in _MAIN_CUSTOM_STAGES)


def pass_num(info, mid):
    record = (info.get("dungeon") or {}).get(str(mid)) or {}
    try:
        return int(record.get("passNum") or 0)
    except (TypeError, ValueError):
        return 0


def state(info, slot=None):
    """已通关的关卡与下一关（全部通关时为 None）；读不到 dungeon 就当一关都没通。"""
    cleared = [mid for mid in MIDS if pass_num(info, mid) > 0]
    return {
        "slot": None if slot is None else int(slot),
        "cleared": cleared,
        "next": next((mid for mid in MIDS if mid not in cleared), None),
    }
