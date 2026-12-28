"""Exercise the real page renderer, without claiming browser layout verification."""
from copy import deepcopy
import sys,unittest
from unittest.mock import patch
from test_dwz_render import Recorder,load
from test_phase211 import DAY,A,B,OWNER,PARTNER,CHILD
from wealth_os import governance as g,governance_pdf as pdf
from wealth_os.ledger import demo_model
class Rerun(Exception):pass
class UI(Recorder):
    def radio(self,label,options,**kwargs):return self.widget(label,self.selection if label=="治理視角" else options[0],**kwargs)
    def multiselect(self,label,options,default,**kwargs):
        v=self.widget(label,default,**kwargs);assert set(v)<=set(options);return v
    def form_submit_button(self,label,**kwargs):return self.overrides.get(label,False) and not kwargs.get("disabled",False)
    def button(self,label,**kwargs):
        self.register(kwargs.get("key"));return self.overrides.get(label,False) and not kwargs.get("disabled",False)
    def error(self,label):raise AssertionError(label)
    def rerun(self):raise Rerun()
def render(m,mode="家庭治理與權限（內控）",session=None,overrides=None):
    u=UI(mode,session,overrides)
    with patch.dict(sys.modules,{"streamlit":u}):
        mod=load("governance_ui")
        try:mod.page(m,DAY,"0",lambda *a:(_ for _ in ()).throw(AssertionError("Unexpected ledger write")),lambda z:u.metrics.extend(z))
        except Rerun:pass
    return u
class Render(unittest.TestCase):
    def test_default_all_tabs(self):
        m=demo_model();old=deepcopy(m);u=render(m)
        for name in ("角色矩陣｜RBAC 與方案閘門","緊急接手｜提醒不等於授權","加密緊急交接 PDF","試用聲明與 AI 用量"):self.assertIn(name,u.sections)
        self.assertEqual(dict(u.metrics)["情境月經常性收入 MRR"],"NT$ 65,460")
        self.assertEqual(m,old)
    def test_denied_cross_tenant(self):
        u=render(demo_model(),overrides={"嘗試存取的虛構家庭":B})
        self.assertNotIn("加密緊急交接 PDF",u.sections);self.assertFalse(u.downloads)
        self.assertTrue(any("拒絕存取" in v for v in u.warnings))
    def test_partner_not_export(self):
        u=render(demo_model(),overrides={"虛構角色":PARTNER})
        self.assertNotIn("加密緊急交接 PDF",u.sections);self.assertIn("緊急接手｜提醒不等於授權",u.sections)
    def test_saas_all_tabs(self):
        u=render(demo_model(),"SaaS 營運與定價（對外）")
        for x in ("Free / Pro / Family","納瓦爾軟體槓桿｜四階段閘門","方案功能與模型配額（虛構營運者）"):self.assertIn(x,u.sections)
        self.assertEqual(dict(u.metrics)["模擬毛利率"],"83.3%")
    def test_actor_notice_and_quota(self):
        m=demo_model();u=render(m,overrides={"已閱讀並確認此虛構封測聲明":True,"記錄示範聲明確認":True})
        self.assertIn("戶長",u.session_state["gov_state"]["tenants"][A]["accepted"])
        v=render(m,session=u.session_state,overrides={"確認只消耗一次模擬配額":True,"執行配額與模型路由試跑":True})
        self.assertEqual(v.session_state["gov_state"]["tenants"][A]["usage"]["2026-12"],1)
    @unittest.skipUnless(pdf.available(),"Optional PDF dependencies missing")
    def test_export_and_clear_context(self):
        m=demo_model();s=g.accept_notice(g.default_state(DAY),OWNER,A,DAY,True)
        u=render(m,session={"gov_state":s,"gov_date":DAY,"gov_rev":0},overrides={"獨立示範密語（12–64 ASCII 字元）":"SamplePass123!","再次輸入示範密語":"SamplePass123!","確認僅有虛構資料，並自行保管密語":True,"產生 AES-256 加密 PDF":True})
        self.assertEqual(len(u.downloads),1);self.assertTrue(u.downloads[0][1].startswith(b"%PDF"))
        self.assertNotIn("SamplePass123!",str(u.session_state))
        v=render(m,session=u.session_state,overrides={"虛構角色":PARTNER})
        self.assertFalse(v.downloads);self.assertNotIn("gov_pdf",v.session_state)
    def test_revoke_then_denied(self):
        m=demo_model();u=render(m,overrides={"啟用選定席位":False,"確認僅變更虛構角色":True,"套用虛構成員權限":True})
        self.assertNotIn("配偶",u.session_state["gov_state"]["tenants"][A]["active"])
        v=render(m,session=u.session_state,overrides={"虛構角色":PARTNER})
        self.assertTrue(any("拒絕存取" in x for x in v.warnings))
