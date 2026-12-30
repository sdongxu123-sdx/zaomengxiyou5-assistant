"""Game secondary passwords. One Windows-user-protected record per account, never per plan."""
import ctypes as ct
from ctypes import wintypes as wt
import os
import re
import tempfile
from pathlib import Path


class VaultError(Exception):
    pass


class Blob(ct.Structure):
    _fields_ = [('size', wt.DWORD), ('ptr', ct.c_void_p)]


def _dpapi(raw, profile, protect):
    if os.name != 'nt':
        raise VaultError('当前系统不支持 Windows 凭据保护。')
    api = ct.WinDLL('crypt32', use_last_error=True)
    kernel = ct.WinDLL('kernel32', use_last_error=True)
    fn = api.CryptProtectData if protect else api.CryptUnprotectData
    ptr = ct.POINTER(Blob)
    fn.argtypes = [ptr, ct.c_void_p, ptr, ct.c_void_p, ct.c_void_p, wt.DWORD, ptr]
    fn.restype = wt.BOOL
    kernel.LocalFree.argtypes = [ct.c_void_p]
    kernel.LocalFree.restype = ct.c_void_p
    buf = ct.create_string_buffer(raw)
    salt = ct.create_string_buffer(('lanyue.secondary.v1:' + profile).encode())
    data = Blob(len(raw), ct.addressof(buf))
    scope = Blob(len(salt)-1, ct.addressof(salt))
    out = Blob()
    try:
        # CRYPTPROTECT_UI_FORBIDDEN; do not set CRYPTPROTECT_LOCAL_MACHINE.
        if not fn(ct.byref(data), None, ct.byref(scope), None, None, 1, ct.byref(out)):
            raise VaultError('Windows 无法保护或读取该密码，请重新保存。')
        return ct.string_at(out.ptr, out.size)
    finally:
        ct.memset(ct.addressof(buf), 0, len(buf))
        if out.ptr:
            ct.memset(out.ptr, 0, out.size)
            kernel.LocalFree(out.ptr)


def _path(root, scope):
    if not isinstance(scope, str) or not re.fullmatch(r'[0-9a-f]{16}:[0-7]',scope):
        raise VaultError('请先选择账号和存档。')
    p = Path(root)/'secondary'/(scope.split(':')[0]+'.bin')
    if p.is_symlink() or not p.resolve().is_relative_to(Path(root).resolve()):
        raise VaultError('本地凭据目录异常。')
    return p


def _load(p):
    if not p.is_file():
        return False, b''
    data = p.read_bytes()
    if not (5 < len(data) <= 8192 and data[:4] in (b'LY1+', b'LY1-')):
        raise VaultError('密码文件损坏，请清除后重新保存。')
    return data[3:4] == b'+', data[4:]


def status(root, scope):
    try:
        active, data = _load(_path(root,scope)) if scope else (False,b'')
        return dict(saved=bool(data),enabled=active,error=False)
    except (VaultError,OSError):
        return dict(saved=False,enabled=False,error=True)


def write(root, scope, body):
    p = _path(root,scope)
    op = body.get('op')
    fields = {'op','scope'}
    if op=='clear' and set(body)==fields:
        p.unlink(missing_ok=True)
        return
    on = body.get('enabled')
    if type(on) is not bool:
        raise VaultError('请明确是否启用二级密码。')
    if op=='save' and set(body)==fields|{'enabled','password'}:
        value = body['password']
        if (not isinstance(value,str) or not value.strip() or len(value)>128 or
                any(ord(c)<32 or 0xd800<=ord(c)<=0xdfff for c in value)):
            raise VaultError('请输入有效的游戏二级密码。')
        data = _dpapi(value.encode('utf8'),p.stem,True)
    elif op=='toggle' and set(body)==fields|{'enabled'}:
        _,data=_load(p)
        if not data:
            raise VaultError('请先填写并保存二级密码。')
        if on:
            _dpapi(data,p.stem,False)
    else:
        raise VaultError('二级密码设置参数无效。')
    p.parent.mkdir(exist_ok=True,parents=True)
    fd,name=tempfile.mkstemp(dir=p.parent,prefix='.secondary-')
    try:
        with os.fdopen(fd,'wb') as f:
            f.write((b'LY1+' if on else b'LY1-')+data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name,p)
    finally:
        Path(name).unlink(missing_ok=True)


def for_action(bench,scope):
    from .service import ConflictError
    try:
        if not re.fullmatch(r'[0-9a-f]{16}:[0-7]',scope or ''):
            return ''
        p=_path(bench.storage.root,scope)
        enabled,data=_load(p)
        if not enabled:
            return ''
        if not bench.real_only or scope!=bench.accounts.active_scope() or scope!=bench.storage.current_scope():
            raise ConflictError('账号或存档已变化，请重新读取。')
        return _dpapi(data,p.stem,False).decode('utf8')
    except (VaultError,OSError,UnicodeError):
        raise ConflictError('二级密码无法读取，请在游戏与配置中重新保存。') from None


def configure(bench,body):
    from .service import ConflictError,ValidationError
    with bench._lock:
        bench._account_idle_locked('修改二级密码设置')
        scope=bench.accounts.active_scope()
        if (not bench.real_only or not scope or scope!=bench.storage.current_scope()
                or not isinstance(body,dict) or scope!=body.get('scope')):
            raise ConflictError('当前账号或存档已变化，请刷新后重新设置。')
        try:
            write(bench.storage.root,scope,body)
        except VaultError as exc:
            raise ValidationError(str(exc)) from None
        except OSError:
            raise ValidationError('本机保存失败，请检查数据目录权限。') from None
        # Do not reuse an old confirmation after credentials have changed.
        if (bench._query_state or {}).get('id') in ('wash_free','time_crystal','bag_warehouse'):
            bench._query_state=None
            bench._station_options=([],0)
    return bench.bootstrap()
