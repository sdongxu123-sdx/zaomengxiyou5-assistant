# -*- coding: utf-8 -*-
"""双开：用独立数据目录再起一个界面进程。

同一份程序目录开两个窗口之所以会串号，是因为账号、gui_config、停止标记、日志、方案
都是全局单文件，后登录的那个直接盖掉前一个。这里给二号实例一个 data-2/ 作为
ZM5_DATA_DIR：账号与配置落在它自己的 config/，日志落在自己的 logs/，
代码与配置表仍然共享一份。
"""
import os
import shutil
import subprocess
import sys
import msvcrt

from runtime_paths import APP_DIR, DATA_DIR, RES_DIR, IS_SECONDARY

SECOND_DIR_NAME = "data-2"
LOCK_NAME = ".instance.lock"
# 首次创建二号目录时补上的小文件：偏好、版本记录、许可证（同机同证，复制一份不算新授权）
SEED_FILES = ("ui_prefs.json", "game_version.json", "client_version.json", "license.dat")
# 界面派生子进程时会设置这些变量；二号窗口一条都不该继承（停止标记、上轮配置路径…）
WORKER_ENV = ("ZM5_STOP_FLAG", "ZM5_GUI_CONFIG", "ZM5_RECORD_INDEX", "ZM5_QUOTA_SELECTION",
              "ZM5_EMIT_SAVE_STATE", "ZM5_GAME_VERSION", "ZM5_RAW_LOG",
              "ZM5_GARDEN_PASSWORD", "ACCOUNT_PASSWORD")


def second_dir():
    return os.path.join(DATA_DIR, SECOND_DIR_NAME)


def try_lock(directory):
    """独占一个数据目录；已被别的窗口占用时返回 None。

    锁随文件句柄走，进程退出由系统释放，不需要清理残留标记。
    返回的句柄必须一直持有，否则锁立刻就没了。
    """
    os.makedirs(directory, exist_ok=True)
    handle = open(os.path.join(directory, LOCK_NAME), "a+b")
    try:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        handle.close()
        return None
    return handle


def _copy_if_newer(src, dst):
    try:
        if os.path.isfile(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
            return
        shutil.copy2(src, dst)
    except OSError:
        pass


def seed(target):
    """把能安全共用的小文件补进二号目录。

    账号库、账号密码、profiles、日志一律不复制：复制了就是两个窗口抢同一个号，
    而双开的真实需求恰恰是登另一个账号。
    """
    target_config = os.path.join(target, "config")
    os.makedirs(target_config, exist_ok=True)
    for name in SEED_FILES:
        _copy_if_newer(os.path.join(DATA_DIR, "config", name),
                       os.path.join(target_config, name))


def launch_second():
    if IS_SECONDARY:
        return {"ok": False, "error": "二号窗口不能再双开"}
    target = second_dir()
    probe = try_lock(target)
    if probe is None:
        return {"ok": False, "error": "二号窗口已经在运行：" + target}
    try:
        seed(target)
    finally:
        probe.close()
    env = os.environ.copy()
    for key in WORKER_ENV:
        env.pop(key, None)
    env["ZM5_DATA_DIR"] = target
    command = [sys.executable]
    if not getattr(sys, "frozen", False):
        command.append(os.path.join(RES_DIR, "webui.py"))
    try:
        proc = subprocess.Popen(command, cwd=APP_DIR, env=env)
    except OSError as exc:
        return {"ok": False, "error": "启动二号窗口失败：%s" % exc}
    return {"ok": True, "dataDir": target, "pid": proc.pid}
