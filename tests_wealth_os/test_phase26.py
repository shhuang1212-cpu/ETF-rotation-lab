import unittest
from copy import deepcopy
import json
import numpy as np
from wealth_os.retirement import *
from wealth_os.ledger import demo_model,export_model,import_model
from wealth_os.decision import decision_snapshot,committee_snapshot,fingerprint,mark_review,save_policy
from wealth_os.rotation import ledger_hash

TODAY="2026-12-27"
def simple(**changes):
    p=demo(TODAY)
    p.update(current_age=60,retire_age=60,end_age=62,monthly_spend=1000,essential_monthly=1000,
        terminal_floor=0,annual_contribution=0,inflation=0,real_growth=0,equity_mean=0,equity_vol=0,bond_mean=0,bond_vol=0,cash_mean=0,
        cash_pct=100,bond_pct=0,lump_amount=0,slow_age=100,late_age=110,care_monthly=0,withdraw_rate=4)
    for s in p["sources"]:s["monthly"]=0
    p.update(changes)
    return p

class RetirementValidation(unittest.TestCase):
    def bad(self,**kw):
        p=demo(TODAY);p.update(kw)
        with self.assertRaises(ValueError):validate(p)
    def test_demo(self):validate(demo(TODAY))
    def test_ages(self):
        self.bad(current_age=53);self.bad(end_age=51);self.bad(retire_age=52.0);self.bad(current_age=True)
    def test_nan_and_infinity(self):
        self.bad(inflation=float("nan"));self.bad(equity_vol=float("inf"));self.bad(cash_mean=True)
    def test_negative_amounts(self):self.bad(start_assets=-1);self.bad(terminal_floor=-1);self.bad(essential_monthly=0)
    def test_spending(self):self.bad(essential_monthly=100000)
    def test_weights(self):self.bad(cash_pct=80,bond_pct=30)
    def test_phase_order(self):self.bad(slow_age=85,late_age=80)
    def test_future_lump_excludes_monthly(self):self.bad(lump_amount=100000)
    def test_invalid_monthly_labor_pension_start(self):
        p=demo(TODAY);p["sources"][2]["start"]=59
        with self.assertRaises(ValueError):validate(p)
    def test_invalid_lump_start(self):
        p=simple(lump_amount=100000,lump_age=59)
        with self.assertRaises(ValueError):validate(p)
    def test_duplicate_sources(self):
        p=demo(TODAY);p["sources"][4]=deepcopy(p["sources"][0])
        with self.assertRaises(ValueError):validate(p)
    def test_missing_or_extra_keys(self):
        p=demo(TODAY);p.pop("seed")
        with self.assertRaises(ValueError):validate(p)
        self.bad(extra_name="unexpected")
    def test_future_source_not_applied_early(self):
        p=simple(end_age=70);p["sources"][1].update(monthly=1000,start=65,end=66,cpi_pct=100)
        self.assertEqual(income_at(p,64)["labor_insurance"],0)
        self.assertEqual(income_at(p,65)["labor_insurance"],12000)
        self.assertEqual(income_at(p,66)["labor_insurance"],12000)
        self.assertEqual(income_at(p,67)["labor_insurance"],0)
    def test_non_indexed_income(self):
        p=simple(inflation=10);p["sources"][0].update(monthly=100,start=61,end=62,cpi_pct=0)
        self.assertAlmostEqual(income_at(p,61)["rent"],1200/1.1)
        p["sources"][0]["cpi_pct"]=100
        self.assertAlmostEqual(income_at(p,62)["rent"],1200)
    def test_phase_preserves_essential(self):
        p=simple(monthly_spend=2000,essential_monthly=1000,slow_age=70,late_age=80,slow_pct=50,late_pct=25,care_monthly=500)
        self.assertEqual(spending_at(p,69),(12000,12000))
        self.assertEqual(spending_at(p,70),(12000,6000))
        self.assertEqual(spending_at(p,80),(18000,3000))
    def test_labor_pension_comparison_and_adjustment(self):
        p=labor_insurance(45000,30,65,65)
        self.assertAlmostEqual(p["monthly"],20925)
        self.assertAlmostEqual(labor_insurance(45000,30,65,60)["monthly"],16740)
        self.assertAlmostEqual(labor_insurance(45000,30,65,80)["monthly"],25110)
    def test_labor_pension_alternate(self):
        self.assertAlmostEqual(labor_insurance(10000,15,65,65)["monthly"],4162.5)
    def test_labor_pension_reject(self):
        with self.assertRaises(ValueError):labor_insurance(45000,14,65,65)
        with self.assertRaises(ValueError):labor_insurance(45000,30,65,59)

class RetirementProjection(unittest.TestCase):
    def test_pv_no_return(self):
        p=simple(terminal_floor=10000)
        q=target_at(p,60)
        self.assertAlmostEqual(q["pv"],46000)
        self.assertAlmostEqual(q["rate_target"],310000)
        self.assertEqual(q["target"],q["rate_target"])
    def test_delayed_pension_bridge(self):
        p=simple(end_age=64);p["sources"][1].update(monthly=1000,start=62,end=110,cpi_pct=100)
        self.assertEqual(target_at(p,60)["pv"],24000)
        self.assertEqual(target_at(p,60)["first_gap"],12000)
        self.assertEqual(target_at(p,62)["first_gap"],0)
        self.assertEqual(target_at(p,62)["pv"],0)
    def test_temporary_income_not_permanent(self):
        p=simple();p["sources"][3].update(monthly=1000,start=60,end=62)
        q=target_at(p,60)
        self.assertEqual(q["first_gap"],0);self.assertEqual(q["durable_gap"],12000)
    def test_accumulation_compound_beginning_contrib(self):
        p=simple(current_age=58,retire_age=60,real_growth=10,annual_contribution=100)
        q=projection(p,1000)
        self.assertAlmostEqual(q["projected"],((1000+100)*1.1+100)*1.1)
        self.assertAlmostEqual(q["coast_projected"],1210)
        self.assertAlmostEqual(q["coast_target"],q["target"]/1.1**2)
    def test_no_future_asset_as_current(self):
        p=simple(current_age=58,retire_age=62,end_age=65,lump_age=60,lump_amount=500)
        q=projection(p,1000)
        self.assertEqual(q["coast_projected"],1500)
        self.assertEqual(q["timeline"][0]["capital"],1000)
    def test_freedom_within_horizon(self):
        p=simple(annual_contribution=150000)
        q=projection(p,0)
        self.assertEqual(q["freedom_age"],62);self.assertEqual(q["freedom_year"],2028)
    def test_not_reached(self):self.assertIsNone(projection(simple(),0)["freedom_age"])
    def test_bucket_no_double_count(self):
        p=simple(cash_pct=20,bond_pct=30)
        b=buckets(p,100000)
        self.assertEqual(b["cash"]+b["bond"]+b["equity"],100000)
        self.assertEqual(b["after"],82500)
        self.assertAlmostEqual(b["buffer_years"],50000/12000)
    def test_no_withdrawal_bucket(self):
        p=simple();p["sources"][0].update(monthly=1500,start=60,end=62)
        self.assertIsNone(buckets(p,100000)["buffer_years"])

class RetirementMonteCarlo(unittest.TestCase):
    def test_analytical_balance(self):
        p=simple();z=run(p,50000,dynamic=False,paths=10)
        self.assertEqual(z["terminal"],[14000]*3)
        self.assertEqual(z["survival"],1.)
        self.assertIsNone(z["survival30"])
        self.assertEqual(z["median_spending"],36000)
    def test_failure_sticky(self):
        p=simple();p["sources"][0].update(monthly=5000,start=61,end=62)
        z=run(p,0,dynamic=False,paths=10)
        self.assertEqual(z["survival"],0)
        self.assertGreater(z["terminal"][1],0)
        self.assertEqual(z["median_shortfall"],12000)
    def test_zero_assets_income_funds_life(self):
        p=simple();p["sources"][0].update(monthly=1000,start=60,end=62)
        z=run(p,0,dynamic=True,paths=10)
        self.assertEqual(z["survival"],1)
        self.assertEqual(z["terminal"][1],0)
    def test_terminal_floor_separate(self):
        p=simple(terminal_floor=15000);z=run(p,50000,dynamic=False,paths=10)
        self.assertEqual(z["survival"],1)
        self.assertEqual(z["floor_success"],0)
    def test_exact_30_years(self):
        p=simple(end_age=89);z=run(p,360000,dynamic=False,paths=10)
        self.assertEqual(z["survival30"],1)
        p["end_age"]=90;z=run(p,360000,dynamic=False,paths=10)
        self.assertEqual(z["survival30"],1);self.assertEqual(z["survival"],0)
    def test_inflation_conversion(self):
        p=simple(end_age=60,inflation=10,cash_mean=10)
        z=run(p,50000,dynamic=False,paths=10)
        self.assertAlmostEqual(z["terminal"][1],38000)
        p["cash_mean"]=0
        self.assertAlmostEqual(run(p,50000,dynamic=False,paths=10)["terminal"][1],38000/1.1)
    def test_accumulation_timing(self):
        p=simple(current_age=59,retire_age=60,end_age=60,cash_mean=10,annual_contribution=10000)
        z=run(p,40000,dynamic=False,paths=10)
        self.assertAlmostEqual(z["start"][1],55000)
        self.assertAlmostEqual(z["terminal"][1],(55000-12000)*1.1)
    def test_retirement_lump(self):
        p=simple(end_age=60,lump_amount=12000,lump_age=60)
        z=run(p,0,dynamic=False,paths=10)
        self.assertEqual(z["survival"],1);self.assertAlmostEqual(z["terminal"][1],0)
    def test_pension_not_added_pre_retirement(self):
        p=simple(current_age=59,retire_age=60,end_age=60)
        p["sources"][0].update(monthly=10000,start=59,end=60)
        z=run(p,10000,dynamic=False,paths=10)
        self.assertAlmostEqual(z["start"][1],10000)
        self.assertAlmostEqual(z["terminal"][1],118000)
    def test_cash_first_then_bonds(self):
        b=np.array([[5000.,6000.,7000.]])
        paid=deduct(b,np.array([12000.]))
        np.testing.assert_array_equal(b,[[0,0,6000]])
        np.testing.assert_array_equal(paid,[12000])
    def test_shock_not_on_cash_bond(self):
        p=simple(end_age=60,cash_pct=25,bond_pct=25,cash_years=0,bond_years=0)
        z=run(p,100000,dynamic=False,paths=4,shock_years=(1,))
        self.assertAlmostEqual(z["terminal"][1],100000-12000-17500)
    def test_shock_year_two(self):
        p=simple(end_age=61,cash_pct=0,bond_pct=0,cash_years=0,bond_years=0)
        z=run(p,100000,dynamic=False,paths=4,shock_years=(2,))
        self.assertAlmostEqual(z["rows"][0]["p50"],88000)
        self.assertAlmostEqual(z["terminal"][1],76000*.65)
    def test_no_refill_down_year(self):
        p=simple(end_age=61,cash_pct=0,bond_pct=0,equity_mean=10,cash_years=1,bond_years=1)
        z=run(p,100000,dynamic=False,paths=4,shock_years=(1,))
        self.assertEqual(z["rows"][0]["cash"],0);self.assertEqual(z["rows"][0]["bond"],0)
    def test_refill_positive_year(self):
        p=simple(end_age=61,cash_pct=0,bond_pct=0,equity_mean=10,cash_years=1,bond_years=1)
        z=run(p,100000,dynamic=False,paths=4)
        self.assertAlmostEqual(z["rows"][0]["cash"],12000);self.assertAlmostEqual(z["rows"][0]["bond"],12000)
        self.assertAlmostEqual(z["rows"][0]["p50"],88000*1.1)
    def test_reproducibility(self):
        p=demo(TODAY);draws=returns(p,32)
        np.testing.assert_array_equal(draws,returns(p,32))
        self.assertEqual(run(p,16000000,draws,paths=32),run(p,16000000,draws,paths=32))
    def test_shock_matrix_not_mutated(self):
        p=simple();d=returns(p,4);copy=d.copy()
        run(p,100000,d,paths=4,shock_years=(1,))
        np.testing.assert_array_equal(d,copy)
    def test_nonnegative_returns_and_perfect_corr(self):
        p=demo(TODAY);p["correlation"]=-1
        x=returns(p,1000);self.assertTrue(np.all(x>=0))
        self.assertAlmostEqual(np.corrcoef(np.log(x[:,:,1]).ravel(),np.log(x[:,:,2]).ravel())[0,1],-1)
    def test_invalid_draws(self):
        with self.assertRaises(ValueError):run(simple(),100,np.zeros((2,5,3)),paths=5)
    def test_guardrail_essential(self):
        p=simple(monthly_spend=2000,essential_monthly=1500)
        z=run(p,100000,dynamic=True,paths=3)
        self.assertGreaterEqual(z["rows"][0]["spend"],18000)
        self.assertLess(z["rows"][0]["spend"],24000)
    def test_guardrail_raise_cap(self):
        g,cut,boost,*_=guardrail(np.array([1e9]),100.,100.,0.,np.array([1.49]),.04,np.array([False]),.02)
        self.assertAlmostEqual(g[0],150)
        self.assertTrue(boost[0]);self.assertFalse(cut[0])
    def test_guardrail_no_raise_when_income_full(self):
        g,*_=guardrail(np.array([1e9]),100.,100.,200.,np.array([1.]),.04,np.array([False]),.02)
        self.assertEqual(g[0],100)
    def test_guardrail_freeze(self):
        g,cut,boost,low,high,frozen=guardrail(np.array([5000.]),100.,200.,0.,np.array([1.]),.05,np.array([True]),.02)
        self.assertTrue(frozen[0]);self.assertLess(g[0],200.)
    def test_demo_full_paths(self):
        p=demo(TODAY);z=run(p,p["start_assets"])
        self.assertEqual(z["paths"],10000);self.assertEqual(len(z["rows"]),48)
        self.assertAlmostEqual(z["survival30"],.9996)
        self.assertAlmostEqual(z["survival"],.968)
        self.assertAlmostEqual(z["floor_success"],.9117)
        self.assertLessEqual(z["floor_success"],z["survival"])
        self.assertGreaterEqual(z["essential"],z["survival"])

class RetirementLedger(unittest.TestCase):
    def test_legacy_no_plan(self):
        m=demo_model();s=decision_snapshot(m,TODAY)
        self.assertFalse(s["retirement"]["configured"]);self.assertIsNone(s["retirement"]["projection"])
        self.assertFalse(committee_snapshot(s)["retirement"]["configured"])
    def test_save_is_pure_and_roundtrip(self):
        m=demo_model();p=demo(TODAY);n=save(m,p,TODAY)
        self.assertNotIn("retirement_plan",m);self.assertEqual(n["retirement_plan"]["start_assets"],0)
        for k in m:
            if k!="audit":self.assertEqual(m[k],n[k])
        self.assertEqual(import_model(export_model(n)),n)
    def test_remove_preserve_other_data(self):
        m=demo_model();n=remove(save(m,demo(TODAY),TODAY))
        self.assertNotIn("retirement_plan",n)
        for k in m:
            if k!="audit":self.assertEqual(m[k],n[k])
    def test_fingerprint(self):
        m=demo_model();n=save(m,demo(TODAY),TODAY)
        self.assertNotEqual(fingerprint(m),fingerprint(n));self.assertNotEqual(ledger_hash(m),ledger_hash(n))
    def test_missing_liquid_capital(self):
        m=demo_model();n=save(m,demo(TODAY),TODAY);s=decision_snapshot(n,TODAY)
        self.assertIsNone(s["retirement"]["capital"]);self.assertIsNone(s["retirement"]["projection"])
    def test_linked_no_double_count(self):
        m=demo_model();m["loans"]=[]
        m=save_policy(m,{"broker_cash_eligible":True})
        s=decision_snapshot(m,TODAY);h=s["household"]
        cap,_=linked_capital(s)
        self.assertAlmostEqual(cap,float(s["free_cash"]+h["investment"]["nav"]-h["investment"]["cash"]-s["goal_risk"]))
    def test_linked_stale(self):
        s=decision_snapshot(demo_model(),"2028-01-01")
        self.assertIsNone(linked_capital(s)[0])
    def test_reference_not_MC(self):
        m=demo_model();m["loans"]=[]
        p=demo(TODAY);p["confirmed"]=True
        n=save(m,p,TODAY);n=mark_review(n,TODAY,True)
        s=decision_snapshot(n,TODAY);v=s["retirement"]
        self.assertTrue(v["configured"]);self.assertTrue(v["verified"])
        cf=committee_snapshot(s)["retirement"]
        self.assertIsNone(cf["monte_carlo"]);self.assertIsNotNone(cf["target"])
    def test_bad_import_sandbox_asset(self):
        m=save(demo_model(),demo(TODAY),TODAY);m["retirement_plan"]["start_assets"]=1
        with self.assertRaises(ValueError):export_model(m)
    def test_review_changes_invalidate(self):
        m=demo_model();m["loans"]=[];p=demo(TODAY);p["confirmed"]=True
        n=mark_review(save(m,p,TODAY),TODAY,True)
        p["monthly_spend"]=100000
        n=save(n,p,TODAY);self.assertFalse(decision_snapshot(n,TODAY)["retirement"]["verified"])

if __name__=="__main__":unittest.main()
