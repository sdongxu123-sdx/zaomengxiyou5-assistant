# -*- coding: utf-8 -*-
"""游戏版本及按版本轮换的邪角色活动。

版本以线上为准：每次成功读到 4399 的线上版本，若与本地记录不同就覆盖
config/game_version.json，界面和执行子进程都读这一份，不再需要人工维护。
只有从未成功检测过的首次运行才会用到下面的 GAME_VERSION 种子值。
"""
import json
import os
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

from runtime_paths import config_path

# 种子版本：仅在没有本地记录时兜底，正常情况下会被线上检测结果覆盖。
# 20261012官方配置：沙僧/二郎神10月12日结束，悟空/瑶瑶10月19日结束，唐僧/龙女10月26日结束。
GAME_VERSION = "47.8"
ROTATION_BASE_VERSION = "47.4"
VERSION_FILE = config_path("game_version.json")

# 从基准版本起，每增加 0.1 进入下一组。
XIE_ROLE_CYCLE = (
    ("RUN_ACT_XBAJIE", "RUN_ACT_XBAILONG"),       # 八戒、白龙
    ("RUN_ACT_XSHASENG", "RUN_ACT_XYANGJIAN"),    # 沙僧、二郎神
    ("RUN_ACT_XWUKONG", "RUN_ACT_XYAOYAO"),       # 悟空、瑶瑶
    ("RUN_ACT_XTANG", "RUN_ACT_XLONG"),           # 唐僧、龙女
)
XIE_ROLE_NAMES = {
    "RUN_ACT_XBAJIE": "邪八戒",
    "RUN_ACT_XBAILONG": "邪白龙",
    "RUN_ACT_XSHASENG": "邪沙僧",
    "RUN_ACT_XYANGJIAN": "邪二郎神",
    "RUN_ACT_XWUKONG": "邪悟空",
    "RUN_ACT_XYAOYAO": "邪瑶瑶",
    "RUN_ACT_XTANG": "邪唐僧",
    "RUN_ACT_XLONG": "邪龙女",
}
XIE_ROLE_SWITCHES = frozenset(key for group in XIE_ROLE_CYCLE for key in group)


def _parsable(value):
    try:
        return bool(value) and Decimal(str(value)).is_finite()
    except (InvalidOperation, ValueError):
        return False


def _read_record():
    """本地记录 (版本, 检测时间)；没有或损坏返回 ("", "")。"""
    try:
        with open(VERSION_FILE, encoding="utf-8") as stream:
            raw = json.load(stream)
        version = str(raw.get("version") or "").strip()
        if _parsable(version):
            return version, str(raw.get("checkedAt") or "")
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return "", ""


def update_local_version(version, checked_at=""):
    """线上版本覆盖本地记录；数值相同只刷新检测时间。返回是否真的换了版本。"""
    version = str(version or "").strip()
    if not _parsable(version):
        return False
    old, _ = _read_record()
    changed = bool(old) and Decimal(old) != Decimal(version)
    tmp = VERSION_FILE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as stream:
            json.dump({"version": version, "checkedAt": str(checked_at or "")},
                      stream, ensure_ascii=False, indent=2)
        os.replace(tmp, VERSION_FILE)
    except OSError:
        return False
    return changed


def resolution():
    """(轮换使用的版本, 来源 online/seed)。

    界面启动时拿到的线上版本通过 ZM5_GAME_VERSION 传给子进程，
    避免界面长时间开着后本地记录被别的进程改写、本轮执行版本前后不一致。
    """
    env_version = os.environ.get("ZM5_GAME_VERSION", "").strip()
    if _parsable(env_version):
        return env_version, "online"
    version, _ = _read_record()
    if version:
        return version, "online"
    return GAME_VERSION, "seed"


def effective_version():
    return resolution()[0]


def version_source():
    return resolution()[1]


def version_checked_at():
    """本地记录的检测时间；版本与本地记录不一致（或还没有记录）时返回空串。"""
    version, checked_at = _read_record()
    return checked_at if version and version == effective_version() else ""


def active_xie_group(game_version=None):
    """返回该游戏版本开放的邪角色开关组。

    线上版本可能带热修位（如 47.71），按 0.1 向下取整，仍算 47.7 这一轮。
    """
    if game_version in (None, ""):
        game_version = effective_version()
    try:
        value = Decimal(str(game_version)).quantize(Decimal("0.1"), rounding=ROUND_FLOOR)
    except (InvalidOperation, ValueError):
        raise ValueError("无法解析游戏版本: %s" % game_version)
    steps = (value - Decimal(ROTATION_BASE_VERSION)) * 10
    index = int(steps)
    if index < 0:
        raise ValueError("游戏版本低于轮换基准 %s: %s" % (ROTATION_BASE_VERSION, game_version))
    return XIE_ROLE_CYCLE[index % len(XIE_ROLE_CYCLE)]


def active_xie_switches(game_version=None):
    return frozenset(active_xie_group(game_version))


def active_xie_names(game_version=None):
    return tuple(XIE_ROLE_NAMES[key] for key in active_xie_group(game_version))
