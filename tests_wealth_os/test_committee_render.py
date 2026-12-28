"""Actual page Python with recording Streamlit stand-in, no browser layout assertion."""
import sys,unittest,json
from copy import deepcopy
from unittest.mock import patch
from test_dwz_render import Recorder,load
from wealth_os.ledger import base_model
from wealth_os import committee as c
from test_phase29 import DAY,AT
class UI(Recorder):
    def radio(self,label,options,**kwargs):return self.widget(label,self.selection if label=="檢視資料" else options[0],**kwargs)
    def button(self,label,**kwargs):
        self.register(kwargs.get("key"));return self.overrides.get(label,False) and not kwargs.get("disabled",False)
    def error(self,label):self.warnings.append(label)
    def rerun(self):raise Rerun()
class Rerun(Exception):pass
def render(m,mode="虛構委員會沙盒",session=None,overrides=None):
    ui=UI(mode,session,overrides);real=c.utc
    with patch.dict(sys.modules,{"streamlit":ui}),patch.object(c,"utc",side_effect=lambda now=None:real(AT if now is None else now)):
        module=load("committee_ui")
        try:module.committee_page(m,DAY,"0",lambda *args:(_ for _ in ()).throw(AssertionError("Unexpected linked write")),lambda items:ui.metrics.extend(items))
        except Rerun:pass
    return ui
class Render(unittest.TestCase):
    def test_sandbox_default_all_tabs(self):
        m=base_model(DAY);before=deepcopy(m);ui=render(m)
        self.assertEqual(dict(ui.metrics)["IPS 合規評分"],"52.00 /100")
        self.assertIn("五位專責 Agent 審議席次",ui.sections)
        self.assertIn("跨模組資金分配瀑布",ui.sections)
        self.assertIn("本季行為紀律與人工覆盤",ui.sections)
        self.assertEqual(m,before)
    def test_linked_missing(self):
        m=base_model(DAY);ui=render(m,"連動帳本（封測）")
        self.assertIn("0.0–100.0",dict(ui.metrics)["IPS 合規評分"])
        self.assertNotIn("committee_plan",m)
    def test_sandbox_convene_and_history_render(self):
        m=base_model(DAY);first=render(m,overrides={"確認金額是尚未編列的新增用途，僅記錄虛構情境裁決":True,"召開 AI 投資委員會（記錄情境裁決）":True})
        self.assertNotIn("committee_plan",m)
        rec=c.state(first.session_state["ct_demo_"+DAY])["meetings"]
        self.assertEqual(len(rec),1)
        ui=render(m,session=first.session_state)
        self.assertEqual(json.loads(ui.downloads[0][1])["meetings"],rec)
        self.assertTrue(any("鎖定" in x for x in ui.warnings))
    def test_ips_active_and_unactivated(self):
        for mode in ("虛構委員會沙盒","連動帳本（封測）"):
            ui=render(base_model(DAY),mode,overrides={"治理視角":"統一投資政策書 IPS"})
            self.assertIn("IPS 版本稽核",ui.sections)
            self.assertEqual(len(ui.downloads),1)
    def test_ips_pending_render(self):
        m=c.demo(DAY,AT);m=c.request_change(m,dict(c.policy(m),runway_floor="13"),"虛構測試",True,AT)
        ui=render(base_model(DAY),session={"ct_demo_"+DAY:m},overrides={"治理視角":"統一投資政策書 IPS"})
        self.assertIn("IPS 變更冷靜期",ui.sections)
        self.assertIn("pending",json.loads(ui.downloads[0][1]))
