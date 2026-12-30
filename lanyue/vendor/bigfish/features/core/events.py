# -*- coding: utf-8 -*-
"""子进程 stdout 事件协议：一行一个标记，形如 __WP_STATE__{json}。

功能脚本只负责按格式打印，webui._pump 按下面的前缀表决定推给哪个面板；
两边共用同一张表，新增面板时不用再改两处。
"""
import json

# (stdout 前缀, 界面事件名)；顺序即匹配顺序
PANEL_EVENTS = (
    ("__SAVE_STATE__", "save"),
    ("__UNION_STATUS__", "union"),
    ("__BM_", "bm"),
    ("__BW_", "bw"),
    ("__FAIRY_", "fairy"),
    ("__FEED_", "feed"),
    ("__MAIL_", "mail"),
    ("__WP_", "wish"),
    ("__PC_", "petcollect"),
    ("__FM_", "fm"),
    ("__MW_", "magicweapon"),
    ("__WASH_", "wash"),
    ("__GA_", "gearadv"),
    ("__STOVE_", "stove"),
    ("__TB_", "timeboat"),
    ("__TT_", "tongtian"),
)

# 载荷就是回包本身（不带 kind/data 外壳）的事件
RAW_EVENTS = frozenset(("save", "union"))


def emit(kind, payload, default=None):
    """kind 是完整事件名（如 WP_STATE）；标记形如 __WP_STATE__{json}。"""
    print("__%s__%s" % (kind, json.dumps(payload, ensure_ascii=False, default=default)),
          flush=True)


def panel_target(text):
    """这行属于哪个界面面板；不是面板事件返回 None。"""
    for prefix, target in PANEL_EVENTS:
        if text.startswith(prefix):
            return target
    return None


def parse(text):
    """把一行面板事件拆成 (界面事件名, 载荷)；JSON 损坏时抛 ValueError。"""
    for prefix, target in PANEL_EVENTS:
        if not text.startswith(prefix):
            continue
        raw = text[len(prefix):]
        if target in RAW_EVENTS:
            return target, json.loads(raw)
        kind, _, payload = text[2:].partition("__")
        return target, {"kind": kind, "data": json.loads(payload)}
    raise ValueError("不是面板事件: %r" % text[:40])
