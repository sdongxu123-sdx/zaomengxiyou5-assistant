"""Offline software update tests, no account or game access."""
import hashlib
import importlib.util
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from lanyue import software_update as u

p=Path(__file__).resolve().parents[1]/"desktop/apply_update.py"
spec=importlib.util.spec_from_file_location("apply_update",p)
installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(installer)

def release(build=u.BUILD+1):
    tag="v1.1-build"+str(build)
    name=u.PLATFORM_FILES["windows"]
    return {"tag_name":tag,"draft":False,"prerelease":False,"body":"notes",
            "assets":[{"name":name,"size":3,"digest":"sha256:"+hashlib.sha256(b"abc").hexdigest(),
            "browser_download_url":"https://github.com/"+u.REPO+"/releases/download/"+tag+"/"+name}]}

class UpdaterTest(unittest.TestCase):
    def test_public_feed_and_fallback(self):
        published=release()
        with patch.object(u,"_read_release",return_value=published) as read:
            self.assertEqual(u._release(),published)
            self.assertEqual(read.call_args.args,(u.FEED,"raw.githubusercontent.com"))
        with patch.object(u,"_read_release",side_effect=[OSError("offline"),published]) as read:
            self.assertEqual(u._release(),published)
            self.assertEqual(read.call_count,2)

    def test_checks(self):
        self.assertTrue(u.select_release(release(),"windows")["available"])
        self.assertFalse(u.select_release(release(u.BUILD),"windows")["available"])
        self.assertFalse(u.select_release(release(),"android")["available"])
        a=release();a["draft"]=True
        self.assertFalse(u.select_release(a,"windows")["available"])
        for field,value in (("digest","sha256:bad"),("browser_download_url","https://evil.invalid/a"),("size",0)):
            a=release();a["assets"][0][field]=value
            with self.assertRaises(ValueError):u.select_release(a,"windows")
    def test_public_version_reset_uses_build_number(self):
        for platform, previous, build in (("windows",11040,11042),("android",11041,11043)):
            row=release(build)
            row["tag_name"]=f"v1.0-build{build}"
            name=u.PLATFORM_FILES[platform]
            row["assets"][0].update(name=name,browser_download_url=f"https://github.com/{u.REPO}/releases/download/{row['tag_name']}/{name}")
            self.assertTrue(u.select_release(row,platform,previous)["available"])
            self.assertFalse(u.select_release(row,platform,build)["available"])
    def test_install_preserves_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"root";root.mkdir()
            (root/"data").mkdir();(root/"data/plan.json").write_bytes(b"original")
            (root/"engine/core").mkdir(parents=True);(root/"engine/core/gui_config.py").write_bytes(b"custom")
            package=Path(tmp)/"test.zip"
            with zipfile.ZipFile(package,"w") as z:
                for n in ("run.py","desktop/bin/LanyueWorkbench.exe","lanyue/software_update.py","engine/core/gui_config.py"):
                    z.writestr(n,b"new")
            installer.apply(root,package)
            self.assertEqual((root/"data/plan.json").read_bytes(),b"original")
            self.assertEqual((root/"engine/core/gui_config.py").read_bytes(),b"custom")
            self.assertEqual((root/"run.py").read_bytes(),b"new")
            with zipfile.ZipFile(package,"a") as z:z.writestr("../evil",b"bad")
            with self.assertRaises(ValueError):installer.apply(root,package)
            self.assertFalse((Path(tmp)/"evil").exists())
    def test_bad_digest_does_not_stage(self):
        class Stream:
            def __init__(self):self.items=iter([b"bad",b""])
            def geturl(self):return "https://github.com/a"
            def read(self,n):return next(self.items)
            def __enter__(self):return self
            def __exit__(self,*args):pass
        with tempfile.TemporaryDirectory() as tmp,patch.object(u,"check",return_value=u.select_release(release(),"windows")),patch.object(u,"urlopen",return_value=Stream()):
            with self.assertRaises(ValueError):u.stage(tmp,u.BUILD+1)
            self.assertFalse((Path(tmp)/"software-update/ready.json").exists())
    def test_good_download(self):
        class Stream:
            def __init__(self):self.items=iter([b"abc",b""])
            def geturl(self):return "https://release-assets.githubusercontent.com/a"
            def read(self,n):return next(self.items)
            def __enter__(self):return self
            def __exit__(self,*args):pass
        with tempfile.TemporaryDirectory() as tmp,patch.object(u,"check",return_value=u.select_release(release(),"windows")),patch.object(u,"urlopen",return_value=Stream()),patch.object(u,"platform",return_value="windows"):
            self.assertTrue(u.stage(tmp,u.BUILD+1)["ready"])
            self.assertEqual(u.verify_staged(tmp)["target"],u.BUILD+1)
            (Path(tmp)/"software-update"/u.PLATFORM_FILES["windows"]).write_bytes(b"bad")
            with self.assertRaises(ValueError):u.verify_staged(tmp)
