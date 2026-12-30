"""Synthetic game data and an in-memory transport; no login or real account."""
from pathlib import Path
from unittest.mock import patch
import unittest,copy,json,inspect,sys,shutil
from lanyue import station
from lanyue.query_engine import ReadOnlyQueryRunner
from lanyue.engine import LegacyEngine

CORE=Path(__file__).resolve().parents[1]/'engine'/'core'
with patch.object(sys,'path',[str(CORE)]+sys.path):
    import lanyue_station_data as data
    import lanyue_station_act as act
    import wash_api

SCOPE="a"*16+":0"


class Session:
    def __init__(self):
        self.user=dict(ticket=25,yuanbao=10)
        self.info=dict(uid='fixture',spirit=1800,vip=dict(level=8),compose=dict(level=3),
                       everyDaySetting={},dungeon={"1":{"passNum":1}},
                       bag=dict(itemBagMax=90,consumablesBagMax=60,
                                item={str(k):dict(id=k,count=n,lock=0) for k,n in (
                                    (101201001,30),(101202001,20),(101203001,13),
                                    (101006007,24),(101006004,35),(101006005,17))},
                                magicWeapon={'m':dict(name='玲珑宝塔',entityId='private-amulet',fiveElements=[1,3],growthRate=1.2)},
                                rune={'r':dict(name='青玉灵符',entityId='private-rune',hpMax=65,atk=28)},
                                wing={'w':dict(name='流云翼',inlay=[dict(name='赤羽',entityId='private-feather',hpMax=22,atk=42)])}))
        self.mails=[dict(id='private-mail',title='每日好礼',sender='系统',status=0,
                         content='BODY_NEVER_SHOW',subType='ticket,101201001',count='5,2',
                         createTime=1798000000000,expireTime=2100000000000),
                    dict(id='notice',title='维护通知',sender='系统',expireTime=2100000000000)]
        self.writes=[]

    def add(self,key,n):
        self.info['bag']['item'].setdefault(str(key),dict(id=key,count=0))['count']+=n

    def request(self,path,payload):
        if path=='connector.roleHandler.getUserInfo':
            return dict(code=200,user=copy.deepcopy(self.user))
        if path=='scene.mailHandler.getAllMail':
            return dict(code=200,mails=copy.deepcopy(self.mails))
        self.writes.append((path,payload))
        if path=='scene.mailHandler.getAndRemoveMail':
            assert payload==dict(mailId='private-mail')
            self.mails.pop(0)
            self.user['ticket']+=5
            self.add(101201001,2)
            return dict(code=200,give=[dict(type='coin',subType='ticket',count=5),
                                       dict(type='item',subType=101201001,count=2)])
        if path=='scene.itemHandler.compose':
            assert payload==dict(composeId=4001)
            self.add(101201001,-3)
            self.add(101201002,1)
            return dict(code=200)
        if path=='scene.itemHandler.propExchange':
            self.add(payload['sId'],-payload['num'])
            self.add(payload['tId'],payload['num'])
            return dict(code=200)
        if path.endswith('.tryResetRuneAttr'):
            assert payload==dict(entityId='private-rune',password='',type=2)
            self.info['everyDaySetting']['runeResetNum']=1
            return dict(code=200,newAttr=dict(hpMax=92,atk=19))
        if path.endswith('.confirmResetRuneAttr'):
            assert payload==dict(password='')
            self.info['bag']['rune']['r'].update(hpMax=92,atk=19)
            return dict(code=200)
        if path.endswith('.tryResetAttrFreeVIP'):
            assert payload==dict(entityId='private-amulet',password='')
            self.info['everyDaySetting']['amuletResetCnt']=1
            self.info['bag']['magicWeapon']['m']['growthRate']=1.4
            return dict(code=200,newMagicWeapon=self.info['bag']['magicWeapon']['m'])
        raise AssertionError("unexpected request")

    def disconnect(self):
        pass


def fixture_engine(folder):
    """Copy code only to a throwaway core with a local transport instead of the login module."""
    assert not (folder/'teacher_trial.py').exists() and not (folder/'pypomelo').exists()
    for name in ('lanyue_station_data','lanyue_station_read','lanyue_station_act','lanyue_game_status',
                 'stove_tool','material_exchange','bag_warehouse','wash_data','wash_api','mail_center','wash_run'):
        shutil.copy2(CORE/(name+'.py'),folder)
    (folder/'game_version.py').write_text("from pathlib import Path\ndef config_table_path(k): return Path("+
                                         repr(data.wd.DEFAULT_CONFIG_DIR)+")/(k+'.json')\n",'utf8')
    (folder/'teacher_trial.py').write_text('import copy\n'+inspect.getsource(Session)+'''
def connect(*args):
    flow=Session()
    return flow,copy.deepcopy(flow.info)
def enter(flow,slot):
    return copy.deepcopy(flow.info)
''','utf8')
    return LegacyEngine(folder.parent/'data',app_dir=folder,deps_dir=folder,python_exe=sys.executable)


class TestStation(unittest.TestCase):
    def setUp(self):
        self.flow=Session()

    def snap(self,k):
        return data.read(self.flow,copy.deepcopy(self.flow.info),SCOPE,k)

    def job(self,k,needle,n=1):
        s=self.snap(k)
        key=next(t for t,v in s.commands.items() if needle in v.values())
        return dict(kind=k,scope=SCOPE,token=key,count=n,confirmed=True)

    def do(self,job,decide=lambda rows:None):
        return act.execute(self.flow,copy.deepcopy(self.flow.info),job,lambda:copy.deepcopy(self.flow.info),
                           lambda:None,decide)['code']

    def test_projection_no_private_raw(self):
        for k in data.KINDS:
            packet=self.snap(k).data
            self.assertTrue(packet['options'],k)
            runner=ReadOnlyQueryRunner.__new__(ReadOnlyQueryRunner)
            public=station.normalize(k,packet,runner._result)
            self.assertNotIn('private-',json.dumps(public))
            self.assertNotIn('BODY_NEVER_SHOW',json.dumps(public))
        self.assertFalse(self.flow.writes)

    def test_mail_ack_and_removal(self):
        job=self.job('mail_list','private-mail')
        self.assertEqual(self.do(job),'received')
        self.assertEqual(self.do(job),'changed')
        self.assertEqual(len(self.flow.writes),1)

    def test_missing_or_expired_not_actionable(self):
        for change in [dict(expireTime=1616800000000),dict(id=''),dict(count='5'),dict(subType='missing')]:
            self.flow=Session()
            self.flow.mails[0].update(change)
            self.assertFalse(self.snap('mail_list').commands)

    def test_refine(self):
        self.assertEqual(self.do(self.job('stove_recipes',4001)),'refined')
        self.assertEqual(len(self.flow.writes),1)

    def test_material(self):
        job=self.job('material_exchange',101006007,3)
        self.assertEqual(self.do(dict(job,count=9999)),'changed')
        self.assertEqual(self.do(job),'exchanged')
        self.assertEqual(len(self.flow.writes),1)

    def test_changed_material(self):
        job=self.job('material_exchange',101006007)
        self.flow.add(101006007,-1)
        self.assertEqual(self.do(job),'changed')
        self.assertFalse(self.flow.writes)

    def test_changed_balance(self):
        job=self.job('stove_recipes',4001)
        self.flow.user['ticket']+=1
        self.assertEqual(self.do(job),'changed')
        self.assertFalse(self.flow.writes)

    def test_locked_and_spent(self):
        self.flow.info['bag']['item']['101201001']['lock']=1
        self.assertFalse(any(v['recipe']==4001 for v in self.snap('stove_recipes').commands.values()))
        self.flow.info['everyDaySetting']['runeResetNum']=1
        self.assertFalse(any(v['system']=='rune' for v in self.snap('wash_free').commands.values()))
        self.flow.user['secondPassword']={'havePwd':True}
        self.assertFalse(self.snap('wash_free').commands)

    def test_wash_decisions(self):
        for decision,code,n in [('keep','kept',1),('replace','replaced',2),(None,'unknown',1)]:
            self.flow=Session()
            self.assertEqual(self.do(self.job('wash_free','rune'),lambda rows:decision),code)
            self.assertEqual(len(self.flow.writes),n)

    def test_magic_direct_no_second_call(self):
        self.assertEqual(self.do(self.job('wash_free','magic')),'direct')
        self.assertEqual(len(self.flow.writes),1)

    def test_no_delta_not_success(self):
        job=self.job('material_exchange',101006007)
        old=copy.deepcopy(self.flow.info)
        response=act.execute(self.flow,old,job,lambda:old,lambda:None,lambda x:None)
        self.assertEqual(response['code'],'unknown')
        self.assertEqual(len(self.flow.writes),1)
