"""仅监听本机回环地址的 HTTP 服务与静态资源。"""

from __future__ import annotations

import json
import os
import traceback
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .catalog import VERSION
from .service import ValidationError, Workbench, WorkbenchError

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_BODY_BYTES = 64 * 1024

STATIC_FILES = {
    "/announcements.js": ("announcements.js","text/javascript; charset=utf-8"),
    "/announcements.css": ("announcements.css","text/css; charset=utf-8"),
    "/release-announcements.json": ("release-announcements.json","application/json; charset=utf-8"),
    "/mobile.css": ("mobile.css","text/css; charset=utf-8"),
    "/mobile.js": ("mobile.js","application/javascript; charset=utf-8"),
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/studio.css": ("studio.css", "text/css; charset=utf-8"),
    "/studio.js": ("studio.js", "text/javascript; charset=utf-8"),
    # DSH 竞技模块的独立资源；不修改 studio 资源。
    "/pvp.css": ("pvp.css", "text/css; charset=utf-8"),
    "/pvp.js": ("pvp.js", "text/javascript; charset=utf-8"),
    "/petlab.css": ("petlab.css", "text/css; charset=utf-8"),
    "/petlab.js": ("petlab.js", "text/javascript; charset=utf-8"),
    "/growth.css": ("growth.css", "text/css; charset=utf-8"),
    "/growth.js": ("growth.js", "text/javascript; charset=utf-8"),
    "/ui-common.css": ("ui-common.css", "text/css; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml; charset=utf-8"),
}

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; font-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
}


THEMES = ('light', 'dark', 'system', 'mist', 'bamboo', 'sky', 'iris', 'tea')


def _read_theme(root):
    # WebView2 uses a different localhost port at each start.
    try:
        with (root / "appearance.txt").open("r", encoding="ascii") as src:
            value = src.read(16).strip()
        if value in THEMES:
            return value
    except (OSError, UnicodeError):
        pass
    return "system"


def _log_layout(data):
    if not isinstance(data,dict) or set(data) not in ({"open","box"},{"open","box","orb"}) or type(data["open"]) is not bool:
        raise ValidationError("日志窗口状态无效。")
    orb=data.get("orb")
    if orb is not None and (not isinstance(orb,dict) or set(orb)!={"x","y"}
            or not all(type(v) is int and 0<=v<=65535 for v in orb.values())):
        raise ValidationError("日志按钮位置无效。")
    box=data["box"]
    if box is not None and (not isinstance(box,dict) or set(box)!={"x","y","w","h"}
            or not all(type(v) is int and 0<=v<=65535 for v in box.values())
            or box["w"]<200 or box["h"]<168):
        raise ValidationError("日志窗口大小无效。")
    return data


def _read_log_layout(root):
    try:
        with (root/"log-window.json").open(encoding="ascii") as f:
            return _log_layout(json.loads(f.read(512)))
    except (OSError,ValueError,ValidationError):
        return {"open":False,"box":None}


def _read_plan_lock(root):
    # Persist only this local UI preference; do not change the saved plan.
    try:
        with (root/"daily-selection-lock.txt").open(encoding="ascii") as f:
            return f.read(16).strip()=="on"
    except (OSError,UnicodeError):
        return False


def _write_theme(root, value):
    _write_preference(root, "appearance.txt", value)


def _write_preference(root, filename, value):
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=root, prefix=".appearance-", delete=False) as tmp:
        path = Path(tmp.name)
    try:
        path.write_text(value, encoding="ascii")
        os.replace(path, root / filename)
    finally:
        path.unlink(missing_ok=True)


class WorkbenchHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, workbench):
        self.workbench = workbench
        super().__init__(address, handler)


class WorkbenchHandler(BaseHTTPRequestHandler):
    server_version = "LanyueWorkbench/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if os.environ.get("LANYUE_HTTP_LOG"):
            super().log_message(fmt, *args)

    def _send_bytes(self, status, body, content_type, cache_control="no-store"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _send_error(self, status, code, message):
        self._send_json(status, {"error": {"code": code, "message": message}})

    def _path(self):
        return urlsplit(self.path).path

    def _check_host(self):
        allowed = {
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        }
        if self.headers.get("Host", "") not in allowed:
            raise WorkbenchError("仅接受本机工作台页面发出的请求。")

    def _drain_request_body(self):
        """Consume a bounded unread request body before replying with an error.

        Closing or reusing an HTTP/1.1 connection with unread body bytes can make
        the peer see a connection reset instead of the 400/409 JSON response.
        """
        raw = self.headers.get("Content-Length", "0")
        try:
            length = int(raw)
        except ValueError:
            return
        if 0 < length <= MAX_BODY_BYTES:
            try:
                self.rfile.read(length)
            except OSError:
                pass

    def _read_json_object(self):
        self._body_consumed = True
        raw_length = self.headers.get("Content-Length", "0")
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise WorkbenchError("请求长度无效。") from exc
        if length < 0 or length > MAX_BODY_BYTES:
            raise WorkbenchError("请求内容过大。")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise WorkbenchError("请求内容不是有效的 JSON。") from exc
        if not isinstance(data, dict):
            raise WorkbenchError("请求内容必须是 JSON 对象。")
        return data

    def _dispatch(self, callback):
        try:
            self._check_host()
            if self.command in ("POST", "PUT", "DELETE"):
                origin = self.headers.get("Origin")
                if ((origin and origin != "http://" + self.headers.get("Host", ""))
                        or self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site")):
                    self.close_connection = True
                    raise ValidationError("请在工作台本机窗口中操作。")
            callback()
        except WorkbenchError as exc:
            if not getattr(self, "_body_consumed", False):
                self._drain_request_body()
                self._body_consumed = True
            self._send_error(exc.status, exc.code, exc.message)
        except Exception:
            traceback.print_exc()
            self._send_error(500, "internal_error", "本机服务处理请求时出现异常。")

    def do_GET(self):
        self._dispatch(self._get)

    def do_HEAD(self):
        self._dispatch(self._get)

    def _get(self):
        path = self._path()
        if path == "/api/toolbox":
            from .toolbox_bridge import lookup
            args = parse_qs(urlsplit(self.path).query)
            try:
                data = lookup(args.get("topic", [""])[0], args.get("camp", ["0"])[0])
            except (OSError, ValueError, KeyError, TypeError, ImportError):
                self._send_error(400, "unavailable", "配置不完整，请检查版本并同步配置。")
                return
            self._send_json(200, data)
            return
        if path == "/api/bootstrap":
            self._send_json(200, self.server.workbench.bootstrap())
            return
        if path == "/api/logs/current":
            self._send_json(200, self.server.workbench.current_logs())
            return
        if path == "/api/accounts/password/captcha":
            query = parse_qs(urlsplit(self.path).query)
            challenge = (query.get("challenge") or [""])[0]
            image, content_type = self.server.workbench.password_captcha_image(challenge)
            self._send_bytes(200, image, content_type)
            return
        if path == "/api/accounts/session":
            self._send_json(200, self.server.workbench.play_session_status())
            return
        if path == "/api/accounts/saves":
            self._send_json(200, self.server.workbench.read_role_saves())
            return
        if path == "/api/software-announcements":
            from .release_announcements import read
            self._send_json(200, read())
            return
        if path in STATIC_FILES:
            name, content_type = STATIC_FILES[path]
            file_path = STATIC_DIR / name
            if not file_path.is_file():
                self._send_error(404, "not_found", "静态资源不存在。")
                return
            content = file_path.read_bytes()
            if name == "index.html":
                root = self.server.workbench.storage.root
                layout = json.dumps(_read_log_layout(root),separators=(",",":")).encode("ascii")
                content = content.replace(b"<html ", b"<html data-log-layout='" + layout + b"' ", 1)
                locked = b"true" if _read_plan_lock(root) else b"false"
                content = content.replace(b"<html ", b'<html data-plan-locked="'+locked+b'" ', 1)
                theme = _read_theme(root)
                content = content.replace(b'data-theme="system"', b'data-theme="' + theme.encode("ascii") + b'"', 1)
            self._send_bytes(200, content, content_type)
            return
        self._send_error(404, "not_found", "请求的地址不存在。")

    def do_PUT(self):
        self._dispatch(self._put)

    def _put(self):
        path = self._path()
        if path == "/api/local/tickets":
            bench = self.server.workbench
            body = self._read_json_object()
            with bench._lock:
                bench._account_idle_locked("修改点券设置")
                scope = bench.accounts.active_scope()
                if not bench.real_only or not scope or scope != bench.storage.current_scope() or scope != body.get("scope"):
                    raise ValidationError("当前存档已变化，请刷新后再设置。")
                if type(body.get("enabled")) is not bool:
                    raise ValidationError("请选择是否提示点券补次。")
                _write_preference(bench.storage.root, bench.ticket_file(scope), "on" if body["enabled"] else "off")
                bench._quota_note = None
            self._send_json(200, bench.bootstrap())
            return
        if path == "/api/secondary":
            from .secondary import configure
            self._send_json(200, configure(self.server.workbench, self._read_json_object()))
            return
        if path == "/api/favorites":
            self._send_json(200, self.server.workbench.toggle_favorite(self._read_json_object()))
            return
        if path == "/api/local/log-window":
            layout = _log_layout(self._read_json_object())
            _write_preference(self.server.workbench.storage.root, "log-window.json", json.dumps(layout))
            self._send_json(200, {"saved":True})
            return
        if path == "/api/local/plan-lock":
            body = self._read_json_object()
            if set(body)!={"locked"} or type(body["locked"]) is not bool:
                raise ValidationError("请选择是否锁定日常勾选。")
            _write_preference(self.server.workbench.storage.root,"daily-selection-lock.txt","on" if body["locked"] else "off")
            self._send_json(200,{"locked":body["locked"]})
            return
        if path == "/api/local/theme":
            body = self._read_json_object()
            if set(body) != {"theme"} or body["theme"] not in THEMES:
                raise ValidationError("请选择列表中的外观主题。")
            _write_theme(self.server.workbench.storage.root, body["theme"])
            self._send_json(200, {"theme": body["theme"]})
            return
        if path == "/api/local/boat-notes":
            self._send_json(200, self.server.workbench.save_boat_notes(self._read_json_object()))
            return
        if path == "/api/farm/preference" and self.server.workbench.real_only:
            self._send_json(200, self.server.workbench.farm.save_preference(self._read_json_object()))
            return
        if path == "/api/plan-tabs":
            self._send_json(200,self.server.workbench.edit_plan_tabs(self._read_json_object()))
            return
        if path == "/api/plan":
            body = self._read_json_object()
            if "revision" in body or "changes" in body:
                self._send_json(200, self.server.workbench.set_plan(body.get("plan"), daily=body))
            else:
                self._send_json(200, self.server.workbench.set_plan(body.get("plan")))
            return
        prefix = "/api/task-options/"
        if path.startswith(prefix) and len(path) > len(prefix):
            task_key = path[len(prefix):]
            body = self._read_json_object()
            self._send_json(
                200,
                self.server.workbench.set_task_options(task_key, body.get("options")),
            )
            return
        self._send_error(404, "not_found", "请求的地址不存在。")

    def do_PATCH(self):
        self._dispatch(self._patch)

    def _patch(self):
        if self._path() != "/api/settings":
            self._send_error(404, "not_found", "请求的地址不存在。")
            return
        body = self._read_json_object()
        self._send_json(200, self.server.workbench.update_settings(body))

    def do_POST(self):
        self._dispatch(self._post)

    def _post(self):
        path = self._path()
        if path == "/api/accounts/session/load":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.load_play_session(body.get("scope")))
            return
        if path in {
            "/api/actions", "/api/station", "/api/game-choice",
            "/api/boat-execution/start", "/api/inventory-execution/start",
            "/api/market-execution/start", "/api/manhuang-team/start",
            "/api/clear/elite/start", "/api/farm/start",
            "/api/accounts/saves/switch", "/api/accounts/saves/create",
        }:
            self.server.workbench.require_play_session()
        if path in ("/api/software-update/check", "/api/software-update/download", "/api/software-update/ready"):
            from . import software_update as su
            body = self._read_json_object()
            try:
                if path.endswith("/check"):
                    result = su.check()
                else:
                    wb = self.server.workbench
                    with wb._lock:
                        wb._account_idle_locked("更新软件")
                        if (getattr(wb, "_original", None) or {}).get("busy"):
                            raise ValidationError("请等待当前操作完成后再更新软件。")
                    if path.endswith("/download"):
                        if type(body.get("target")) is not int:
                            raise ValidationError("请先检查软件版本。")
                        result = su.stage(wb.storage.root, body["target"])
                    else:
                        result = su.verify_staged(wb.storage.root)
                        result = {"ready": True, "target": result["target"]}
                self._send_json(200, result)
            except WorkbenchError:
                raise
            except (OSError, ValueError, KeyError) as exc:
                reason=str(exc) if isinstance(exc,su.UpdateNotice) else "更新信息或安装包未通过核验，请重新检查版本。"
                self._send_json(503, {"error":{"code":"software_update","message":reason}})
            return

        if path == "/api/pvp":
            # DSH 独立模块：不进入或改动 Codex 的 /api/original 状态。
            from .pvp import dispatch as dispatch_pvp
            body = self._read_json_object()
            if body.get("cmd") not in ("state", "poll", "stop", "save"):
                self.server.workbench.require_play_session()
            self._send_json(200, dispatch_pvp(self.server.workbench, body))
            return
        if path == "/api/petlab":
            # DSH 独立灵宠模块：仍由原版工具箱脚本真实访问游戏服务器。
            from .petlab import dispatch as dispatch_petlab
            body = self._read_json_object()
            if body.get("cmd") not in ("state", "poll", "stop", "save"):
                self.server.workbench.require_play_session()
            self._send_json(200, dispatch_petlab(self.server.workbench, body))
            return
        if path == "/api/growth":
            # DSH 独立成长模块：复用大肥鱼只读数据层与法宝单次操作。
            from .growth import dispatch as dispatch_growth
            body = self._read_json_object()
            if body.get("cmd") not in ("state", "poll", "stop", "save"):
                self.server.workbench.require_play_session()
            self._send_json(200, dispatch_growth(self.server.workbench, body))
            return
        if path == "/api/original":
            from .original import dispatch
            body = self._read_json_object()
            if body.get("cmd") not in ("state", "poll", "stop", "save"):
                self.server.workbench.require_play_session()
            self._send_json(200, dispatch(self.server.workbench, body))
            return
        if path == "/api/runs/favorites":
            body = self._read_json_object()
            if not isinstance(body.get("revision"), str) or not body.get("confirmed"):
                raise ValidationError("请先确认本页收藏。")
            self._send_json(200, self.server.workbench.start_run(daily=body, favorites_only=True))
            return
        if path == "/api/runs":
            body = self._read_json_object()
            if "revision" in body or "confirmed" in body:
                kwargs = {"task_keys": body["task_keys"]} if "task_keys" in body else {}
                self._send_json(200, self.server.workbench.start_run(daily=body, **kwargs))
            elif "task_keys" in body:
                self._send_json(200, self.server.workbench.start_run(body.get("task_keys")))
            else:
                self._send_json(200, self.server.workbench.start_run())
            return
        if path == "/api/runs/stop":
            body = self._read_json_object()
            kwargs = {"expected_id": body["run_id"]} if "run_id" in body else {}
            self._send_json(200, self.server.workbench.stop_run(**kwargs))
            return
        if path == "/api/logs/clear":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.clear_scope_logs(body.get("scope")))
            return
        if path == "/api/queries":
            body = self._read_json_object()
            extra={"area":body["area"]} if "area" in body else {}
            self._send_json(200, self.server.workbench.start_query(body.get("id"), expected_scope=body.get("scope"),**extra))
            return
        if path == "/api/station":
            self._send_json(200,self.server.workbench.station_action(self._read_json_object()))
            return
        if path == "/api/game-choice":
            self._send_json(200, self.server.workbench.game_choice(self._read_json_object()))
            return
        if path == "/api/queries/stop":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.stop_query(request_id=body.get("request_id")))
            return
        if path == "/api/actions":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.start_action(body.get("id"), body.get("acknowledge_unknown", False), body.get("vote")))
            return
        if path == "/api/actions/stop":
            self._read_json_object()
            self._send_json(200, self.server.workbench.stop_action())
            return
        if path == "/api/boat-execution/start":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.start_boat_execution(body))
            return
        if path == "/api/boat-execution/stop":
            self._read_json_object()
            self._send_json(200, self.server.workbench.stop_boat_execution())
            return
        if path == "/api/inventory-execution/start":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.start_inventory_execution(body))
            return
        if path == "/api/inventory-execution/stop":
            self._read_json_object()
            self._send_json(200, self.server.workbench.stop_inventory_execution())
            return
        if path == "/api/market-execution/start":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.start_market_execution(body))
            return
        if path == "/api/market-execution/stop":
            self._read_json_object()
            self._send_json(200, self.server.workbench.stop_market_execution())
            return
        if path == "/api/manhuang-team/start":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.start_manhuang_team(body))
            return
        if path == "/api/manhuang-team/stop":
            self._read_json_object()
            self._send_json(200, self.server.workbench.stop_manhuang_team())
            return
        if path == "/api/game-release/refresh":
            self._read_json_object()
            self._send_json(200, self.server.workbench.refresh_game_release())
            return
        if path == "/api/game-release/sync-config":
            self._read_json_object()
            self._send_json(200, self.server.workbench.sync_game_config())
            return
        if path == "/api/clear/elite/start":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.start_elite_clear(body))
            return
        if path == "/api/farm/start":
            body = self._read_json_object()
            if not self.server.workbench.real_only:
                self._send_error(404, "not_found", "请求的地址不存在。")
                return
            scope = body.pop("scope", None)
            if not isinstance(scope, str) or not scope:
                raise ValidationError("请先选择当前账号和存档。")
            self._send_json(200, self.server.workbench.farm.start(body, expected_scope=scope))
            return
        if path == "/api/farm/stop":
            body = self._read_json_object()
            if not isinstance(body.get("id"), str) or not body["id"]:
                raise ValidationError("请指定要停止的批次。")
            if not self.server.workbench.real_only:
                self._send_error(404, "not_found", "请求的地址不存在。")
                return
            self._send_json(200, self.server.workbench.farm.stop(expected_id=body["id"]))
            return
        if path == "/api/accounts/note":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.set_account_note(body.get("id"), body.get("note")))
            return
        if path == "/api/accounts/switch":
            body = self._read_json_object()
            if not self.server.workbench.real_only:
                self._send_error(404, "not_found", "请求的地址不存在。")
                return
            self._send_json(200, self.server.workbench.switch_account(body.get("id")))
            return
        if path == "/api/accounts/cookie":
            body = self._read_json_object()
            if not self.server.workbench.real_only:
                self._send_error(404, "not_found", "请求的地址不存在。")
                return
            self._send_json(200, self.server.workbench.import_cookie_session(body.get("cookie"), body.get("slot", 0)))
            return
        if path == "/api/accounts/saves/switch":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.switch_role_slot(body.get("slot")))
            return
        if path == "/api/accounts/saves/create":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.create_role_save(body.get("slot"), body.get("role"), body.get("confirm_create") is True))
            return
        if path == "/api/accounts/password/start":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.start_password_login(body.get("username"), body.get("password"), body.get("slot", 0)))
            return
        if path == "/api/accounts/password/captcha":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.continue_password_login(body.get("challenge"), body.get("captcha")))
            return
        if path == "/api/accounts/password/cancel":
            body = self._read_json_object()
            self._send_json(200, self.server.workbench.cancel_password_login(body.get("challenge")))
            return
        self._send_error(404, "not_found", "请求的地址不存在。")

    def do_DELETE(self):
        self._dispatch(self._delete)

    def _delete(self):
        path = self._path()
        if path == "/api/logs":
            self._send_json(200, self.server.workbench.clear_logs())
            return
        if path == "/api/runs":
            self._send_json(200, self.server.workbench.clear_runs())
            return
        self._send_error(404, "not_found", "请求的地址不存在。")


def create_server(host="127.0.0.1", port=0, data_dir=None, pace_seconds=None, engine=None):
    workbench = Workbench(data_dir, pace_seconds=pace_seconds, engine=engine)
    return WorkbenchHTTPServer((host, int(port)), WorkbenchHandler, workbench)
