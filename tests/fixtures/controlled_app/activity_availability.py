"""Tests-only window availability stub; reads no external state."""

import os


def require_open(key):
    if key != "RUN_REBIRTH_REWARD":
        raise RuntimeError("simulated unknown activity key")
    if os.getenv("LANYUE_FAKE_ACTION_SCENARIO") == "rebirth_closed":
        raise RuntimeError("模拟轮回试炼活动窗口未开放")
    return True
