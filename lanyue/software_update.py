"""Software release updates, independent of game configuration and account data."""
from __future__ import annotations
import hashlib
import json
import os
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError

REPO = "sdongxu123-sdx/zaomengxiyou5-assistant"
API = "https://api.github.com/repos/" + REPO + "/releases/latest"
FEED = "https://raw.githubusercontent.com/" + REPO + "/main/windows-release-feed.json"
BUILD = 11012
PLATFORM_FILES = {"windows": "Lanyue-Windows-update.zip", "android": "Lanyue-Android.apk"}
MAX_ASSET = 512 * 1024 * 1024
_LOCK = threading.Lock()

def platform():
    if (Path(__file__).resolve().parent.parent / "android-python").exists():
        return "android"
    if os.name == "nt" and os.getenv("LANYUE_DESKTOP") == "1":
        return "windows"
    return ""

def _request(url):
    return Request(url, headers={"User-Agent":"LanyueWorkbench-Updater/1.1","Accept":"application/vnd.github+json"})

def _read_release(url, host, timeout=15):
    with urlopen(_request(url), timeout=timeout) as stream:
        if urlsplit(stream.geturl()).hostname != host:
            raise ValueError("发行版接口地址异常")
        raw = stream.read(1024*1024+1)
        if len(raw)>1024*1024:
            raise ValueError("发行版信息过大")
        data=json.loads(raw)
        if not isinstance(data,dict) or not isinstance(data.get("tag_name"),str):
            raise ValueError("发行版信息格式错误")
        return data

def _release():
    # GitHub REST's public per-IP quota is easily exhausted on shared networks.
    # The repository-maintained public manifest needs no account or API token.
    try:
        return _read_release(FEED, "raw.githubusercontent.com")
    except (OSError,ValueError):
        pass
    try:
        return _read_release(API,"api.github.com",20)
    except HTTPError as exc:
        if exc.code==404:return None
        raise


def select_release(data, os_name, current=BUILD):
    if not data or data.get("draft") or data.get("prerelease"):
        return {"build":current,"available":False,"message":"暂未发布正式软件更新"}
    tag=data.get("tag_name") or ""
    match=re.fullmatch(r"v[0-9]+\.[0-9]+-build([0-9]{4,9})",tag)
    if not match: raise ValueError("发行版版本标记格式异常")
    build=int(match[1])
    if build<=current:
        return {"build":current,"available":False,"message":"当前已是最新版本","latest":tag}
    name=PLATFORM_FILES.get(os_name)
    if not name:
        return {"build":current,"available":False,"message":"请使用 Windows 或 Android 客户端检查安装更新"}
    for asset in data.get("assets") or []:
        if asset.get("name")!=name: continue
        url=asset.get("browser_download_url")
        digest=asset.get("digest") or ""
        expected="https://github.com/"+REPO+"/releases/download/"+tag+"/"+name
        size=asset.get("size")
        if url!=expected or not re.fullmatch(r"sha256:[0-9a-f]{64}",digest) or type(size)!=int or not 0<size<=MAX_ASSET:
            raise ValueError("更新文件缺少可信 SHA-256 或大小异常")
        return {"build":current,"available":True,"latest":tag,"target":build,
                "name":name,"size":size,"sha256":digest[7:],"url":url,
                "notes":str(data.get("body") or "")[:4000]}
    return {"build":current,"available":False,"message":"该平台的安装包尚未发布","latest":tag}

def check():
    return select_release(_release(),platform())

def stage(root, expected):
    with _LOCK:
        release=check()
        if not release.get("available") or release["target"]!=expected:
            raise ValueError("版本已变化，请重新检查")
        folder=Path(root)/"software-update"
        folder.mkdir(parents=True,exist_ok=True)
        marker=folder/"ready.json"
        marker.unlink(missing_ok=True)
        partial=folder/"download.part"
        final=folder/release["name"]
        if final.is_file() and final.stat().st_size==release["size"]:
            with final.open("rb") as f:
                if hashlib.file_digest(f,"sha256").hexdigest()==release["sha256"]:
                    tmp=folder/"ready.tmp"
                    tmp.write_text(json.dumps(release,ensure_ascii=False),encoding="utf8")
                    os.replace(tmp,marker)
                    return {"ready":True,"latest":release["latest"],"target":expected}
        size=0; h=hashlib.sha256()
        try:
            with urlopen(_request(release["url"]),timeout=45) as response,partial.open("wb") as out:
                dest=urlsplit(response.geturl())
                if dest.scheme!="https" or dest.hostname not in ("github.com","release-assets.githubusercontent.com","objects.githubusercontent.com"):
                    raise ValueError("更新下载地址异常")
                while True:
                    block=response.read(1024*256)
                    if not block: break
                    size+=len(block)
                    if size>release["size"]: raise ValueError("更新包大小不一致")
                    h.update(block);out.write(block)
                out.flush();os.fsync(out.fileno())
            if size!=release["size"] or h.hexdigest()!=release["sha256"]:
                raise ValueError("更新包校验失败，原版本保持不变")
            os.replace(partial,final)
            tmp=folder/"ready.tmp"
            tmp.write_text(json.dumps(release,ensure_ascii=False),encoding="utf8")
            os.replace(tmp,marker)
            return {"ready":True,"latest":release["latest"],"target":expected}
        finally:
            partial.unlink(missing_ok=True)

def verify_staged(root):
    folder=Path(root)/"software-update"
    ready=json.loads((folder/"ready.json").read_text(encoding="utf8"))
    if ready.get("name")!=PLATFORM_FILES.get(platform()) or ready.get("target",0)<=BUILD:
        raise ValueError("未准备有效的新版本")
    path=folder/ready["name"]
    if path.stat().st_size!=ready["size"]:
        raise ValueError("更新包校验失败")
    with path.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=ready["sha256"]:
            raise ValueError("更新包校验失败")
    return ready
