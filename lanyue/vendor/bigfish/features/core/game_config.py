# -*- coding: utf-8 -*-
"""官方配置表读取：tables/game（线上同步的完整表）优先，tables/baseline 兜底。

只登记到客户端会读的表；两处都读不到时返回空表，由调用方按「读不到」处理，
不能当成「没有奖励」。
"""
import json
import os
import threading

from runtime_paths import table_dirs

CONFIG_DIRS = table_dirs("feature_config")

_tables = {}
_lock = threading.Lock()


def table(name):
    """按表名返回字典；表不存在时返回空字典。"""
    with _lock:
        if name in _tables:
            return _tables[name]
    data = {}
    for folder in CONFIG_DIRS:
        try:
            with open(os.path.join(folder, name + ".json"), encoding="utf-8-sig") as stream:
                loaded = json.load(stream)
        except (OSError, ValueError):
            continue
        if isinstance(loaded, dict) and loaded:
            data = loaded
            break
    with _lock:
        _tables.setdefault(name, data)
    return _tables[name]
