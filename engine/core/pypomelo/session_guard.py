"""Local, per-launch game permission; never probes the network.

The server authorizes a new generation only after an explicit user action.
All isolated workers inherit that generation; a server KICK invalidates it
for the whole batch, even if a worker catches the original socket error.
"""
import os
from pathlib import Path
import re

DIR = "LANYUE_PLAY_SESSION_DIR"
TOKEN = "LANYUE_PLAY_SESSION_TOKEN"

class SessionInvalidated(ConnectionError):
    pass

def _paths():
    folder = os.environ.get(DIR)
    token = os.environ.get(TOKEN, "")
    if not folder:
        return None, None
    if not re.fullmatch(r"[0-9a-f]{32}", token):
        return Path(folder), None
    return Path(folder), token

def check():
    folder, token = _paths()
    if folder is None:
        return   # Standalone legacy utilities and old isolated fixtures.
    try:
        if (token and (folder / "current").read_text(encoding="ascii") == token
                and not (folder / ("invalid-" + token)).exists()):
            return
    except OSError:
        pass
    raise SessionInvalidated("游戏会话未载入或已失效，请手动重新载入账号；不会自动重连。")

def invalidate(reason):
    folder, token = _paths()
    if folder is None or not token:
        return
    try:
        # Generation-specific marker: a stale child cannot revoke a new grant.
        with (folder / ("invalid-" + token)).open("x", encoding="ascii") as f:
            f.write("kicked" if reason == "kicked" else "rejected")
    except FileExistsError:
        pass
    except OSError:
        # Fail closed in this process even if the shared directory is gone.
        os.environ.pop(TOKEN, None)
