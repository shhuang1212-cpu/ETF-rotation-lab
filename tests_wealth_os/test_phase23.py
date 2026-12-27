import unittest
from copy import deepcopy
from decimal import Decimal as D
from wealth_os.cashflow import *
from wealth_os.ledger import demo_model,export_model,import_model,upsert
from wealth_os.decision import decision_snapshot,mark_review,save_goal,save_policy
from wealth_os.household import household_summary,add_cash_adjustment
from wealth_os.rotation import ledger_hash
from wealth_os.checkup import build_checkup
TODAY="2026-12-27"

class Cashflow(unittest.TestCase):
    def setUp(self):self.m=demo_case(TODAY)
    def snap(self,m=None):return decision_snapshot(self.m if m is None else m,TODAY)
    def test_month_kpis(self):
        f=self.snap()["monthly_metrics"]
        self.assertEqual(f["income"],140000);self.assertEqual(f["cash_net"],62000);self.assertEqual(f["remaining"],42000)
        self.assertEqual(f["sr"],D(".3"));self.assertEqual(f["dti"],D(23000)/140000);self.assertEqual(f["pcr"],D(".375"))
    def test_no_passive_double_count(self):
        f=self.snap()["monthly_metrics"]
        self.assertEqual(f["passive"],30000)
        self.assertEqual(f["fixed"],37000);self.assertEqual(f["variable"],18000)
    def test_legacy_split_unknown(self):
        v=monthly_metrics(demo_model()["budgets"][0]);self.assertIsNone(v["pcr"]);self.assertIsNone(v["fixed"])
    def test_missing_month_not_zero(self):
        self.assertIsNone(monthly_metrics(row_for(self.m,"2026-12","actual")))
    def test_split_overflow_rejected(self):
        b=deepcopy(self.m["budgets"][-1]);b["cashflow_detail"]["dividend"]="99999"
        with self.assertRaises(ValueError):save_month(self.m,"budget",b,True)
        b=deepcopy(self.m["budgets"][-1]);b["cashflow_detail"]["fixed_living"]="48001"
        with self.assertRaises(ValueError):save_month(self.m,"budget",b,True)
    def test_save_no_confirmation(self):
        with self.assertRaises(ValueError):save_month(self.m,"budget",self.m["budgets"][-1])
    def test_monthly_update_not_bank_transaction(self):
        b=deepcopy(self.m["budgets"][-1]);b["salary"]="100000"
        n=save_month(self.m,"budget",b,True)
        self.assertEqual(household_summary(n),household_summary(self.m));self.assertFalse(self.snap(n)["reviewed"])
        self.assertNotEqual(ledger_hash(n),ledger_hash(self.m))
    def test_trailing_12_aggregate(self):
        t=trend(self.m,TODAY)
        self.assertTrue(t["full"]);self.assertEqual(t["n"],12)
        self.assertEqual(t["mean_income"],145000);self.assertEqual(t["mean_remaining"],47000)
        self.assertEqual(t["sr"],D(47000)/145000)
    def test_trailing_gap(self):
        n=deepcopy(self.m);n["actuals"].pop()
        t=trend(n,TODAY)
        self.assertEqual(t["n"],11);self.assertIsNone(t["mean_remaining"]);self.assertIsNone(t["sr"])
    def test_lifestyle_detection(self):
        n=deepcopy(self.m)
        for b in n["actuals"][-3:]:b["living"]="60000"
        self.assertTrue(lifestyle(n,TODAY)["trigger"])
        n["actuals"][-1].pop("cashflow_detail")
        self.assertFalse(lifestyle(n,TODAY)["available"])
    def test_annual_basics(self):
        r=self.snap()["annual"]
        self.assertEqual(r["amount"],168000);self.assertEqual(r["reserved"],94000)
        self.assertEqual(r["gap"],74000);self.assertEqual(r["monthly"],13429)
        self.assertEqual(r["annual_average"],14000)
    def test_reserve_deducts_once(self):
        s=self.snap();self.assertEqual(s["free_cash"],1406000);self.assertEqual(s["risk"]["layer1"],1406000)
        self.assertEqual(household_summary(self.m)["registered_gross"],1500000)
        self.assertEqual(s["fi_base"],1406000)
    def test_bank_overbook(self):
        x=dict(state(self.m)["items"][0],id="other",name="新增",amount="2000000",reserved="1500000")
        with self.assertRaisesRegex(ValueError,"活存"):save_item(self.m,x,True)
    def test_later_bank_outflow_flags(self):
        n=add_cash_adjustment(self.m,dict(asset_id="CFBANK",date=TODAY,direction="OUT",amount="1450000",source="test"))
        s=self.snap(n);self.assertTrue(s["annual"]["bank_issues"]);self.assertTrue(s["goal_overallocated"])
        self.assertIsNone(s["runway"]);self.assertIsNone(s["risk"]["layer1"])
    def test_separate_goal_reserve_total(self):
        n=save_goal(self.m,dict(name="g",kind="家庭體驗",date="2030-01-01",target="1450000",cash="1450000",risk="0",status="計畫中",note=""))
        self.assertTrue(self.snap(n)["goal_overallocated"])
    def test_duplicate_item(self):
        x=dict(state(self.m)["items"][0],id="duplicate")
        with self.assertRaises(ValueError):save_item(self.m,x,True)
    def test_closed_must_release(self):
        x=dict(state(self.m)["items"][0],status="已支付")
        with self.assertRaises(ValueError):save_item(self.m,x,True)
        x["reserved"]="0";n=save_item(self.m,x,True)
        self.assertEqual(self.snap(n)["annual"]["reserved"],24000)
        self.assertEqual(household_summary(n),household_summary(self.m))
    def test_save_confirmation(self):
        with self.assertRaises(ValueError):save_item(self.m,state(self.m)["items"][0])
    def test_overdue(self):
        x=dict(state(self.m)["items"][0],due="2026-12-26")
        n=save_item(self.m,x,True);s=self.snap(n)
        self.assertEqual(s["annual"]["overdue"],50000);self.assertEqual(s["status"],"danger")
    def test_gap_adjusted_once(self):
        b=dict(self.m["budgets"][-1],annual_reserve="1000")
        n=save_month(self.m,"budget",b,True);s=self.snap(n)
        self.assertEqual(s["annual_gap"],12429);self.assertEqual(s["funding_gap"],12429)
        self.assertEqual(s["expense"],91429)
        self.assertEqual(s["flow"]["remaining"]-s["funding_gap"],48571)
        self.assertIn("ANNUAL_GAP",[f["code"] for f in s["flags"]])
        a=decision_snapshot(n,TODAY,"2026-11","actual")
        self.assertEqual(a["annual_gap"],0);self.assertIn("ANNUAL_GAP",[f["code"] for f in a["flags"]])
    def test_debt_cost(self):
        d=debt_summary(self.m,TODAY)
        self.assertEqual(d["principal"],2200000);self.assertEqual(d["annual_interest"],55600)
        self.assertEqual(d["wacd"],D(55600)/2200000)
    def test_high_dti_gate(self):
        b=dict(self.m["budgets"][-1],salary="20000",rent="10000",other_income="10000")
        n=save_month(self.m,"budget",b,True)
        self.assertTrue(any(f["code"]=="CASHFLOW_POLICY" and f["level"]=="danger" for f in self.snap(n)["flags"]))
    def test_two_months_negative(self):
        n=deepcopy(self.m)
        for b in n["actuals"][-2:]:b["living"]="200000"
        self.assertTrue(any("連續兩個" in f["message"] for f in self.snap(n)["flags"]))
        n["actuals"].pop()
        self.assertFalse(any("連續兩個" in f["message"] for f in self.snap(n)["flags"]))
    def test_compare_zero_rate(self):
        c=compare_debt("120000","0",12,"本息平均攤還","60000","0",12,"0")
        self.assertEqual(c["interest_saved"],0);self.assertEqual(c["difference"],0)
        self.assertEqual(c["first_month_relief"],5000)
    def test_compare_zero_return_matches_interest(self):
        c=compare_debt("1000000","3",120,"本息平均攤還","100000","500",60,"0")
        self.assertAlmostEqual(float(c["difference"]),float(c["interest_saved"]-500),places=7)
    def test_interest_only(self):
        c=compare_debt("1000000","3",12,"到期還本／按月付息","100000","0",12,"0")
        self.assertEqual(c["interest_saved"],3000);self.assertEqual(c["difference"],3000)
        self.assertEqual(c["balance_a"],0);self.assertEqual(c["balance_b"],0)
    def test_negative_return_allowed(self):
        a=compare_debt("100000","3",24,"本息平均攤還","10000","0",12,"-10")
        self.assertGreater(a["difference"],0)
    def test_simulation_rejects_invalid(self):
        for amount,term,ret in (("100001",12,"4"),("10000",0,"4"),("10000",12,"-100")):
            with self.assertRaises(ValueError):compare_debt("100000","3",term,"本息平均攤還",amount,"0",12,ret)
    def test_backup_legacy_and_new(self):
        self.assertEqual(import_model(export_model(self.m)),self.m)
        old=demo_model();self.assertEqual(import_model(export_model(old)),old)
    def test_plan_changes_review_and_ledger_hash(self):
        x=dict(state(self.m)["items"][0],reserved="71000")
        n=save_item(self.m,x,True)
        self.assertFalse(self.snap(n)["reviewed"]);self.assertNotEqual(ledger_hash(n),ledger_hash(self.m))
    def test_checkup_and_cfa_facts(self):
        self.assertIn("年度專款已保留",str(build_checkup(self.m,TODAY)))
        f=decision_facts(self.snap());self.assertEqual(f["reserved"],"94000");self.assertEqual(f["month_metrics"]["income"],"140000")
    def test_no_mutation(self):
        orig=deepcopy(self.m);self.snap();trend(self.m,TODAY);demo_case(TODAY)
        self.assertEqual(self.m,orig)

    def test_annual_reserve_blocks_rotation_even_after_review(self):
        from wealth_os.rotation import demo_policy,demo_market,parse_market_csv,save_rotation_policy,ledger_preview
        from wealth_os.ledger import base_model
        from wealth_os.household import save_asset
        m=base_model("2026-12-21")
        m["accounts"]=[dict(id="A",name="示範券商",cash="100000")]
        m=save_asset(m,dict(id="a",name="示範現金",kind="銀行活存",value="3000000",date="2026-12-25",source="虛構"))
        m["budgets"]=[dict(month="2026-12",salary="100000",rent="0",other_income="0",living="30000",other_expense="0",debt_service="0",annual_reserve="0")]
        p=demo_policy();m=mark_review(save_rotation_policy(m,p),TODAY,True)
        rows=parse_market_csv(demo_market(TODAY))
        self.assertTrue(ledger_preview(m,p,rows,TODAY,"A","DCA","30000",True)["permitted"])
        m=save_item(m,dict(name="稅費",kind=KINDS[0],due="2027-01-02",amount="200000",reserved="0",bank_id="",status="待支付",note=""),True)
        m=mark_review(m,TODAY,True)
        n=ledger_preview(m,p,rows,TODAY,"A","DCA","30000",True)
        self.assertFalse(n["permitted"]);self.assertTrue(any("年度專款" in x for x in n["guard"]))
