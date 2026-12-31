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
BUILD = 11038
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

import time
import http.client
_last=None
class UpdateNotice(ValueError):pass
def _release():
    try:
        return _read_release(FEED, "raw.githubusercontent.com",10)
    except (OSError,ValueError,http.client.HTTPException):
        pass
    # Different build numbers and releases for each platform, never rely on /latest.
    path=FEED.rsplit("/",1)[1]
    try:
        req=_request("https://api.github.com/repos/"+REPO+"/contents/"+path+"?ref=main")
        req.add_header("Accept","application/vnd.github.raw+json")
        with urlopen(req,timeout=12) as stream:
            if urlsplit(stream.geturl()).hostname!="api.github.com":raise ValueError()
            data=json.loads(stream.read(1024*1024))
            if not isinstance(data,dict) or not data.get("tag_name"):raise ValueError()
            return data
    except (OSError,ValueError,http.client.HTTPException):
        raise UpdateNotice("未能连接 GitHub 更新清单，请切换网络后重试。若使用了电脑共享代理，请检查代理是否可用。") from None

def _download(release,part):
    digest=release["sha256"]
    mark=part.with_suffix(".identity")
    if not mark.exists() or mark.read_text("utf8")!=digest:
        part.unlink(missing_ok=True)
        mark.write_text(digest,"utf8")
    bad=False
    for attempt in range(3):
        try:
            req=_request(release["url"])
            req.add_header("Accept","application/octet-stream")
            if attempt==1:
                data=_read_release("https://api.github.com/repos/"+REPO+"/releases/tags/"+release["latest"],"api.github.com",10)
                asset=next((a for a in data.get("assets",[]) if a.get("name")==release["name"]),{})
                if type(asset.get("id"))!=int:continue
                req=_request("https://api.github.com/repos/"+REPO+"/releases/assets/"+str(asset["id"]))
                req.add_header("Accept","application/octet-stream")
            offset=part.stat().st_size if part.is_file() else 0
            if offset>=release["size"]:offset=0
            if offset:req.add_header("Range","bytes=%d-"%offset)
            with urlopen(req,timeout=22) as response:
                dest=urlsplit(response.geturl())
                if dest.scheme!="https" or dest.hostname not in ("github.com","release-assets.githubusercontent.com","objects.githubusercontent.com","api.github.com"):
                    raise UpdateNotice("下载来源异常，已停止更新。")
                if response.status==206:
                    if not response.headers.get("Content-Range","").startswith("bytes %d-"%offset):continue
                elif response.status==200:offset=0
                else:continue
                with part.open("ab" if offset else "wb") as f:
                    while True:
                        block=response.read(128*1024)
                        if not block:break
                        if f.tell()+len(block)>release["size"]:
                            bad=True
                            break
                        f.write(block)
                    f.flush();os.fsync(f.fileno())
                if part.stat().st_size<release["size"]:continue
                with part.open("rb") as f:
                    if hashlib.file_digest(f,"sha256").hexdigest()==digest:
                        mark.unlink(missing_ok=True)
                        return
                bad=True
                part.unlink(missing_ok=True)
        except (OSError,http.client.HTTPException) as exc:
            if getattr(exc,"errno",None) in (28,13):raise UpdateNotice("无法写入更新包，请检查可用空间和目录权限。") from None
            continue
    if bad:raise UpdateNotice("安装包与发布记录不一致，已停止安装，请重新检查版本。")
    raise UpdateNotice("更新包下载中断。已保留下载进度，可切换网络后重试；无需连接电脑。")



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
    global _last
    result=select_release(_release(),platform())
    if result.get("available"):_last=(time.monotonic(),dict(result))
    else:_last=None
    return result

def stage(root, expected):
    with _LOCK:
        cached=_last
        release=cached[1] if cached and time.monotonic()-cached[0]<900 and cached[1]["target"]==expected else check()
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
        try:
            _download(release,partial)
            os.replace(partial,final)
            tmp=folder/"ready.tmp"
            tmp.write_text(json.dumps(release,ensure_ascii=False),encoding="utf8")
            os.replace(tmp,marker)
            return {"ready":True,"latest":release["latest"],"target":expected}
        finally:
            pass  # interrupted bytes are retained for verified resume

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
