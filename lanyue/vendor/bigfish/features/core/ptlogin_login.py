# -*- coding: utf-8 -*-
"""4399 账密直登: 输入 账号/密码 -> 自动登录 ptlogin -> 提取游戏需要的 5 个 cookie。
密码加密复刻自 ptlogin 官方 validation.js:
    CryptoJS.AES.encrypt(明文密码, 'lzYW5qaXVqa').toString()
即 OpenSSL 兼容: 随机8字节salt + EVP_BytesToKey(MD5) 派生 key/iv + AES-256-CBC,
输出 Base64("Salted__"+salt+密文), 形如 U2FsdGVkX1...
"""
import os, base64, hashlib, re, sys, html, time
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401  功能域子目录进 sys.path


CIPHER = b"lzYW5qaXVqa"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/53.0.2785.101 Safari/537.36")

LOGIN_URL = "https://ptlogin.4399.com/ptlogin/login.do?v=1"
VERIFY_URL = "https://ptlogin.4399.com/ptlogin/verify.do"

# 等用户填验证码的会话: captchaId -> (requests.Session, 建立时间, 验证码图字节)。
# 验证码图片和登录提交必须落在同一个会话里, 换会话服务器就不认这张图。
_PENDING = {}
PENDING_TTL = 300


def _evp_bytes_to_key(password: bytes, salt: bytes, key_len=32, iv_len=16):
    """OpenSSL EVP_BytesToKey (MD5), 与 CryptoJS 默认一致。"""
    d = b""; out = b""
    while len(out) < key_len + iv_len:
        d = hashlib.md5(d + password + salt).digest()
        out += d
    return out[:key_len], out[key_len:key_len + iv_len]


def encrypt_password(plain: str) -> str:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
    salt = os.urandom(8)
    key, iv = _evp_bytes_to_key(CIPHER, salt)
    ct = AES.new(key, AES.MODE_CBC, iv).encrypt(pad(plain.encode("utf-8"), 16))
    return base64.b64encode(b"Salted__" + salt + ct).decode()


def _jar_cookies(cj):
    """把 requests CookieJar 扁平成 {name: value}。"""
    out = {}
    for c in cj:
        out[c.name] = c.value
    return out


def _new_session():
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": UA,
                      "Referer": "https://ptlogin.4399.com/ptlogin/loginFrame.do?appId=dev4399&v=1"})
    return s


def _stash_session(captcha_id, session, image=b''):
    now = time.time()
    for key in [k for k, (_, at, _img) in _PENDING.items() if now - at > PENDING_TTL]:
        _PENDING.pop(key, None)
    if captcha_id:
        _PENDING[captcha_id] = (session, now, image)


def _take_session(captcha_id):
    """返回 (会话, 当时那张验证码图字节)；过期或不存在返回 (None, b'')。"""
    item = _PENDING.pop(captcha_id, None) if captcha_id else None
    if not item:
        return None, b''
    session, at, image = item
    if time.time() - at > PENDING_TTL:
        return None, b''
    return session, image


def _image_mime(content):
    content = content or b''
    if content.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if content.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if content.startswith(b'GIF8'):
        return 'image/gif'
    if content.startswith(b'BM'):
        return 'image/bmp'
    if content[:4] == b'RIFF' and content[8:12] == b'WEBP':
        return 'image/webp'
    return ''


def captcha_image_bytes(img_url, session=None):
    """下载验证码图片字节。

    图片接口通常直接回图片字节；若某个入口改回 base64 文本，这里再解一次，
    两种情况都能拿到可用图片。
    """
    content = download_captcha_image(img_url, session=session) or b''
    if not _image_mime(content):
        try:
            decoded = base64.b64decode(content, validate=False)
        except Exception:
            decoded = b''
        if _image_mime(decoded):
            content = decoded
    return content if _image_mime(content) else b''


def captcha_data_url(img_url, session=None):
    """下载验证码图片并转成 data URL，供界面显示。"""
    content = captcha_image_bytes(img_url, session=session)
    if not content:
        return ''
    return 'data:%s;base64,%s' % (_image_mime(content), base64.b64encode(content).decode('ascii'))


def _challenge(verification, session, message=None):
    """把验证码做成一次可回答的挑战: 图片 + captchaId, 会话先留着等密码。"""
    captcha_id = verification.get('session_id') or ''
    img_url = verification.get('img_url') or ''
    image = ''
    content = b''
    if img_url:
        try:
            content = captcha_image_bytes(img_url, session=session)
        except Exception:
            content = b''
        if content:
            image = 'data:%s;base64,%s' % (_image_mime(content), base64.b64encode(content).decode('ascii'))
    if image and captcha_id:
        _stash_session(captcha_id, session, content)
    if not message:
        message = ('输入图片验证码后继续登录' if image
                   else '需要图片验证码，但图片没下下来；点「换一张」重试或改用 Cookie 登录')
    return {'ok':False, 'need_captcha':True, 'status':'captcha_required',
            'session_id':captcha_id, 'image':image, 'error':message,
            'verification':verification}


def captcha_challenge(username: str, verbose=True):
    """只取一张验证码图片, 不提交密码 (界面上的「换一张」)。"""
    s = _new_session()
    verification = check_verify(username, session=s)
    if verbose:
        print('[账密登录] 验证码预检查：' + verification['message'])
    if verification.get('need') is None:
        return {'ok':False, 'status':'verify_error', 'error':verification['message'], 'verification':verification}
    if not verification.get('need'):
        return {'ok':False, 'status':'not_required',
                'error':'这次没有要求图片验证码，直接点「账密登录」即可', 'verification':verification}
    return _challenge(verification, s)


CAPTCHA_RETRY_DEFAULT = 3
CAPTCHA_RETRY_MAX = 10


def _say(log, verbose, text):
    """界面调用走日志回调（进界面与运行日志文件），命令行保持 print。"""
    if log is not None:
        try:
            log(text)
        except Exception:
            pass
    elif verbose:
        print(text)


def _captcha_prefs():
    """验证码相关界面偏好（config/ui_prefs.json）；缺失或损坏按默认。"""
    try:
        import json
        from runtime_paths import config_path
        with open(config_path("ui_prefs.json"), encoding="utf-8") as stream:
            prefs = json.load(stream)
        return prefs if isinstance(prefs, dict) else {}
    except Exception:
        return {}


def _captcha_auto_enabled():
    """「自动识别验证码」总开关，默认开；界面与命令行共用。"""
    return bool(_captcha_prefs().get("captcha_auto", True))


def _captcha_retry_limit():
    """错码自动换图重试次数：关掉重试只试 1 次，次数限制在 1～CAPTCHA_RETRY_MAX。"""
    prefs = _captcha_prefs()
    if not bool(prefs.get("captcha_retry_auto", True)):
        return 1
    try:
        count = int(prefs.get("captcha_retry", CAPTCHA_RETRY_DEFAULT))
    except (TypeError, ValueError):
        count = CAPTCHA_RETRY_DEFAULT
    return max(1, min(count, CAPTCHA_RETRY_MAX))


def _captcha_archive_enabled():
    """「保存验证码存档」开关，默认开；关掉后不写 logs/captcha/。"""
    return bool(_captcha_prefs().get("captcha_archive", True))


def _record_captcha(username, image, text, source, result):
    """存档一次验证码提交（图片+文本+账号+日期+服务器判定）；存档失败不影响登录。"""
    if not _captcha_archive_enabled():
        return
    try:
        import captcha_ocr
        if result.get('ok'):
            verdict = '成功'
        elif result.get('status') == 'captcha_required':
            verdict = '验证码错误或过期'
        else:
            verdict = result.get('error') or result.get('status') or '未知'
        captcha_ocr.record_submission(username, image, text, source, verdict)
    except Exception:
        pass


def _submit_login(s, username, enc, captcha_id, captcha, verification):
    """提交一次账密（可带验证码）并分类结果，自动与人工路径共用。"""
    import requests
    data = {
        "loginFrom": "uframe", "postLoginHandler": "refreshParent", "layoutSelfAdapting": "true",
        "externalLogin": "", "displayMode": "popup", "layout": "vertical", "bizId": "1202010640",
        "appId": "dev4399", "gameId": "", "css": "", "redirectUrl": "",
        "mainDivId": "popup_login_div", "includeFcmInfo": "false",
        "level": "4", "regLevel": "4", "sec": "1", "password": enc,
        "iframeId": "popup_login_frame", "username": username, "autoLogin": "true",
        "sessionId": captcha_id, "captcha": captcha,
    }
    if captcha:
        data['inputCaptcha'] = captcha
    try:
        r = s.post(LOGIN_URL, data=data, allow_redirects=True, timeout=20)
        r.raise_for_status()
    except requests.RequestException as exc:
        return {'ok':False, 'status':'network_error', 'error':'登录请求失败（%s）'%type(exc).__name__,
                'verification':verification or {}}
    text = r.text or ""
    cks = _jar_cookies(s.cookies)

    required = ('USESSIONID','Uauth','Pauth','Xauth')
    uid = str(cks.get('Pauth','')).split('|',1)[0]
    if all(cks.get(k) for k in required) and uid.isdigit():
        return {'ok':True, 'status':'success', 'uid':uid,
                'cookies':{k:cks.get(k,'') for k in (*required,'Puser')}, 'raw':cks,
                'verification':verification or {}}
    status, message = classify_login_error(text)
    return {'ok':False, 'status':status, 'error':message,
            'need_captcha':status=='captcha_required', 'verification':verification or {}}


def _auto_captcha_login(username, password, s, verification, verbose=True, log=None):
    """自动识别并提交，错码换新图重试，次数由界面设置决定（默认 3）。

    位数闸门：识别不满 4 位不提交（必错且推向限流），只换图重识；
    只有真 4 位猜测才消耗提交额度。同图多模型/预处理重识在 captcha_ocr.recognize 内完成。
    返回 (result, 最新verification, tried)：result 为 None 表示回落人工输入；
    tried 表示是否真的尝试过自动识别，用来区分回落提示。
    """
    try:
        import captcha_ocr
    except Exception:
        captcha_ocr = None
    if captcha_ocr is None or not captcha_ocr.available():
        _say(log, verbose, '[验证码] 未安装自动识别模块，转人工输入')
        return None, verification, False
    enc = encrypt_password(password)
    limit = _captcha_retry_limit()
    max_images = limit + 3
    submits = 0
    images = 0
    last = verification
    while submits < limit and images < max_images:
        images += 1
        captcha_id = last.get('session_id') or ''
        img_url = last.get('img_url') or ''
        if not captcha_id or not img_url:
            return None, last, True
        try:
            image = captcha_image_bytes(img_url, session=s)
        except Exception:
            image = b''
        text = captcha_ocr.recognize(image) if image else ''
        if len(text) != captcha_ocr.CAPTCHA_LEN:
            _say(log, verbose, '[验证码] 第%d张图识别=%s（不足4位），不提交，换图重识'
                 % (images, text or '空'))
            retry = check_verify(username, session=s)
            if not retry.get('need'):
                return None, last, True
            last = retry
            continue
        submits += 1
        _say(log, verbose, '[验证码] 账号%s 第%d次自动识别=%s' % (username, submits, text))
        result = _submit_login(s, username, enc, captcha_id, text, last)
        _record_captcha(username, image, text, 'auto', result)
        if result.get('ok'):
            _say(log, verbose, '[验证码] 自动识别登录成功')
            return result, last, True
        if result.get('status') != 'captcha_required':
            # 账密错误、登录限制、网络错误等：换图重试没有意义
            return result, last, True
        time.sleep(0.5)
        retry = check_verify(username, session=s)
        if not retry.get('need'):
            return None, last, True
        last = retry
    _say(log, verbose, '[验证码] 自动识别未通过（提交%d次/取图%d张），转人工输入' % (submits, images))
    return None, last, True


def login_by_password(username: str, password: str, session_id: str = "", captcha: str = "", verbose=True, log=None):
    """账密登录。返回 dict:
      成功: {"ok":True, "uid":..., "cookies":{USESSIONID,Uauth,Pauth,Xauth,Puser}, "raw":{...}}
      需验证码: {"ok":False, "need_captcha":True, "session_id":captchaId, "image":"data:image/..."}
      失败: {"ok":False, "error": "..."}
    需要验证码时 image 与 session_id 一起回传, 填完码把这两项原样带回,
    图片和登录才用同一个会话。
    「自动识别验证码」开关打开时先自动识别提交, 不通过才回落人工输入。
    """
    session, pending_image = _take_session(session_id) if captcha else (None, b'')
    s = session or _new_session()

    verification = None
    if not captcha:
        verification = check_verify(username, session=s)
        _say(log, verbose, '[账密登录] 验证码预检查：' + verification['message'])
        if verification.get('need') is None:
            return {'ok':False, 'status':'verify_error', 'error':verification['message'], 'verification':verification}
        if verification.get('need'):
            if _captcha_auto_enabled():
                result, verification, tried = _auto_captcha_login(username, password, s, verification, verbose, log)
                if result is not None:
                    return result
                if tried:
                    return _challenge(verification, s, '验证码自动识别未通过，请按图片手动输入')
            return _challenge(verification, s)
    enc = encrypt_password(password)
    result = _submit_login(s, username, enc, session_id if captcha else "", captcha, verification)
    if captcha:
        _record_captcha(username, pending_image, captcha, 'manual', result)
        if result.get('status') == 'captcha_required':
            # 码错了或过期了: 顺手换一张新图, 用户不用自己再找入口
            retry = check_verify(username, session=s)
            if retry.get('need'):
                return _challenge(retry, s, '验证码不正确或已过期，请按新图片重新输入')
    return result


def classify_login_error(text):
    text = re.sub(r'<script\b[^>]*>.*?</script>', '', text or '', flags=re.I|re.S)
    text = html.unescape(re.sub(r'<[^>]+>', ' ', text))
    text = re.sub(r'\s+', ' ', text).strip()
    if re.search(r'(验证码|校验码).{0,12}(错误|不正确|不能为空|失效|过期)|请输入.{0,4}(验证码|校验码)|captcha\s*(error|invalid|required)',text,re.I):
        return 'captcha_required','服务器要求验证码或验证码已失效'
    if re.search(r'(账号|帐号|用户名|密码).{0,12}(错误|不正确|不存在)|密码不匹配',text):
        return 'credentials_error','服务器提示账号或密码错误'
    if re.search(r'请稍后再试|频繁|异地|安全验证|短信|手机验证|冻结|封禁|限制',text):
        return 'login_restricted','服务器限制登录或要求其他验证；不能据此认定为图片验证码'
    return 'unknown_error','服务器未返回完整登录票据，原因未确认'


def check_verify(username: str, app_id: str = 'dev4399', session=None):
    """need为None表示查询失败或未知，不能当作无需验证码。"""
    import requests, time
    owned = session is None
    s = session or requests.Session()
    page_url='https://ptlogin.4399.com/ptlogin/loginFrame.do?appId=%s&v=1'%app_id
    s.headers.update({'User-Agent':UA,'Referer':page_url})
    try:
        page=s.get(page_url,timeout=15);page.raise_for_status()
        reply=s.get(VERIFY_URL,params={'username':username,'appId':app_id,
                    't':str(int(time.time()*1000)),'inputWidth':'iptw2'},timeout=15)
        reply.raise_for_status()
        fragment=html.unescape(reply.text or '').strip()
        if fragment=='0':
            return {'need':False,'status':'not_required','message':'当前不要求图片验证码'}
        match=re.search(r"captchaId=([^\"'&\s>]+)",fragment)
        if match:
            captcha_id=match.group(1)
            return {'need':True,'status':'required','session_id':captcha_id,
                    'img_url':'https://ptlogin.4399.com/ptlogin/captcha.do?captchaId='+requests.utils.quote(captcha_id,safe=''),
                    'message':'已检测到图片验证码'}
        return {'need':None,'status':'unknown','message':'验证码查询返回无法识别，停止自动登录'}
    except requests.RequestException as exc:
        return {'need':None,'status':'query_failed','message':'验证码查询失败（%s），停止自动登录'%type(exc).__name__}
    finally:
        if owned:s.close()


def download_captcha_image(img_url: str, session=None) -> bytes:
    """下载验证码图片字节; 传入 session 时沿用预检查那次的 cookie。"""
    import requests
    s = session
    if s is None:
        s = requests.Session()
        s.headers.update({"User-Agent": UA, "Referer": "https://ptlogin.4399.com/"})
    r = s.get(img_url, timeout=15)
    r.raise_for_status()
    return r.content


if __name__ == "__main__":
    # 自测: 只验证加密输出格式, 不碰真实账号
    sample = encrypt_password("test123")
    print("加密样例:", sample)
    assert sample.startswith("U2FsdGVkX1"), "AES 输出不是 OpenSSL Salted 格式!"
    print("格式校验通过: U2FsdGVkX1... = OpenSSL AES(与CryptoJS一致)")
