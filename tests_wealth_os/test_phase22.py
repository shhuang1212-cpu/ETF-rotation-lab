import unittest
from copy import deepcopy
from decimal import Decimal as D
from wealth_os.risk import *
from wealth_os.ledger import base_model,demo_model,export_model,import_model,upsert,add_event
from wealth_os.decision import decision_snapshot,mark_review,save_policy
from wealth_os.checkup import build_checkup
from wealth_os.rotation import ledger_hash
from wealth_os.household import household_summary
TODAY="2026-12-27"

class RiskRadar(unittest.TestCase):
    def setUp(self):
        self.m=demo_case(TODAY)
        self.r=snapshot(self.m,TODAY)

    def test_contract_and_aggregate(self):
        self.assertEqual(self.r["ratio"],300);self.assertEqual(self.r["weakest"],300)
        self.assertEqual(self.r["leverage"],D(1400000)/D(2600000))
        self.assertTrue(self.r["mapped"])
    def test_stress_30(self):
        a=scenario(self.r,"30")
        self.assertEqual([c["ratio"] for c in a["contracts"]],[210,120])
        self.assertEqual(a["aggregate"],180);self.assertEqual(a["weakest"],120)
        self.assertEqual(a["repay"],120000);self.assertEqual(a["add"],360000)
    def test_exact_alternative(self):
        a=scenario(self.r,"30")
        for c in a["contracts"]:
            self.assertEqual(c["after_add"],300);self.assertEqual(c["after_repay"],300)
            self.assertGreaterEqual(c["call_cash"],0)
    def test_tolerance_weakest(self):
        self.assertAlmostEqual(float(self.r["tolerance"]),26.6666666667)
    def test_no_negative_price(self):
        a=scenario(self.r,"100")
        self.assertEqual(a["weakest"],0);self.assertEqual(a["repay"],300000)
        self.assertIsNone(a["contracts"][0]["after_repay"])
    def test_interest_and_cost(self):
        self.assertEqual(self.r["annual_interest"],8000)
        self.assertEqual(scenario(self.r,"30","0.5")["annual_interest"],9500)
        c=deepcopy(state(self.m)["contracts"][0]);c["interest"]="1000"
        n=save_contract(self.m,c,True)
        self.assertEqual(snapshot(n,TODAY)["ratio"],D(900000)/301000*100)
        self.assertLess(scenario(self.r,"0","0","3000")["aggregate"],300)
    def test_cash_surplus_protects_living(self):
        self.assertEqual(self.r["layer1"],1500000);self.assertEqual(self.r["layer2"],285000)
        self.assertEqual(self.r["reserve"],1200000);self.assertEqual(self.r["cash_repay"],300000)
        self.assertEqual(self.r["layer3"],180000)
        self.assertEqual(scenario(self.r,"30")["third"],126000)
    def test_no_double_book(self):
        c=deepcopy(state(self.m)["contracts"][1])
        c["allocations"]=[dict(account="SIM",symbol="MOCK1",quantity="1",recognition="100")]
        with self.assertRaisesRegex(ValueError,"庫存"):save_contract(self.m,c,True)
    def test_missing_mapping(self):
        n=remove_contract(self.m,"P2");r=snapshot(n,TODAY)
        self.assertFalse(r["mapped"]);self.assertIsNone(r["ratio"]);self.assertIsNone(r["layer3"])
        self.assertEqual(r["weakest"],300);self.assertIsNone(scenario(r,"30")["repay"])
    def test_future_stale(self):
        for date in ("2026-12-20","2026-12-28"):
            c=deepcopy(state(self.m)["contracts"][0]);c["date"]=date
            n=save_contract(self.m,c,True);self.assertIsNone(snapshot(n,TODAY)["ratio"])
    def test_loan_change_unconfirms(self):
        l=dict(self.m["loans"][0],balance="100000")
        n=upsert(self.m,"loans",l,["id"])
        r=snapshot(n,TODAY);self.assertFalse(r["mapped"]);self.assertIsNone(r["cash_repay"])
    def test_sale_unconfirms_overallocated(self):
        n=add_event(self.m,dict(account="SIM",date=TODAY,kind="SELL",symbol="MOCK1",quantity="1",price="100",fee="0",tax="0"))
        r=snapshot(n,TODAY);self.assertFalse(r["mapped"])
    def test_exposure_missing_is_unknown(self):
        p=state(self.m);rows=[x for x in p["exposures"] if x["symbol"]!="MOCKL"]
        n=save_exposures(self.m,rows,"1.5",True)
        self.assertIsNone(snapshot(n,TODAY)["leverage"]);self.assertFalse(snapshot(n,TODAY)["mapped"])
    def test_safe_overlap_blocks_pool(self):
        n=save_policy(self.m,dict(safe_positions=[dict(account="SIM",symbol="MOCK1")]))
        s=decision_snapshot(n,TODAY)
        self.assertTrue(s["risk"]["safe_overlap"]);self.assertIsNone(s["risk"]["layer2"])
        self.assertIsNone(s["runway"]);self.assertIsNone(s["spend_cap"])
    def test_review_invalidated_and_hash(self):
        p=state(self.m)
        n=save_exposures(self.m,p["exposures"],"1",True)
        self.assertFalse(decision_snapshot(n,TODAY)["reviewed"])
        self.assertNotEqual(ledger_hash(n),ledger_hash(self.m))
    def test_stale_position_marks(self):
        self.assertIsNone(snapshot(self.m,"2027-01-05")["ratio"])
    def test_maturity_notice(self):
        self.assertTrue(any("25 天" in s for s in self.r["warnings"]))
    def test_actual_call_threshold(self):
        c=deepcopy(state(self.m)["contracts"][0]);c["call"]="350"
        n=save_contract(self.m,c,True)
        r=snapshot(n,TODAY)
        self.assertEqual(r["status"],"danger");self.assertEqual(r["tolerance"],0)
    def test_no_pledge_no_ratio(self):
        r=snapshot(demo_model(),TODAY)
        self.assertEqual(r["active"],0);self.assertIsNone(r["ratio"])
        self.assertIsNone(r["leverage"])
    def test_backup_compatibility_no_double_count(self):
        old=demo_model();self.assertEqual(import_model(export_model(old)),old)
        self.assertEqual(import_model(export_model(self.m)),self.m)
        n=remove_contract(self.m,"P1")
        self.assertEqual(household_summary(n),household_summary(self.m))
    def test_no_confirmation(self):
        with self.assertRaises(ValueError):save_contract(self.m,state(self.m)["contracts"][0])
        with self.assertRaises(ValueError):save_exposures(self.m,[],"1.5")
    def test_unconfirmed_sandbox_does_not_mutate(self):
        a=deepcopy(self.m)
        scenario(self.r,"30");demo_case(TODAY)
        self.assertEqual(self.m,a)
    def test_invalid_numeric_and_limits(self):
        for drop in ("101","-1","NaN"):
            with self.assertRaises(ValueError):scenario(self.r,drop)
        p=state(self.m);p["exposures"][0]["beta"]="6"
        with self.assertRaises(ValueError):save_exposures(self.m,p["exposures"],"1.5",True)
    def test_report_integration(self):
        report=build_checkup(self.m,TODAY)
        self.assertIn("契約級最低維持率",str(report))
        self.assertIn("300.0%",str(report))
    def test_negative_financial_net(self):
        n=deepcopy(self.m);n["assets"][0]["value"]="0";n["loans"][0]["balance"]="2500000"
        # Reconfirm terms against current ledger so denominator, not stale terms, is the blocker.
        n=save_contract(n,state(n)["contracts"][0],True)
        r=snapshot(n,TODAY);self.assertIsNone(r["leverage"]);self.assertEqual(r["status"],"danger")
    def test_safe_holdings_stress_with_no_pledge(self):
        # Configured plan never labels missing/ambiguous defensive positions as spendable.
        n=save_policy(self.m,dict(safe_positions=[dict(account="SIM",symbol="MOCK3")]))
        self.assertIsNone(snapshot(n,TODAY)["layer2"])

    def test_remedy_single_contract(self):
        c=scenario(self.r,"30")["contracts"][1]
        z=remedy(c,"60000","126000")
        self.assertEqual(z["after_repay"],300)
        self.assertEqual(z["after_add"],246)
        self.assertTrue(remedy(c,"100000","0")["cleared"])
        with self.assertRaises(ValueError):remedy(c,"100001","0")
