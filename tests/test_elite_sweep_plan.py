"""Synthetic normalized fixtures only."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine/core"))
from elite_sweep_plan import build_plan, revalidate


class SweepPlanTests(unittest.TestCase):
    def setUp(self):
        self.policy = dict(stages=[(30800,1),(30020,0),(30010,2)], budget=35)
        self.state = dict(revision="fixture:1", energy=40, stages={
            mid: dict(passed=True,available=2) for mid,_ in self.policy["stages"]})

    def test_noncontiguous(self):
        p = build_plan(self.policy,self.state)
        self.assertEqual(p.steps,(30800,30010,30010))
        self.assertEqual((p.total,p.spent,p.energy_left,p.budget_left),(3,30,10,5))
        self.assertEqual(revalidate(p,self.policy,self.state,trusted_fingerprint=p.fingerprint),p)

    def test_exact(self):
        self.policy["budget"] = self.state["energy"] = 30
        self.assertEqual(build_plan(self.policy,self.state).energy_left,0)

    def test_zero(self):
        for rows in ([],[(30010,0)]):
            p = build_plan(dict(stages=rows,budget=0),self.state)
            self.assertEqual((p.steps,p.total,p.spent,p.energy_left),((),0,0,40))

    def test_reject_not_truncate(self):
        for budget in [29,41,None,True,-1,30.0]:
            with self.subTest(budget=budget),self.assertRaises(ValueError):
                build_plan(dict(self.policy,budget=budget),self.state)

    def test_balance(self):
        for energy in [29,None,False,-1,40.0]:
            with self.subTest(energy=energy),self.assertRaises(ValueError):
                build_plan(self.policy,dict(self.state,energy=energy))

    def test_invalid_rows(self):
        rows = [[(30010,0),(30010,1)],[(30810,1)],[(30030,1)],[(30010.0,1)],
                [(True,1)],[(30010,)],None]
        for value in rows + [[(30010,n)] for n in [3,-1,True,1.0,None]]:
            with self.subTest(value=value),self.assertRaises(ValueError):
                build_plan(dict(self.policy,stages=value),self.state)

    def test_available(self):
        for n in [None,False,-1,3,1,0,2.0]:
            self.state["stages"][30010]["available"] = n
            with self.subTest(n=n),self.assertRaises(ValueError):
                build_plan(self.policy,self.state)
        del self.state["stages"][30010]["available"]
        with self.assertRaises(ValueError): build_plan(self.policy,self.state)

    def test_unpassed(self):
        for passed in [False,None,1]:
            self.state["stages"][30800]["passed"] = passed
            with self.assertRaises(ValueError): build_plan(self.policy,self.state)

    def test_drift(self):
        p = build_plan(self.policy,self.state)
        for policy,state in [(dict(self.policy,budget=34),self.state),
                             (dict(self.policy,stages=self.policy["stages"][::-1]),self.state),
                             (self.policy,dict(self.state,revision="fixture:2")),
                             (self.policy,dict(self.state,energy=39))]:
            with self.assertRaises(ValueError):
                revalidate(p,policy,state,trusted_fingerprint=p.fingerprint)
        self.state["stages"][30800]["available"] = 1
        with self.assertRaises(ValueError):
            revalidate(p,self.policy,self.state,trusted_fingerprint=p.fingerprint)

    def test_tampering(self):
        p = build_plan(self.policy,self.state)
        for fake in [replace(p,steps=p.steps[::-1]),replace(p,spent=0),replace(p,fingerprint="0"*64)]:
            with self.assertRaises(ValueError):
                revalidate(fake,self.policy,self.state,trusted_fingerprint=p.fingerprint)
        with self.assertRaises(ValueError):
            revalidate(p,self.policy,self.state,trusted_fingerprint="0"*64)


if __name__ == "__main__":
    unittest.main()
