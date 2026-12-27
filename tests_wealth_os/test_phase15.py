"""Insurance scope, data-quality and backward compatibility regressions."""
import copy,unittest
from decimal import Decimal as D
from wealth_os.ledger import demo_model,replay,export_model,import_model
from wealth_os.decision import decision_snapshot
from wealth_os.insurance import (RISKS,STATUSES,plan,save_policy,save_scenario,remove,
    mark_review,load_sample,snapshot,committee_facts,policy_state)
TODAY="2026-12-27"
def policy(**kw):
    return dict(dict(id="p1",member="成員 A",label="虛構 A",status=STATUSES[0],
         start="2026-01-01",end="2027-01-20",checked=TODAY,annual_premium="36000",
         benefits=dict(zip(RISKS,["1500000","300000",None,"0","0"]))),**kw)
def scenario(**kw):
    return dict(dict(id="s1",member="成員 A",risk="身故",monthly_gap="50000",months=60,
         oneoff="1500000",available="500000",other="0",confirmed=True),**kw)
class InsuranceTests(unittest.TestCase):
    def setUp(self):self.m=demo_model()
    def test_old_backup_unchanged(self):
        self.assertEqual(import_model(export_model(self.m)),self.m)
        self.assertNotIn("insurance_plan",self.m);self.assertEqual(snapshot(self.m,TODAY)["policies"],0)
    def test_sample_expected(self):
        m=load_sample(self.m,TODAY);s=snapshot(m,TODAY)
        self.assertEqual(s["annual_known_premium"],D(24000))
        self.assertEqual(s["scenarios"][0]["gap"],D(2500000))
        self.assertEqual(s["scenarios"][1]["gap"],D(160000))
        self.assertEqual(s["pending_scenarios"],1)
    def test_no_ledger_side_effect(self):
        m=load_sample(self.m,TODAY)
        self.assertEqual(replay(m),replay(self.m))
        self.assertEqual(decision_snapshot(m,TODAY),decision_snapshot(self.m,TODAY))
        self.assertEqual(self.m["events"],m["events"])
    def test_roundtrip(self):
        m=load_sample(self.m,TODAY);self.assertEqual(import_model(export_model(m)),m)
    def test_no_sample_overwrite(self):
        with self.assertRaises(ValueError):load_sample(load_sample(self.m,TODAY),TODAY)
    def test_member_isolation(self):
        m=save_scenario(save_policy(self.m,policy(member="成員 B")),scenario());r=snapshot(m,TODAY)["scenarios"][0]
        self.assertEqual(r["known_benefit"],0);self.assertEqual(r["quality"],"待補資料")
    def test_match_casefold(self):
        m=save_scenario(save_policy(self.m,policy()),scenario(member="成員 a"))
        self.assertEqual(snapshot(m,TODAY)["scenarios"][0]["known_benefit"],D(1500000))
    def test_policy_not_active(self):
        for q in (policy(status="已終止"),policy(end="2026-12-25"),policy(start="2027-01-01"),
                  policy(status="待核對"),policy(checked="2020-01-01"),policy(checked="2027-01-01")):
            m=save_scenario(save_policy(self.m,q),scenario());r=snapshot(m,TODAY)["scenarios"][0]
            self.assertEqual(r["known_benefit"],0)
    def test_unknown_reimbursement(self):
        m=save_scenario(save_policy(self.m,policy()),scenario(risk="醫療"));r=snapshot(m,TODAY)["scenarios"][0]
        self.assertEqual(r["pending"],1);self.assertEqual(r["quality"],"待補資料")
    def test_zero_known_vs_unknown(self):
        m=save_scenario(save_policy(self.m,policy()),scenario(risk="失能"));r=snapshot(m,TODAY)["scenarios"][0]
        self.assertEqual(r["known_benefit"],0);self.assertEqual(r["counted"],1);self.assertEqual(r["pending"],0)
    def test_premium_once(self):
        m=save_policy(self.m,policy());s=snapshot(m,TODAY)
        self.assertEqual(s["annual_known_premium"],D(36000));self.assertEqual(len(s["expiries"]),1)
    def test_unknown_premium(self):
        s=snapshot(save_policy(self.m,policy(annual_premium=None)),TODAY)
        self.assertEqual(s["premium_unknown"],1);self.assertEqual(s["annual_known_premium"],0)
    def test_status_pending_premium(self):
        s=snapshot(save_policy(self.m,policy(status="待核對")),TODAY)
        self.assertEqual(s["premium_unknown"],1);self.assertEqual(s["annual_known_premium"],0)
    def test_zero_gap_not_approval(self):
        m=save_scenario(save_policy(self.m,policy()),scenario(months=0,oneoff="0"))
        r=snapshot(m,TODAY)["scenarios"][0];self.assertEqual(r["gap"],0);self.assertEqual(r["quality"],"已登記情境")
    def test_bad_inputs(self):
        for q in (scenario(months=-1),scenario(months=True),scenario(monthly_gap="-1"),scenario(other="NaN"),
                  scenario(confirmed="true"),scenario(risk="未知"),scenario(member="")):
            with self.assertRaises(ValueError):save_scenario(self.m,q)
        for q in (policy(annual_premium="-1"),policy(benefits={}),policy(checked=None),policy(start="2029-01-01"),
                  policy(label=""),policy(status="不存在")):
            with self.assertRaises(ValueError):save_policy(self.m,q)
    def test_unknown_field_rejected(self):
        with self.assertRaises(ValueError):save_policy(self.m,policy(real_name="bad"))
    def test_duplicate_policy_label(self):
        m=save_policy(self.m,policy())
        with self.assertRaises(ValueError):save_policy(m,policy(id="p2"))
    def test_duplicate_scenario(self):
        m=save_scenario(self.m,scenario())
        with self.assertRaises(ValueError):save_scenario(m,scenario(id="s2"))
    def test_edit_and_remove(self):
        m=save_policy(self.m,policy());m=save_policy(m,policy(annual_premium="40000"))
        self.assertEqual(snapshot(m,TODAY)["annual_known_premium"],D(40000))
        m=remove(m,"policies","p1");self.assertEqual(plan(m)["policies"],[])
    def test_review_invalidation(self):
        m=mark_review(save_policy(self.m,policy()),TODAY,True);self.assertFalse(snapshot(m,TODAY)["review_due"])
        m=save_scenario(m,scenario());self.assertTrue(snapshot(m,TODAY)["review_due"])
    def test_requires_review_confirmation(self):
        with self.assertRaises(ValueError):mark_review(self.m,TODAY,False)
        with self.assertRaises(ValueError):mark_review(self.m,TODAY,True)
    def test_opaque_committee(self):
        f=committee_facts(snapshot(load_sample(self.m,TODAY),TODAY))
        self.assertNotIn("示範成員",str(f));self.assertNotIn("benefits",f)
        self.assertEqual(f["positive_scenarios"],3)
    def test_invalid_backup(self):
        m=copy.deepcopy(self.m);m["insurance_plan"]={"policies":[], "scenarios":[scenario(months=-2)],"review_date":None}
        with self.assertRaises(ValueError):export_model(m)
if __name__=="__main__":unittest.main()
