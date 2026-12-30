"""Rebuild Android assets from reviewed allowlist and platform version metadata."""
from pathlib import Path
import re
import zipfile

android=Path(__file__).resolve().parent
root=android.parent
names=(android/"bundle-files.txt").read_text(encoding="utf8").splitlines()
target=android/"app/src/main/assets/workbench.zip"
gradle=(android/"app/build.gradle").read_text(encoding="utf8")
build=int(re.search(r"(?m)^\s*versionCode\s+(\d+)\s*$",gradle)[1])
version=re.search(r"(?m)^\s*versionName\s+['\"]([0-9]+\.[0-9]+)['\"]",gradle)[1]
blocked=("/accounts/","/logs/","account.local.json","account.enc","state.json","/reports/",".env","password.txt",".jks",".keystore")

def substitute(text,pattern,replacement):
    result,count=re.subn(pattern,replacement,text,count=1)
    if count!=1: raise ValueError("Missing Android version marker: "+pattern)
    return result

with zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as z:
    for name in names:
        if not name.strip(): continue
        p=Path(name)
        if p.is_absolute() or ".." in p.parts or any(x in ("/"+name.lower()) for x in blocked):
            raise ValueError("Unsafe bundle member")
        over=android/"overlay"/p
        source=over if over.is_file() else root/p
        if name=="lanyue/catalog.py":
            text=substitute(source.read_text(encoding="utf8"),r'(?m)^VERSION = "[0-9]+\.[0-9]+"',f'VERSION = "{version}"')
            z.writestr(name,text)
        elif name=="lanyue/software_update.py":
            text=substitute(source.read_text(encoding="utf8"),r"(?m)^BUILD = \d+",f"BUILD = {build}")
            text=substitute(text,r'/main/(?:windows-)?release-feed\.json',"/main/android-release-feed.json")
            z.writestr(name,text)
        elif name=="lanyue/static/studio.js":
            text=substitute(source.read_text(encoding="utf8"),r"当前软件 v[0-9]+\.[0-9]+ · \d+",f"当前软件 v{version} · {build}")
            text=substitute(text,r"(?<=: ')v[0-9]+\.[0-9]+(?=';)",f"v{version}")
            z.writestr(name,text)
        else:
            z.write(source,name)
print(f"Android v{version} build {build}: bundle rebuilt, {len(names)} files")
