import unittest
from copy import deepcopy
from decimal import Decimal as D
from wealth_os.tax import *
from wealth_os.ledger import demo_model,export_model,import_model,replay
from wealth_os.decision import decision_snapshot,fingerprint,committee_snapshot,mark_review
from wealth_os.rotation import ledger_hash
from wealth_os.household import household_summary
from wealth_os.cashflow import demo_case as cf_demo,remove_item,save_item
from wealth_os.checkup import build_checkup,render_html
T="2026-12-27"

class TaxTests(unittest.TestCase):
    def single(self,y=115,**kwargs):
        r=blank(y);r.update(married=False,people=[person(**kwargs)],as_of=T)
        return r
    def example(self):
        r=blank(114);r.update(people=[person(salary="2000000",dividend="1000000",interest="150000",other="400000"),
          person(salary="1500000",dividend="600000",interest="100000",other="200000"),
          person(EXEMPT_TYPES[2],interest="100000")],withheld="210000",as_of=T)
        return r
    def test_official_114_all_ten_routes(self):
        # MOF FAQ 1239, 115-04-10 official 114 worked example.
        z=calculate(self.example())
        expected=[733600,417400,479000,423300,379400,781600,580800,592400,605120,580800]
        self.assertEqual([x["balance"] for x in z["options"] if x["deduction"]=="標準"],expected)
        self.assertEqual(z["best"]["route"],ROUTES[4]);self.assertEqual(z["best"]["balance"],379400)
    def test_demo(self):
        z=calculate(demo(115,T));self.assertEqual(len(z["options"]),20);self.assertEqual(z["best"]["tax"],335680);self.assertEqual(z["due"],115680);self.assertEqual(z["saved"],236920)
    def test_year_bands_114(self):
        self.assertEqual([progressive(a,114)["tax"] for a in (590000,1330000,2660000,4980000)],[29500,118300,384300,1080300])
    def test_year_bands_115(self):
        self.assertEqual([progressive(a,115)["tax"] for a in (610000,1380000,2770000,5190000)],[30500,122900,400900,1126900])
    def test_tax_zero(self):
        self.assertEqual(calculate(self.single())["best"]["tax"],0)
    def test_salary_deduction_cap_and_no_negative(self):
        self.assertEqual(calculate(self.single(salary="100000"))["best"]["tax"],0)
        self.assertEqual(calculate(self.single(salary="1000000"))["best"]["net"],536000)
    def test_115_minor_exemption(self):
        r=self.single(other="1000000");r["people"].append(person(EXEMPT_TYPES[2]))
        x=calculate(r)["best"]
        self.assertEqual(x["living"],51500);self.assertEqual(x["net"],560000)
    def test_114_minor_basic_living(self):
        r=self.single(114,other="1000000");r["people"].append(person(EXEMPT_TYPES[2]))
        self.assertEqual(calculate(r)["best"]["living"],101000)
    def test_senior_and_disabled(self):
        r=self.single(other="1000000");r["people"][0].update(kind=EXEMPT_TYPES[1],disabled=True)
        self.assertEqual(calculate(r)["best"]["net"],485500)
    def test_dividend_credit_refundable(self):
        z=calculate(self.single(dividend="50000"))
        self.assertEqual(z["best"]["tax"],-4250);self.assertEqual(z["refund"],4250)
    def test_dividend_credit_cap(self):
        z=calculate(self.single(dividend="1000000"));self.assertEqual(z["a"]["credit"],80000)
    def test_high_income_separate_dividend(self):
        z=calculate(self.single(other="10000000",dividend="4000000"));self.assertEqual(z["best"]["div_method"],DIVIDENDS[1])
    def test_no_negative_savings(self):
        self.assertGreaterEqual(calculate(self.example())["saved"],0)
    def test_overseas_threshold(self):
        self.assertEqual(calculate(self.single(overseas="999999"))["overseas_in"],0)
        self.assertEqual(calculate(self.single(overseas="1000000"))["overseas_in"],1000000)
    def test_amt_threshold(self):
        self.assertEqual(calculate(self.single(overseas="7500000"))["best"]["topup"],0)
        self.assertEqual(calculate(self.single(overseas="8000000"))["best"]["topup"],100000)
    def test_amt_compare_before_dividend_credit(self):
        r=self.single(dividend="100000",overseas="8000000")
        z=calculate(r)
        self.assertEqual(z["a"]["credit"],8500);self.assertEqual(z["a"]["topup"],100000);self.assertEqual(z["a"]["tax"],91500)
    def test_separate_dividend_in_amt(self):
        z=calculate(self.single(overseas="8000000",dividend="2000000"))
        self.assertEqual(z["b"]["base"],10000000)
    def test_overseas_foreign_credit_caps(self):
        r=self.single(overseas="9000000");r.update(other_amt="1000000",foreign_tax="999999")
        z=calculate(r)["best"]
        self.assertEqual(z["basic"],500000);self.assertEqual(z["foreign_credit"],450000);self.assertEqual(z["topup"],50000)
    def test_foreign_credit_cannot_refund(self):
        r=self.single(overseas="8000000");r["foreign_tax"]="200000"
        self.assertEqual(calculate(r)["best"]["tax"],0)
    def test_no_overseas_credit_below_threshold(self):
        r=self.single(overseas="999999");r.update(other_amt="9000000",foreign_tax="100000")
        self.assertEqual(calculate(r)["best"]["foreign_credit"],0)
    def test_nhi_threshold_and_cap(self):
        self.assertEqual([nhi(x) for x in (0,19999,20000,10000000,20000000)],[0,0,422,211000,211000])
    def test_gift_116_exemption(self):
        self.assertEqual(gift(115,2600000)["tax"],16000);self.assertEqual(gift(116,2600000)["tax"],0)
    def test_gift_brackets(self):
        self.assertEqual(gift(115,2440000+28110000)["tax"],2811000)
        self.assertEqual(gift(115,2440000+56210000)["tax"],7026000)
        self.assertEqual(gift(115,2440000+56210001)["tax"],7026000)
    def test_two_year_gift_timing(self):
        q=gift_timing(115,4000000,0,0,2000000)
        self.assertEqual(q["concentrated"],156000);self.assertEqual(q["split"],0)
    def test_two_year_gift_excess_guard(self):
        with self.assertRaises(ValueError):gift_timing(115,10000,0,0,20000)
    def test_nhi_invalid(self):
        with self.assertRaises(ValueError):nhi(-1)
    def test_rental_house_land(self):
        self.assertEqual(rent_scenario(600000,200000)["standard"],342000)
        self.assertIsNone(rent_scenario(600000,200000,False)["standard"])
    def test_rental_no_negative(self):
        self.assertEqual(rent_scenario(1000,2000)["actual"],0)
    def test_housing_boundaries(self):
        for sold,rate in (("2022-01-01",".45"),("2022-01-02",".35"),("2025-01-01",".35"),("2025-01-02",".2"),("2030-01-01",".2"),("2030-01-02",".15")):
            self.assertEqual(housing_sale("2020-01-01",sold,1000000)["rate"],D(rate))
    def test_housing_self_home(self):
        self.assertEqual(housing_sale("2020-01-01","2026-01-01",5000000,True)["tax"],100000)
        with self.assertRaises(ValueError):housing_sale("2020-01-01","2025-12-31",5000000,True)
    def test_housing_unsupported_old(self):
        with self.assertRaises(ValueError):housing_sale("2015-01-01","2026-01-01",5000000)
    def test_income_delta_does_not_mutate(self):
        r=self.single();before=deepcopy(r);z=income_scenario(r,0,{"overseas":8000000})
        self.assertEqual(z["delta"],100000);self.assertEqual(r,before)
    def test_etf_income_scenario(self):
        r=self.single();z=distribution_scenario(r,0,1000000,20000,0,30000,[20000])
        self.assertEqual(z["tax_change"],-1700);self.assertEqual(z["nhi"],422);self.assertEqual(z["net"],51278)
    def test_etf_missing_payout_basis_error(self):
        with self.assertRaises(ValueError):distribution_scenario(self.single(),0,1000000,20000,0,0,[])
    def test_invalid_tax_year(self):
        with self.assertRaises(ValueError):blank(116)
    def test_bad_person_type(self):
        r=self.single();r["people"][0]["salary"]=True
        with self.assertRaises(ValueError):calculate(r)
    def test_minor_cannot_be_taxpayer(self):
        r=self.single();r["people"][0]["kind"]=EXEMPT_TYPES[2]
        with self.assertRaises(ValueError):calculate(r)
    def test_invalid_key(self):
        r=self.single();r["extra"]="0"
        with self.assertRaises(ValueError):calculate(r)
    def test_invalid_negative(self):
        with self.assertRaises(ValueError):calculate(self.single(salary="-1"))
    def test_invalid_overseas_nan(self):
        with self.assertRaises(ValueError):calculate(self.single(overseas="NaN"))
    def test_no_salary_split_when_no_salary(self):
        r=blank(115);z=calculate(r);self.assertEqual(len(z["options"]),12)
    def test_no_unsupported_extra_deduction(self):
        r=self.single();r["ltc"]=180000
        with self.assertRaises(ValueError):calculate(r)

class TaxIntegration(unittest.TestCase):
    def setUp(self):
        self.m=cf_demo(T);self.r=demo(115,T);self.r["reviewed"]=True
        self.r["reserve_id"]="CFTAX"
    def test_legacy_no_tax_flags(self):
        z=snapshot(demo_model(),T);self.assertFalse(z["configured"]);self.assertEqual(z["extra_gap"],0);self.assertEqual(z["flags"],[])
    def test_linked_budget_no_duplicate(self):
        base=decision_snapshot(self.m,T);m=save(self.m,self.r,True);s=decision_snapshot(m,T)
        self.assertEqual(s["annual"],base["annual"]);self.assertEqual(s["tax"]["extra_gap"],0);self.assertEqual(s["current_annual_gap"],base["current_annual_gap"])
        self.assertEqual(s["tax"]["selected"]["gap"],45680)
    def test_tax_underfunded_estimate_only_increment(self):
        x=next(x for x in cf_state(self.m)["items"] if x["id"]=="CFTAX");x["amount"]="100000"
        m=save_item(self.m,x,True);m=save(m,self.r,True);s=decision_snapshot(m,T)
        self.assertEqual(s["tax"]["extra_gap"],15680);self.assertEqual(s["tax"]["extra_monthly"],3136)
        self.assertEqual(s["annual"]["gap"],54000) # tax 30k + insurance 24k
    def test_unlinked_same_year_unknown(self):
        r=dict(self.r,reserve_id="");m=save(self.m,r,True);z=snapshot(m,T)
        self.assertEqual(z["extra_gap"],0);self.assertTrue(any(f["level"]=="unknown" for f in z["flags"]))
    def test_unlinked_no_candidate(self):
        m=save(demo_model(),dict(self.r,reserve_id=""),True);z=snapshot(m,T)
        self.assertEqual(z["extra_gap"],115680)
        self.assertEqual(z["extra_monthly"],19280)
    def test_draft_not_added(self):
        m=save(demo_model(),dict(self.r,reserve_id="",reviewed=False),True);z=snapshot(m,T)
        self.assertEqual(z["extra_gap"],0);self.assertTrue(any(f["level"]=="unknown" for f in z["flags"]))
    def test_stale_tax_not_added(self):
        m=save(demo_model(),dict(self.r,reserve_id="",as_of="2026-01-01"),True)
        self.assertEqual(snapshot(m,T)["extra_gap"],0)
    def test_confirm_required(self):
        with self.assertRaises(ValueError):save(self.m,self.r)
    def test_non_tax_fund_rejected(self):
        with self.assertRaises(ValueError):save(self.m,dict(self.r,reserve_id="CFINS"),True)
    def test_missing_fund_rejected(self):
        with self.assertRaises(ValueError):save(self.m,dict(self.r,reserve_id="UNKNOWN"),True)
    def test_wrong_year_fund_rejected(self):
        r=demo(114,T);r["reserve_id"]="CFTAX"
        with self.assertRaises(ValueError):save(self.m,r,True)
    def test_linked_fund_cannot_delete(self):
        m=save(self.m,self.r,True)
        with self.assertRaises(ValueError):remove_item(m,"CFTAX")
    def test_remove_tax_preserves_fund(self):
        m=save(self.m,self.r,True);n=remove(m,115,True);self.assertEqual(n["cashflow_plan"],m["cashflow_plan"])
    def test_paid_not_reserved(self):
        m=save(self.m,self.r,True)
        x=next(x for x in cf_state(m)["items"] if x["id"]=="CFTAX");x.update(status="已支付",reserved="0")
        m=save_item(m,x,True);z=snapshot(m,T)
        self.assertIsNone(z["selected"]["gap"]);self.assertEqual(z["extra_gap"],0)
    def test_backup_and_no_ledger_mutation(self):
        n=save(self.m,self.r,True)
        for k in ("accounts","assets","events","loans","budgets","actuals","cashflow_plan","cash_adjustments"):self.assertEqual(n[k],self.m[k])
        self.assertEqual(import_model(export_model(n)),n)
        self.assertEqual(household_summary(n)["registered_net"],household_summary(self.m)["registered_net"])
    def test_fingerprints(self):
        n=save(self.m,self.r,True);self.assertNotEqual(fingerprint(n),fingerprint(self.m));self.assertNotEqual(ledger_hash(n),ledger_hash(self.m))
    def test_report_facts(self):
        n=save(self.m,self.r,True);s=decision_snapshot(n,T)
        self.assertEqual(committee_snapshot(s)["tax"]["years"][0]["balance"],"115680")
        rep=build_checkup(n,T);self.assertIn("報稅專款估計未備金額",render_html(rep).decode("utf-8"))
    def test_replace_no_duplicate_year(self):
        n=save(self.m,self.r,True);n=save(n,dict(self.r,withheld="200000"),True)
        self.assertEqual(len(state(n)["records"]),1)
    def test_legacy_roundtrip(self):
        m=demo_model();self.assertNotIn("tax_plan",import_model(export_model(m)))
