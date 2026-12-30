"""Offline test for separate, explicit next-period Rebirth vote."""
from pathlib import Path
from unittest import TestCase,mock
import copy,sys,tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"engine"/"core"),str(ROOT)]
import lanyue_rebirth_vote as vote
import rebirth_trial as rt
import lanyue_rebirth_policy as policy
from lanyue.storage import Storage
from lanyue.query_engine import ReadOnlyQueryRunner

P={"activity_id":2106,"official_max":30,"vote_floor":21,"vote_names":["危月燕","亢金龙","房日兔","天牢星官"],"vote_max":3}
def info(cur=21,period=2106):return {"uid":"virtual","rebirthTower":{"cur":cur,"score":0,"actId":period,"reward":{}}}
class Fake:
    def __init__(self):
        self.calls=[];self.counts={"0":10,"1":20};self.mark=0;self.bad=None
    def request(self,route,payload):
        self.calls.append((route,copy.deepcopy(payload)))
        if route=="connector.roleHandler.getUserInfo":return {"code":200,"user":{"ticket":10,"yuanbao":20}}
        if route==vote.GET:
            assert payload=={}
            return {"code":200,"vote":dict(self.counts),"voteNum":self.mark}
        if route==vote.VOTE:
            if self.bad=="crash":raise RuntimeError("lost")
            if self.bad!="flag":
                self.mark=1
            if self.bad!="count":
                for i in payload["voteList"]:self.counts[str(i)]=self.counts.get(str(i),0)+1
            return {"code":200,"vote":dict(self.counts),"voteNum":self.mark}
        raise AssertionError(route)
    def writes(self):return [p for r,p in self.calls if r==vote.VOTE]

class VoteTests(TestCase):
    def test_read_unlocked_locked_closed_and_unknown(self):
        f=Fake()
        with mock.patch.object(vote,"require_open"):
            self.assertEqual(vote.read(f,info(20),P)["status"],"locked")
            self.assertEqual(f.calls,[(vote.GET,{})])
            self.assertEqual(vote.read(f,info(),P)["counts"],[10,20,0,0])
            self.assertEqual(f.calls,[(vote.GET,{}),(vote.GET,{})])
        with mock.patch.object(vote,"require_open",side_effect=RuntimeError("closed")):
            self.assertEqual(vote.read(f,info(),P)["status"],"closed")
        with self.assertRaises(RuntimeError):vote.parse({"code":200,"vote":{}},P)
        with self.assertRaises(RuntimeError):vote.parse({"code":200,"vote":{"4":1},"voteNum":0},P)
    def test_compatible_read_shapes_without_weakening_authorization(self):
        for mark in (0,False,"0","false",0.0):
            v=vote.parse({"code":200,"vote":[4,"5",None,0.0],"voteNum":mark},P)
            self.assertEqual((v["status"],v["counts"]),("ready",[4,5,0,0]))
        for mark in (1,True,"1","true",1.0):
            self.assertEqual(vote.parse({"code":200,"vote":{"0":"4"},"voteNum":mark},P)["status"],"voted")
        for mark in (None,"",{},[],1.5):
            with self.assertRaises(RuntimeError):vote.parse({"code":200,"vote":{},"voteNum":mark},P)
        f=Fake()
        with mock.patch.object(vote,"require_open"):
            self.assertEqual(vote.read(f,info(20),P)["counts"],[10,20,0,0])
            f.mark=None
            self.assertEqual(vote.read(f,info(21),P)["status"],"unknown")
            self.assertFalse(f.writes())
    def test_actual_server_shape_string_counts_and_single_submission(self):
        class ServerShape(Fake):
            def request(self,route,payload):
                result=super().request(route,payload)
                if route in (vote.GET,vote.VOTE):
                    result["vote"]={str(i):str(result["vote"].get(str(i),0)) for i in range(len(P["vote_names"]))}
                return result
        f=ServerShape()
        with mock.patch.object(vote,"require_open"):
            before=vote.read(f,info(),P)
            self.assertEqual((before["status"],before["counts"]),("ready",[10,20,0,0]))
            result=vote.submit(f,info(),lambda:info(),P,[0,2],before["fingerprint"],2106)
            self.assertEqual((result["status"],result["counts"]),("voted",[11,20,1,0]))
            self.assertEqual(f.writes(),[{"voteList":[0,2]}])
            f.mark=None
            unknown=vote.read(f,info(),P)
            self.assertEqual((unknown["status"],unknown["issue"]),("unknown","marker_invalid"))
            self.assertEqual(len(f.writes()),1)
    def test_single_submission_and_refuse_second(self):
        f=Fake();fp=vote.binding(P)["fingerprint"];stages=[]
        with mock.patch.object(vote,"require_open"):
            result=vote.submit(f,info(),lambda:info(),P,[0,2],fp,2106,lambda:stages.append("submit"),lambda:stages.append("verify"))
            self.assertEqual(result["status"],"voted")
            self.assertEqual(result["counts"],[11,20,1,0])
            self.assertEqual(stages,["submit","verify"])
            self.assertEqual(f.writes(),[{"voteList":[0,2]}])
            with self.assertRaises(RuntimeError):
                vote.submit(f,info(),lambda:info(),P,[0],fp,2106)
            self.assertEqual(len(f.writes()),1)
    def test_invalid_selection_binding_window_period_zero_writes(self):
        for select,fp,period,cur in [([],None,2106,21),([0,0],None,2106,21),([0,1,2,3],None,2106,21),([True],None,2106,21),([4],None,2106,21),([0],"x",2106,21),([0],None,2107,21),([0],None,2106,20)]:
            f=Fake()
            with mock.patch.object(vote,"require_open"):
                with self.assertRaises((ValueError,RuntimeError)):
                    vote.submit(f,info(cur),lambda:info(),P,select,fp or vote.binding(P)["fingerprint"],period)
            self.assertEqual(f.writes(),[])
    def test_unknown_receipts_no_retry(self):
        for bad in ("count","flag","crash"):
            f=Fake();f.bad=bad
            with mock.patch.object(vote,"require_open"):
                with self.assertRaises(RuntimeError):
                    vote.submit(f,info(),lambda:info(),P,[0],vote.binding(P)["fingerprint"],2106)
            self.assertEqual(len(f.writes()),1)
    def test_journal_scope_period_and_interrupted_status(self):
        with tempfile.TemporaryDirectory() as d:
            s=Storage(d)
            for status in ("running","submitting","verifying"):
                s.save_action({"id":status,"action_id":"rebirth_vote","status":status,"scope":"a"*16+":0","period":2106})
            records=Storage(d).snapshot()["actions"]
            self.assertEqual(len(records),3)
            self.assertTrue(all(r["status"]=="unknown" and r["submitted"] and r["scope"]=="a"*16+":0" and r["period"]==2106 and "已投票" in r["message"] for r in records))
    def test_normalized_query_only_whitelisted_vote(self):
        x=object.__new__(ReadOnlyQueryRunner)
        v=vote.parse({"code":200,"vote":{"0":4},"voteNum":0},P)
        raw={"cur":21,"total_score":210000,"actId":2106,"official_max":30,"challenge_max":30,"vote_floor":21,
             "reward_layers":[3,6,9,11,13,15,25],"rebirth_vote":{**v,"opaque":"secret"}}
        result=x._normalize("rebirth_trial",raw)
        self.assertEqual(result["rebirth"]["vote"]["counts"],[4,0,0,0])
        self.assertNotIn("opaque",result["rebirth"]["vote"])
        raw["rebirth_vote"]["period"]=2107
        self.assertEqual(x._normalize("rebirth_trial",raw)["rebirth"]["vote"],{"status":"unknown"})
