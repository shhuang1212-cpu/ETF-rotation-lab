"""Execute actual Streamlit page against the recording stand-in."""
import json,sys,unittest
from copy import deepcopy
from unittest.mock import patch
from test_dwz_render import Recorder,load
from test_phase210 import AT,DAY
from wealth_os.ledger import base_model
from wealth_os import line_hub as l,committee as c
class Rerun(Exception):pass
class UI(Recorder):
    def radio(self,label,options,**kwargs):return self.widget(label,self.selection if label=="檢視資料" else options[0],**kwargs)
    def button(self,label,**kwargs):
        self.register(kwargs.get("key"));return self.overrides.get(label,False) and not kwargs.get("disabled",False)
    def error(self,label):self.warnings.append(label)
    def rerun(self):raise Rerun()
def render(m,mode="虛構通訊沙盒",session=None,overrides=None):
    ui=UI(mode,session,overrides);real=c.utc
    with patch.dict(sys.modules,{"streamlit":ui}),patch.object(c,"utc",side_effect=lambda x=None:real(AT if x is None else x)):
        mod=load("line_ui")
        try:mod.page(m,DAY,"0",lambda *args:(_ for _ in ()).throw(AssertionError("Unexpected linked write")),lambda z:ui.metrics.extend(z))
        except Rerun:pass
    return ui
class Render(unittest.TestCase):
    def test_all_tabs_sandbox(self):
        m=base_model(DAY);old=deepcopy(m);ui=render(m)
        self.assertEqual(dict(ui.metrics)["虛構綁定頻道"],"2 / 2")
        for name in ("P0–P3 通知閘門","指令試跑｜本地簽章與白名單","多模態意圖與 OCR 人機協作","通知事件與送達稽核"):self.assertIn(name,ui.sections)
        self.assertEqual(m,old)
        flex=json.loads(ui.downloads[0][1]);self.assertEqual(flex["type"],"flex");self.assertNotIn("NT$",json.dumps(flex,ensure_ascii=False))
    def test_linked_empty(self):
        m=base_model(DAY);ui=render(m,"連動帳本（封測）")
        self.assertIn("跨模組事件掃描",ui.sections);self.assertNotIn("line_plan",m)
    def test_manual_send_and_history(self):
        m=base_model(DAY);ui=render(m,overrides={"確認僅模擬掃描與送達":True,"模擬送出壓力事件":True})
        s=l.state(ui.session_state["lh_sandbox_"+DAY]);self.assertEqual(len(s["messages"]),1);self.assertNotIn("line_plan",m)
        ui2=render(m,session=ui.session_state);self.assertEqual(dict(ui2.metrics)["虛構綁定頻道"],"2 / 2")
        self.assertEqual(json.loads(ui2.downloads[-1][1])["messages"],s["messages"])
    def test_command_roundtrip(self):
        m=base_model(DAY);ui=render(m,overrides={"確認只執行本地指令預覽":True,"執行虛構 Webhook 指令":True})
        s=l.state(ui.session_state["lh_sandbox_"+DAY]);self.assertEqual(len(s["interactions"]),1)
        ui2=render(m,session=ui.session_state);self.assertIn("大額支出試算",ui2.sections)
        self.assertEqual(dict(ui2.metrics)["本週模擬互動"],"1 次")
    def test_ocr_pending_review(self):
        m=base_model(DAY);ui=render(m,overrides={"確認這是虛構 OCR 門檻試算":True,"建立虛構 OCR 待確認草稿":True})
        s=l.state(ui.session_state["lh_sandbox_"+DAY]);self.assertEqual(s["drafts"][0]["status"],"待人工確認")
        ui2=render(m,session=ui.session_state,overrides={"確認已人工核對虛構欄位；不寫入任何財務模組":True,"記錄草稿核對":True})
        self.assertEqual(l.state(ui2.session_state["lh_sandbox_"+DAY])["drafts"][0]["status"],"已人工確認（未入帳）")
        self.assertNotIn("line_plan",m)
