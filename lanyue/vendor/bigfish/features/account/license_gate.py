# -*- coding: utf-8 -*-
"""离线授权：Ed25519 验签 + 机器指纹 + 到期日 + 防回拨。

私钥只在作者本机（`tools/make_license.py` 使用），本模块只内嵌公钥，
因此这里只能验签、不能签发。许可证文件 `license.dat` 放在数据目录
（开发态是仓库根目录，打包后是 exe 同级目录），不联网也能判断是否可用。

许可证内容（明文，签名只覆盖 payload 的规范字节）::

    {"payload": {"v": 1, "machine": "K7QM3XDA-...", "name": "张三",
                 "expire": "2027-10-27", "issued": "2026-10-27T09:00:00Z"},
     "sig": "<base64 的 64 字节 Ed25519 签名>"}
"""
import base64
import hashlib
import hmac
import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from functools import wraps

from Crypto.PublicKey import ECC
from Crypto.Signature import eddsa

# 公钥（DER / base64）。改动这里等于换密钥，已签发的许可证全部作废。
PUBLIC_KEY_B64 = "MCowBQYDK2VwAyEACcuvNILLiqX5k0jG1sU6djobv3YaEiIK65g+BPALUeE="

LICENSE_NAME = "license.dat"
STATE_NAME = "license_state.json"
CLOCK_SKEW = timedelta(hours=24)
PAYLOAD_VERSION = 1

# 测试/临时目录用：设置后许可证与状态文件读写都在这里。
DATA_DIR_OVERRIDE = None

_machine_cache = None


def _config_dir():
    """许可证与防回拨记录属于本机配置，统一放在数据目录的 config/ 下。"""
    if DATA_DIR_OVERRIDE:
        return os.path.join(DATA_DIR_OVERRIDE, "config")
    from runtime_paths import CONFIG_DIR
    return CONFIG_DIR


def license_path():
    return os.path.join(_config_dir(), LICENSE_NAME)


def state_path():
    return os.path.join(_config_dir(), STATE_NAME)


def normalize_machine(code):
    return re.sub(r"[^A-Z0-9]", "", str(code or "").upper())


def machine_code():
    """本机机器码：MachineGuid + 系统盘卷序列号，SHA-256 取前 20 字节做 base32。"""
    global _machine_cache
    if _machine_cache:
        return _machine_cache
    parts = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Cryptography", 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            parts.append(str(winreg.QueryValueEx(key, "MachineGuid")[0]))
    except Exception:
        parts.append("machine-guid-unavailable")
    root = os.environ.get("SystemDrive", "C:") + "\\"
    try:
        import ctypes
        serial = ctypes.c_uint()
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(root), None, 0, ctypes.byref(serial),
            None, None, None, 0)
        parts.append("%08X" % serial.value if ok else "volume-serial-unavailable")
    except Exception:
        parts.append("volume-serial-unavailable")
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).digest()[:20]
    raw = base64.b32encode(digest).decode("ascii")
    _machine_cache = "-".join(raw[i:i + 8] for i in range(0, 32, 8))
    return _machine_cache


def canonical_bytes(payload):
    return json.dumps(payload, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def verify_payload(payload, sig_b64):
    """只用公钥验签：签名对不上返回 False，不抛异常。"""
    if not isinstance(payload, dict):
        return False
    try:
        signature = base64.b64decode(sig_b64, validate=True)
        public = ECC.import_key(base64.b64decode(PUBLIC_KEY_B64))
        eddsa.new(public, "rfc8032").verify(canonical_bytes(payload), signature)
        return True
    except (ValueError, TypeError, KeyError):
        return False


def parse_expire(value):
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _state_key():
    seed = "zm5-license-state|" + normalize_machine(machine_code()) + "|" + PUBLIC_KEY_B64
    return hashlib.sha256(seed.encode("utf-8")).digest()


def _load_last_run():
    """读取防回拨记录；被改过或不存在都返回 None（当作首次运行）。"""
    try:
        with open(state_path(), "r", encoding="utf-8") as f:
            raw = json.load(f)
        last = str(raw["last"])
        mac = str(raw["mac"])
        expect = hmac.new(_state_key(), last.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(mac, expect):
            return None
        stamp = datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return stamp
    except (OSError, ValueError, KeyError, TypeError):
        return None


def mark_run(now=None):
    """激活状态下记录本次运行时间，只增不减，供下次判断系统时间是否被往回拨。"""
    now = now or datetime.now(timezone.utc)
    last = _load_last_run()
    if last and last > now:
        now = last
    text = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    mac = hmac.new(_state_key(), text.encode("utf-8"), hashlib.sha256).hexdigest()
    try:
        with open(state_path(), "w", encoding="utf-8") as f:
            json.dump({"last": text, "mac": mac}, f, ensure_ascii=False)
    except OSError:
        pass


def _result(state, message, payload=None, days_left=0, expire=""):
    payload = payload or {}
    return {
        "state": state,
        "machineCode": machine_code(),
        "message": message,
        "name": payload.get("name", "") or "",
        "expire": expire or payload.get("expire", "") or "",
        "daysLeft": days_left,
    }


def status(now=None):
    """当前授权状态：active / unlicensed / invalid / mismatch / expired / clock。"""
    now = now or datetime.now(timezone.utc)
    path = license_path()
    if not os.path.isfile(path):
        return _result("unlicensed", "第一次使用需要激活：把机器码发给作者换取许可证")
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        payload = raw["payload"]
        sig = raw["sig"]
    except (OSError, ValueError, KeyError, TypeError):
        return _result("invalid", "许可证文件损坏，请让作者重新发送")
    if not verify_payload(payload, sig):
        return _result("invalid", "许可证无效或被修改，请让作者重新发送")
    if payload.get("v") != PAYLOAD_VERSION:
        return _result("invalid", "许可证版本不受支持，请更新助手")
    if normalize_machine(payload.get("machine")) != normalize_machine(machine_code()):
        return _result("mismatch", "这张许可证属于另一台电脑，请把本机机器码发给作者")
    expire = parse_expire(payload.get("expire"))
    if expire is None:
        return _result("invalid", "许可证的到期日格式不对，请让作者重新发送")
    days_left = (expire - now.date()).days
    if days_left < 0:
        return _result("expired", "许可证已于 %s 到期，请把机器码发给作者续期" % expire,
                       payload, 0, expire.isoformat())
    last = _load_last_run()
    if last and now < last - CLOCK_SKEW:
        return _result("clock", "系统时间比上次运行还早，请校正系统时间后再试",
                       payload, days_left, expire.isoformat())
    return _result("active", "", payload, days_left, expire.isoformat())


def is_active():
    return status()["state"] == "active"


class LicenseError(RuntimeError):
    def __init__(self, license_status):
        self.license = license_status
        super().__init__(license_status["message"] or "未激活")


def require_active():
    lic = status()
    if lic["state"] != "active":
        raise LicenseError(lic)
    return lic


def install_license(path):
    """导入许可证文件：校验通过后复制到数据目录，失败返回 ok=False 和具体原因。"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        payload = raw["payload"]
        sig = raw["sig"]
    except (OSError, ValueError, KeyError, TypeError):
        return {"ok": False, "error": "无法读取该文件：不是有效的许可证", "license": status()}
    if not verify_payload(payload, sig):
        return {"ok": False, "error": "许可证无效或被修改，请让作者重新发送", "license": status()}
    if payload.get("v") != PAYLOAD_VERSION:
        return {"ok": False, "error": "许可证版本不受支持，请更新助手", "license": status()}
    if normalize_machine(payload.get("machine")) != normalize_machine(machine_code()):
        return {"ok": False, "error": "这张许可证属于另一台电脑，请把本机机器码发给作者",
                "license": status()}
    expire = parse_expire(payload.get("expire"))
    if expire is None:
        return {"ok": False, "error": "许可证的到期日格式不对，请让作者重新发送", "license": status()}
    if expire < datetime.now(timezone.utc).date():
        return {"ok": False, "error": "这张许可证已于 %s 到期，请让作者续期" % expire,
                "license": status()}
    try:
        with open(license_path(), "w", encoding="utf-8") as f:
            json.dump({"payload": payload, "sig": sig}, f, ensure_ascii=False)
    except OSError as exc:
        return {"ok": False, "error": "写入许可证失败：%s" % exc, "license": status()}
    mark_run()
    return {"ok": True, "license": status()}


def license_required(fn):
    """给 Api 方法加一道门：未激活直接返回错误，不进任何联网/写盘流程。"""
    @wraps(fn)
    def wrapper(self, *args, **kwargs):
        try:
            require_active()
        except LicenseError as exc:
            return {"ok": False, "error": str(exc), "license": exc.license}
        return fn(self, *args, **kwargs)
    return wrapper
