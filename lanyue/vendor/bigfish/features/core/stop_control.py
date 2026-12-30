# -*- coding: utf-8 -*-
"""顶栏「做完本项停」的跨进程开关。

界面写一个标记文件，子进程在任务边界检查；不在任务中途打断，保证当前这一项
（一次副本、一次领取）完整跑完，后面的任务不再开始。
"""
import os

FLAG_ENV = "ZM5_STOP_FLAG"


class StopAfterTask(BaseException):
    """用户要求做完当前任务就结束。继承 BaseException，避免被任务里的 except Exception 吞掉。"""


def flag_path():
    return os.environ.get(FLAG_ENV) or ""


def requested():
    path = flag_path()
    return bool(path) and os.path.exists(path)


def check():
    if requested():
        raise StopAfterTask()
