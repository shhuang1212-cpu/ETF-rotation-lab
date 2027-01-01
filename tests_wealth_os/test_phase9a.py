"""Route coverage, deterministic snapshot projections and native-renderer tests."""
import ast
from copy import deepcopy
from pathlib import Path
from types import ModuleType
from contextlib import nullcontext
from unittest.mock import patch
import unittest
from wealth_os import navigation as nav, navigation_ui as ui, checkup, decision
from wealth_os.ledger import demo_model, base_model
from wealth_os import advisor_service_ui, membership_ui, membership
from test_phase8 import RenderRecorder, NOW

TODAY = "2027-01-01"
ROOT = Path(__file__).resolve().parents[1]

class Recorder:
    """Minimal widget recorder; callbacks run only on explicitly simulated click."""
    def __init__(self,state=None,overrides=None):
        self.session_state=state if state is not None else {}
        self.overrides=overrides or {}
        self.widgets={}
        self.expanded=[]
        self.buttons={}
        self.titles=[]
        self.sections=[]
        self.notices=[]
        self.captions=[]
        self.cards=[]
    def _widget(self,label,options,index,key):
        self.assert_unique(key)
        value=self.overrides.get(key,self.session_state.get(key,options[index]))
        if value not in options:value=options[index]
        self.session_state[key]=value
        return value
    def assert_unique(self,key):
        assert key not in self.widgets,key
        self.widgets[key]=True
    def button(self,label,*,key,on_click=None,args=(),**kwargs):
        self.assert_unique(key)
        self.buttons[key]=(label,on_click,args,kwargs)
        return False
    def click(self,key):
        _,callback,args,_=self.buttons[key]
        assert callback is not None
        callback(*args)
    def radio(self,label,options,index=0,key=None,**kwargs):
        return self._widget(label,options,index,key)
    def selectbox(self,label,options,index=0,key=None,**kwargs):
        return self._widget(label,options,index,key)
    def expander(self,title,expanded=False):
        self.expanded.append((title,expanded))
        return nullcontext()
    def container(self,**kwargs):return nullcontext()
    def columns(self,n):return [nullcontext() for _ in range(n if type(n) is int else len(n))]
    def title(self,v):self.titles.append(v)
    def subheader(self,v):self.sections.append(v)
    def caption(self,v):self.captions.append(v)
    def warning(self,v):self.notices.append(("warning",v))
    def error(self,v):self.notices.append(("danger",v))
    def info(self,v):self.notices.append(("unknown",v))
    def success(self,v):self.notices.append(("ready",v))
    def markdown(self,*a,**kw):pass
    def write(self,*a,**kw):pass
    def metrics(self,items):self.cards.extend(items)

class RouteTests(unittest.TestCase):
    def test_exact_existing_dispatch_coverage(self):
        tree=ast.parse((ROOT/"wealth_os_v2.py").read_text())
        routes=set()
        for node in ast.walk(tree):
            if isinstance(node,ast.If) and isinstance(node.test,ast.Compare):
                c=node.test
                if isinstance(c.left,ast.Name) and c.left.id=="page" and len(c.comparators)==1:
                    q=c.comparators[0]
                    if isinstance(q,ast.Constant) and isinstance(q.value,str) and isinstance(c.ops[0],ast.Eq):
                        routes.add(q.value)
        self.assertEqual(routes,set(nav.ROUTES)-{nav.HOME})
        self.assertEqual(len(routes),22)
        self.assertEqual(len(nav.GROUPS),5)
        self.assertEqual(sum(len(entries) for _,_,entries in nav.GROUPS),22)
    def test_unique_ids_and_valid_targets(self):
        self.assertEqual(len({x[0] for x in nav.ROUTES.values()}),23)
        self.assertTrue(all(r in nav.ROUTES for r in nav.SECTION_ROUTES.values()))
        self.assertTrue(all(r in nav.ROUTES for r,*_ in nav.GUIDE))
    def test_initial_route_and_corrupt_state(self):
        for value in (None,42,[],{},'removed page'):
            state={nav.ROUTE_KEY:value,"wo_model":{"unchanged":True}}
            self.assertEqual(nav.current_route(state),nav.HOME)
            self.assertEqual(state["wo_model"],{"unchanged":True})
    def test_all_routes_and_back_without_ledger_changes(self):
        state={"wo_model":demo_model(),"member7_token":"demo","advisor8_token":"demo"}
        original=deepcopy(state)
        for route in nav.ROUTES:
            nav.go_to(state,route)
            self.assertEqual(nav.current_route(state),route)
        nav.go_to(state,nav.HOME)
        self.assertEqual({k:v for k,v in state.items() if k!=nav.ROUTE_KEY},original)
    def test_unknown_route_not_applied(self):
        state={nav.ROUTE_KEY:nav.HOME}
        for r in ('fake',None,[]):
            with self.assertRaises(ValueError):
                nav.go_to(state,r)
        self.assertEqual(state[nav.ROUTE_KEY],nav.HOME)
    def test_sidebar_all_buttons_click_real_callback(self):
        state={"wo_model":demo_model()}
        rec=Recorder(state)
        self.assertEqual(ui.sidebar(rec),nav.HOME)
        self.assertEqual(len(rec.buttons),23)
        self.assertEqual(len(rec.expanded),5)
        self.assertFalse(any(expanded for _,expanded in rec.expanded))
        for route,(ident,group,_) in nav.ROUTES.items():
            rec.click("nav9a_open_"+ident)
            refreshed=Recorder(state)
            self.assertEqual(ui.sidebar(refreshed),route)
            self.assertEqual([title for title,expanded in refreshed.expanded if expanded],[group] if group else [])
            self.assertEqual(refreshed.buttons["nav9a_open_"+ident][3]["type"],"primary")
        self.assertEqual(state["wo_model"],demo_model())

class CrossPageTests(unittest.TestCase):
    def test_advisor_to_membership_callback_without_creating_authorization(self):
        class ClickRecorder(RenderRecorder):
            def button(self,label,**kw):
                self.register(kw.get("key"))
                if kw.get("key")=="nav9a_advisor_to_member":
                    self.fn,self.args=kw["on_click"],kw["args"]
                return False
        rec=ClickRecorder(None,{})
        advisor_service_ui.render(TODAY,lambda items:None,st=rec,now=NOW)
        rec.fn(*rec.args)
        self.assertEqual(rec.session_state[nav.ROUTE_KEY],"多會員與個人化管理")
        self.assertNotIn("member7_token",rec.session_state)
        self.assertFalse(rec.session_state["advisor8_service"]._grants)
    def test_member_to_advisor_callback_preserves_owner_session(self):
        class ClickRecorder(RenderRecorder):
            def button(self,label,**kw):
                self.register(kw.get("key"))
                if kw.get("key")=="nav9a_member_to_advisor":
                    self.fn,self.args=kw["on_click"],kw["args"]
                return False
        service=membership.Sandbox(TODAY)
        token=service.sign_in("SIM-A-戶長",NOW,confirmed=True)
        rec=ClickRecorder(None,{"member7_service":service,"member7_token":token})
        membership_ui.render(TODAY,lambda items:None,st=rec,now=NOW)
        rec.fn(*rec.args)
        self.assertEqual(rec.session_state[nav.ROUTE_KEY],"SaaS 顧問服務整合中心")
        self.assertEqual(rec.session_state["member7_token"],token)
        self.assertEqual(rec.session_state["member7_service"].whoami(token,NOW)["role"],"戶長")


class PeriodTests(unittest.TestCase):
    def setUp(self): self.m=demo_model()
    def test_default_current_budget(self):
        self.assertEqual(nav.normalize_period(self.m,TODAY),{"basis":"budget","month":"2027-01"})
    def test_actual_uses_last_complete_month_across_year(self):
        self.assertEqual(nav.normalize_period(self.m,TODAY,{"basis":"actual"}),{"basis":"actual","month":"2026-12"})
    def test_existing_past_budget_selectable(self):
        p={"basis":"budget","month":"2026-12"}
        self.assertEqual(nav.normalize_period(self.m,TODAY,p),p)
    def test_removed_period_resets_without_touching_model(self):
        m=base_model("2026-12-21");original=deepcopy(m)
        self.assertEqual(nav.normalize_period(m,TODAY,{"basis":"budget","month":"2026-12"}),{"basis":"budget","month":"2027-01"})
        self.assertEqual(m,original)
    def test_bad_preference_resets(self):
        for p in (None,[],{"basis":{}},{"basis":"unexpected","month":8}):
            self.assertEqual(nav.normalize_period(self.m,TODAY,p),{"basis":"budget","month":"2027-01"})
    def test_shared_ui_pref_survives_widget_cleanup(self):
        state={}
        rec=Recorder(state,{"nav9a_month_widget_budget":"2026-12"})
        self.assertEqual(ui.period_controls(rec,self.m,TODAY)["month"],"2026-12")
        for key in list(state):
            if "widget" in key:del state[key]
        rec=Recorder(state)
        self.assertEqual(ui.period_controls(rec,self.m,TODAY)["month"],"2026-12")
        # Switch to actual; prior budget month is not silently interpreted as actual.
        rec=Recorder(state,{"nav9a_basis_widget":"actual"})
        self.assertEqual(ui.period_controls(rec,self.m,TODAY),{"basis":"actual","month":"2026-12"})
        for key in list(state):
            if "widget" in key:del state[key]
        self.assertEqual(ui.period_controls(Recorder(state),self.m,TODAY),{"basis":"actual","month":"2026-12"})
    def test_invalid_concentration_defaults(self):
        for value in (None,False,101,0,float("nan"),{},float("inf")):
            self.assertEqual(nav.concentration(value),40.0)
        self.assertEqual(nav.concentration("25"),25.0)

class OverviewTests(unittest.TestCase):
    def test_home_matches_checkup_report_exactly_readonly(self):
        m=demo_model();old=deepcopy(m)
        for period in ({"basis":"budget","month":"2026-12"},{"basis":"budget","month":"2027-01"},{"basis":"actual","month":"2026-12"}):
            for cap in (40,25,90):
                result=nav.overview(m,TODAY,period,cap)
                report=checkup.build_checkup(m,TODAY,period["month"],period["basis"],concentration_pct=str(float(cap)))
                self.assertEqual(result["report"],report)
                self.assertEqual(result["headline"],[(x["項目"],x["數值"]) for x in report["headline"][:3]])
                self.assertEqual(result["report"]["oldest"],decision.decision_snapshot(m,TODAY,period["month"],period["basis"])["household"]["oldest"])
        self.assertEqual(m,old)
    def test_empty_and_missing_actual_are_unknown_not_zero_filled(self):
        for m in (demo_model(),base_model("2026-12-21")):
            r=nav.overview(m,TODAY,{"basis":"actual"})
            self.assertEqual(r["report"]["overall"],"unknown")
            self.assertEqual(dict(r["headline"])["預留後月餘裕"],"待確認")
            self.assertEqual(dict(r["headline"])["安全護城河"],"待確認")
    def test_danger_not_downgraded_by_missing_other_inputs(self):
        m=demo_model()
        result=nav.overview(m,TODAY,{"basis":"budget","month":"2026-12"})
        self.assertEqual(result["report"]["overall"],"danger")
        tasks=result["tasks"]
        self.assertEqual([nav.LEVEL_ORDER[x["status"]] for x in tasks],sorted(nav.LEVEL_ORDER[x["status"]] for x in tasks))
        for task in tasks:
            section=next(x for x in result["report"]["sections"] if x["key"]==task["key"])
            self.assertEqual(task["action"],section["actions"][0] if section["actions"] else "查看此構面的完整檢核。")
            self.assertIn(task["route"],nav.ROUTES)
    def test_home_render_guide_and_priority_navigation(self):
        m=demo_model();old=deepcopy(m);state={"wo_model":m}
        rec=Recorder(state)
        ui.home(rec,m,TODAY,rec.metrics)
        self.assertEqual(rec.titles,["我的家庭財富"])
        self.assertEqual(len(rec.cards),3)
        self.assertIn("這次先處理什麼？",rec.sections)
        for i,(route,*_) in enumerate(nav.GUIDE,1):
            rec.click("nav9a_guide_"+str(i))
            self.assertEqual(state[nav.ROUTE_KEY],route)
        rec.click("nav9a_priority_first")
        self.assertEqual(state[nav.ROUTE_KEY],nav.overview(m,TODAY,state[nav.PERIOD_KEY])["tasks"][0]["route"])
        self.assertEqual(m,old)
        self.assertTrue(any("2027-01" in c and "月度預算" in c for c in rec.captions))
    def test_home_failed_report_not_fabricated(self):
        m=demo_model();rec=Recorder()
        with patch.object(nav,"overview",side_effect=ValueError("bad data")):
            ui.home(rec,m,TODAY,rec.metrics)
        self.assertFalse(rec.cards)
        self.assertTrue(any(level=="warning" for level,_ in rec.notices))
        rec.click("nav9a_home_invalid")
        self.assertEqual(rec.session_state[nav.ROUTE_KEY],nav.EDIT)

if __name__=="__main__":
    unittest.main()
