"""Independent real-account sign-in helpers.

The first entry point accepts an existing 4399 session Cookie header. It is
parsed and validated with the built-in game-token login flow before a session
is saved. Raw Cookie text, uid and access tokens never enter bootstrap,
responses, logs or exception messages produced here.
"""

from __future__ import annotations

import re
import os
import hmac
import sys
import threading
import time
import urllib.parse
import uuid

from .accounts import REQUIRED_COOKIES, _normalise, _public

COOKIE_LIMIT = 16384
_NAME = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
_UID = re.compile(r"^[0-9]{1,24}$")
FORBIDDEN_USERNAME = set('/\\:*?"<>|')
CAPTCHA_TTL = 180.0
CAPTCHA_LIMIT = 512 * 1024


class LoginError(Exception):
    """A deliberately sanitised error safe to show to the local user."""


def parse_cookie_input(raw, slot=0):
    """Turn a pasted Cookie request header into a private account session.

    Accepts an optional ``Cookie:`` prefix and surrounding quotes around
    individual values. Duplicate names, line breaks and incomplete required
    credentials are rejected rather than guessed around.
    """
    if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot <= 7:
        raise LoginError("请选择 1–8 之间的本机存档位。")
    if not isinstance(raw, str) or not raw.strip():
        raise LoginError("请粘贴从浏览器复制的完整 Cookie。")
    if len(raw) > COOKIE_LIMIT:
        raise LoginError("Cookie 内容过长，请只粘贴 4399 登录所需的请求头。")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise LoginError("Cookie 中不能包含换行或其他控制字符。")
    text = raw.strip()
    if text[:7].lower() == "cookie:":
        text = text[7:].strip()
    cookies = {}
    for part in text.split(";"):
        piece = part.strip()
        if not piece:
            continue
        if "=" not in piece:
            raise LoginError("Cookie 格式不正确，应为 name=value; name=value。")
        name, value = piece.split("=", 1)
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if not _NAME.fullmatch(name):
            raise LoginError("Cookie 中存在无效的名称。")
        if not value:
            # Browsers commonly leave optional analytics keys such as Qnick
            # empty. Ignore those, while still requiring all four credentials.
            if name in REQUIRED_COOKIES:
                raise LoginError("登录所需的 Cookie 项为空，请复制完整的当前会话。")
            continue
        if name in cookies:
            raise LoginError("Cookie 中存在重复名称，请只保留当前登录的一组值。")
        cookies[name] = value
    if any(not cookies.get(key) for key in REQUIRED_COOKIES):
        raise LoginError("Cookie 不完整，需要包含 USESSIONID、Uauth、Pauth 和 Xauth。")
    auth_fields = cookies["Pauth"].split("|")
    if len(auth_fields) < 2:
        raise LoginError("Pauth 结构不正确，未识别到 4399 账号标识。")
    uid, username = auth_fields[0].strip(), auth_fields[1].strip()
    if not _UID.fullmatch(uid) or not username:
        raise LoginError("Pauth 中没有有效的账号或会话标识。")
    for _ in range(2):
        decoded = urllib.parse.unquote(username)
        if decoded == username:
            break
        username = decoded
    if not username or username in (".", "..") or len(username) > 128 or any(ord(ch) < 32 or ch in FORBIDDEN_USERNAME for ch in username):
        raise LoginError("Cookie 中的账号名称无效。")
    account = {
        "uid": uid,
        "username": username,
        "record_index": slot,
        "cookies": cookies,
    }
    clean = _normalise(account)
    if clean is None:
        raise LoginError("Cookie 会话结构不完整，未保存。")
    return clean


def validate_cookie_session(engine, account):
    """Exchange the supplied Cookie for a game token, keeping the token private."""
    clean = _normalise(account)
    if clean is None:
        raise LoginError("会话结构不完整，未发起校验。")
    try:
        sys.path.insert(0, str(engine.app_dir))
        sys.path.insert(0, str(engine.deps_dir))
        from pypomelo.login4399 import fetch_game_token

        # Explicit sign-in validation is not a background game re-login.
        extra = {"session_required": False} if os.environ.get("LANYUE_PLAY_SESSION_DIR") else {}
        token = fetch_game_token(str(clean["uid"]), clean["username"], clean["cookies"], **extra)
    except Exception:
        raise LoginError("会话校验未完成：Cookie 可能已失效，或登录服务暂时不可用，请重新登录后再试。") from None
    if not isinstance(token, str) or "|" not in token or len(token) < 6:
        raise LoginError("登录服务未返回有效的游戏会话，请重新登录后再试。")
    # Deliberately discard the token: it is not needed by the local game
    # scripts, which read the saved cookies and fetch their own short-lived
    # tokens inside each isolated execution.
    return clean


class LoginCenter:
    """Coordinates sign-in validation with the workbench's saved profiles."""

    def __init__(self, workbench):
        self.workbench = workbench
        self._lock = threading.RLock()
        self._validator = None
        self._pending = None
        self._connecting = False

    @property
    def busy(self):
        """True while a direct password sign-in is awaiting captcha or a response."""
        return bool(self._connecting or self._pending is not None)

    def _drop_pending(self):
        pending, self._pending = self._pending, None
        if pending is not None:
            try:
                pending["session"].close()
            except Exception:
                pass

    def _purge_expired(self):
        pending = self._pending
        if pending is not None and time.monotonic() - pending["created"] > CAPTCHA_TTL:
            self._drop_pending()

    def _ptlogin(self):
        """Load the bundled protocol helpers only for direct sign-in."""
        engine = self.workbench.engine
        for folder in (str(engine.deps_dir), str(engine.app_dir)):
            if folder not in sys.path:
                sys.path.insert(0, folder)
        import ptlogin_login
        return ptlogin_login

    def _new_session(self, pt):
        import requests
        return requests.Session()

    @staticmethod
    def _image_type(data):
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if data.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if data.startswith((b"GIF87a", b"GIF89a")):
            return "image/gif"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "image/webp"
        return None

    def _require_idle_operations_locked(self):
        bench = self.workbench
        if bench._active_public_locked() is not None:
            raise LoginError("任务正在执行，请先等待结束或停止后再登录。")
        if bench._query_ctx is not None:
            raise LoginError("只读查询正在执行，请等待完成或先停止后再登录。")
        if bench._action_ctx is not None:
            raise LoginError("受控操作正在执行，请等待结束或先停止后再登录。")
        if bench._boat_ctx is not None:
            raise LoginError("逐项兑换正在执行，请等待结束或先停止后再登录。")
        if getattr(bench, "_market_ctx", None) is not None:
            raise LoginError("受控黑市操作正在执行，请等待结束或先停止后再登录。")
        if bench.farm.active:
            raise LoginError("主线刷图正在执行，请等待结束或先停止后再登录。")

    def _load_captcha(self, pt, session, verification):
        image = pt.download_captcha_image(verification["img_url"], session=session)
        if not isinstance(image, (bytes, bytearray)) or not (16 <= len(image) <= CAPTCHA_LIMIT):
            raise LoginError("验证码图片无效，未发起账密提交。")
        image = bytes(image)
        content_type = self._image_type(image)
        if content_type is None:
            raise LoginError("验证码图片格式未识别，未发起账密提交。")
        return image, content_type

    def _install_direct_session_locked(self, account, source):
        """Install a successful official sign-in without returning any credential."""
        bench = self.workbench
        checked = _normalise(account)
        if checked is None:
            raise LoginError("登录未返回完整会话，未保存。")
        result = bench.accounts.install_session(checked)
        bench._reset_play_session_locked()
        bench._query_state = None
        bench._action_state = None
        bench._boat_state = None
        bench._market_state = None
        with bench.farm._lock:
            bench.farm._state = None
        label = _public(checked)["label"]
        bench.storage.append_log("success", f"账号与存档 · 4399 {source}登录成功并保存 {label}；尚未执行游戏任务。")
        boot = bench.bootstrap()
        return {"login": {"ok": True, "message": "4399 登录成功，已保存并设为当前账号。", **result}, "workbench": boot}

    @staticmethod
    def _validate_password_fields(username, password, slot):
        if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot <= 7:
            raise LoginError("请选择 1–8 之间的本机存档位。")
        if not isinstance(username, str) or not isinstance(password, str):
            raise LoginError("请输入 4399 账号和密码。")
        username = username.strip()
        if not username or len(username) > 128 or any(ord(ch) < 32 or ord(ch) == 127 for ch in username):
            raise LoginError("4399 账号格式不正确，请检查后重试。")
        if not password or len(password) > 256 or "\x00" in password:
            raise LoginError("请输入有效的 4399 密码。")
        return username, password

    def _direct_post(self, pt, pending, captcha, session_id):
        """One official account/password POST using the pending same-session jar."""
        form = {
            "loginFrom": "uframe", "postLoginHandler": "refreshParent", "layoutSelfAdapting": "true",
            "externalLogin": "", "displayMode": "popup", "layout": "vertical", "bizId": "1202010640",
            "appId": "dev4399", "gameId": "", "css": "", "redirectUrl": "",
            "sessionId": "", "mainDivId": "popup_login_div", "includeFcmInfo": "false",
            "level": "4", "regLevel": "4", "sec": "1",
            "password": pt.encrypt_password(pending["password"]),
            "iframeId": "popup_login_frame", "username": pending["username"], "autoLogin": "true",
            "sessionId": session_id, "captcha": captcha,
        }
        if captcha:
            form["sessionId"] = session_id
            form["inputCaptcha"] = captcha
        try:
            reply = pending["session"].post(pt.LOGIN_URL, data=form, allow_redirects=True, timeout=20)
            reply.raise_for_status()
            text = reply.text or ""
        except Exception:
            raise LoginError("登录请求未完成，可能是网络暂时不可用；未保存任何会话。") from None
        jar = {}
        try:
            for cookie in pending["session"].cookies:
                jar[cookie.name] = cookie.value
        except Exception:
            raise LoginError("登录服务返回的会话无法读取，未保存。") from None
        uid = str(jar.get("Pauth", "")).split("|", 1)[0]
        if all(isinstance(jar.get(k), str) and jar.get(k) for k in REQUIRED_COOKIES) and _UID.fullmatch(uid):
            return {"ok": True, "uid": uid, "cookies": {k: jar[k] for k in REQUIRED_COOKIES}, "puser": jar.get("Puser")}
        try:
            status, _ = pt.classify_login_error(text)
        except Exception:
            status = "unknown_error"
        if status == "captcha_required":
            return {"ok": False, "status": "captcha_required"}
        if status == "credentials_error":
            return {"ok": False, "status": "credentials_error", "message": "4399 提示账号或密码不正确，未保存任何会话。"}
        if status == "login_restricted":
            return {"ok": False, "status": "login_restricted", "message": "4399 要求完成其他安全验证或暂时限制登录。请按官方提示处理；未保存任何会话。"}
        return {"ok": False, "status": "unknown_error", "message": "4399 未返回完整登录票据，原因未能确认；未保存任何会话。"}

    def _challenge(self, pending):
        return {"ok": False, "status": "captcha_required", "challenge": pending["id"],
                "message": "4399 要求图片验证码。请输入图片中的字符；原会话仍保留，尚未保存新账号。"}

    def start_password_login(self, username, password, slot=0):
        """Begin official 4399 password sign-in; keep credentials only in RAM."""
        bench = self.workbench
        username, password = self._validate_password_fields(username, password, slot)
        if not bench.real_only:
            raise LoginError("真实账号登录仅在独立真实产品中可用。")
        with self._lock, bench._lock:
            self._require_idle_operations_locked()
            self._connecting = True
            self._drop_pending()
            session = None
            try:
                pt = self._ptlogin()
                session = self._new_session(pt)
                session.headers.update({"User-Agent": pt.UA, "Referer": "https://ptlogin.4399.com/ptlogin/loginFrame.do?appId=dev4399&v=1"})
                try:
                    verification = pt.check_verify(username, session=session)
                except Exception:
                    raise LoginError("无法向 4399 确认登录校验要求，请稍后重试；未保存任何会话。") from None
                need = verification.get("need") if isinstance(verification, dict) else None
                if need is None:
                    raise LoginError("暂时无法确认账号的验证码要求，请稍后重试；未保存任何会话。")
                pending = {"id": uuid.uuid4().hex, "username": username, "password": password,
                           "slot": slot, "session": session, "created": time.monotonic(), "verification": verification}
                if need:
                    try:
                        pending["image"], pending["content_type"] = self._load_captcha(pt, session, verification)
                    except LoginError:
                        raise
                    except Exception:
                        raise LoginError("验证码图片获取失败，还没有提交密码；请稍后重试。") from None
                    self._pending = pending
                    return self._challenge(pending)
                result = self._direct_post(pt, pending, "", verification.get("session_id", ""))
                if result["ok"]:
                    return self._finish_direct_locked(pt, pending, result, "账密")
                session_id = verification.get("session_id", "")
                if result["status"] == "captcha_required" and session_id:
                    try:
                        pending["image"], pending["content_type"] = self._load_captcha(pt, session, verification)
                    except Exception:
                        raise LoginError("服务器要求图片验证码，但图片未能获取；未保存任何会话。") from None
                    self._pending = pending
                    return self._challenge(pending)
                self._drop_pending()
                raise LoginError(result.get("message", "登录未完成，未保存任何会话。"))
            finally:
                self._connecting = False
                if self._pending is None and session is not None:
                    try:
                        session.close()
                    except Exception:
                        pass

    def _finish_direct_locked(self, pt, pending, result, source):
        try:
            username = result.get("puser") or pending["username"]
            account = {"uid": result["uid"], "username": username, "record_index": pending["slot"], "cookies": result["cookies"]}
            self._drop_pending()
            return self._install_direct_session_locked(account, source)
        finally:
            self._drop_pending()

    def captcha_image(self, challenge):
        with self._lock:
            self._purge_expired()
            pending = self._pending
            if pending is None or not isinstance(challenge, str) or not hmac.compare_digest(challenge, pending["id"]):
                raise LoginError("验证码已失效，请重新开始账密登录。")
            return pending["image"], pending["content_type"]

    def cancel_password_login(self, challenge):
        with self._lock, self.workbench._lock:
            pending = self._pending
            if pending is not None and isinstance(challenge, str) and hmac.compare_digest(challenge, pending["id"]):
                self._drop_pending()
                return {"cancelled": True}
            return {"cancelled": False}

    def continue_password_login(self, challenge, captcha):
        """Submit one captcha answer over the original pending login session."""
        answer = captcha.strip() if isinstance(captcha, str) else ""
        if not answer or len(answer) > 32 or any(ord(ch) < 33 or ord(ch) == 127 for ch in answer):
            raise LoginError("请输入图片中的验证码字符。")
        bench = self.workbench
        with self._lock, bench._lock:
            self._connecting = True
            try:
                self._purge_expired()
                pending = self._pending
                if pending is None or not isinstance(challenge, str) or not hmac.compare_digest(challenge, pending["id"]):
                    raise LoginError("验证码已失效，请重新开始账密登录。")
                self._require_idle_operations_locked()
                pt = self._ptlogin()
                result = self._direct_post(pt, pending, answer, pending["verification"].get("session_id", ""))
                if result["ok"]:
                    return self._finish_direct_locked(pt, pending, result, "账密")
                if result["status"] == "captcha_required":
                    try:
                        fresh = pt.check_verify(pending["username"], session=pending["session"])
                        if not isinstance(fresh, dict) or fresh.get("need") is not True:
                            raise LoginError("验证码未通过或已失效，请重新开始登录。")
                        pending["image"], pending["content_type"] = self._load_captcha(pt, pending["session"], fresh)
                        pending["verification"] = fresh
                        pending["created"] = time.monotonic()
                        return {**self._challenge(pending), "message": "验证码未通过或已失效，已更换图片；请重新输入。"}
                    except LoginError:
                        self._drop_pending()
                        raise
                    except Exception:
                        self._drop_pending()
                        raise LoginError("验证码刷新失败，请重新开始登录。") from None
                self._drop_pending()
                raise LoginError(result.get("message", "登录未完成，未保存任何会话。"))
            finally:
                self._connecting = False

    def _validate(self, account):
        if self._validator is not None:
            return self._validator(account)
        return validate_cookie_session(self.workbench.engine, account)

    def import_cookie(self, raw, slot=0):
        bench = self.workbench
        if not bench.real_only:
            raise LoginError("真实账号登录仅在独立真实产品中可用。")
        account = parse_cookie_input(raw, slot)
        # Hold the shared workbench lock across validation and atomic install:
        # no task can start against one account while its session is changing.
        with self._lock, bench._lock:
            self._purge_expired()
            if self._pending is not None:
                raise LoginError("已有账密登录正在等待验证码，请先完成或取消后再导入 Cookie。")
            if bench._active_public_locked() is not None:
                raise LoginError("任务正在执行，请先等待结束或停止后再登录。")
            if bench._query_ctx is not None:
                raise LoginError("只读查询正在执行，请等待完成或先停止后再登录。")
            if bench._action_ctx is not None:
                raise LoginError("受控操作正在执行，请等待结束或先停止后再登录。")
            if bench._boat_ctx is not None:
                raise LoginError("逐项兑换正在执行，请等待结束或先停止后再登录。")
            if getattr(bench, "_market_ctx", None) is not None:
                raise LoginError("受控黑市操作正在执行，请等待结束或先停止后再登录。")
            if bench.farm.active:
                raise LoginError("主线刷图正在执行，请等待结束或先停止后再登录。")
            try:
                checked = self._validate(account)
            except LoginError:
                raise
            except Exception:
                raise LoginError("登录校验未通过，未保存任何会话。") from None
            checked = _normalise(checked)
            if checked is None or str(checked["uid"]) != str(account["uid"]):
                raise LoginError("登录校验返回的账号信息不一致，未保存。")
            result = bench.accounts.install_session(checked)
            bench._reset_play_session_locked()
            # The active session and possibly its credentials changed. Do not
            # leave an older account's displayed result attached to it.
            bench._query_state = None
            bench._action_state = None
            bench._boat_state = None
            bench._market_state = None
            with bench.farm._lock:
                bench.farm._state = None
            label = _public(checked)["label"]
            bench.storage.append_log("success", f"账号与存档 · Cookie 会话校验通过并保存 {label}；尚未执行游戏任务。")
            boot = bench.bootstrap()
        return {"login": {"ok": True, "message": "会话校验通过，已保存并设为当前账号。", **result}, "workbench": boot}
