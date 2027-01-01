"""Offline announcement feed tests. No account, game or external network."""
import json
import unittest
from unittest.mock import patch
from lanyue import release_announcements as a
from lanyue.software_update import BUILD as WINDOWS_BUILD
from pathlib import Path
import re

ANDROID_BUILD=int(re.search(r"(?m)^\s*versionCode\s+(\d+)\s*$", (Path(__file__).resolve().parents[1]/"android/app/build.gradle").read_text(encoding="utf-8"))[1])

class Response:
    def __init__(self, obj, url=a.URL):
        self.raw=json.dumps(obj).encode();self.url=url
    def read(self,n):return self.raw[:n]
    def geturl(self):return self.url
    def __enter__(self):return self
    def __exit__(self,*args):pass

def item(build=99999):
    return dict(platform='android',version='8.0',build=build,date='2027-01-01',title='test',items=['offline'])

class BulletinTests(unittest.TestCase):
    def test_local_fallback(self):
        with patch.object(a,'urlopen',side_effect=OSError('offline')):
            result=a.read()
        self.assertEqual(result['source'],'local')
        self.assertTrue({'windows','android'}.issubset(x['platform'] for x in result['items']))
    def test_remote_merges_history(self):
        data={'schema':1,'items':[item()]}
        with patch.object(a,'urlopen',return_value=Response(data)):
            result=a.read()
        self.assertEqual(result['source'],'online')
        self.assertEqual(result['items'][0]['build'],99999)
        self.assertGreater(len(result['items']),1)
    def test_wrong_host_falls_back(self):
        with patch.object(a,'urlopen',return_value=Response({'schema':1,'items':[item()]},'https://example.invalid/bulletin')):
            self.assertEqual(a.read()['source'],'local')
    def test_bad_schema_and_duplicate_rejected(self):
        for data in ({'schema':2,'items':[item()]},{'schema':1,'items':[item(),item()]},{'schema':1,'items':[dict(item(),items=[123])]}):
            with self.assertRaises(ValueError):a.validate(data)
            with patch.object(a,'urlopen',return_value=Response(data)):
                self.assertEqual(a.read()['source'],'local')


    def test_local_public_versions_unique_and_latest_build_preserved(self):
        with patch.object(a,"urlopen",side_effect=OSError("offline")):
            result=a.read()
        keys=[(x["platform"],x["version"]) for x in result["items"]]
        self.assertEqual(len(keys),len(set(keys)))
        self.assertEqual(set(keys),{("windows","1.0"),("android","1.0")})
        self.assertEqual(next((x["version"], x["build"]) for x in result["items"] if x["platform"]=="windows"),("1.0",WINDOWS_BUILD))
        self.assertEqual(next((x["version"], x["build"]) for x in result["items"] if x["platform"]=="android"),("1.0",ANDROID_BUILD))

    def test_duplicate_build_not_duplicate_public_version(self):
        old={**item(100),"items":["old","shared"]}
        new={**item(200),"items":["new","shared"]}
        other={**new,"platform":"windows"}
        rows=a.by_version([old,new,other])
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[("android","8.0")]["build"],200)
        self.assertEqual(rows[("android","8.0")]["items"],["new","shared","old"])
        self.assertEqual(rows[("windows","8.0")]["items"],["new","shared"])

    def test_curated_online_summary_replaces_same_version_history(self):
        with patch.object(a,"urlopen",side_effect=OSError("offline")):
            local=a.read()
        latest=next(x for x in local["items"] if x["platform"]=="windows" and x["version"]=="1.0")
        row={**latest,"title":"summary","items":["curated"]}
        with patch.object(a,"urlopen",return_value=Response({"schema":1,"items":[row]})):
            result=a.read()
        windows=[x for x in result["items"] if (x["platform"],x["version"])==("windows","1.0")]
        self.assertEqual(windows,[row])
        self.assertTrue(any(x["platform"]=="android" for x in result["items"]))

    def test_remote_stale_build_does_not_replace_newer_local(self):
        row=dict(platform="android",version="1.3",build=11013,date="2026-12-30",title="old",items=["stale"])
        with patch.object(a,"urlopen",return_value=Response({"schema":1,"items":[row]})):
            result=a.read()
        latest=next(x for x in result["items"] if x["platform"]=="android")
        self.assertEqual((latest["version"],latest["build"]),("1.0",ANDROID_BUILD))
        self.assertFalse(any(x["version"]=="1.3" for x in result["items"]))
        self.assertNotIn("stale",latest["items"])
