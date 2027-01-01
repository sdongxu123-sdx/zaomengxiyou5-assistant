"""懒月工作台启动入口。

默认启动仅监听 127.0.0.1 的本机服务，并用 Edge / Chrome 的应用窗口模式打开。
开发或自动化测试可使用 `--no-browser --port 0`。
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lanyue.server import create_server  # noqa: E402


def _log(message):
    if sys.stdout is not None:
        try:
            print(message, flush=True)
        except OSError:
            pass


def _find_browser():
    override = os.environ.get("LANYUE_BROWSER")
    candidates = []
    if override:
        candidates.append(override)
    if os.name == "nt":
        roots = [
            os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            os.environ.get("PROGRAMFILES", r"C:\Program Files"),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        for root in roots:
            if not root:
                continue
            candidates.extend(
                [
                    str(Path(root) / "Microsoft/Edge/Application/msedge.exe"),
                    str(Path(root) / "Google/Chrome/Application/chrome.exe"),
                ]
            )
        for command in ("msedge", "chrome"):
            found = shutil.which(command)
            if found:
                candidates.append(found)
        # 蛋神助手使用系统 WebView2；这里再补一个常见的 Edge 安装位置。
        candidates.append(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    else:
        for command in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
            found = shutil.which(command)
            if found:
                candidates.append(found)
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def _open_app_window(url, data_dir):
    browser = _find_browser()
    if browser is None:
        opened = webbrowser.open(url, new=1)
        return None, opened

    profile_dir = Path(data_dir) / "browser-profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    args = [
        browser,
        f"--app={url}",
        f"--user-data-dir={profile_dir}",
        "--window-size=1180,900",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        # A fresh Edge profile can otherwise open its own sync-confirmation
        # window and dim the workbench before the user has changed anything.
        "--disable-sync",
        "--disable-background-mode",
        "--no-service-autorun",
        "--disable-component-update",
        "--disable-background-networking",
        "--disable-features=msEdgeSidebarV2,msEdgeCollections,msEdgeShoppingAssistant,"
        "msEdgeFirstRunExperience,msEdgeFRE,msEdgeIdentityFRE,msEdgeSync,msEdgeSyncFRE",
    ]
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    process = subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )
    return process, True


def main(argv=None):
    parser = argparse.ArgumentParser(description="懒月工作台 · 本机工作台")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("LANYUE_PORT", "0")))
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("LANYUE_DATA_DIR", str(ROOT / "data")),
    )
    parser.add_argument("--no-browser", action="store_true", help="只运行本机服务")
    parser.add_argument("--debug", action="store_true", help="打印请求日志")
    args = parser.parse_args(argv)

    if args.host not in ("127.0.0.1", "localhost"):
        raise SystemExit("懒月工作台初版只允许监听本机回环地址。")
    if args.debug:
        os.environ["LANYUE_HTTP_LOG"] = "1"

    # 正式入口只服务真实账号。演练仍可用于内部回归，但不能从产品入口启用。
    os.environ["LANYUE_REAL_ONLY"] = "1"
    os.environ["LANYUE_PLAY_SESSION_ENABLED"] = "1"
    # Desktop loopback only. Never override an explicit operator opt-out.
    # Each action still needs a fresh quote and a single confirmed POST.
    os.environ.setdefault("LANYUE_INVENTORY_LIVE_WRITE", "1")
    os.environ.setdefault("LANYUE_MARKET_LIVE_WRITE", "1")
    data_dir = Path(args.data_dir).expanduser().resolve()
    if os.environ.get("LANYUE_SKIP_CONFIG_SYNC") != "1":
        from lanyue.updater import ensure_in_background
        ensure_in_background()
    server = create_server(args.host, args.port, data_dir)
    monitor = server.workbench.release_monitor
    monitor.start_background()
    port = server.server_port
    url = f"http://127.0.0.1:{port}/"
    _log(f"懒月工作台已启动：{url}")
    _log(f"本机数据目录：{data_dir}")

    if args.no_browser:
        try:
            server.serve_forever(poll_interval=0.2)
        except KeyboardInterrupt:
            pass
        finally:
            monitor.stop_background()
            server.server_close()
        return 0

    serving_thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.15}, daemon=True
    )
    serving_thread.start()
    process, opened = _open_app_window(url, data_dir)
    try:
        if process is not None:
            # 某些浏览器版本会先用一个引导进程移交窗口，再很快退出。
            # 引导进程提前退出时留一点时间让真正的应用窗口接上服务。
            try:
                code = process.wait(timeout=1.2)
            except subprocess.TimeoutExpired:
                code = process.wait()
            if code == 0:
                time.sleep(0.4)
        elif not opened:
            _log("未找到可用的浏览器，请手动打开上面的地址。")
            while True:
                time.sleep(3600)
        else:
            # 默认浏览器回退模式无法可靠获知标签页何时关闭，保持服务直到 Ctrl+C。
            _log("若浏览器没有自动打开，请手动访问上面的地址；关闭本窗口可退出服务。")
            while True:
                time.sleep(3600)
    except KeyboardInterrupt:
        if process is not None and process.poll() is None:
            process.terminate()
    finally:
        monitor.stop_background()
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        # pythonw 无控制台时也保留一份可排查的启动错误。
        try:
            fallback_dir = Path(
                os.environ.get("LANYUE_DATA_DIR", str(ROOT / "data"))
            ).expanduser()
            fallback_dir.mkdir(parents=True, exist_ok=True)
            (fallback_dir / "launcher-error.log").write_text(
                traceback.format_exc(), encoding="utf-8"
            )
        except OSError:
            pass
        raise
