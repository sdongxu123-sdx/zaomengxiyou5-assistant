"""Tests-only legacy runtime. Never imported by the real adapter."""

from __future__ import annotations

import os
import time
from pathlib import Path


class FakeGuardStop(RuntimeError):
    pass


def scenario():
    return os.environ.get("LANYUE_FAKE_SCENARIO", "normal")


def prepare(keys):
    print("准备账号上下文：cookie=TOP_SECRET_COOKIE password=hunter2")
    if scenario() == "halt-before":
        raise FakeGuardStop("模拟保护：活动次数已耗尽")
