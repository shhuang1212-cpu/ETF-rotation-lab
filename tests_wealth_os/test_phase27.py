import unittest
from copy import deepcopy
from decimal import Decimal as D
import numpy as np
from wealth_os import dwz as d, retirement as r
from wealth_os.ledger import demo_model, export_model, import_model, validate_structure
from wealth_os.decision import decision_snapshot,committee_snapshot,fingerprint
from wealth_os.rotation import ledger_hash
from wealth_os.cashflow import state,save_item,remove_item
from test_phase26 import simple

TODAY="2026-12-27"

class DWZValidation(unittest.TestCase):
    def bad(self,**fields):
        p=d.demo(TODAY);p.update(fields)
        with self.assertRaises(ValueError):d.validate(p)
    def test_demo(self):self.assertEqual(d.validate(d.demo(TODAY))["reference_age"],43)
    def test_blank(self):self.assertEqual(d.blank(TODAY,r.demo(TODAY))["horizon_age"],90)
    def test_invalid_age(self):self.bad(reference_age=True);self.bad(peak_age=99);self.bad(horizon_age=42)
    def test_invalid_number(self):self.bad(floor=-1);self.bad(fade="nan");self.bad(discount=101)
    def test_invalid_health(self):self.bad(health_end=99)
    def test_invalid_version(self):self.bad(version="unknown")
    def test_duplicate_experience(self):
        p=d.demo(TODAY);self.bad(experiences=p["experiences"]+[p["experiences"][0]])
    def test_reversed_window(self):
        p=d.demo(TODAY);p["experiences"][0]["open"]="2027-01-01"
        self.bad(experiences=p["experiences"])
    def test_malformed_schedule(self):
        p=d.demo(TODAY);p["experiences"][2]["scheduled"]=""
        self.bad(experiences=p["experiences"])
    def test_wish_schedule_reject(self):
        p=d.demo(TODAY);p["experiences"][1]["scheduled"]="2027-01-01"
        self.bad(experiences=p["experiences"])
    def test_uncompleted_actual(self):
        p=d.demo(TODAY);p["experiences"][1]["actual"]="100"
        self.bad(experiences=p["experiences"])
    def test_future_completion(self):
        p=d.demo(TODAY);p["experiences"][0]["completed"]="2027-01-01"
        self.bad(experiences=p["experiences"])
    def test_quarter_duplicate(self):
        p=d.demo(TODAY);self.bad(quarters=p["quarters"]+[p["quarters"][0]])
    def test_quarter_invalid(self):
        for q in ("2026-Q0","26-Q1","2026-Q5"):
            with self.assertRaises(ValueError):d.qend(q)
    def test_gift_zero(self):
        p=d.demo(TODAY);p["gifts"][0]["amount"]="0";self.bad(gifts=p["gifts"])
    def test_gift_duplicate(self):
        p=d.demo(TODAY);self.bad(gifts=p["gifts"]+[p["gifts"][0]])
    def test_gift_future_completed(self):
        p=d.demo(TODAY);p["gifts"][0]["status"]="已完成";self.bad(gifts=p["gifts"])
    def test_duplicate_other_gift(self):
        p=d.demo(TODAY);self.bad(other_gifts=p["other_gifts"]+[p["other_gifts"][0]])
    def test_malformed_link(self):
        m=demo_model();p=d.demo(TODAY);p["quarters"][0]["reserve_id"]="nonexistent"
        with self.assertRaises(ValueError):d.save(m,p,TODAY)

class DWZModel(unittest.TestCase):
    def setUp(self):self.p=d.demo(TODAY)
    def test_quarter(self):
        self.assertEqual(d.quarter(TODAY),"2026-Q4");self.assertEqual(d.qshift("2026-Q4",1),"2027-Q1")
        self.assertEqual(d.qend("2028-Q1").isoformat(),"2028-03-31")
    def test_memory(self):
        self.assertEqual(d.memory_pv(5,2,0,0),15)
        self.assertEqual(d.memory_pv(5,2,100,0),5)
        self.assertLess(d.memory_pv(5,2,5,2),15)
    def test_urgency(self):
        z=d.summary(self.p,TODAY);self.assertEqual(z["urgent"],1);self.assertEqual(z["completed"],1)
        self.assertGreater(z["memory"],0);self.assertEqual(len(z["milestones"]),3)
    def test_missed_window(self):
        self.p["experiences"][2]["scheduled"]="2026-12-26"
        x=next(x for x in d.experience_rows(self.p,TODAY) if x["id"]=="dwz-demo-3")
        self.assertTrue(x["missed"]);self.assertTrue(x["urgent"])
    def test_quarter_budget(self):
        q=d.quarter_summary(self.p,"2026-Q4")
        self.assertEqual(q["actual"],60000);self.assertEqual(q["remaining"],40000);self.assertEqual(q["usage"],D(".6"))
    def test_missing_quarter(self):
        self.assertIsNone(d.quarter_summary(self.p,"2026-Q3")["target"]);self.assertIsNone(d.summary(self.p,TODAY)["annual_usage"])
    def test_quarter_overbook(self):
        self.p["quarters"][0]["target"]="10000";q=d.quarter_summary(self.p,"2026-Q4")
        self.assertEqual(q["overbook"],50000);self.assertEqual(q["remaining"],0)
    def test_only_scheduled(self):
        z=d.schedule(self.p,TODAY)
        self.assertEqual(z["costs"],{2027:D(1085000),2029:D(220000),2034:D(1650000)})
        self.assertTrue(z["warnings"])
    def test_cancel(self):
        self.p["experiences"][2]["status"]="取消";self.assertEqual(d.schedule(self.p,TODAY)["costs"][2027],1000000)
    def test_overdue_expense(self):
        self.p["experiences"][2]["scheduled"]="2026-10-01"
        self.assertEqual(d.schedule(self.p,"2027-01-01")["costs"][2027],1085000)
    def test_known_gift(self):
        row=d.gift_rows(self.p)[0];self.assertEqual(row["limit"],2730000);self.assertEqual(row["after_remaining"],1730000);self.assertEqual(row["incremental_tax"],0)
    def test_gift_limit_per_donor(self):
        self.p["gifts"][0]["amount"]="3000000"
        self.p["other_gifts"][0]["amount"]="100000"
        row=d.gift_rows(self.p)[0];self.assertEqual(row["incremental_tax"],37000);self.assertEqual(row["tax_budget"],37000)
    def test_gift_unknown_year(self):
        row=d.gift_rows(self.p)[1];self.assertIsNone(row["limit"]);self.assertIsNone(row["incremental_tax"]);self.assertEqual(row["tax_budget"],150000)
    def test_other_unconfirmed(self):
        self.p["other_gifts"][0]["confirmed"]=False
        self.assertIsNone(d.gift_rows(self.p)[0]["incremental_tax"])
    def test_overdue_gift(self):
        self.p["gifts"][0]["date"]="2026-01-01"
        self.assertEqual(d.gift_rows(self.p,None,"2027-01-01")[0]["year"],2027)
    def test_completed_gift_not_future_outflow(self):
        self.p["gifts"][0].update(date="2026-01-01",status="已完成")
        self.assertEqual(d.schedule(self.p,TODAY)["costs"][2027],85000)
    def test_tax_mismatch(self):
        m={"tax_plan":{"records":[dict(year=116,gift_a="200",gift_b="0")]}}
        row=d.gift_rows(self.p,m)[0];self.assertTrue(row["conflict"]);self.assertIsNone(row["incremental_tax"])
    def test_no_double_count_of_matching_tax_record(self):
        m={"tax_plan":{"records":[dict(year=116,gift_a="0",gift_b="0")]}}
        row=d.gift_rows(self.p,m)[0];self.assertFalse(row["conflict"]);self.assertEqual(row["incremental_tax"],0)

class DWZLedger(unittest.TestCase):
    def setUp(self):
        self.m=demo_model();self.n=d.save(self.m,d.demo(TODAY),TODAY)
    def test_legacy(self):self.assertFalse(decision_snapshot(self.m,TODAY)["dwz"]["configured"])
    def test_roundtrip(self):
        self.assertEqual(import_model(export_model(self.n))["dwz_plan"],self.n["dwz_plan"])
    def test_save_does_not_change_financial_rows(self):
        for k in ("assets","events","loans","budgets","actuals","quotes","accounts"):self.assertEqual(self.n[k],self.m[k])
    def test_hashes_change(self):
        self.assertNotEqual(fingerprint(self.m),fingerprint(self.n));self.assertNotEqual(ledger_hash(self.m),ledger_hash(self.n))
    def test_committee(self):
        z=committee_snapshot(decision_snapshot(self.n,TODAY))["dwz"]
        self.assertEqual(z["urgent"],1);self.assertEqual(z["actual"],"60000");self.assertIsNone(z["monte_carlo"])
    def test_sync(self):
        n=d.sync_reserve(self.n,"2026-Q4",TODAY,True)
        row=state(n)["items"][0];self.assertEqual(row["amount"],"40000");self.assertEqual(row["reserved"],"0")
        self.assertEqual(n["assets"],self.n["assets"])
        self.assertEqual(d.quarter_summary(n["dwz_plan"],"2026-Q4")["reserve_id"],row["id"])
    def test_sync_confirm(self):
        with self.assertRaises(ValueError):d.sync_reserve(self.n,"2026-Q4",TODAY)
    def test_link_no_dup(self):
        n=d.sync_reserve(self.n,"2026-Q4",TODAY,True);n=d.sync_reserve(n,"2026-Q4",TODAY,True)
        self.assertEqual(len(state(n)["items"]),1)
    def test_existing_needs_explicit(self):
        q=dict(id="other",name="旅行",kind="家庭活動",due="2026-12-31",amount="40000",reserved="0",bank_id="",status="待支付",note="")
        n=save_item(self.n,q,True)
        with self.assertRaises(ValueError):d.sync_reserve(n,"2026-Q4",TODAY,True)
        n=d.sync_reserve(n,"2026-Q4",TODAY,True,"other");self.assertEqual(len(state(n)["items"]),1)
    def test_delete_linked_blocked(self):
        n=d.sync_reserve(self.n,"2026-Q4",TODAY,True)
        with self.assertRaises(ValueError):remove_item(n,state(n)["items"][0]["id"])
    def test_unlink_preserves(self):
        n=d.sync_reserve(self.n,"2026-Q4",TODAY,True);z=d.unlink_reserve(n,"2026-Q4",TODAY)
        self.assertEqual(state(z),state(n));self.assertFalse(d.quarter_summary(z["dwz_plan"],"2026-Q4")["reserve_id"])
    def test_remove_preserves(self):
        n=d.sync_reserve(self.n,"2026-Q4",TODAY,True);z=d.remove(n)
        self.assertNotIn("dwz_plan",z);self.assertEqual(state(z),state(n))
    def test_credit_only_matching_verified_reserve(self):
        p=deepcopy(self.n["dwz_plan"]);p["experiences"][2]["scheduled"]="2026-12-30"
        n=d.save(self.n,p,TODAY);n=d.sync_reserve(n,"2026-Q4",TODAY,True)
        q=state(n)["items"][0];q["reserved"]="20000";q["bank_id"]=next(x["id"] for x in n["assets"] if x["kind"]=="銀行活存")
        n=save_item(n,q,True)
        s=dict(all_fresh=True,stale_cash=[],goal_overallocated=False,annual={"bank_issues":[]})
        self.assertEqual(d.reserve_credit(n["dwz_plan"],n,s,"2026-Q4")[0],20000)
        self.assertEqual(d.schedule(n["dwz_plan"],TODAY,n,s)["costs"][2026],65000)
        s["all_fresh"]=False;self.assertEqual(d.reserve_credit(n["dwz_plan"],n,s,"2026-Q4")[0],0)

class DWZMonteCarlo(unittest.TestCase):
    def test_demo_full(self):
        p=d.demo(TODAY);rp=r.demo(TODAY);z=d.simulate(p,rp,rp["start_assets"],TODAY)
        self.assertAlmostEqual(z["baseline"]["floor_success"],.9117)
        self.assertAlmostEqual(z["planned"]["plan_floor_success"],.8715)
        self.assertEqual(z["candidate"],52);self.assertEqual(z["planned"]["terminal"],z["glide"]["terminal"])
    def test_no_extra_baseline(self):
        p=simple();z=r.run(p,50000,paths=10);a=r.run(p,50000,paths=10,extra_outflows={})
        self.assertEqual(z,a)
    def test_retired_pay_essentials_first(self):
        p=simple();z=r.run(p,12000,paths=10,extra_outflows={60:10000})
        self.assertEqual(z["rows"][0]["portfolio"],12000);self.assertEqual(z["rows"][0]["extra_paid"],0)
        self.assertEqual(z["extra_success"],0);self.assertEqual(z["plan_floor_success"],0)
    def test_exact_pay_extra(self):
        p=simple();z=r.run(p,50000,paths=10,extra_outflows={60:10000})
        self.assertEqual(z["terminal"],[4000]*3);self.assertEqual(z["median_extra_paid"],10000)
    def test_accumulation_stop(self):
        p=simple(current_age=58,retire_age=60,annual_contribution=1000)
        a=r.run(p,50000,paths=10);b=r.run(p,50000,paths=10,stop_contributions_age=58)
        self.assertEqual(a["terminal"][1]-b["terminal"][1],2000)
    def test_accumulation_extra(self):
        p=simple(current_age=58,retire_age=60)
        z=r.run(p,50000,paths=10,extra_outflows={58:1000})
        self.assertEqual(z["rows"][0]["p50"],49000)
    def test_extra_failure_sticky(self):
        p=simple(current_age=58,retire_age=60,annual_contribution=1000)
        z=r.run(p,0,paths=10,extra_outflows={58:5000})
        self.assertEqual(z["extra_success"],0);self.assertEqual(z["median_extra_shortfall"],4000)
    def test_no_floor_reduction(self):
        p=d.demo(TODAY);p["floor"]="0";rp=r.demo(TODAY)
        self.assertEqual(d.scenario_inputs(p,rp,TODAY)[0]["terminal_floor"],rp["terminal_floor"])
    def test_inflation(self):
        p=d.demo(TODAY);rp=r.demo(TODAY)
        self.assertAlmostEqual(d.scenario_inputs(p,rp,TODAY)[1][44],1085000/(1+float(rp["inflation"])/100))
    def test_age_mismatch(self):
        p=d.demo(TODAY);p["reference_age"]=42
        with self.assertRaises(ValueError):d.scenario_inputs(p,r.demo(TODAY),TODAY)
    def test_horizon_mismatch(self):
        p=d.demo(TODAY);p["horizon_age"]=91
        with self.assertRaises(ValueError):d.scenario_inputs(p,r.demo(TODAY),TODAY)
    def test_reject_invalid_extra(self):
        p=simple()
        for extra in ({59:100},{60:-1},{60:float("nan")},{60:True}):
            with self.assertRaises(ValueError):r.run(p,50000,paths=10,extra_outflows=extra)
    def test_reject_invalid_stop(self):
        with self.assertRaises(ValueError):r.run(simple(),50000,paths=10,stop_contributions_age=61)
