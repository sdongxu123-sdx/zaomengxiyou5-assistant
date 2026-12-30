"""Run the vendor loader in a child process, exactly as the growth worker does."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class HeartConfigTests(unittest.TestCase):
    def check_worker(self, source):
        setup = ("from lanyue.bigfish_grow_worker import _activate_vendor\n"
                 "_activate_vendor()\nimport heart_data as h\n")
        subprocess.run([sys.executable, "-B", "-c", setup + source], cwd=ROOT, check=True)

    def test_grades(self):
        self.check_worker("""
s = h.state(dict(spirit=350,p1=dict(name='A',level=54,heart={'10001':2,'10002':5})))
schools = {x['id']:x for x in s['roles'][0]['schools']}
assert len(schools)==6 and all(len(x['costs'])==5 and min(x['costs'])>0 for x in schools.values())
assert schools[10001]['nextCost']==600 and schools[10001]['nextBonus']==200
assert schools[10002]['nextCost'] is None
""")

    def test_balance(self):
        self.check_worker("""
assert h._spirit(dict(spirit=0,p1=dict(spirit=300)))==0
assert h._spirit(dict(p2=dict(spirit='42')))==42
assert h._spirit(dict(p1=dict(spirit=21),p2=dict(spirit=22))) is None
for value in (None, 'invalid', -1):
    s=h.state(dict(spirit=value,p1=dict(name='A',level=54)))
    assert s['wallet']['spirit'] is None
    assert s['roles'][0]['recommendTen']['spiritNeed'] is None
""")

    def test_bad_config(self):
        self.check_worker("""
h._table('HeartLev').clear()
try:
    h._school_rows()
except ValueError as e:
    assert 'HeartLev' in str(e)
else:
    raise AssertionError('missing costs must not display as zero')
""")

    def test_terms(self):
        ui=(ROOT/'lanyue/static/growth.js').read_text('utf8')
        self.assertNotIn('灵蕴',ui.replace('灵蕴境',''))
        self.assertGreaterEqual(ui.count("metric('灵魂'"),2)
        self.assertIn('灵蕴境',(ROOT/'lanyue/catalog.py').read_text('utf8'))
