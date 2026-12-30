import unittest,io,contextlib
from engine.core.time_energy import show_status
from lanyue.query_engine import _boat_line,_parse_time_energy_status,ReadOnlyQueryRunner

class Boat(unittest.TestCase):
    def test_limiters(self):
        for left,energy,cap in [(6,30,3),(2,30,2),(6,3,1),(6,1,0),(0,40,0)]:
            line=_boat_line(1,'普通',2,left,6,'关卡123已用3次',False,energy)
            self.assertEqual((line['cap'],line['week_used']),(cap,6-left))
    def test_sources(self):
        for k,limit in [(6,5),(10,5),(4,2),(11,2)]:
            self.assertEqual(_boat_line(k,'项目',1,6,6,f'剩余1/{limit}次',False,20)['today'],limit-1)
    def test_uncertain(self):
        for value in ['','剩余3/2次','剩余1/5次','剩余2/2次','今日次数待核对']:
            self.assertIsNone(_boat_line(4,'共享',3,6,6,value,False,30)['cap'])
    def test_status_snapshot(self):
        data=dict(energy=7,everyWeekSetting={'timeEnergy':{}},demonTower={'count':0},
                  everyDaySetting={'landformChallengeCnt':2})
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            show_status(data,0)
        rows=_parse_time_energy_status(buf.getvalue(),0)
        r=ReadOnlyQueryRunner.__new__(ReadOnlyQueryRunner)._normalize('time_energy_exchange',rows)['boat']
        self.assertEqual(len(r['items']),11)
        self.assertEqual(r['items'][9]['cap'],1)
        self.assertEqual(r['items'][7]['cap'],2)
        self.assertIsNone(r['items'][10]['cap'])
    def test_unknown_balance(self):
        for info in ({},{'energy':6},{'energy':False}):
            with self.assertRaises(ValueError):show_status(info,0)

