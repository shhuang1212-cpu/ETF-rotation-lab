import unittest,json
from copy import deepcopy
from decimal import Decimal as D
from io import BytesIO
from wealth_os import governance as g, governance_pdf as pdf
from wealth_os.ledger import demo_model,base_model,export_model,import_model
from wealth_os.insurance import load_sample
DAY="2026-12-28";A="SIM-A";B="SIM-B";OWNER=A+"-戶長";PARTNER=A+"-配偶";CHILD=A+"-子女"
class Governance(unittest.TestCase):
    def setUp(self):self.s=g.default_state(DAY)
    def test_default(self):
        g.validate(self.s);self.assertEqual(self.s["tenants"][A]["plan"],"Family");self.assertEqual(self.s["tenants"][B]["plan"],"Pro")
    def test_role_isolation(self):
        for u in g.USERS:
            for t in g.TENANTS:
                if g.USERS[u][0]!=t:
                    for action in g.ACTIONS:self.assertFalse(g.allows(self.s,u,t,action))
        for u in ("SIM-OPERATOR","SIM-UNKNOWN","戶長"):
            self.assertFalse(g.allows(self.s,u,A,"白話總覽"))
    def test_roles(self):
        self.assertTrue(g.allows(self.s,OWNER,A,"加密交接匯出"));self.assertTrue(g.allows(self.s,PARTNER,A,"交接申請"))
        self.assertFalse(g.allows(self.s,PARTNER,A,"財務明細"));self.assertFalse(g.allows(self.s,PARTNER,A,"加密交接匯出"))
        self.assertTrue(g.allows(self.s,CHILD,A,"教育唯讀"));self.assertFalse(g.allows(self.s,CHILD,A,"白話總覽"))
    def test_revoke(self):
        n=g.change_member(self.s,OWNER,A,"配偶",False,DAY,True)
        self.assertFalse(g.allows(n,PARTNER,A,"白話總覽"));self.assertTrue(g.allows(self.s,PARTNER,A,"白話總覽"))
        self.assertEqual(n["logs"][-1]["actor"],OWNER)
    def test_owner_immutable(self):
        for actor,t,r in ((OWNER,A,"戶長"),(PARTNER,A,"子女"),(OWNER,B,"配偶")):
            with self.assertRaises(ValueError):g.change_member(self.s,actor,t,r,False,DAY,True)
        with self.assertRaises(ValueError):g.change_member(self.s,OWNER,A,"子女",False,DAY)
    def test_plan_downgrade_fail_closed(self):
        n=g.configure_plan(self.s,A,"Free",DAY,True)
        self.assertEqual(n["tenants"][A]["active"],["戶長"]);self.assertFalse(g.allows(n,OWNER,A,"加密交接匯出"))
        n=g.configure_plan(n,A,"Family",DAY,True);self.assertFalse(g.allows(n,PARTNER,A,"白話總覽"))
    def test_flags_and_quota_bounds(self):
        with self.assertRaises(ValueError):g.configure_flags(self.s,"Free",["投資委員會"],3,False,DAY,True)
        n=g.configure_flags(self.s,"Family",["總覽"],1,True,DAY,True)
        self.assertFalse(g.allows(n,OWNER,A,"設定成員"));self.assertTrue(g.allows(n,OWNER,A,"白話總覽"))
        with self.assertRaises(ValueError):g.configure_flags(self.s,"Free",["總覽"],5001,False,DAY,True)
    def test_remind_no_elevation(self):
        n=g.set_handover(self.s,OWNER,A,"2026-10-29",60,DAY,True)
        self.assertTrue(g.reminder(n,PARTNER,A,DAY)["due"]);self.assertFalse(g.allows(n,PARTNER,A,"加密交接匯出"))
        with self.assertRaises(ValueError):g.set_handover(n,OWNER,A,"2026-12-29",60,DAY,True)
    def test_request_and_revoke(self):
        n=g.request(self.s,PARTNER,A,DAY,True);self.assertTrue(n["tenants"][A]["requested"])
        self.assertFalse(g.allows(n,PARTNER,A,"加密交接匯出"))
        with self.assertRaises(ValueError):g.request(n,PARTNER,A,DAY,True)
        with self.assertRaises(ValueError):g.request(n,OWNER,A,DAY,True)
        n=g.change_member(n,OWNER,A,"配偶",False,DAY,True);self.assertFalse(n["tenants"][A]["requested"])
    def test_notice_required(self):
        with self.assertRaises(ValueError):g.quota_trial(self.s,OWNER,A,"快查與白話摘要",DAY,True)
        with self.assertRaises(ValueError):g.log_export(self.s,OWNER,A,DAY,True)
        n=g.accept_notice(self.s,OWNER,A,DAY,True)
        self.assertEqual(g.log_export(n,OWNER,A,DAY,True)["logs"][-1]["action"],"交接匯出")
        with self.assertRaises(ValueError):g.accept_notice(n,OWNER,A,DAY,True)
    def test_quota_month_boundary_and_plan(self):
        n=g.configure_flags(self.s,"Family",g.default_flags()["Family"],1,False,DAY,True)
        n=g.accept_notice(n,OWNER,A,DAY,True);n,route=g.quota_trial(n,OWNER,A,"投資委員會",DAY,True)
        self.assertEqual(route,"推理（模擬）");self.assertEqual(n["tenants"][A]["usage"]["2026-12"],1)
        with self.assertRaises(ValueError):g.quota_trial(n,OWNER,A,"快查與白話摘要",DAY,True)
        n,_=g.quota_trial(n,OWNER,A,"快查與白話摘要","2027-01-01",True)
        self.assertEqual(n["tenants"][A]["usage"]["2027-01"],1)
    def test_partner_limit(self):
        n=g.accept_notice(self.s,PARTNER,A,DAY,True)
        with self.assertRaises(ValueError):g.quota_trial(n,PARTNER,A,"投資委員會",DAY,True)
        n,_=g.quota_trial(n,PARTNER,A,"快查與白話摘要",DAY,True)
        self.assertEqual(n["tenants"][A]["usage"]["2026-12"],1)
        self.assertEqual(n["tenants"][B]["usage"],{})
    def test_downgrade_revoke_notice(self):
        n=g.accept_notice(self.s,PARTNER,A,DAY,True);n=g.configure_plan(n,A,"Pro",DAY,True);n=g.configure_plan(n,A,"Family",DAY,True)
        n=g.change_member(n,OWNER,A,"配偶",True,DAY,True)
        self.assertNotIn("配偶",n["tenants"][A]["accepted"])
    def test_economics_cohort(self):
        e=g.economics(g.sample_economics())
        self.assertEqual((e["old"],e["paid"],e["net_add"]),(100,114,14))
        self.assertEqual(e["mrr"],D(65460));self.assertEqual(e["arr"],D(785520));self.assertEqual(e["consult_revenue"],D(18000))
        self.assertEqual(e["nrr"],D(55440)/D(57000));self.assertEqual(e["churn"],D(".04"));self.assertEqual(e["renewal"],D(".96"))
        self.assertEqual(e["gm"],(D(65460)-10900)/65460)
    def test_no_division_by_zero(self):
        x={k:False if k.endswith("_incident") else 0 for k in g.sample_economics()}
        e=g.economics(x)
        for key in ("nrr","churn","arpu","cac","ltv","ltv_cac","gm"):self.assertIsNone(e[key])
        self.assertIn("資料不足",e["health"])
    def test_incident_red_override(self):
        for k in ("isolation_incident","compliance_incident"):
            x=g.sample_economics();x[k]=True;self.assertIn("停止擴張",g.economics(x)["health"])
        x=g.sample_economics();x["llm"]=50000;self.assertIn("停止擴張",g.economics(x)["health"])
    def test_invalid_funnel_or_negative(self):
        x=g.sample_economics();x["consult"]=999
        with self.assertRaises(ValueError):g.economics(x)
        x=g.sample_economics();x["cloud"]=-1
        with self.assertRaises(ValueError):g.economics(x)
    def test_gate(self):
        stage,_=g.stage_gate(12,True,10,70,5,False,True,True,True);self.assertEqual(stage,3)
        stage,_=g.stage_gate(12,True,15,80,6,False,False,True,True);self.assertEqual(stage,1)
        stage,_=g.stage_gate(11,True,20,90,9,False,True,True,True);self.assertEqual(stage,0)
        stage,_=g.stage_gate(12,True,10,70,5,True,True,True,True);self.assertLess(stage,2)
    def test_snapshot_redaction(self):
        m=demo_model();m["accounts"][0]["name"]="SHOULD-NOT-LEAK";m["loans"][0]["name"]="SECRET-NAME"
        before=deepcopy(m);snap=g.handover_snapshot(m,DAY)
        self.assertEqual(m,before);raw=json.dumps(snap,ensure_ascii=False)
        self.assertNotIn("SHOULD-NOT-LEAK",raw);self.assertNotIn("SECRET-NAME",raw)
        self.assertEqual(snap["account_count"],len(m["accounts"]))
        self.assertEqual(snap["net"],"2674600")
    def test_snapshot_empty_and_insurance(self):
        self.assertEqual(g.handover_snapshot(base_model(DAY),DAY)["policy_count"],0)
        m=load_sample(demo_model(),DAY)
        self.assertEqual(g.handover_snapshot(m,DAY)["policy_count"],1)
    @unittest.skipUnless(pdf.available(),"Optional encrypted PDF dependencies not installed")
    def test_pdf_encryption_and_password(self):
        from pypdf import PdfReader
        from pypdf.errors import FileNotDecryptedError
        m=demo_model();m["accounts"][0]["name"]="PRIVATE"
        snap=g.handover_snapshot(m,DAY);data=pdf.encrypted_pdf(snap,"SamplePass123!")
        r=PdfReader(BytesIO(data))
        self.assertTrue(r.is_encrypted);self.assertEqual(r.decrypt("wrong"),0)
        with self.assertRaises(FileNotDecryptedError):len(r.pages)
        self.assertTrue(r.decrypt("SamplePass123!"))
        text=" ".join(p.extract_text() for p in r.pages)
        self.assertIn("緊急交接快照",text);self.assertIn("2,674,600",text);self.assertNotIn("PRIVATE",text)
        self.assertEqual(r.trailer["/Encrypt"]["/V"],5)
        with self.assertRaises(ValueError):pdf.encrypted_pdf(snap,"short")
    def test_model_roundtrip_does_not_write_sandbox(self):
        m=demo_model();before=export_model(m)
        g.configure_plan(self.s,A,"Free",DAY,True)
        self.assertEqual(before,export_model(m));self.assertNotIn("governance_plan",import_model(before))
