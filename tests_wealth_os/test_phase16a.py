"""Financial-report accuracy, missing data, no mutation and safe export regressions."""
import unittest,copy
from decimal import Decimal as D
from wealth_os.ledger import (base_model,demo_model,export_model,import_model,upsert)
from wealth_os.insurance import load_sample
from wealth_os.rotation import save_rotation_policy,demo_policy
from wealth_os.decision import decision_snapshot,mark_review,save_goal
from wealth_os.checkup import build_checkup,render_html
TODAY="2026-12-27"
def section(r,key):return next(x for x in r["sections"] if x["key"]==key)
def row(s,label):return next(x["數值"] for x in s["rows"] if x["項目"]==label)
class CheckupTests(unittest.TestCase):
    def setUp(self):self.m=demo_model()
    def test_demo_matches_existing_ledger(self):
        r=build_checkup(self.m,TODAY);s=decision_snapshot(self.m,TODAY)
        self.assertEqual(row(section(r,"balance"),"已登記家庭淨資產"),"NT$ 2,674,600")
        self.assertEqual(row(section(r,"cash"),"預留後月餘裕"),"NT$ 48,000")
        self.assertEqual(row(section(r,"balance"),"護城河"),f"{s['runway']:.1f} 月")
        self.assertEqual(row(section(r,"retirement"),"FI 情境缺口"),f"NT$ {s['fi_gap']:,.0f}")
        self.assertEqual(r["overall"],"danger")
    def test_empty_no_false_green_or_coverage(self):
        r=build_checkup(base_model(TODAY),TODAY)
        self.assertEqual(r["assessed"],0);self.assertEqual(r["overall"],"unknown")
        self.assertEqual(row(section(r,"cash"),"負債收支比 DTI"),"待確認")
        self.assertEqual(row(section(r,"insurance"),"已知年保費小計"),"待確認")
    def test_insurance_and_rotation_not_mutated(self):
        m=save_rotation_policy(load_sample(self.m,TODAY),demo_policy())
        before=export_model(m);r=build_checkup(m,TODAY)
        self.assertEqual(export_model(m),before)
        self.assertEqual(row(section(r,"insurance"),"已知年保費小計"),"NT$ 24,000")
        self.assertEqual(row(section(r,"insurance"),"有正缺口的情境"),"3 筆")
        self.assertEqual(row(section(r,"cash"),"預留後月餘裕"),"NT$ 48,000")
        self.assertEqual(import_model(before),m)
    def test_actual_never_falls_back_to_budget(self):
        r=build_checkup(self.m,TODAY,"2026-11","actual")
        self.assertEqual(row(section(r,"cash"),"家庭月收入"),"待確認")
        self.assertEqual(r["basis"],"實際月結")
        self.assertFalse(section(r,"cash")["complete"])
    def test_known_debt_gap_adjustment(self):
        m=copy.deepcopy(self.m);b=copy.deepcopy(m["budgets"][0]);b["debt_service"]="0";m=upsert(m,"budgets",b,["month"])
        r=build_checkup(m,TODAY)
        self.assertEqual(row(section(r,"cash"),"預留後月餘裕"),"NT$ 48,000")
        self.assertEqual(row(section(r,"cash"),"負債收支比 DTI"),"18.5%")
    def test_report_does_not_count_policy_benefit_as_asset(self):
        a=build_checkup(self.m,TODAY);b=build_checkup(load_sample(self.m,TODAY),TODAY)
        self.assertEqual(a["headline"],b["headline"])
        self.assertEqual(section(a,"balance"),section(b,"balance"))
    def test_self_report_optional_and_not_suitability(self):
        r=build_checkup(self.m,TODAY,answers={"comfort":"高"})
        self.assertEqual(r["risk"][-1]["自述"],"高")
        self.assertIn("不是正式適合度",r["risk_note"])
        self.assertEqual(build_checkup(self.m,TODAY)["headline"],r["headline"])
        with self.assertRaises(ValueError):build_checkup(self.m,TODAY,answers={"comfort":"無限"})
    def test_concentration_reference_validation(self):
        for val in ("-1","0","101","NaN"):
            with self.assertRaises(ValueError):build_checkup(self.m,TODAY,concentration_pct=val)
    def test_missing_marks_concentration_unknown(self):
        m=copy.deepcopy(self.m)
        # add a valid later change to the current holdings' valuation timeline with a missing required quote
        m["quotes"]=[x for x in m["quotes"] if not (x["date"]=="2026-12-25" and x["symbol"]=="MOCK2")]
        # Use the exact currently held symbol from the live demo, not an assumed one.
        from wealth_os.ledger import replay
        x=replay(self.m)
        if x["positions"]:
            symbol=x["positions"][0]["symbol"];d=x["as_of"]
            m=copy.deepcopy(self.m);m["quotes"]=[q for q in m["quotes"] if (q["date"],q["symbol"])!=(d,symbol)]
            # Keep that date in the series using an unrelated quote.
            m["quotes"].append(dict(date=d,symbol="UNRELATED",price="100",source="虛構"))
            r=build_checkup(m,TODAY)
            self.assertEqual(row(section(r,"investment"),"最大單一代號集中度"),"待確認")
        else:self.fail("demo must contain holdings")
    def test_html_escape_and_no_remote_dependencies(self):
        m=save_goal(self.m,dict(name="<script>alert(1)</script>",kind="家庭體驗",date="2027-12-01",target="5000",cash="0",risk="0",status="計畫中",note="虛構"))
        h=render_html(build_checkup(m,TODAY)).decode()
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;",h)
        self.assertNotIn("<script>",h);self.assertNotIn("https://",h);self.assertIn("家庭財務健檢報告",h)
        self.assertIn("不加密",h)
    def test_stale_snapshot_does_not_green(self):
        r=build_checkup(mark_review(self.m,TODAY,True),"2027-02-15")
        self.assertEqual(r["assessed"],0);self.assertNotEqual(r["overall"],"ready")
    def test_same_symbol_group_across_accounts(self):
        m=base_model(TODAY)
        m["accounts"]=[dict(id="a",name="虛構 A",cash="0"),dict(id="b",name="虛構 B",cash="0")]
        m["opening_positions"]=[dict(account="a",symbol="MOCK1",quantity="1",cost="100",price="100"),
                                dict(account="b",symbol="MOCK1",quantity="2",cost="100",price="100"),
                                dict(account="b",symbol="MOCK2",quantity="1",cost="100",price="100")]
        r=build_checkup(m,TODAY);detail=section(r,"investment")["detail"]
        self.assertEqual(len(detail),2)
        self.assertEqual(detail[0]["證券代號"],"MOCK1")
        self.assertEqual(detail[0]["證券市值占比"],"75.0%")
