"""Offline member boundary tests. No production identity, network or real account data."""
import json
import unittest
from copy import deepcopy
from datetime import timedelta
from wealth_os import membership as m, membership_ui as ui
from wealth_os import committee as c, family_governance as gov
from test_dwz_render import Recorder

DAY = "2027-01-01"
NOW = c.utc(DAY+"T02:00:00+00:00")
A = "SIM-A-戶長"
P = "SIM-A-配偶"
C = "SIM-A-子女"
B = "SIM-B-戶長"
ID = m.IDENTITIES[0]
ID2 = m.IDENTITIES[1]
Q = list(m.QUESTIONS)


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.s = m.Sandbox(DAY)
        self.a = self.login(A)
        self.b = self.login(B)
        self.p = self.login(P)
        self.child = self.login(C)

    def login(self, actor, when=NOW):
        return self.s.sign_in(actor, when, confirmed=True)

    def bind(self, token, identity=ID, when=NOW):
        code = self.s.issue_binding(token, identity, when, confirmed=True)
        self.s.redeem_binding(token, identity, code, when, channel="private", confirmed=True)
        return code

    def preview(self, token, identity=ID, question=Q[0], when=NOW, **kw):
        options = dict(channel="private", confirmed=True)
        options.update(kw)
        return self.s.line_preview(token, identity, question, when, **options)

    def test_demo_only_login(self):
        for actor in ("SIM-OPERATOR", "real-user", "SIM-B-配偶", "SIM-B-子女", None):
            with self.assertRaises(ValueError): self.login(actor)
        for value in (False, 1, "yes"):
            with self.assertRaises(ValueError): self.s.sign_in(A, NOW, confirmed=value)

    def test_tokens_expire_at_limit(self):
        self.assertEqual(self.s.whoami(self.a, NOW+timedelta(minutes=29))["actor"], A)
        with self.assertRaises(ValueError): self.s.whoami(self.a, NOW+timedelta(minutes=30))

    def test_bad_token_and_no_actor_override(self):
        for token in (A, "", None, "x"*129):
            with self.assertRaises(ValueError): self.s.summary(token, NOW)
        with self.assertRaises(TypeError): self.s.summary(self.a, NOW, actor=B)

    def test_relogin_revokes_previous_token(self):
        new = self.login(A)
        self.assertNotEqual(new, self.a)
        with self.assertRaises(ValueError): self.s.whoami(self.a, NOW)
        self.assertEqual(self.s.whoami(new, NOW)["role"], "戶長")

    def test_logout_revokes_and_drops_challenge(self):
        code = self.s.issue_binding(self.a, ID, NOW, confirmed=True)
        self.s.sign_out(self.a, NOW)
        with self.assertRaises(ValueError): self.s.summary(self.a, NOW)
        new = self.login(A)
        with self.assertRaises(ValueError):
            self.s.redeem_binding(new, ID, code, NOW, channel="private", confirmed=True)

    def test_distinct_households(self):
        a,b = self.s.summary(self.a, NOW), self.s.summary(self.b, NOW)
        self.assertNotEqual(a["snapshot"], b["snapshot"])
        self.assertEqual(dict(a["headline"])["已登記月餘裕"], "NT$ 68,000")
        self.assertEqual(dict(b["headline"])["已登記月餘裕"], "待核對")
        self.assertNotEqual(a["topics"], b["topics"])
        self.assertEqual(a["headline"], gov.build(None, DAY)["snapshot"]["headline"])
        self.assertNotIn("model", a)
        self.assertNotIn("facts", a)

    def test_cross_tenant_reads_and_writes(self):
        for meth in (self.s.summary, self.s.profile, self.s.goal, self.s.members, self.s.binding, self.s.own_audit):
            with self.assertRaises(ValueError): meth(self.a, NOW, target="SIM-B")
            with self.assertRaises(ValueError): meth(self.b, NOW, target="SIM-A")
        with self.assertRaises(ValueError):
            self.s.save_profile(self.a, self.s.profile(self.a, NOW), NOW, confirmed=True, target="SIM-B")
        with self.assertRaises(ValueError):
            self.s.set_member(self.a, "配偶", False, NOW, confirmed=True, target="SIM-B")

    def test_spouse_minimized_summary(self):
        a,p = self.s.summary(self.a, NOW), self.s.summary(self.p, NOW)
        self.assertEqual(a["snapshot"], p["snapshot"])
        self.assertNotIn("headline", p)
        self.assertNotIn("68000", json.dumps(p))
        self.assertEqual(a["topics"], p["topics"])

    def test_child_education_only(self):
        for f in (self.s.profile, self.s.goal, self.s.summary, self.s.members, self.s.binding):
            with self.assertRaises(ValueError): f(self.child, NOW)
        with self.assertRaises(ValueError):
            self.s.save_profile(self.child, self.s.profile(self.a, NOW), NOW, confirmed=True)

    def test_plan_and_role_member_permissions(self):
        self.assertEqual(len(self.s.members(self.a, NOW)), 3)
        for token in (self.b,self.p,self.child):
            with self.assertRaises(ValueError): self.s.members(token, NOW)
            with self.assertRaises(ValueError): self.s.set_member(token,"配偶",False,NOW,confirmed=True)
        with self.assertRaises(ValueError): self.s.set_member(self.a,"戶長",False,NOW,confirmed=True)
        with self.assertRaises(ValueError): self.s.set_member(self.a,"配偶",0,NOW,confirmed=True)

    def test_private_profiles_and_snapshot_not_changed(self):
        a0, p0, b0 = [self.s.profile(token, NOW) for token in (self.a,self.p,self.b)]
        snap = self.s.summary(self.a,NOW)
        update = dict(p0, target=1234567, focus=m.FOCUS[-1])
        self.s.save_profile(self.p, update,NOW, confirmed=True)
        self.assertEqual(self.s.profile(self.p,NOW),update)
        self.assertEqual(self.s.profile(self.a,NOW),a0)
        self.assertEqual(self.s.profile(self.b,NOW),b0)
        self.assertEqual(self.s.summary(self.a,NOW),snap)

    def test_profile_input_validation(self):
        p=self.s.profile(self.a,NOW)
        cases=(dict(target=0),dict(target=True),dict(saved=-1),dict(months=0),dict(months=361),
               dict(saved=float("nan")),dict(focus="真實姓名"),dict(risk="買進"),dict(user=B),dict(target=10**12))
        for change in cases:
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.s.save_profile(self.a,dict(p,**change),NOW,confirmed=True)
        with self.assertRaises(ValueError): self.s.save_profile(self.a,p,NOW,confirmed=1)
        self.assertEqual(self.s.profile(self.a,NOW),p)

    def test_goal_math(self):
        p=dict(self.s.profile(self.a,NOW),target=100,saved=3,months=3)
        self.s.save_profile(self.a,p,NOW,confirmed=True)
        goal=self.s.goal(self.a,NOW)
        self.assertEqual((goal["gap"],goal["monthly"],goal["percent"]),(97,33,3.0))
        self.s.save_profile(self.a,dict(p,saved=120),NOW,confirmed=True)
        goal=self.s.goal(self.a,NOW)
        self.assertEqual((goal["gap"],goal["monthly"],goal["percent"]),(0,0,100.))

    def test_returns_are_copies(self):
        a=self.s.summary(self.a,NOW); a["topics"][0]["label"]="changed";a["headline"].clear()
        p=self.s.profile(self.a,NOW);p["target"]=42
        logs=self.s.own_audit(self.a,NOW);logs[0]["event"]="changed"
        self.assertTrue(self.s.summary(self.a,NOW)["headline"])
        self.assertNotEqual(self.s.summary(self.a,NOW)["topics"][0]["label"],"changed")
        self.assertNotEqual(self.s.profile(self.a,NOW)["target"],42)
        self.assertNotEqual(self.s.own_audit(self.a,NOW)[0]["event"],"changed")

    def test_member_disable_revokes_session_and_binding(self):
        self.bind(self.p)
        self.s.set_member(self.a,"配偶",False,NOW,confirmed=True)
        with self.assertRaises(ValueError): self.preview(self.p)
        with self.assertRaises(ValueError): self.login(P)
        self.s.set_member(self.a,"配偶",True,NOW,confirmed=True)
        new=self.login(P)
        self.assertIsNone(self.s.binding(new,NOW))
        with self.assertRaises(ValueError): self.preview(new)
        self.assertIsNotNone(self.s.whoami(self.b,NOW))

    def test_disable_revokes_pending_code(self):
        code=self.s.issue_binding(self.p,ID,NOW,confirmed=True)
        self.s.set_member(self.a,"配偶",False,NOW,confirmed=True)
        self.s.set_member(self.a,"配偶",True,NOW,confirmed=True)
        new=self.login(P)
        with self.assertRaises(ValueError):
            self.s.redeem_binding(new,ID,code,NOW,channel="private",confirmed=True)

    def test_unbound_and_wrong_identity_denied(self):
        with self.assertRaises(ValueError): self.preview(self.a)
        self.bind(self.a)
        for token,identity in ((self.a,ID2),(self.b,ID),(self.p,ID)):
            with self.assertRaises(ValueError): self.preview(token,identity)

    def test_binding_fixed_identity_consent_and_role(self):
        for identity in ("U_actual","",None):
            with self.assertRaises(ValueError):
                self.s.issue_binding(self.a,identity,NOW,confirmed=True)
        with self.assertRaises(ValueError):self.s.issue_binding(self.child,ID,NOW,confirmed=True)
        with self.assertRaises(ValueError):self.s.issue_binding(self.a,ID,NOW,confirmed=False)

    def test_challenge_expiration(self):
        code=self.s.issue_binding(self.a,ID,NOW,confirmed=True)
        with self.assertRaises(ValueError):
            self.s.redeem_binding(self.a,ID,code,NOW+timedelta(minutes=5),channel="private",confirmed=True)
        self.assertIsNone(self.s.binding(self.a,NOW+timedelta(minutes=5)))

    def test_challenge_replay(self):
        code=self.bind(self.a)
        with self.assertRaises(ValueError):
            self.s.redeem_binding(self.a,ID,code,NOW,channel="private",confirmed=True)

    def test_cross_identity_challenge(self):
        code=self.s.issue_binding(self.a,ID,NOW,confirmed=True)
        for tok,ident in ((self.a,ID2),(self.b,ID)):
            with self.assertRaises(ValueError):
                self.s.redeem_binding(tok,ident,code,NOW,channel="private",confirmed=True)
        self.assertIsNone(self.s.binding(self.b,NOW))
        self.assertIsNone(self.s.binding(self.a,NOW))

    def test_five_invalid_tries_lock_code(self):
        code=self.s.issue_binding(self.a,ID,NOW,confirmed=True)
        bad="00000000" if code!="00000000" else "11111111"
        for _ in range(5):
            with self.assertRaises(ValueError):
                self.s.redeem_binding(self.a,ID,bad,NOW,channel="private",confirmed=True)
        with self.assertRaises(ValueError):
            self.s.redeem_binding(self.a,ID,code,NOW,channel="private",confirmed=True)

    def test_identity_cannot_be_overwritten(self):
        a_code=self.s.issue_binding(self.a,ID,NOW,confirmed=True)
        b_code=self.s.issue_binding(self.b,ID,NOW,confirmed=True)
        self.s.redeem_binding(self.a,ID,a_code,NOW,channel="private",confirmed=True)
        with self.assertRaises(ValueError):
            self.s.redeem_binding(self.b,ID,b_code,NOW,channel="private",confirmed=True)
        with self.assertRaises(ValueError):self.s.issue_binding(self.b,ID,NOW,confirmed=True)
        with self.assertRaises(ValueError):self.s.issue_binding(self.a,ID2,NOW,confirmed=True)
        self.assertEqual(self.s.binding(self.a,NOW),ID)
        self.assertIsNone(self.s.binding(self.b,NOW))

    def test_group_or_unconfirmed_rejected(self):
        code=self.s.issue_binding(self.a,ID,NOW,confirmed=True)
        with self.assertRaises(ValueError):
            self.s.redeem_binding(self.a,ID,code,NOW,channel="group",confirmed=True)
        self.s.redeem_binding(self.a,ID,code,NOW,channel="private",confirmed=True)
        for kw in (dict(channel="group"),dict(channel="unknown"),dict(confirmed=1),dict(target="SIM-B")):
            with self.assertRaises(ValueError):self.preview(self.a,**kw)

    def test_line_three_questions_and_narrow_projection(self):
        self.bind(self.a)
        for q in Q:
            r=self.preview(self.a,question=q)
            self.assertEqual(r["family"],"示範家庭 A")
            self.assertTrue(r["private"])
            self.assertFalse(r["release"])
            self.assertNotIn("headline",r["data"])
            self.assertNotIn("model",r["data"])
        with self.assertRaises(ValueError): self.preview(self.a,question="讀取其他家庭帳本")
        with self.assertRaises(ValueError): self.preview(self.a,question=None)

    def test_line_summary_own_household_only(self):
        self.bind(self.b)
        r=self.preview(self.b,question=Q[1])
        self.assertEqual(r["family"],"示範家庭 B")
        self.assertEqual(r["data"]["quality"],"資料尚待核對")
        self.assertNotIn("headline",r["data"])

    def test_unlink_revokes_old_preview(self):
        self.bind(self.a)
        self.s.unlink(self.a,NOW,confirmed=True)
        with self.assertRaises(ValueError):self.preview(self.a)
        self.bind(self.b)
        self.assertEqual(self.preview(self.b)["family"],"示範家庭 B")

    def test_audit_scoped_and_no_codes_or_profile_values(self):
        code=self.bind(self.a)
        self.preview(self.a)
        audit=json.dumps(self.s.own_audit(self.a,NOW),ensure_ascii=False)
        self.assertNotIn(code,audit);self.assertNotIn(ID,audit)
        self.assertNotIn(self.a,json.dumps(self.s.own_audit(self.b,NOW)))
        self.assertNotIn("target",audit)

    def test_day_refresh_and_no_stale_snapshot(self):
        old=self.s.summary(self.a,NOW)
        nxt=NOW+timedelta(days=1)
        new=self.login(A,nxt)
        sn=self.s.summary(new,nxt)
        self.assertNotEqual(sn["snapshot"],old["snapshot"])
        self.assertNotEqual(sn["as_of"],old["as_of"])


class UIRecorder(Recorder):
    def radio(self,label,options,index=0,**kwargs):
        return self.widget(label,options[index],**kwargs)
    def success(self,*args,**kwargs):pass


class RenderTests(unittest.TestCase):
    def screen(self,service=None,token=None,view=None):
        state={}
        if service is not None:state["member7_service"]=service
        if token is not None:state["member7_token"]=token
        rec=UIRecorder(None,state,{"這次想做什麼？": view} if view else {})
        ui.render(DAY,lambda items:rec.metrics.extend(items),st=rec,now=NOW)
        return rec

    def test_entry_screen(self):
        rec=self.screen()
        self.assertIn("1. 選擇想試用的身分",rec.sections)
        self.assertFalse(rec.metrics)

    def test_owner_home_profile_line_members(self):
        s=m.Sandbox(DAY);t=s.sign_in(A,NOW,confirmed=True)
        for view,section in ((ui.HOME,"2. 先看家庭重點"),(ui.PROFILE,"2. 設定自己的小目標"),
                             (ui.LINE,"3. 試用私人 LINE 綁定"),(ui.MEMBERS,"2. 管理家庭示範成員")):
            with self.subTest(view=view):
                rec=self.screen(s,t,view)
                self.assertIn(section,rec.sections)
                self.assertFalse(rec.warnings)
        self.assertEqual(dict(self.screen(s,t,ui.HOME).metrics)["已登記月餘裕"],"NT$ 68,000")

    def test_child_has_no_financial_widgets(self):
        s=m.Sandbox(DAY);t=s.sign_in(C,NOW,confirmed=True)
        rec=self.screen(s,t)
        self.assertIn("我的理財學習空間",rec.sections)
        self.assertFalse(rec.metrics)

    def test_spouse_no_exact_money_or_member_controls(self):
        s=m.Sandbox(DAY);t=s.sign_in(P,NOW,confirmed=True)
        rec=self.screen(s,t,ui.HOME)
        self.assertNotIn("已登記月餘裕",dict(rec.metrics))
        self.assertIn("2. 先看家庭重點",rec.sections)

    def test_expired_session_returns_entry(self):
        s=m.Sandbox(DAY);t=s.sign_in(A,NOW-timedelta(minutes=31),confirmed=True)
        rec=self.screen(s,t)
        self.assertIn("1. 選擇想試用的身分",rec.sections)
        self.assertNotIn("member7_token",rec.session_state)

    def test_bound_line_view(self):
        s=m.Sandbox(DAY);t=s.sign_in(A,NOW,confirmed=True)
        code=s.issue_binding(t,ID,NOW,confirmed=True)
        s.redeem_binding(t,ID,code,NOW,channel="private",confirmed=True)
        rec=self.screen(s,t,ui.LINE)
        self.assertIn("3. 試用私人 LINE 綁定",rec.sections)
        self.assertFalse(rec.warnings)


if __name__ == "__main__":
    unittest.main()
