import unittest,json
from decimal import Decimal as D
from copy import deepcopy
from wealth_os.property import *
from wealth_os.ledger import demo_model,base_model,replay,export_model,import_model,upsert
from wealth_os.household import household_summary,remove_asset
from wealth_os.cashflow import remove_item
from wealth_os.decision import decision_snapshot,fingerprint
from wealth_os.rotation import ledger_hash

class PropertyTests(unittest.TestCase):
    def setUp(self):
        self.t="2026-12-27";self.m=demo_case(self.t);self.p=state(self.m);self.s=snapshot(self.m,self.t)
    def test_legacy_no_flags(self):
        m=demo_model();s=snapshot(m,self.t);self.assertFalse(s["configured"]);self.assertEqual(s["flags"],[]);self.assertIsNone(s["equity"])
    def test_demo_exact(self):
        z=self.s
        self.assertEqual(z["gross"],17000000);self.assertEqual(z["equity"],12000000)
        self.assertEqual(z["annual_net"],344810);self.assertEqual(z["occupancy"],D(9)/11)
        self.assertEqual(z["project_gap"],185000)
    def test_asset_and_debt_not_double(self):
        h=household_summary(self.m)
        self.assertEqual(h["registered_gross"],19000000);self.assertEqual(h["registered_debt"],5000000)
        self.assertEqual(h["registered_net"],14000000)
    def test_NOI_coC(self):
        r=next(x for x in self.s["rows"] if x["id"]=="RERENT")
        self.assertEqual(r["gpr"],720000);self.assertEqual(r["rent"],648000);self.assertEqual(r["noi"],558000)
        self.assertEqual(r["reserve"],51840);self.assertEqual(r["net"],218160);self.assertEqual(r["cap"],D(558000)/8000000)
        self.assertEqual(r["coc"],D(218160)/3000000)
    def test_net_zero_denominator(self):
        r=deepcopy(self.p["properties"][1]);r["initial_equity"]="0"
        s=snapshot(save(self.m,"properties",r,True),self.t);self.assertIsNone(s["coc"])
    def test_loan_duplicate_reject(self):
        r=deepcopy(self.p["properties"][1]);r["loan_ids"].append("REHLOAN")
        with self.assertRaises(ValueError):save(self.m,"properties",r,True)
    def test_wrong_loan_reject(self):
        r=deepcopy(self.p["properties"][1]);r["loan_ids"]=["NOT_REAL"]
        with self.assertRaises(ValueError):save(self.m,"properties",r,True)
    def test_unassigned_mortgage_unknown(self):
        r=deepcopy(self.p["properties"][1]);r["loan_ids"]=[]
        z=snapshot(save(self.m,"properties",r,True),self.t)
        self.assertFalse(z["mapped"]);self.assertIsNone(z["equity"])
    def test_link_asset_cannot_delete(self):
        with self.assertRaises(ValueError):remove_asset(self.m,"RERENT")
    def test_link_fund_cannot_delete(self):
        with self.assertRaises(ValueError):remove_item(self.m,"REFUND")
    def test_fund_cannot_reuse(self):
        r=deepcopy(self.p["properties"][1]);r["repair_fund_id"]="REFUND"
        with self.assertRaises(ValueError):save(self.m,"properties",r,True)
    def test_invalid_vacancy(self):
        r=deepcopy(self.p["properties"][1]);r["vacancy_pct"]="101"
        with self.assertRaises(ValueError):save(self.m,"properties",r,True)
    def test_unconfirmed_save(self):
        with self.assertRaises(ValueError):save(self.m,"properties",self.p["properties"][0])
    def test_rent_partial_month(self):
        r=deepcopy(self.p["units"][0]);r["start"]="2026-12-15"
        z=snapshot(save(self.m,"units",r,True),self.t)
        self.assertIsNone(next(u for u in z["leases"] if u["id"]==r["id"])["expected"])
    def test_rent_missing_not_overdue(self):
        r=next(u for u in self.s["leases"] if u["id"]=="U2")
        self.assertIsNone(r["received"]);self.assertEqual(r["payment_status"],"待核對")
    def test_rent_confirmed_short(self):
        m=save(self.m,"receipts",dict(unit_id="U2",month=self.t[:7],amount="0"),True);z=snapshot(m,self.t)
        self.assertEqual(next(u for u in z["leases"] if u["id"]=="U2")["payment_status"],"已核對未足額")
        self.assertEqual(self.m["assets"],m["assets"])
    def test_month_not_double_or_retroactive(self):
        old=self.p["months"][0];new=dict(old,rent_received="333")
        m=save(self.m,"months",new,True)
        self.assertEqual(len(m["property_plan"]["months"]),len(self.p["months"]))
        self.assertEqual(self.m["actuals"],m["actuals"]);self.assertEqual(self.m["budgets"],m["budgets"])
    def test_history_missing_month(self):
        r=self.p["months"][0];m=remove(self.m,"months",(r["asset_id"],r["month"]),True)
        z=snapshot(m,self.t)
        a=next(x for x in z["history"] if x["month"]==r["month"]);self.assertFalse(a["complete"]);self.assertIsNone(a["net"])
    def test_principal_exceeds_payment(self):
        x=dict(self.p["months"][0],principal_paid="999999")
        with self.assertRaises(ValueError):save(self.m,"months",x,True)
    def test_project_spent_and_gap(self):
        x=self.s["projects"][0];self.assertEqual(x["forecast"],635000)
        self.assertEqual(x["spent"],150000);self.assertEqual(x["obligation"],485000);self.assertEqual(x["gap"],185000)
    def test_project_actual_over_budget(self):
        x=deepcopy(self.p["projects"][0]);x["lines"][0]["spent"]="800000";m=save(self.m,"projects",x,True)
        self.assertTrue(any(f["level"]=="danger" and "超支" in f["message"] for f in snapshot(m,self.t)["flags"]))
    def test_completion_disarms_commitment(self):
        x=deepcopy(self.p["projects"][0]);x["stage"]="完工";m=save(self.m,"projects",x,True);z=snapshot(m,self.t)
        self.assertEqual(z["project_gap"],0);self.assertEqual(z["projects"][0]["spent"],150000)
        self.assertEqual(m["cashflow_plan"],self.m["cashflow_plan"])
    def test_project_pressure(self):
        a=project_scenario(600000,120000,10);b=project_scenario(600000,120000,10,20,3,70)
        self.assertEqual(a["payback"],5);self.assertEqual(b["cost"],720000);self.assertEqual(b["income"],84000)
        self.assertGreater(b["payback"],a["payback"]);self.assertLess(b["irr"],a["irr"])
    def test_no_income_no_irr(self):
        x=project_scenario(100,0,5);self.assertIsNone(x["payback"]);self.assertIsNone(x["irr"])
    def test_equal_outlay(self):
        x=compare_hold(100,0,0,0,0,0,0,0,0,10);self.assertEqual(x["difference"],0)
    def test_amortization_no_more_than_principal(self):
        x=compare_hold(100,20,2,2,30,0,0,0,0,2);self.assertEqual(x["debt"],0);self.assertEqual(x["hold"],82)
    def test_sale_cost_invalid(self):
        with self.assertRaises(ValueError):compare_hold(100,80,0,0,0,30,0,0,0,2)
    def test_review_and_rotation_hash_invalidated(self):
        x=dict(self.p["projects"][0],note="changed")
        m=save(self.m,"projects",x,True)
        self.assertNotEqual(fingerprint(m),fingerprint(self.m));self.assertNotEqual(ledger_hash(m),ledger_hash(self.m))
        self.assertFalse(decision_snapshot(m,self.t)["reviewed"])
    def test_gate_and_facts(self):
        s=decision_snapshot(self.m,self.t)
        self.assertTrue(any(x["code"]=="PROPERTY" for x in s["flags"]))
        self.assertNotEqual(s["status"],"ready")
        json.dumps(facts(s["property"]))
    def test_freshness(self):
        z=snapshot(self.m,"2027-03-01");self.assertFalse(z["mapped"]);self.assertIsNone(z["annual_net"])
    def test_backup_roundtrip(self):
        self.assertEqual(import_model(export_model(self.m)),self.m)
    def test_no_removed_sinking_fund_twice(self):
        a=decision_snapshot(self.m,self.t)
        self.assertEqual(a["annual"]["reserved"],500000);self.assertEqual(a["free_cash"],1500000)

    def test_additional_property_gap_not_double_counted(self):
        s=decision_snapshot(self.m,self.t)
        self.assertEqual(s["property"]["project_extra_gap"],35000)
        self.assertEqual(s["property"]["project_gap"],185000)
        # Existing annual plan covers 150000 unpaid; only 35000 adds to risk protection.
        from wealth_os.risk import snapshot as rs
        prev=deepcopy(s);prev["property"]["configured"]=False
        self.assertEqual(s["risk"]["reserve"]-rs(self.m,self.t,prev)["reserve"],35000)
