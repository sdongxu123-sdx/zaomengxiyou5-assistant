# -*- coding: utf-8 -*-
"""4399 图片验证码自动识别（ddddocr 离线模型）与提交存档。

未安装 ddddocr 时 available() 返回 False，登录流程回落人工输入。
存档在 logs/captcha/：每次提交一张图 + records.csv 一行（时间/账号/来源/文本/判定/图片名）。
"""
import csv
import os
import re
import sys
import threading
import time

_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _root not in sys.path:
    sys.path.insert(0, _root)
import bootstrap_paths  # noqa: E402,F401
from runtime_paths import log_path

# 4399 验证码为大小写字母+数字；服务器不区分大小写（实测），识别结果统一转小写提交
CHARSET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
# 4399 验证码固定 4 位；不满 4 位的识别结果不提交
CAPTCHA_LEN = 4

_OCR = None
_BETA_OCR = None
_OCR_LOCK = threading.Lock()
_RECORD_LOCK = threading.Lock()

_CSV_HEADER = ("时间", "账号", "来源", "识别文本", "服务器判定", "图片文件")


def available():
    try:
        import ddddocr  # noqa: F401
        return True
    except Exception:
        return False


def _get_ocr():
    global _OCR
    with _OCR_LOCK:
        if _OCR is None:
            import ddddocr
            ocr = ddddocr.DdddOcr(show_ad=False)
            ocr.set_ranges(CHARSET)
            _OCR = ocr
    return _OCR


def _get_beta_ocr():
    global _BETA_OCR
    with _OCR_LOCK:
        if _BETA_OCR is None:
            import ddddocr
            ocr = ddddocr.DdddOcr(show_ad=False, beta=True)
            ocr.set_ranges(CHARSET)
            _BETA_OCR = ocr
    return _BETA_OCR


def _classify(ocr, image_bytes):
    try:
        return str(ocr.classification(image_bytes) or '').strip()
    except Exception:
        return ''


def _binarize_png(image_bytes):
    """白底彩色描边字 -> 黑字白底并放大，补默认模型漏的字；失败返回空串。"""
    try:
        import io
        import numpy as np
        from PIL import Image
        im = Image.open(io.BytesIO(image_bytes)).convert('L')
        mask = np.array(im) < 240
        solid = Image.fromarray(np.where(mask, 0, 255).astype(np.uint8))
        solid = solid.resize((solid.width * 3, solid.height * 3), Image.LANCZOS)
        buf = io.BytesIO()
        solid.save(buf, format='PNG')
        return buf.getvalue()
    except Exception:
        return ''


def recognize(image_bytes):
    """识别验证码图片字节，返回小写文本；失败返回空串。

    服务器不区分大小写（实测），故统一转小写提交。
    4399 验证码固定 4 位。默认模型常漏字吐 3 位，按离线 A/B 选出的顺序升级：
    默认原图 -> beta 原图 -> 默认二值化放大 -> beta 二值化放大，取第一个满 4 位的结果；
    都不满 4 位时返回默认原图结果，由调用方的位数闸门决定不提交、换图。
    """
    if not image_bytes:
        return ''
    raw = _classify(_get_ocr(), image_bytes)
    best = raw
    if len(raw) != CAPTCHA_LEN:
        beta = _classify(_get_beta_ocr(), image_bytes)
        if len(beta) == CAPTCHA_LEN:
            best = beta
        else:
            bin_png = _binarize_png(image_bytes)
            if bin_png:
                for ocr in (_get_ocr(), _get_beta_ocr()):
                    text = _classify(ocr, bin_png)
                    if len(text) == CAPTCHA_LEN:
                        best = text
                        break
    return best.lower()


def _image_ext(content):
    if content.startswith(b'\x89PNG\r\n\x1a\n'):
        return '.png'
    if content.startswith(b'\xff\xd8\xff'):
        return '.jpg'
    if content.startswith(b'GIF8'):
        return '.gif'
    if content.startswith(b'BM'):
        return '.bmp'
    if content[:4] == b'RIFF' and content[8:12] == b'WEBP':
        return '.webp'
    return '.png'


def record_submission(username, image_bytes, text, source, verdict):
    """存档一次验证码提交，返回图片文件名；失败返回空串，不影响登录。"""
    try:
        with _RECORD_LOCK:
            directory = log_path("captcha")
            os.makedirs(directory, exist_ok=True)
            now = time.localtime()
            stamp = time.strftime("%Y%m%d_%H%M%S", now)
            safe = re.sub(r"[^0-9A-Za-z_.@-]", "_", str(username or "").strip())[:40] or "unknown"
            name = ''
            if image_bytes:
                ext = _image_ext(image_bytes)
                name = stamp + "_" + safe + ext
                path = os.path.join(directory, name)
                seq = 1
                while os.path.exists(path):
                    name = "%s_%s_%d%s" % (stamp, safe, seq, ext)
                    path = os.path.join(directory, name)
                    seq += 1
                with open(path, "wb") as stream:
                    stream.write(image_bytes)
            csv_path = os.path.join(directory, "records.csv")
            fresh = not os.path.exists(csv_path)
            with open(csv_path, "a", encoding="utf-8-sig" if fresh else "utf-8", newline="") as stream:
                writer = csv.writer(stream)
                if fresh:
                    writer.writerow(_CSV_HEADER)
                writer.writerow((time.strftime("%Y-%m-%d %H:%M:%S", now),
                                 str(username or ""), source, text, verdict, name))
        return name
    except Exception:
        return ''