"""Apply a verified Windows software update once the shell closes; no data writes."""
import ctypes, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, zipfile
from pathlib import Path

MAX_EXPANDED=1024*1024*1024
def allowed(name):
    if not name or "\\" in name or ":" in name or name.startswith("/") or any(p in ("",".","..") for p in name.split("/")):
        return False
    low=name.lower()
    if name in ("lanyue/data/elite_daily_tasks.json","lanyue/data/stages.json"):return True
    if any(p in (".git","__pycache__","accounts","logs","reports","data","runtime","ipc","signing") for p in low.split("/")):
        return False
    if any(s in low for s in ("account.local","account.enc","state.json","password.txt",".jks",".keystore",".env")):
        return False
    return (name in ("run.py","requirements.txt","README.md","启动懒月工作台.bat") or
            name.startswith(("lanyue/","engine/core/")) or
            name in ("desktop/bin/LanyueWorkbench.exe","desktop/bin/Microsoft.Web.WebView2.Core.dll","desktop/bin/Microsoft.Web.WebView2.WinForms.dll","desktop/bin/WebView2Loader.dll",
                     "desktop/LanyueDesktop.cs","desktop/app.manifest","desktop/build.ps1","desktop/Lanyue.ico","desktop/apply_update.py"))

def preserved(name,dest):
    return dest.exists() and (name.startswith("engine/core/cg_config_out_") or name.endswith(("/gui_config.py","/main_custom_stages.json","/lanyue_dungeon_catalog.json")))

def validated_members(archive):
    seen=set(); total=0; result=[]
    for item in archive.infolist():
        name=item.filename
        if item.is_dir(): continue
        if not allowed(name) or name.casefold() in seen or (item.external_attr>>16)&0o170000==0o120000:
            raise ValueError("invalid update path")
        total+=item.file_size
        if total>MAX_EXPANDED:raise ValueError("expanded update exceeds limit")
        seen.add(name.casefold());result.append(item)
    if not {"run.py","desktop/bin/lanyueworkbench.exe","lanyue/software_update.py"}.issubset(seen):
        raise ValueError("incomplete update")
    return result

def apply(root,package):
    root=Path(root).resolve()
    with tempfile.TemporaryDirectory(prefix="lanyue-verified-") as tmp:
        temp=Path(tmp); extracted=temp/"new"; backup=temp/"old"
        with zipfile.ZipFile(package) as z:
            members=validated_members(z)
            for i in members:
                out=extracted/i.filename;out.parent.mkdir(parents=True,exist_ok=True)
                with z.open(i) as source,out.open("wb") as dest:shutil.copyfileobj(source,dest)
        changes=[]
        try:
            for item in members:
                name=item.filename; dest=root/name
                if not dest.resolve().is_relative_to(root):raise ValueError("unsafe destination")
                if preserved(name,dest):continue
                old=backup/name
                existed=dest.is_file()
                if existed:
                    old.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dest,old)
                elif dest.exists():raise ValueError("destination is not a file")
                dest.parent.mkdir(parents=True,exist_ok=True)
                # Stage on the same drive to make replacement atomic.
                with tempfile.NamedTemporaryFile(dir=dest.parent,prefix=".update-",delete=False) as f: staged=Path(f.name)
                try:
                    shutil.copy2(extracted/name,staged)
                    os.replace(staged,dest)
                    changes.append((dest,old,existed))
                finally:staged.unlink(missing_ok=True)
        except BaseException:
            for dest,old,existed in reversed(changes):
                if existed:shutil.copy2(old,dest)
                else:dest.unlink(missing_ok=True)
            raise

def wait_pid(pid):
    kernel=ctypes.windll.kernel32
    kernel.OpenProcess.restype=ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_uint32]
    kernel.CloseHandle.argtypes=[ctypes.c_void_p]
    handle=kernel.OpenProcess(0x00100000,False,pid)
    if handle:
        try:
            if kernel.WaitForSingleObject(handle,30000)!=0:raise RuntimeError("应用未退出")
        finally:kernel.CloseHandle(handle)

def main():
    root,data,pid=Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),int(sys.argv[3])
    folder=data/"software-update"
    exe=root/"desktop/bin/LanyueWorkbench.exe"
    try:
        wait_pid(pid)
        meta=json.loads((folder/"ready.json").read_text(encoding="utf8"))
        package=folder/"Lanyue-Windows-update.zip"
        if meta.get("name")!=package.name or package.stat().st_size!=meta.get("size") or not re.fullmatch("[0-9a-f]{64}",meta.get("sha256","")):
            raise ValueError("invalid staged package")
        with package.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=meta["sha256"]:raise ValueError("invalid staged digest")
        apply(root,package)
        (folder/"ready.json").unlink(missing_ok=True)
        (folder/"last-result.txt").write_text("更新成功",encoding="utf8")
    except Exception as exc:
        (folder/"last-result.txt").write_text("更新失败，原文件已保留或回滚："+type(exc).__name__,encoding="utf8")
        ctypes.windll.user32.MessageBoxW(0,"软件更新失败，请重新启动后重试。","懒月工作台",0x10)
    env=os.environ.copy();env["LANYUE_DATA_DIR"]=str(data)
    subprocess.Popen([str(exe)],cwd=root,env=env)

if __name__=="__main__":main()
