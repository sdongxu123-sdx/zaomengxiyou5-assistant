# -*- coding: utf-8 -*-
"""pomelo 回包判定：成功、拒绝原因、按动作抛错。

服务器拒绝（code 非 200 或带 error）在这里统一成一句「动作失败：原因」，
调用方不用再各写一遍 isinstance / code / error 三件套。
"""


def ok(reply):
    return (isinstance(reply, dict) and not reply.get("error")
            and reply.get("code", 200) == 200)


def detail(reply):
    """拒绝原因：优先 error，其次 code；非字典回包原样返回。"""
    if not isinstance(reply, dict):
        return reply
    error = reply.get("error")
    return error if error is not None else reply.get("code")


def expect(reply, action):
    """不是成功就抛 RuntimeError，否则原样返回回包。"""
    if not isinstance(reply, dict):
        raise RuntimeError("%s失败：回包不是对象（%s）" % (action, type(reply).__name__))
    if not ok(reply):
        raise RuntimeError("%s失败：%s" % (action, detail(reply)))
    return reply
