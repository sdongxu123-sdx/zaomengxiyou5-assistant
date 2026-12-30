"""Rebuild the Android app asset from the reviewed source allowlist."""
from pathlib import Path
import zipfile

android=Path(__file__).resolve().parent
root=android.parent
names=(android/"bundle-files.txt").read_text(encoding="utf8").splitlines()
target=android/"app/src/main/assets/workbench.zip"
blocked=("/accounts/","/logs/","account.local.json","account.enc","state.json","/reports/",".env","password.txt",".jks",".keystore")
with zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as z:
    for name in names:
        p=Path(name)
        if p.is_absolute() or ".." in p.parts or any(x in ("/"+name.lower()) for x in blocked):
            raise ValueError("Unsafe bundle member")
        over=android/"overlay"/p
        source=over if over.is_file() else root/p
        z.write(source,name)
print("Bundle rebuilt:",len(names),"files")
