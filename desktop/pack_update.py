"""Create the software-only Windows update ZIP from tracked source plus the compiled shell."""
import subprocess,zipfile
from pathlib import Path
from apply_update import allowed
root=Path(__file__).resolve().parent.parent
def pack(target):
    names=subprocess.check_output(["git","-C",str(root),"ls-files","-z"])
    files=[x.decode("utf8") for x in names.split(b"\0") if x]
    files+=["desktop/bin/LanyueWorkbench.exe"]
    files=sorted(set(x for x in files if allowed(x)))
    if not set(("run.py","lanyue/software_update.py","desktop/bin/LanyueWorkbench.exe")).issubset(files):raise ValueError("missing build files")
    with zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name in files:
            z.write(root/name,name)
    print(len(files),"files")
if __name__=="__main__":
    import sys
    pack(sys.argv[1])
