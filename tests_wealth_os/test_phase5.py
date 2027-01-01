"""Phase 5 tests: integrated evidence, local signed feedback, isolation and no writes."""
import unittest
from copy import deepcopy
from unittest.mock import patch
from uuid import uuid4
from wealth_os import line_investment as p, line_investment_ui as ui, committee as c, line_hub as l
from wealth_os.ledger import export_model, demo_model
from test_dwz_render import Recorder

NOW="2027-01-01T02:00:00+00:00"
DAY="2027-01-01"
HIST="2026-12-18"
LATER="2027-01-01T02:01:00+00:00"

def eid():return "SIM-"+uuid4().hex

class SavingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m=c.demo(DAY,NOW)
        # Deterministic empty record with schedule-independent real sealed logic.
        with patch.object(p.j,"expected_decisions",return_value=[]):
            cls.r=p.review(cls.m,NOW)
        cls.h=p.review(cls.m,NOW,p.HISTORY,HIST)

    def send(self,r=None):
        return p.send_preview(p.empty(),r or self.r,NOW,True)[0]

    def reply(self,st,cmd,r=None,now=NOW,identity="owner",event=None):
        r=r or self.r
        raw,sig,_=p.reply_preview(p.active(st,r),cmd,now,event or eid(),identity)
        return p.receive(st,r,raw,sig,now,True)

    def reviewed(self,r=None):
        r=r or self.r;s=self.send(r)
        s,_=self.reply(s,"/已閱讀",r)
        return self.reply(s,"/完成複核",r)[0]

    def test_no_history_fallback(self):
        with patch.object(p.j,"expected_decisions",return_value=[]),patch.object(p.b,"load",side_effect=AssertionError("fallback")):
            r=p.review(self.m,NOW)
        self.assertTrue(r["blocked"]);self.assertFalse(r["market"]["rows"])
        self.assertIn("協議尚未開始",r["market"]["blocks"][0])

    def test_expected_missing_week(self):
        target={"decision_date":"2027-01-01","week_end":"2027-01-07","decision_open_utc":"2027-01-01T01:00:00Z"}
        with patch.object(p.j,"expected_decisions",return_value=[target]):
            r=p.market(p.LATEST,NOW)
        self.assertIn("尚無正式聯合週封存",r["blocks"][0]);self.assertEqual(r["decision"],DAY)

    def test_corrupt_archive_fails_closed(self):
        with patch.object(p.j,"load",side_effect=ValueError("corrupt")),patch.object(p.b,"load",side_effect=AssertionError("fallback")):
            r=p.review(self.m,NOW)
        self.assertTrue(r["blocked"]);self.assertFalse(r["market"]["rows"])

    def test_valid_history_actual_archive(self):
        r=self.h
        self.assertFalse(r["market"]["blocks"]);self.assertEqual(r["market"]["decision"],HIST)
        self.assertEqual([v["market"] for v in r["market"]["rows"]],["台灣加權","NASDAQ","費城半導體"])
        self.assertEqual(r["month"],"2026-12");self.assertNotEqual(r["scope"],self.r["scope"])
        self.assertIn("歷史練習",p.card(r)["subtitle"])

    def test_historical_never_reads_linked(self):
        with self.assertRaises(ValueError):p.review(self.m,NOW,p.HISTORY,HIST,p.LINKED,confirmed=True)
        with self.assertRaises(ValueError):p.review(self.m,NOW,p.HISTORY,None)
        self.assertEqual(p.review({},NOW,p.HISTORY,HIST),self.h)

    def test_linked_readonly_scope(self):
        before=export_model(self.m)
        with self.assertRaises(ValueError):p.review(self.m,NOW,source=p.LINKED)
        q=p.review(self.m,NOW,source=p.LINKED,epoch="a",confirmed=True)
        z=p.review(self.m,NOW,source=p.LINKED,epoch="b",confirmed=True)
        self.assertNotEqual(q["scope"],z["scope"]);self.assertEqual(export_model(self.m),before)
        self.assertIsNone(p.active(self.send(q),z))

    def test_danger_over_budget(self):
        r=p.review(self.m,NOW,p.HISTORY,HIST,budget=1000000)
        self.assertTrue(r["blocked"]);self.assertEqual(r["risk"],"優先處理")
        self.assertTrue(any("超過" in t["label"] for t in r["checks"]))

    def test_unknown_risk_no_green(self):
        r=p.review(demo_model(),NOW,source=p.LINKED,confirmed=True)
        self.assertTrue(r["blocked"]);self.assertIn(r["risk"],("待核對","優先處理"))

    def test_amount_validation(self):
        for value in (True,-1,1.5,float("nan"),float("inf"),1e10):
            with self.subTest(value=value),self.assertRaises(ValueError):p.review(self.m,NOW,budget=value)

    def test_send_requires_consent(self):
        for value in (False,1,"yes"):
            with self.assertRaises(ValueError):p.send_preview(p.empty(),self.r,NOW,value)

    def test_dedup_and_no_mutation(self):
        st=p.empty();new,created=p.send_preview(st,self.r,NOW,True)
        self.assertTrue(created);self.assertEqual(st,p.empty())
        result,created=p.send_preview(new,self.r,LATER,True)
        self.assertFalse(created);self.assertEqual(result,new);self.assertEqual(len(result["events"]),1)

    def test_stale_then_refresh(self):
        st=self.send();before=deepcopy(st)
        new=deepcopy(self.r);new["fingerprint"]="changed"
        raw,sig,_=p.reply_preview(p.active(st,self.r),"/已閱讀",NOW,eid())
        with self.assertRaisesRegex(ValueError,"失效"):p.receive(st,new,raw,sig,NOW,True)
        self.assertEqual(st,before)
        st,created=p.send_preview(st,new,NOW,True)
        self.assertTrue(created);self.assertEqual(p.active(st,new)["revision"],2)
        self.assertIsNone(p.active(st,self.r));self.assertEqual(p.monthly(st,new)["weeks"],1)
        with self.assertRaises(ValueError):p.receive(st,new,raw,sig,NOW,True)

    def test_changed_budget_changes_fingerprint(self):
        r=p.review(self.m,NOW,p.HISTORY,HIST,budget=50000)
        self.assertNotEqual(r["fingerprint"],self.h["fingerprint"])

    def test_signed_reply_and_terminal(self):
        st=self.reviewed();self.assertEqual(p.active(st,self.r)["status"],"reviewed")
        self.assertTrue(p.active(st,self.r)["blocked"])
        self.assertEqual(p.monthly(st,self.r)["reviewed"],1)
        with self.assertRaises(ValueError):self.reply(st,"/完成複核")

    def test_wrong_signature_and_permission(self):
        st=self.send();n=p.active(st,self.r)
        old=deepcopy(st)
        raw,sig,_=p.reply_preview(n,"/已閱讀",NOW,eid())
        with self.assertRaisesRegex(ValueError,"簽章"):p.receive(st,raw=raw,signature="bad",r=self.r,now=NOW,confirmed=True)
        for identity in ("group","partner"):
            with self.assertRaisesRegex(ValueError,"私聊"):self.reply(st,"/已閱讀",identity=identity)
        self.assertEqual(st,old)

    def test_replay_event_dedup(self):
        st=self.send();n=p.active(st,self.r)
        raw,sig,_=p.reply_preview(n,"/已閱讀",NOW,eid())
        first,yes=p.receive(st,self.r,raw,sig,NOW,True);self.assertTrue(yes)
        second,yes=p.receive(first,self.r,raw,sig,LATER,True)
        self.assertFalse(yes);self.assertEqual(first,second)

    def test_out_of_order(self):
        st=self.send()
        with self.assertRaises(ValueError):self.reply(st,"/完成複核")
        st,_=self.reply(st,"/待複核",now=LATER)
        raw,sig,_=p.reply_preview(p.active(st,self.r),"/已閱讀",NOW,eid())
        with self.assertRaisesRegex(ValueError,"早於上一筆"):p.receive(st,self.r,raw,sig,LATER,True)
        with self.assertRaises(ValueError):self.reply(st,"/已閱讀",now=NOW)

    def test_expired_event_and_week(self):
        st=self.send()
        raw,sig,_=p.reply_preview(p.active(st,self.r),"/已閱讀",NOW,eid())
        with self.assertRaisesRegex(ValueError,"時間"):p.receive(st,self.r,raw,sig,"2027-01-01T02:06:00Z",True)
        with self.assertRaisesRegex(ValueError,"本期"):p.send_preview(st,self.r,"2027-01-04T02:00:00Z",True)

    def test_skip_terminal(self):
        st,_=self.reply(self.send(),"/本次略過")
        self.assertEqual(p.active(st,self.r)["status"],"skip")
        self.assertEqual(p.monthly(st,self.r)["reviewed"],0)
        with self.assertRaises(ValueError):self.reply(st,"/已閱讀")

    def test_month_dedup_and_scope(self):
        st=self.reviewed(self.h)
        self.assertEqual(p.monthly(st,self.h)["reviewed"],1)
        self.assertEqual(p.monthly(st,self.r)["weeks"],0)
        r=deepcopy(self.h);r["fingerprint"]="new"
        self.assertEqual(p.monthly(st,r)["reviewed"],0)
        st,_=p.send_preview(st,r,NOW,True)
        self.assertEqual(p.monthly(st,r)["weeks"],1)

    def test_practice_record_only_explicit_history(self):
        with self.assertRaises(ValueError):p.record_practice(self.reviewed(),self.r,1000,True)
        with self.assertRaises(ValueError):p.record_practice(self.send(self.h),self.h,1000,True)
        st=self.reviewed(self.h)
        with self.assertRaises(ValueError):p.record_practice(st,self.h,60001,True)
        with self.assertRaises(ValueError):p.record_practice(st,self.h,1000,False)
        result,yes=p.record_practice(st,self.h,1000,True)
        self.assertTrue(yes);self.assertFalse(st["practice"])
        self.assertEqual(p.monthly(result,self.h)["practice"]["amount"],1000)
        duplicate,yes=p.record_practice(result,self.h,1000,True)
        self.assertFalse(yes);self.assertEqual(duplicate,result)
        with self.assertRaises(ValueError):p.record_practice(result,self.h,2000,True)

    def test_masked_card(self):
        card=p.card(self.r);data=str(l.flex(card))
        for token in ("SIM-OWNER","SIM-PARTNER","60000","NT$","fictional-test-key"):
            self.assertNotIn(token,data)
        self.assertIn("無交易",data);self.assertIn("NRS",data)
        sample=deepcopy(card);sample["title"]="<script>bad</script>"
        self.assertNotIn("<script>",ui.phone_html(sample))

class SavingsRecorder(Recorder):
    def radio(self,label,options,**kw):
        return self.widget(label,options[0],**kw)
    def download_button(self,label,data,file_name,mime,**kw):
        return super().download_button(label,data,file_name,mime,**kw)
    def success(self,*args,**kw):pass

class SavingsUI(unittest.TestCase):
    def run_ui(self,overrides=None,session=None):
        st=SavingsRecorder("",session,overrides)
        m=demo_model();before=export_model(m)
        with patch.object(p.j,"expected_decisions",return_value=[]):
            ui.render(m,DAY,"0",lambda x:st.metrics.extend(x),st=st,now=NOW)
        self.assertEqual(export_model(m),before)
        return st
    def test_default_waiting_ui(self):
        st=self.run_ui()
        self.assertEqual(len(st.sections),3)
        self.assertIn(("行情狀態","待封存／核對"),st.metrics)
        self.assertEqual(len(st.downloads),1)
        self.assertEqual(st.session_state["wo5_state"],p.empty())
    def test_history_ui(self):
        st=self.run_ui({"行情模式":p.HISTORY})
        self.assertIn(("行情狀態","歷史練習可讀"),st.metrics)
        self.assertTrue(any("歷史練習" in w for w in st.warnings))
    def test_linked_confirmation_gate(self):
        st=self.run_ui({"家庭檢核資料":p.LINKED})
        self.assertNotIn("wo5_state",st.session_state)
