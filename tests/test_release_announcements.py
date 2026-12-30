"""Offline announcement feed tests. No account, game or external network."""
import json
import unittest
from unittest.mock import patch
from lanyue import release_announcements as a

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
