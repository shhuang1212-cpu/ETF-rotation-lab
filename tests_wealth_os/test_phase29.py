import unittest
from datetime import timedelta
from copy import deepcopy
from decimal import Decimal as D
from wealth_os import committee as c, rotation as rot, insurance
from wealth_os.ledger import base_model,demo_model,export_model,import_model

DAY="2026-12-28";AT="2026-12-28T03:00:00+00:00"
class Committee(unittest.TestCase):
    def setUp(self):
        self.m=c.demo(DAY,AT);self.f=c.facts(self.m,DAY)
        self.p=c.proposal(etf=50000,property=100000,experience=50000)
    def test_coherent_snapshot_and_score(self):
        self.assertTrue(self.f["verified"])
        self.assertEqual(self.f["weakest"],300);self.assertEqual(self.f["free_cash"],1476000)
        score=c.compliance(self.f);self.assertEqual(score["known"],score["total"]);self.assertEqual(score["score"],52)
        self.assertEqual(self.f["retirement_mc"],.26)
    def test_research_cooldown_and_retirement(self):
        orig=deepcopy(self.m);r,h=c.evaluate(self.m,self.f,self.p)
        self.assertEqual(r["status"],"冷靜期");self.assertEqual(h,168)
        self.assertEqual(len(r["votes"]),5);self.assertFalse(r["release"]);self.assertFalse(r["veto"])
        self.assertLess(r["impact"]["retirement_mc_after"],r["impact"]["retirement_mc_before"])
        self.assertEqual(self.m,orig)
    def test_hard_veto_runway(self):
        r,h=c.evaluate(self.m,self.f,c.proposal(experience=1400000,hot=True))
        self.assertEqual(r["status"],"駁回情境");self.assertEqual(h,0)
        self.assertTrue(any("護城河" in x for x in r["veto"]))
    def test_overcash_veto(self):
        r,h=c.evaluate(self.m,self.f,c.proposal(etf=2000000))
        self.assertTrue(any("第一層現金" in x for x in r["veto"]))
    def test_weak_contract_veto(self):
        r,h=c.evaluate(self.m,self.f,c.proposal(kind="質押增額",pledge_add=50000,contract="P2"))
        self.assertEqual(r["status"],"駁回情境");self.assertEqual(D(r["impact"]["pledge_after"]),200)
    def test_missing_contract(self):
        r,h=c.evaluate(self.m,self.f,c.proposal(kind="質押增額",pledge_add=1000))
        self.assertTrue(any("承接契約" in x for x in r["unknown"]));self.assertFalse(r["release"])
    def test_insurance_gap_veto(self):
        p=deepcopy(insurance.plan(self.m)["scenarios"][0]);p["oneoff"]="5000000"
        m=insurance.mark_review(insurance.save_scenario(self.m,p),DAY,True)
        f=c.facts(m,DAY);r,h=c.evaluate(m,f,self.p)
        self.assertNotEqual(f["source_hash"],self.f["source_hash"])
        self.assertTrue(any("身故／醫療" in x for x in r["veto"]));self.assertEqual(r["status"],"駁回情境")
    def test_legacy_unknown(self):
        m=base_model(DAY);f=c.facts(m,DAY);s=c.compliance(f)
        self.assertIsNone(s["score"]);self.assertEqual(s["known"],0)
        r,h=c.evaluate(m,f,c.proposal(etf=1000),active=False)
        self.assertTrue(r["unknown"]);self.assertFalse(r["veto"]);self.assertEqual(r["status"],"冷靜期")
        self.assertEqual(D(c.waterfall(f,300000)["unassigned"]),300000)
    def test_missing_premium_budget(self):
        m=deepcopy(self.m);del m["cashflow_plan"]
        f=c.facts(m,DAY)
        self.assertFalse(f["premium_budget_known"]);self.assertEqual(D(c.waterfall(f,100000)["unassigned"]),100000)
    def test_invalid_proposal(self):
        for kw in (dict(etf=-1),dict(etf=float("nan")),dict(pledge_add=0,contract="P1"),dict()):
            with self.assertRaises(ValueError):c.proposal(**kw)
    def test_policies_bounded_and_normalized(self):
        p=c.defaults()
        for q in (dict(p,runway_floor="11"),dict(p,pledge_floor="200"),dict(p,weights=[1]*5),dict(p,property_min="99"),dict(p,retirement_min="10")):
            with self.assertRaises(ValueError):c.validate_policy(q)
        with self.assertRaises(ValueError):c.request_change(self.m,dict(p,runway_floor="12.0"),"無變更",True,AT)
    def test_ips_two_confirmations(self):
        p=dict(c.policy(self.m),runway_floor="13")
        n=c.request_change(self.m,p,"虛構測試",True,AT)
        self.assertEqual(c.version(n),1);self.assertEqual(c.policy(n)["runway_floor"],"12")
        with self.assertRaises(ValueError):c.enact(n,True,c.utc(AT)+timedelta(hours=71,minutes=59))
        with self.assertRaises(ValueError):c.enact(n,False,c.utc(AT)+timedelta(hours=72))
        z=c.enact(n,True,c.utc(AT)+timedelta(hours=72))
        self.assertEqual(c.version(z),2);self.assertEqual(c.policy(z)["runway_floor"],"13");self.assertEqual(import_model(export_model(z)),z)
    def test_ips_cancel(self):
        n=c.request_change(self.m,dict(c.policy(self.m),runway_floor="13"),"虛構",True,AT)
        z=c.cancel_change(n,"撤銷測試");self.assertIsNone(c.state(z)["pending"]);self.assertEqual(c.version(z),1)
    def test_audit_roundtrip_and_isolation(self):
        n=c.convene(self.m,self.p,True,AT)
        self.assertEqual(import_model(export_model(n)),n)
        self.assertEqual({k:v for k,v in n.items() if k not in ("committee_plan","audit")},{k:v for k,v in self.m.items() if k not in ("committee_plan","audit")})
        self.assertEqual(c.weekly(n,DAY,AT)["locked"],1)
        tampered=deepcopy(n);tampered["committee_plan"]["meetings"][0]["result"]["status"]="核准情境"
        with self.assertRaises(ValueError):c.validate_committee(tampered)
    def test_cooldown_same_proposal_and_reconvene(self):
        n=c.convene(self.m,self.p,True,AT);old=c.state(n)["meetings"][0]
        p=dict(self.p,title="換標題也不可跳過冷靜期",etf="50000.00",hot=True)
        with self.assertRaises(ValueError):c.convene(n,p,True,c.utc(AT)+timedelta(days=6))
        z=c.convene(n,p,True,c.utc(AT)+timedelta(days=7),parent=old["id"])
        self.assertEqual(c.state(z)["meetings"][1]["parent"],old["id"]);self.assertEqual(c.state(z)["meetings"][0],old)
        self.assertEqual(import_model(export_model(z)),z)
    def test_waterfall_conservation_and_stop(self):
        w=c.waterfall(self.f,300000);self.assertEqual(sum(D(x["allocated"]) for x in w["rows"])+D(w["unassigned"]),300000);self.assertFalse(w["release"])
        f=deepcopy(self.f);f["annual_gap"]=D(200000);w=c.waterfall(f,100000)
        self.assertEqual(D(w["rows"][0]["allocated"]),100000);self.assertTrue(all(D(x["allocated"])==0 for x in w["rows"][1:]))
    def test_research_same_strategy_and_ledger(self):
        p=rot.rotation_state(self.m)["policy"]
        self.assertEqual(c.policy_evidence_hash(p),c.policy_evidence_hash(dict(p,hot="1.00")))
        ev=dict(policy_hash=c.policy_evidence_hash(p),ledger_hash=rot.ledger_hash(self.m),authoritative_source=True,as_of=DAY,signature="a"*64,dataset_hash="b"*64,research_pass=True,verified=True,fictional=False)
        self.assertTrue(c.facts(self.m,DAY,ev)["research"]["passed"])
        self.assertFalse(c.facts(self.m,DAY,dict(ev,fictional=True))["research"]["passed"])
        self.assertFalse(c.facts(self.m,DAY,dict(ev,policy_hash="c"*64))["research"]["passed"])
        self.assertFalse(c.facts(self.m,DAY,dict(ev,ledger_hash="c"*64))["research"]["passed"])
        self.assertFalse(c.facts(self.m,"2027-02-01",ev)["research"]["passed"])
    def test_bds_requires_all_signals(self):
        m=deepcopy(self.m)
        leg=dict(symbol="MOCK1",side="BUY",qty="1",price="100",gross="100",cost="0",reason="示範")
        dr=dict(id="test1",date=DAY,period="2026-12",mode="DCA",account=m["accounts"][0]["id"],policy_hash="a"*64,market_hash="a"*64,ledger_hash="a"*64,status="已取消",note="",legs=[leg],review_hash=rot._hash([leg]),matches=[])
        m["rotation_plan"]["drafts"]=[dr,dict(dr,id="test2")]
        self.assertIsNone(c.discipline(m,DAY)["score"])
        n=c.record_override(m,"test1","有理由覆寫","虛構核對",True,AT)
        self.assertIsNone(c.discipline(n,DAY)["score"])
        n=c.record_override(n,"test2","無合理理由覆寫","虛構核對",True,AT)
        self.assertEqual(c.discipline(n,DAY)["score"],50)
        with self.assertRaises(ValueError):c.record_override(n,"test2","有理由覆寫","重複",True,AT)
