import unittest,json
from copy import deepcopy
from datetime import timedelta
from wealth_os import line_hub as l,committee as c
from wealth_os.ledger import base_model,export_model,import_model
AT="2026-12-28T00:30:00+00:00" # Monday 08:30 Taipei
DAY="2026-12-28"
def plus(t,h):return c.utc(t)+timedelta(hours=h)
class Hub(unittest.TestCase):
    def setUp(self):self.m=c.demo(DAY,AT);self.z=l.snapshot(self.m,DAY)
    def simulate(self,m,events,t):return l.process(m,events,t,confirmed=True)
    def test_score_boundaries(self):
        self.assertEqual(l.score(85,85,85),85)
        self.assertEqual(l.classify("MARKET",85,85,85),0)
        self.assertEqual(l.classify("MARKET",60,60,60),1)
        self.assertEqual(l.classify("MARKET",59,59,59),-1)
        self.assertEqual(l.classify("WEEKLY",20,20,20),2)
        with self.assertRaises(ValueError):l.score(True,30,40)
    def test_sources_and_snapshot_readonly(self):
        old=deepcopy(self.m);ev=l.sources(self.m,AT)
        self.assertEqual({e["code"] for e in ev},{"PLEDGE","RUNWAY"})
        self.assertTrue(all(e["priority"]==-1 for e in ev))
        self.assertEqual(self.z["weakest"],300);self.assertEqual(self.m,old)
        e=l.sources(base_model(DAY),AT)
        self.assertIn("REVIEW",[x["code"] for x in e]);self.assertNotIn("PLEDGE",[x["code"] for x in e])
    def test_p0_only_owner_bypass(self):
        late=plus(AT,15);p=l.config();p["cap"]=0;p["enabled"]["PLEDGE"]=False
        m=l.save_config(self.m,p,True)
        n=self.simulate(m,[l.event("PLEDGE",late,100,100,90,3,"manual")],late);s=l.state(n)
        self.assertEqual(s["messages"][0]["audience"],l.OWNER)
        self.assertEqual(s["messages"][0]["priority"],0)
        self.assertIn("手動示範",s["messages"][0]["card"]["topics"][0])
        self.assertTrue(l.is_quiet(p,late))
    def test_p0_unbound_pending(self):
        p=l.config();p["owner"]=False;m=l.save_config(self.m,p,True)
        n=self.simulate(m,[l.event("CRO_VETO",AT,100,100,90,3)],AT);s=l.state(n)
        self.assertFalse(s["messages"]);self.assertEqual(s["events"][0]["status"],"未綁定")
    def test_cooldown_and_crossing(self):
        e=lambda t,tier,a:l.event("MARKET",t,a,a,a,tier)
        m=self.simulate(self.m,[e(AT,2,70)],AT)
        t=plus(AT,1);m=self.simulate(m,[e(t,2,70)],t)
        self.assertEqual(l.state(m)["events"][-1]["status"],"已降噪")
        t=plus(AT,2);m=self.simulate(m,[e(t,3,90)],t)
        self.assertEqual([x["priority"] for x in l.state(m)["messages"]],[1,0])
        t=plus(AT,3);m=self.simulate(m,[e(t,3,90)],t)
        self.assertEqual(len(l.state(m)["messages"]),2)
    def test_same_event_replay(self):
        e=l.event("MARKET",AT,90,90,90,3)
        n=self.simulate(self.m,[e],AT);n=self.simulate(n,[e],AT)
        self.assertEqual(len(l.state(n)["events"]),1);self.assertEqual(len(l.state(n)["messages"]),1)
    def test_recovery_cancels_queued_stale(self):
        t=plus(AT,1);m=self.simulate(self.m,[l.event("MARKET",t,70,70,70,2)],t)
        self.assertEqual(l.state(m)["events"][0]["status"],"待排程")
        t=plus(t,1);m=self.simulate(m,[l.event("MARKET",t,70,70,70,2)],t)
        t=plus(t,1);m=self.simulate(m,[l.event("MARKET",t,10,10,10,1)],t)
        self.assertTrue(all(x["status"]=="已降噪" for x in l.state(m)["events"]))
        m=self.simulate(m,[],plus(AT,24));self.assertFalse(l.state(m)["messages"])
    def test_p1_batch_and_due(self):
        t=plus(AT,-1)
        ev=[l.event(k,t,65,65,65,1) for k in ("DCA","ROTATE")]
        m=self.simulate(self.m,ev,t);self.assertFalse(l.state(m)["messages"])
        m=self.simulate(m,[],AT)
        self.assertEqual(len(l.state(m)["messages"]),1);self.assertEqual(len(l.state(m)["messages"][0]["events"]),2)
    def test_cap_and_week_reset(self):
        p=l.config();p["cap"]=3;m=l.save_config(self.m,p,True)
        for i in range(4):
            t=plus(AT,24*i);m=self.simulate(m,[l.event("BILL",t,70,70,70,1,"sample"+str(i))],t)
        self.assertEqual(l.stats(m,t)["non_p0"],3);self.assertEqual(l.state(m)["events"][-1]["status"],"本週額度暫緩")
        t=plus(AT,7*24);m=self.simulate(m,[],t);self.assertEqual(l.stats(m,t)["non_p0"],1)
    def test_quiet_nonp0_and_release(self):
        t=plus(AT,15)
        # Due during morning but process at late night -> queued.
        n=self.simulate(self.m,[l.event("BILL",AT,70,70,70,1)],t)
        self.assertEqual(l.state(n)["events"][0]["status"],"免打擾暫緩")
        n=self.simulate(n,[],plus(AT,24));self.assertEqual(len(l.state(n)["messages"]),1)
    def test_p2_sunday_and_mask(self):
        t="2027-01-03T11:00:00+00:00";n=self.simulate(self.m,[l.event("WEEKLY",t,40,40,40,1)],t)
        self.assertFalse(l.state(n)["messages"])
        n=self.simulate(n,[],plus(t,1));x=l.state(n)["messages"][0]
        self.assertEqual(x["audience"],l.GROUP)
        self.assertNotIn("NT$",json.dumps(x["card"],ensure_ascii=False));self.assertFalse(any("現金" in r[0] for r in x["card"]["rows"]))
    def test_config_and_ledger_isolation(self):
        before=deepcopy(self.m);p=l.config();p["cap"]=4
        with self.assertRaises(ValueError):l.save_config(self.m,p,True)
        n=self.simulate(self.m,[l.event("MARKET",AT,90,90,90,3)],AT)
        self.assertEqual({k:v for k,v in n.items() if k not in ("line_plan","audit")},{k:v for k,v in before.items() if k not in ("line_plan","audit")})
        self.assertEqual(import_model(export_model(n)),n)
        x=deepcopy(n);x["line_plan"]["messages"][0]["audience"]=l.GROUP
        with self.assertRaises(ValueError):l.validate_line(x)
    def test_webhook_hmac_dedup_and_permissions(self):
        raw,sign,secret=l.signed_preview("/總覽",l.OWNER,l.OWNER,AT,"SIM-x")
        self.assertTrue(l.verify_signature(raw,sign,secret));self.assertFalse(l.verify_signature(raw+b" ",sign,secret))
        with self.assertRaises(ValueError):l.receive(self.m,raw,"bad",secret,AT,True)
        n,r,st=l.receive(self.m,raw,sign,secret,AT,True);self.assertEqual(st,"模擬回覆")
        nn,r,st=l.receive(n,raw,sign,secret,AT,True);self.assertEqual(nn,n);self.assertEqual(st,"重複事件")
        raw,sign,secret=l.signed_preview("/理賠",l.PARTNER,l.GROUP,AT,"SIM-y")
        n,r,st=l.receive(n,raw,sign,secret,AT,True);self.assertIsNone(r)
        raw,sign,secret=l.signed_preview("/總覽","SIM-UNKNOWN",l.GROUP,AT,"SIM-z")
        n,r,st=l.receive(n,raw,sign,secret,AT,True);self.assertIsNone(r)
    def test_group_preview_safe_and_no_raw_text(self):
        raw,sign,secret=l.signed_preview("/模擬 12345688 不應存入日誌",l.PARTNER,l.GROUP,AT,"SIM-ab")
        n,r,st=l.receive(self.m,raw,sign,secret,AT,True);self.assertEqual(st,"模擬回覆")
        self.assertNotIn("NT$",json.dumps(r,ensure_ascii=False));self.assertNotIn("12345688",json.dumps(l.state(n),ensure_ascii=False))
        self.assertNotIn("不應存入日誌",json.dumps(l.state(n),ensure_ascii=False))
        self.assertTrue(l.flex(r)["contents"]["type"]=="bubble")
    def test_committee_preview_no_meeting(self):
        raw,sign,secret=l.signed_preview("/問委員會 1500000 跨模組",l.OWNER,l.OWNER,AT,"SIM-ac")
        n,r,st=l.receive(self.m,raw,sign,secret,AT,True)
        self.assertEqual(r["title"],"投資委員會情境預覽");self.assertEqual(c.state(n),c.state(self.m))
    def test_ocr_human_gate(self):
        n=l.ocr_draft(self.m,"claim",{"類別":95,"日期":92,"金額":89},AT,confirmed=True);x=l.state(n)["drafts"][0]
        self.assertEqual(x["status"],"待修正")
        with self.assertRaises(ValueError):l.review_draft(n,x["id"],"確認",AT,confirmed=True)
        n=l.review_draft(n,x["id"],"修正",AT,confirmed=True)
        n=l.review_draft(n,x["id"],"確認",AT,confirmed=True)
        self.assertEqual(l.state(n)["drafts"][0]["status"],"已人工確認（未入帳）")
        self.assertEqual(n["events"],self.m["events"]);self.assertEqual(n["insurance_plan"],self.m["insurance_plan"])
        with self.assertRaises(ValueError):l.review_draft(n,x["id"],"確認",AT,confirmed=True)
    def test_high_confidence_still_pending(self):
        n=l.ocr_draft(self.m,"expense",{"類別":90,"日期":90,"金額":95},AT,confirmed=True);self.assertEqual(l.state(n)["drafts"][0]["status"],"待人工確認")
        with self.assertRaises(ValueError):l.ocr_draft(n,"expense",{"類別":90,"日期":90,"金額":95},AT,user=l.PARTNER,channel=l.GROUP,confirmed=True)
    def test_clock_and_no_future(self):
        n=self.simulate(self.m,[],AT)
        with self.assertRaises(ValueError):self.simulate(n,[],plus(AT,-1))
        with self.assertRaises(ValueError):self.simulate(n,[l.event("WEEKLY",plus(AT,1),50,50,50,1)],AT)
