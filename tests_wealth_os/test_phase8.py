"""Consent, advisor workflow, scenario-only operations and headless UI checks."""
import json
import unittest
from datetime import timedelta
from copy import deepcopy
from wealth_os import advisor_service as s, advisor_service_ui as ui
from wealth_os import membership as m, committee as c, governance as p, checkup, family_governance as gov
from test_dwz_render import Recorder

DAY="2027-01-01"
NOW=c.utc(DAY+"T02:00:00+00:00")
A1,A2=tuple(s.ADVISORS)
TRACK=s.SCOPES[1]
READ=s.SCOPES[0]


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.members=m.Sandbox(DAY)
        self.s=s.Sandbox(self.members)
        self.owner=self.members.sign_in("SIM-A-戶長",NOW,confirmed=True)
        self.b=self.members.sign_in("SIM-B-戶長",NOW,confirmed=True)
        self.spouse=self.members.sign_in("SIM-A-配偶",NOW,confirmed=True)
        self.child=self.members.sign_in("SIM-A-子女",NOW,confirmed=True)
        self.advisor=self.s.sign_in(A1,NOW,confirmed=True)
        self.other=self.s.sign_in(A2,NOW,confirmed=True)
        self.op=self.s.sign_in(s.OPERATOR,NOW,confirmed=True)

    def grant(self, token=None, advisor=A1, scope=TRACK, days=7, now=NOW, **kw):
        opts={"confirmed":True};opts.update(kw)
        return self.s.grant(token or self.owner,advisor,scope,days,now,**opts)

    def update(self,g,state=s.STATES[1],due="2027-01-02",rev=0,task="T1",token=None,now=NOW,**kw):
        opts={"confirmed":True};opts.update(kw)
        return self.s.update_task(token or self.advisor,g["tenant"],g["id"],task,rev,state,due,now,**opts)

    def reminder(self,g,token=None,task="T1",now=NOW,**kw):
        opts={"confirmed":True,"channel":"private"};opts.update(kw)
        return self.s.advisor_reminder(token or self.advisor,g["tenant"],g["id"],task,now,**opts)

    def bind_owner(self,token=None):
        token=token or self.owner
        ident=m.IDENTITIES[0];code=self.members.issue_binding(token,ident,NOW,confirmed=True)
        self.members.redeem_binding(token,ident,code,NOW,channel="private",confirmed=True)
        return ident

    def test_no_default_grants(self):
        self.assertEqual(self.s.advisor_cases(self.advisor,NOW),[])
        self.assertEqual(self.s.owner_cases(self.owner,NOW),[])
        self.assertEqual(self.s.advisor_cases(self.other,NOW),[])

    def test_bad_identity_and_consent(self):
        for who in ("SIM-A-戶長","random",None):
            with self.assertRaises(ValueError):self.s.sign_in(who,NOW,confirmed=True)
        for confirm in (False,1,"yes"):
            with self.assertRaises(ValueError):self.s.sign_in(A1,NOW,confirmed=confirm)
            with self.assertRaises(ValueError):self.grant(confirmed=confirm)

    def test_tokens_cannot_be_interchanged(self):
        with self.assertRaises(ValueError):self.s.advisor_cases(self.owner,NOW)
        with self.assertRaises(ValueError):self.s.owner_cases(self.advisor,NOW)
        with self.assertRaises(ValueError):self.s.whoami(self.op,NOW+timedelta(minutes=30))

    def test_relogin_and_logout_revoke_token(self):
        new=self.s.sign_in(A1,NOW,confirmed=True)
        with self.assertRaises(ValueError):self.s.advisor_cases(self.advisor,NOW)
        self.s.sign_out(new,NOW)
        with self.assertRaises(ValueError):self.s.advisor_cases(new,NOW)

    def test_only_owner_may_grant(self):
        for tok in (self.spouse,self.child,self.advisor,self.op):
            with self.assertRaises(ValueError):self.grant(tok)
        with self.assertRaises(ValueError):self.grant(target="SIM-B")
        with self.assertRaises(ValueError):self.grant(advisor=s.OPERATOR)

    def test_input_allowlist(self):
        for kw in (dict(days=True),dict(days=1),dict(days=31),dict(scope="原始帳本"),dict(advisor="實際姓名")):
            with self.subTest(kw=kw),self.assertRaises(ValueError):self.grant(**kw)

    def test_same_phase7_snapshot_minimum_projection(self):
        g=self.grant()
        orig=self.members.summary(self.owner,NOW)
        self.assertEqual(g["summary"]["snapshot"],orig["snapshot"])
        self.assertEqual(g["summary"]["counts"],orig["counts"])
        self.assertEqual(g["summary"]["topics"],orig["topics"])
        self.assertEqual(set(g["summary"]),{"family","as_of","quality","snapshot","counts","topics","checkup"})
        self.assertNotIn("headline",g["summary"])
        self.assertNotIn("68,000",json.dumps(g,ensure_ascii=False))
        self.assertEqual(len(g["tasks"]),3)
        report=checkup.build_checkup(gov.demo(DAY),DAY)
        self.assertEqual(g["summary"]["checkup"]["aspects"],[dict(name=q["name"],status=q["status_label"]) for q in report["sections"]])
        self.assertEqual(g["summary"]["checkup"]["assessed"],report["assessed"])
        self.assertEqual(set(g["summary"]["checkup"]),{"overall","assessed","aspects"})
        self.assertTrue(all(set(x)=={"name","status"} for x in g["summary"]["checkup"]["aspects"]))

    def test_checkup_owner_projection_permissions(self):
        for token in (self.spouse,self.child,self.advisor):
            with self.assertRaises(ValueError):self.members.advisor_checkup(token,NOW)
        with self.assertRaises(ValueError):self.members.advisor_checkup(self.owner,NOW,target="SIM-B")
        self.assertEqual(len(self.members.advisor_checkup(self.owner,NOW)["aspects"]),5)

    def test_cross_advisor_and_tenant_denied(self):
        g=self.grant()
        for tok,target in ((self.other,"SIM-A"),(self.advisor,"SIM-B"),(self.op,"SIM-A")):
            with self.assertRaises(ValueError):self.s.case(tok,target,g["id"],NOW)
        self.assertEqual(self.s.advisor_cases(self.other,NOW),[])
        with self.assertRaises(ValueError):self.s.owner_cases(self.b,NOW,target="SIM-A")

    def test_distinct_authorized_families(self):
        a=self.grant();b=self.grant(self.b,advisor=A2)
        self.assertNotEqual(a["summary"]["snapshot"],b["summary"]["snapshot"])
        self.assertEqual(b["summary"]["quality"],"資料尚待核對")
        self.assertEqual([x["tenant"] for x in self.s.advisor_cases(self.advisor,NOW)],["SIM-A"])
        self.assertEqual([x["tenant"] for x in self.s.advisor_cases(self.other,NOW)],["SIM-B"])

    def test_same_advisor_multiple_grants(self):
        a=self.grant();b=self.grant(self.b)
        self.assertEqual({x["tenant"] for x in self.s.advisor_cases(self.advisor,NOW)},{"SIM-A","SIM-B"})
        self.s.revoke(self.owner,A1,a["id"],NOW,confirmed=True)
        self.assertEqual([x["id"] for x in self.s.advisor_cases(self.advisor,NOW)],[b["id"]])

    def test_read_only_grant(self):
        g=self.grant(scope=READ)
        self.assertNotIn("tasks",g)
        with self.assertRaises(ValueError):self.update(g)
        with self.assertRaises(ValueError):self.reminder(g)

    def test_revoke_restricts_all_paths(self):
        g=self.grant();self.update(g)
        self.s.revoke(self.owner,A1,g["id"],NOW,confirmed=True)
        self.assertEqual(self.s.advisor_cases(self.advisor,NOW),[])
        self.assertEqual(self.s.owner_cases(self.owner,NOW),[])
        with self.assertRaises(ValueError):self.s.case(self.advisor,"SIM-A",g["id"],NOW)
        with self.assertRaises(ValueError):self.update(g,rev=1)
        with self.assertRaises(ValueError):self.reminder(g)
        self.assertFalse(any(x["tenant"]=="SIM-A" for x in self.s.advisor_audit(self.advisor,NOW)))
        self.assertTrue(any("撤銷" in x["event"] for x in self.s.owner_audit(self.owner,NOW)))

    def test_wrong_owner_cannot_revoke(self):
        g=self.grant()
        for t in (self.b,self.spouse,self.child):
            with self.assertRaises(ValueError):self.s.revoke(t,A1,g["id"],NOW,confirmed=True)
        with self.assertRaises(ValueError):self.s.revoke(self.owner,A1,g["id"],NOW,confirmed=1)
        self.assertEqual(self.s.advisor_cases(self.advisor,NOW)[0]["id"],g["id"])

    def test_grant_expiry_exact_and_removal(self):
        g=self.grant();self.update(g)
        before=NOW+timedelta(days=7,seconds=-1)
        token=self.s.sign_in(A1,before,confirmed=True)
        self.assertEqual(len(self.s.advisor_cases(token,before)),1)
        at=NOW+timedelta(days=7)
        self.assertEqual(self.s.advisor_cases(token,at),[])
        with self.assertRaises(ValueError):self.s.case(token,"SIM-A",g["id"],at)
        self.assertEqual(self.s._grants,{})

    def test_snapshot_not_live_and_grant_survives_owner_logout(self):
        g=self.grant()
        self.members.sign_out(self.owner,NOW)
        later=NOW+timedelta(days=1);advisor=self.s.sign_in(A1,later,confirmed=True)
        self.assertEqual(self.s.case(advisor,"SIM-A",g["id"],later)["summary"]["as_of"],DAY)

    def test_regrant_resets_and_invalidates_old_id(self):
        g=self.grant();self.update(g)
        newer=self.grant(scope=READ)
        self.assertNotEqual(g["id"],newer["id"])
        self.assertNotIn("tasks",newer)
        with self.assertRaises(ValueError):self.update(g,rev=1)
        with self.assertRaises(ValueError):self.s.revoke(self.owner,A1,g["id"],NOW,confirmed=True)
        self.assertEqual(self.s.advisor_cases(self.advisor,NOW)[0]["id"],newer["id"])

    def test_update_transitions_and_revision(self):
        g=self.grant()
        t=self.update(g)
        self.assertEqual((t["state"],t["revision"]),(s.STATES[1],1))
        with self.assertRaises(ValueError):self.update(g,state=s.STATES[3],due=None,rev=0)
        t=self.update(g,state=s.STATES[3],due=None,rev=1)
        self.assertEqual((t["state"],t["due"],t["revision"]),(s.STATES[3],"2027-01-02",2))
        t=self.update(g,state=s.STATES[0],due=None,rev=2)
        self.assertEqual((t["state"],t["due"],t["revision"]),(s.STATES[0],None,3))

    def test_invalid_update_date_state_and_confirmation(self):
        g=self.grant()
        for kw in (dict(due="2026-12-31"),dict(due="2027-01-08"),dict(due="20270102"),
                   dict(due=None),dict(state=s.STATES[3],due=None),dict(rev=True),
                   dict(task="not-a-task"),dict(token=self.other),dict(confirmed=False)):
            with self.subTest(kw=kw),self.assertRaises(ValueError):self.update(g,**kw)
        self.assertEqual(self.s.case(self.advisor,"SIM-A",g["id"],NOW)["tasks"][0]["revision"],0)

    def test_completion_does_not_change_risk_snapshot(self):
        g=self.grant();before=self.members.summary(self.owner,NOW)
        self.update(g)
        self.update(g,state=s.STATES[3],due=None,rev=1)
        self.assertEqual(self.members.summary(self.owner,NOW),before)
        self.assertEqual(self.s.case(self.advisor,"SIM-A",g["id"],NOW)["summary"],g["summary"])

    def test_operations_not_advisor_access_to_family(self):
        self.grant()
        for fn in (self.s.advisor_cases,self.s.advisor_audit):
            with self.assertRaises(ValueError):fn(self.op,NOW)
        with self.assertRaises(ValueError):self.s.economics(self.advisor,p.sample_economics(),NOW)

    def test_economics_matches_existing_engine(self):
        self.grant()
        x=p.sample_economics();r=self.s.economics(self.op,x,NOW);prior=p.economics(x)
        self.assertEqual(r["mrr"],65460);self.assertEqual(r["paid"],114)
        self.assertEqual(r["contribution"],50060)
        self.assertEqual(r["nrr"],prior["nrr"]);self.assertEqual(r["consult_revenue"],prior["consult_revenue"])
        self.assertFalse(r["actual"]);self.assertFalse(r["payment_enabled"]);self.assertFalse(r["launch_allowed"])
        self.assertNotIn("tenant",r)

    def test_economics_invalid_and_zero_denominators(self):
        x=p.sample_economics()
        with self.assertRaises(ValueError):self.s.economics(self.op,dict(x,trials=0),NOW)
        with self.assertRaises(ValueError):self.s.economics(self.op,dict(x,llm=-1),NOW)
        zero={k:False if type(v) is bool else 0 for k,v in x.items()}
        r=self.s.economics(self.op,zero,NOW)
        self.assertEqual(r["mrr"],0);self.assertIsNone(r["gm"])
        self.assertFalse(r["launch_allowed"])

    def test_incident_never_launches(self):
        r=self.s.economics(self.op,dict(p.sample_economics(),isolation_incident=True),NOW)
        self.assertIn("停止擴張",r["health"])
        self.assertFalse(r["launch_allowed"])

    def test_advisor_reminder_requires_schedule_and_private(self):
        g=self.grant()
        with self.assertRaises(ValueError):self.reminder(g)
        self.update(g)
        for kw in (dict(channel="group"),dict(confirmed=1),dict(token=self.other)):
            with self.assertRaises(ValueError):self.reminder(g,**kw)
        r=self.reminder(g)
        self.assertFalse(r["release"]);self.assertEqual(r["channel"],"private")
        self.assertNotIn("tenant",r);self.assertNotIn("identity",r)
        self.assertNotIn(g["tasks"][0]["label"],json.dumps(r,ensure_ascii=False))

    def test_owner_reminder_requires_binding(self):
        g=self.grant();self.update(g)
        def preview(**kw):
            opts=dict(channel="private",confirmed=True);opts.update(kw)
            return self.s.owner_reminder(self.owner,A1,g["id"],"T1",NOW,**opts)
        with self.assertRaises(ValueError):preview()
        identity=self.bind_owner()
        r=preview()
        self.assertEqual(r,self.reminder(g))
        self.assertNotIn(identity,json.dumps(r))
        with self.assertRaises(ValueError):preview(channel="group")
        self.members.unlink(self.owner,NOW,confirmed=True)
        with self.assertRaises(ValueError):preview()

    def test_after_revoke_owner_line_preview_denied(self):
        g=self.grant();self.update(g);self.bind_owner()
        self.s.revoke(self.owner,A1,g["id"],NOW,confirmed=True)
        with self.assertRaises(ValueError):self.s.owner_reminder(self.owner,A1,g["id"],"T1",NOW,channel="private",confirmed=True)

    def test_expired_due_no_draft(self):
        g=self.grant();self.update(g,due=DAY)
        later=NOW+timedelta(days=1);t=self.s.sign_in(A1,later,confirmed=True)
        with self.assertRaises(ValueError):self.reminder(g,token=t,now=later)

    def test_return_values_cannot_mutate_state(self):
        g=self.grant();g["summary"]["topics"].clear();g["tasks"][0]["state"]="edited"
        reread=self.s.advisor_cases(self.advisor,NOW)[0]
        self.assertTrue(reread["summary"]["topics"]);self.assertEqual(reread["tasks"][0]["state"],s.STATES[0])
        self.update(reread)
        a=self.s.owner_audit(self.owner,NOW);a.clear()
        self.assertTrue(self.s.owner_audit(self.owner,NOW))


class RenderRecorder(Recorder):
    def radio(self,label,options,index=0,**kwargs):return self.widget(label,options[index],**kwargs)
    def success(self,*args,**kwargs):pass
    def progress(self,value,**kwargs):assert 0<=value<=1


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.m=m.Sandbox(DAY);self.s=s.Sandbox(self.m)
        self.owner=self.m.sign_in("SIM-A-戶長",NOW,confirmed=True)

    def render(self,mode=ui.OWNER,member_token=None,work_token=None,overrides=None):
        state={"member7_service":self.m,"advisor8_service":self.s}
        if member_token:state["member7_token"]=member_token
        if work_token:state["advisor8_token"]=work_token
        rec=RenderRecorder(None,state,{"這次想做什麼？":mode,**(overrides or {})})
        ui.render(DAY,lambda cards:rec.metrics.extend(cards),st=rec,now=NOW)
        return rec

    def test_owner_needs_phase7_session(self):
        rec=self.render()
        self.assertIn("1. 由家庭決定分享哪些資料",rec.sections)
        self.assertNotIn("新增／更新一筆虛構授權",rec.sections)

    def test_owner_grant_screen(self):
        rec=self.render(member_token=self.owner)
        self.assertIn("新增／更新一筆虛構授權",rec.sections)
        self.assertFalse(rec.warnings)

    def test_owner_active_grant_and_scheduled_reminder(self):
        g=self.s.grant(self.owner,A1,TRACK,7,NOW,confirmed=True)
        adv=self.s.sign_in(A1,NOW,confirmed=True)
        self.s.update_task(adv,"SIM-A",g["id"],"T1",0,s.STATES[1],DAY,NOW,confirmed=True)
        rec=self.render(member_token=self.owner)
        self.assertIn("目前有效的授權",rec.sections)
        self.assertEqual(len(rec.warnings),1)
        self.assertIn("重新授權",rec.warnings[0])

    def test_workstation_login(self):
        rec=self.render(ui.WORK)
        self.assertIn("選擇示範工作身分",rec.sections)

    def test_empty_then_authorized_queue(self):
        adv=self.s.sign_in(A1,NOW,confirmed=True)
        rec=self.render(ui.WORK,work_token=adv)
        self.assertEqual(dict(rec.metrics)["有效授權家庭"],"0")
        self.s.grant(self.owner,A1,TRACK,7,NOW,confirmed=True)
        rec=self.render(ui.WORK,work_token=adv)
        self.assertEqual(dict(rec.metrics)["有效授權家庭"],"1")
        self.assertIn("安排下一次服務",rec.sections)
        self.assertFalse(rec.warnings)

    def test_read_only_ui_no_task_editor(self):
        adv=self.s.sign_in(A1,NOW,confirmed=True)
        self.s.grant(self.owner,A1,READ,7,NOW,confirmed=True)
        rec=self.render(ui.WORK,work_token=adv)
        self.assertNotIn("安排下一次服務",rec.sections)
        self.assertFalse(rec.warnings)

    def test_operations_default_and_invalid(self):
        op=self.s.sign_in(s.OPERATOR,NOW,confirmed=True)
        rec=self.render(ui.WORK,work_token=op)
        self.assertIn("3. SaaS 營運情境試算",rec.sections)
        self.assertEqual(dict(rec.metrics)["情境月經常性收入"],"NT$ 65,460")
        rec=self.render(ui.WORK,work_token=op,overrides={"試用（戶／件）":0})
        self.assertTrue(rec.warnings)
        self.assertFalse(rec.metrics)


if __name__=="__main__":
    unittest.main()
