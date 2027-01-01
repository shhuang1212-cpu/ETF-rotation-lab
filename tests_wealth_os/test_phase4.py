"""Phase 4 integrated read-only advisor regression, using real prior engines."""
import unittest
from copy import deepcopy
from unittest.mock import patch
from wealth_os import family_advisor as a, family_advisor_ui as ui, committee as c
from wealth_os.ledger import demo_model, export_model
from test_dwz_render import Recorder
from decimal import Decimal as D

TODAY="2027-01-01"
NOW=TODAY+"T04:00:00+00:00"

class Advisor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m=c.demo(TODAY,NOW)
        cls.r,cls.f=a.build(cls.m,TODAY)
    def test_readonly_and_source(self):
        old=export_model(self.m)
        report,f=a.build(self.m,TODAY)
        self.assertEqual(export_model(self.m),old)
        self.assertEqual(report["source_hash"],f["source_hash"])
        self.assertEqual(report,self.r)
        self.assertEqual(len({r["code"] for r in report["checks"]}),len(report["checks"]))
    def test_four_lenses_and_task_order(self):
        r=self.r
        self.assertEqual(set(x["lens"] for x in r["checks"]),set(x[0] for x in a.LENSES))
        self.assertEqual(r["tasks"],[v for v in r["checks"] if v["level"]!="ready"])
        self.assertEqual([a.ORDER[v["level"]] for v in r["checks"]],sorted(a.ORDER[v["level"]] for v in r["checks"]))
        self.assertEqual(sum(r["counts"].values()),len(r["checks"]))
        self.assertFalse(any(v["level"]=="ready" for v in r["tasks"]))
    def test_incomplete_no_green(self):
        r,f=a.build(demo_model(),TODAY)
        self.assertEqual(r["status"],"unknown")
        self.assertIsNone(f["runway"])
        self.assertEqual(r["counts"]["ready"],0)
    def test_calendar_rollover_and_no_oos_claim(self):
        checks={v["code"]:v for v in self.r["checks"]}
        self.assertEqual(checks["tax"]["level"],"unknown")
        self.assertEqual(checks["research"]["level"],"unknown")
        self.assertIn("尚無相符",checks["research"]["evidence"])
    def test_known_risk_not_hidden_by_unknown(self):
        f=deepcopy(self.f);f["risk_danger"]=True;f["verified"]=False;f["insurance_gaps"]=["身故"]
        f["insurance_complete"]=False
        with patch.object(c,"facts",return_value=f):
            r,_=a.build(self.m,TODAY)
        self.assertEqual(r["status"],"danger")
        self.assertEqual({t["code"] for t in r["tasks"] if t["level"]=="danger"},{"insurance","pledge"})
        self.assertTrue(all(t["level"]=="danger" for t in r["tasks"][:2]))
    def test_negative_cash_and_goal_overbooking(self):
        f=deepcopy(self.f);f["monthly_remaining"]=D("-100");f["goal_overallocated"]=True
        with patch.object(c,"facts",return_value=f):
            r,_=a.build(self.m,TODAY)
        self.assertEqual({t["code"] for t in r["tasks"] if t["level"]=="danger"},{"runway","cashflow"})
    def test_missing_fields_never_pass(self):
        f=deepcopy(self.f);f["dwz_usage"]=None;f["alloc"]["drift"]=None;f["runway"]=None
        with patch.object(c,"facts",return_value=f):
            r,_=a.build(self.m,TODAY)
        checks={t["code"]:t for t in r["checks"]}
        for k in ("allocation","runway","experience"):
            self.assertEqual(checks[k]["level"],"unknown")
    def test_report_read_mark_does_not_change_status(self):
        r=self.r;code=r["tasks"][0]["code"];old=deepcopy(r)
        out=a.report_text(r,ui.DEMO,[code]).decode()
        self.assertIn("- [x] "+r["tasks"][0]["status"],out)
        self.assertIn("已閱讀不代表缺口解除",out)
        self.assertEqual(r,old)
        self.assertNotIn("SIMBANK",out)
    def test_compare_same_cash_not_summed(self):
        old=export_model(self.m);f_old=deepcopy(self.f)
        q=a.compare(self.m,self.f,"100000",True)
        self.assertFalse(q["release"]);self.assertEqual(export_model(self.m),old);self.assertEqual(self.f,f_old)
        base,etf,life=q["scenarios"]
        self.assertEqual(D(base["impact"]["cash_after"]),self.f["free_cash"])
        self.assertEqual(D(etf["impact"]["cash_after"]),D(life["impact"]["cash_after"]))
        self.assertEqual(D(etf["impact"]["cash_after"]),self.f["free_cash"]-D("100000"))
        self.assertEqual(D(etf["impact"]["runway_after"]),D(life["impact"]["runway_after"]))
        self.assertLessEqual(life["impact"]["retirement_mc_after"],base["impact"]["retirement_mc_after"])
        self.assertEqual(etf["impact"]["retirement_mc_after"],base["impact"]["retirement_mc_after"])
        self.assertTrue(etf["unknown"]);self.assertTrue(etf["conditions"])
    def test_amount_exceeds_available_known_blocks(self):
        r=a.compare(self.m,self.f,"2000000",True)
        for v in r["scenarios"][1:]:
            self.assertEqual(v["status"],"有已知阻擋")
            self.assertTrue(v["veto"])
    def test_compare_rejects_invalid_or_unconfirmed(self):
        for val in ("0","-1","NaN","Infinity","1e13",True):
            with self.assertRaises(ValueError):a.compare(self.m,self.f,val,True)
        for consent in (False,1,"yes"):
            with self.assertRaises(ValueError):a.compare(self.m,self.f,100,consent)
    def test_missing_snapshot_comparison(self):
        m=demo_model();r,f=a.build(m,TODAY);q=a.compare(m,f,1000,True)
        self.assertTrue(all(v["impact"]["cash_after"] is None for v in q["scenarios"]))
        self.assertTrue(all(v["status"]=="待資料核對" for v in q["scenarios"][1:]))

class AdvisorRecorder(Recorder):
    def __init__(self,source=ui.DEMO,view=ui.OVERVIEW,overrides=None,session=None):
        super().__init__(source,session,overrides);self.view=view;self.msg=[];self.expanders=[]
    def radio(self,label,options,**kw):
        self.register(kw.get("key"));return self.view if label=="這次想做什麼？" else self.selection
    def write(self,*args,**kw):self.msg.extend(str(a) for a in args)
    def info(self,*args,**kw):self.msg.extend(str(a) for a in args)
    def expander(self,label,*args,**kw):self.expanders.append(label);return super().expander(label,*args,**kw)

class Render(unittest.TestCase):
    def render(self,**kw):
        model=demo_model();old=deepcopy(model);st=AdvisorRecorder(**kw)
        ui.render(model,TODAY,"1",lambda values:st.metrics.extend(values),st=st)
        self.assertEqual(model,old)
        return st
    def test_default_overview(self):
        st=self.render()
        self.assertIn("先處理最重要的事",st.sections)
        self.assertIn("四種顧問視角",st.sections)
        self.assertEqual(len(st.metrics),3)
        self.assertEqual(len(st.downloads),1)
        self.assertEqual(len([x for x in st.expanders if "項待複核" in x]),4)
    def test_link_confirmation_is_required(self):
        with patch.object(a,"build",side_effect=AssertionError("unconfirmed linked read")):
            st=self.render(source=ui.LINKED)
        self.assertEqual(st.metrics,[])
        self.assertEqual(st.downloads,[])
    def test_linked_unknown(self):
        st=self.render(source=ui.LINKED,overrides={"確認目前試用帳本僅含虛構資料，允許唯讀整合":True})
        self.assertTrue(any("15 項資料待核對" in x for x in st.msg))
        self.assertIn("待核對",str(st.metrics))
    def test_comparison_requires_confirmation(self):
        with patch.object(a,"compare",side_effect=AssertionError("unconfirmed compare")):
            st=self.render(view=ui.COMPARE)
        self.assertEqual(st.tables,[])
    def test_comparison_table(self):
        st=self.render(view=ui.COMPARE,overrides={"確認這只是虛構金額，並未安排於其他專款":True})
        self.assertEqual(len(st.tables),1)
        self.assertEqual(len(st.tables[0]),3)
        self.assertEqual(len(st.expanders),2)
if __name__=="__main__":unittest.main()
