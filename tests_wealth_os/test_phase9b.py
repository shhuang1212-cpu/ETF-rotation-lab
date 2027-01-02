import ast
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import time,unittest
from wealth_os.family_cloud import *
from wealth_os.family_cloud_ui import render,PREFIX,LOGIN,BINDING,SELECTED,DRAFT,STALE
from contextlib import nullcontext
from wealth_os.cloud_store import Login,Conflict

ROOT=Path(__file__).resolve().parents[1]
A="00000000-0000-4000-8000-000000000001"
B="00000000-0000-4000-8000-000000000002"
C="00000000-0000-4000-8000-000000000003"
KEY="sb_publishable_123456789012345678901234"
URL="https://test-project.supabase.co"
DAY=date(2027,1,1)
VALUES=dict(cash=500000,investments=200000,other_assets=1000000,debt=800000,
            monthly_income=90000,monthly_expenses=30000,monthly_debt=20000,monthly_reserve=10000)

class ClientTests(unittest.TestCase):
    def setUp(self):
        self.transport=Mock();self.store=FamilyStore(URL,KEY,self.transport)
        self.login=Login(A,"mock-token",time.time()+3600)
    def test_modes_fail_closed(self):
        self.assertEqual(config_mode({},{}),"demo")
        self.assertEqual(config_mode({},{"enabled":True}),"legacy")
        cfg={"enabled":True,"test_only":True,"url":URL,"publishable_key":KEY}
        self.assertEqual(config_mode(cfg,{}),"family")
        for f,l in [(cfg,{"enabled":True}),({**cfg,"test_only":False},{}),
                    ({**cfg,"url":"https://evil.example"},{}),({**cfg,"publishable_key":"sb_secret_bad"},{}),
                    ({"enabled":"true"},{}),([],{}),(None,{})]:
            with self.assertRaises(StoreError): config_mode(f,l)
    def test_auth_identity_verified_and_no_password_in_repr(self):
        self.transport.side_effect=[{"access_token":"token","expires_in":3600,"user":{"id":A}},{"id":A}]
        login=self.store.signin("test@example.com","secret")
        self.assertEqual(login.user_id,A);self.assertNotIn("token",repr(login))
        self.assertEqual(self.transport.call_args_list[1].args[2]["Authorization"],"Bearer token")
    def test_auth_mismatch_rejected(self):
        self.transport.side_effect=[{"access_token":"token","expires_in":3600,"user":{"id":A}},{"id":B}]
        with self.assertRaises(StoreError): self.store.signin("x","y")
    def test_signout_local_scope(self):
        self.store.logout(self.login)
        self.assertEqual(self.transport.call_args.args[1],"/auth/v1/logout?scope=local")
    def test_expired_never_calls_backend(self):
        with self.assertRaises(SessionExpired): self.store.list(Login(A,"old",0))
        self.transport.assert_not_called()
    def test_no_anonymous_rpc(self):
        with self.assertRaises(SessionExpired): self.store.list(None)
        self.transport.assert_not_called()
    def test_list_and_bearer_only(self):
        self.transport.return_value={"families":[{"id":B,"label":"測試家庭","role":"owner"}],"invitations":[]}
        self.assertEqual(self.store.list(self.login)["families"][0]["id"],B)
        method,path,headers,body=self.transport.call_args.args
        self.assertEqual((method,path,body),("POST","/rest/v1/rpc/wo9b_list",{}))
        self.assertEqual(headers["Authorization"],"Bearer mock-token");self.assertEqual(headers["apikey"],KEY)
    def test_list_malformed_and_role(self):
        for obj in [None,{"families":[],"invitations":[],"other":1},
           {"families":[{"id":B,"label":"A","role":"admin"}],"invitations":[]},
           {"families":[{"id":B,"label":"A","role":"owner"}]*2,"invitations":[]}]:
            self.transport.return_value=obj
            with self.assertRaises(StoreError): self.store.list(self.login)
    def test_family_read_mismatched_identity(self):
        self.transport.return_value={"id":C,"label":"B","role":"owner","snapshot":None}
        with self.assertRaises(StoreError):self.store.get(self.login,B)
    def test_valid_snapshot(self):
        snap=dict(VALUES,revision=2,as_of=DAY.isoformat(),updated_at="2027-01-01T01:00:00Z")
        self.transport.return_value={"id":B,"label":"A","role":"viewer","snapshot":snap}
        self.assertEqual(self.store.get(self.login,B)["snapshot"],snap)
        snap["cash"]=-1
        with self.assertRaises(StoreError):self.store.get(self.login,B)
    def test_save_expected_revision_and_null(self):
        self.transport.return_value=3
        vals={**VALUES,"debt":None}
        self.assertEqual(self.store.save(self.login,B,2,DAY.isoformat(),vals,DAY),3)
        body=self.transport.call_args.args[3]
        self.assertEqual(body["p_revision"],2);self.assertIsNone(body["p_debt"])
        self.assertNotIn("user_id",body);self.assertNotIn("role",body)
    def test_save_conflict_propagates(self):
        self.transport.side_effect=Conflict("conflict")
        with self.assertRaises(Conflict):self.store.save(self.login,B,0,DAY.isoformat(),VALUES,DAY)
    def test_save_wrong_return_revision(self):
        self.transport.return_value=8
        with self.assertRaises(StoreError):self.store.save(self.login,B,1,DAY.isoformat(),VALUES,DAY)
    def test_save_invalid_never_transmits(self):
        for rev,day,values in [(True,DAY.isoformat(),VALUES),(0,"2027-02-01",VALUES),
             (0,DAY.isoformat(),{**VALUES,"cash":1.1}),(0,DAY.isoformat(),{**VALUES,"cash":True}),
             (0,DAY.isoformat(),{**VALUES,"cash":-1}),(0,DAY.isoformat(),{**VALUES,"extra":0})]:
            with self.assertRaises(StoreError):self.store.save(self.login,B,rev,day,values,DAY)
        self.transport.assert_not_called()
    def test_invite_cannot_grant_owner(self):
        with self.assertRaises(StoreError):self.store.invite(self.login,B,"a@b.com","owner")
        self.transport.assert_not_called()
    def test_invite_response_explicit_and_bound_to_id(self):
        self.transport.return_value=True
        self.store.respond(self.login,B,False)
        self.assertEqual(self.transport.call_args.args[3],{"p_invite":B,"p_accept":False})
        with self.assertRaises(StoreError):self.store.respond(self.login,B,1)
    def test_leave_revoke_confirm_result(self):
        self.transport.return_value=False
        with self.assertRaises(StoreError): self.store.revoke(self.login,B,C,"member")
        with self.assertRaises(StoreError): self.store.leave(self.login,B)
    def test_summary_unknown_zero_and_negative(self):
        r=summary(VALUES)
        self.assertEqual(r["net"],900000); self.assertEqual(r["surplus"],30000);self.assertEqual(r["filled"],8)
        r=summary({**VALUES,"debt":None,"monthly_income":None})
        self.assertIsNone(r["net"]);self.assertIsNone(r["surplus"])
        r=summary({k:0 for k in FIELDS})
        self.assertEqual(r["net"],0);self.assertEqual(r["surplus"],0);self.assertIsNone(r["months"])
        self.assertLess(summary({**VALUES,"monthly_income":100})["surplus"],0)
    def test_parse_blank_and_limits(self):
        self.assertEqual(parse_amounts({k:"" for k in FIELDS}),{k:None for k in FIELDS})
        self.assertEqual(parse_amounts({k:"0" for k in FIELDS}),{k:0 for k in FIELDS})
        for val in ("1,000","-1","1e3","NaN","1000000000001","１"):
            with self.assertRaises(StoreError):parse_amounts({**{k:"0" for k in FIELDS},"cash":val})

class Rerun(Exception):pass
class Recorder:
    """Test restricted shell behavior without optional Streamlit dependency."""
    def __init__(self,state):self.session_state=state;self.sidebar=nullcontext();self.titles=[];self.buttons=[];self.forms=[];self.notices=[]
    def title(self,v):self.titles.append(v)
    def caption(self,*a):pass
    def subheader(self,*a):pass
    def text(self,*a):pass
    def info(self,v):self.notices.append(v)
    def error(self,v):self.notices.append(v)
    def warning(self,v):self.notices.append(v)
    def markdown(self,*a):pass
    def write(self,*a):pass
    def metric(self,*a):pass
    def form(self,key,**kw):self.forms.append(key);return nullcontext()
    def container(self,**kw):return nullcontext()
    def expander(self,*a,**kw):return nullcontext()
    def columns(self,n):return [nullcontext()]*n
    def checkbox(self,*a,**kw):return False
    def text_input(self,*a,**kw):return ""
    def date_input(self,*a,**kw):return DAY
    def radio(self,label,options,**kw):return options[0]
    def button(self,v,**kw):self.buttons.append(v);return False
    def form_submit_button(self,*a,**kw):return False
    def rerun(self):raise Rerun()
class ShellTests(unittest.TestCase):
    def setUp(self):
        self.store=Mock();self.store.binding="new";self.login=Login(A,"token",time.time()+3600)
        self.state={BINDING:"new",LOGIN:self.login,SELECTED:B}
        self.store.list.return_value={"families":[{"id":B,"label":"A","role":"viewer"}],"invitations":[]}
        self.store.get.return_value={"id":B,"label":"A","role":"viewer","snapshot":None}
    def test_project_switch_clears_demo_and_login(self):
        st=Recorder({"wo_model":"private",BINDING:"old",LOGIN:self.login})
        render(st,self.store,DAY)
        self.assertEqual(st.titles,["登入我的家庭"]);self.assertNotIn("wo_model",st.session_state)
        self.store.list.assert_not_called()
    def test_viewer_has_no_edit_or_member_form(self):
        st=Recorder(self.state);render(st,self.store,DAY)
        self.assertEqual(st.titles,["家庭財務工作空間"]);self.assertEqual(st.forms,[])
        self.store.members.assert_not_called();self.store.save.assert_not_called()
    def test_revocation_fresh_list_discards_old_workspace(self):
        self.store.list.return_value={"families":[],"invitations":[]}
        st=Recorder({**self.state,PREFIX+"amount_old":"500000"})
        with self.assertRaises(Rerun):render(st,self.store,DAY)
        self.assertNotIn(SELECTED,st.session_state);self.assertNotIn(PREFIX+"amount_old",st.session_state)
        self.store.get.assert_not_called()
    def test_outage_no_rerun_loop_no_ledger(self):
        self.store.list.side_effect=StoreError("offline")
        st=Recorder(self.state);render(st,self.store,DAY)
        self.assertEqual(st.titles,[]);self.assertNotIn(SELECTED,st.session_state)
        self.assertIn("重新連線",st.buttons)
        self.store.get.assert_not_called()
    def _workspace(self,revision=3,role="editor",cash=600000):
        self.store.list.return_value={"families":[{"id":B,"label":"A","role":role}],"invitations":[]}
        self.store.get.return_value={"id":B,"label":"A","role":role,"snapshot":
            dict(VALUES,cash=cash,revision=revision,as_of=DAY.isoformat(),updated_at="2027-01-01T01:00:00Z")}
    def _start(self,st):
        st.button=Mock(side_effect=lambda label,**kw:label=="開始編輯目前版本")
        with self.assertRaises(Rerun):render(st,self.store,DAY)
        st.button=Mock(return_value=False)
    def _submit_always(self,st):
        st.form_submit_button=Mock(return_value=True)
        st.checkbox=Mock(return_value=True)
        st.text_input=Mock(side_effect=lambda label,**kw:"800000" if label.startswith(FIELDS["cash"]) else kw.get("value",""))
    def test_editor_requires_explicit_start(self):
        self._workspace()
        st=Recorder(self.state);self._submit_always(st);render(st,self.store,DAY)
        self.assertEqual(st.forms,[]);self.assertIn("開始編輯目前版本",st.buttons)
        self.store.save.assert_not_called()
        self._start(st)
        st.form_submit_button=Mock(return_value=False)
        render(st,self.store,DAY)
        self.assertEqual(len(st.forms),1);self.assertTrue(st.forms[0].startswith("wo9b_snapshot_form"))
        self.store.members.assert_not_called()
    def test_updated_revision_discards_legacy_draft(self):
        self._workspace()
        st=Recorder({**self.state,PREFIX+"draft_stamp":B+"_2",PREFIX+"amount_old":"999"})
        self._submit_always(st);render(st,self.store,DAY)
        self.assertNotIn(PREFIX+"amount_old",st.session_state)
        self.assertTrue(any("版本已更新" in msg for msg in st.notices))
        self.assertEqual(st.forms,[])
        self.store.save.assert_not_called()
    def test_live_stale_submit_never_rebases_to_new_revision(self):
        self._workspace(3)
        st=Recorder(self.state);self._start(st);render(st,self.store,DAY)
        old_form=st.forms[-1]
        self.assertEqual(st.session_state[DRAFT][:3],(B,"editor",3))
        # A saves revision 4 before C submits the stale form. Even a submit event
        # reporting True on any rendered form must not trigger save on this pass.
        self._workspace(4,cash=700000);st.forms.clear()
        st.session_state[PREFIX+"amount_old"]="800000"
        self._submit_always(st);render(st,self.store,DAY)
        self.assertNotIn(DRAFT,st.session_state)
        self.assertTrue(st.session_state[STALE])
        self.assertNotIn(PREFIX+"amount_old",st.session_state)
        self.assertEqual(st.forms,[]);self.store.save.assert_not_called()
        render(st,self.store,DAY)
        self.assertEqual(st.forms,[]);self.store.save.assert_not_called()
        # Only a new explicit start creates a new form using the latest base.
        self._start(st);st.form_submit_button=Mock(return_value=False)
        render(st,self.store,DAY)
        self.assertNotEqual(st.forms[-1],old_form)
        self.assertEqual(st.session_state[DRAFT][:3],(B,"editor",4))
    def test_successful_save_transmits_pinned_revision(self):
        self._workspace(3)
        st=Recorder(self.state);self._start(st)
        self._submit_always(st)
        with self.assertRaises(Rerun):render(st,self.store,DAY)
        self.store.save.assert_called_once()
        self.assertEqual(self.store.save.call_args.args[2],3)
        self.assertEqual(self.store.save.call_args.args[4]["cash"],800000)
        self.assertNotIn(DRAFT,st.session_state)
    def test_race_after_read_remains_database_conflict(self):
        self._workspace(3)
        st=Recorder(self.state);self._start(st);self._submit_always(st)
        self.store.save.side_effect=Conflict("revision conflict")
        with self.assertRaises(Rerun):render(st,self.store,DAY)
        self.assertEqual(self.store.save.call_args.args[2],3)
        self.assertIn("未覆蓋",st.session_state[PREFIX+"notice"])
        self.assertNotIn(DRAFT,st.session_state)
    def test_viewer_downgrade_clears_edit_draft(self):
        self._workspace(3)
        st=Recorder(self.state);self._start(st)
        self._workspace(3,role="viewer")
        self._submit_always(st);render(st,self.store,DAY)
        self.assertNotIn(DRAFT,st.session_state);self.assertEqual(st.forms,[])
        self.store.save.assert_not_called()
    def test_cancel_reopen_new_form_identity_same_revision(self):
        self._workspace(3)
        st=Recorder(self.state);self._start(st);render(st,self.store,DAY)
        old_form=st.forms[-1]
        st.button=Mock(side_effect=lambda label,**kw:label=="取消編輯")
        with self.assertRaises(Rerun):render(st,self.store,DAY)
        self.assertNotIn(DRAFT,st.session_state)
        self._start(st);render(st,self.store,DAY)
        self.assertNotEqual(st.forms[-1],old_form)
        self.store.save.assert_not_called()


class ArchitectureTests(unittest.TestCase):
    def test_entry_stops_before_legacy_dispatch(self):
        tree=ast.parse((ROOT/"wealth_os_v2.py").read_text())
        gate=next(x for x in tree.body if isinstance(x,ast.If) and ast.unparse(x.test)=="workspace_mode == 'family'")
        self.assertIn("family_cloud_page",ast.unparse(gate));self.assertIn("st.stop()",ast.unparse(gate))
        self.assertLess(gate.lineno,next(x.lineno for x in tree.body if isinstance(x,ast.Assign) and ast.unparse(x.targets[0])=="cloud"))
    def test_sql_scope_privileges(self):
        sql=(ROOT/"docs/phase9b_family_workspace.sql").read_text().lower()
        self.assertNotIn("grant select",sql);self.assertNotIn("grant insert",sql)
        self.assertEqual(sql.count("enable row level security"),4)
        self.assertEqual(sql.count("security definer set search_path = ''"),12)
        self.assertIn("to authenticated;",sql)
        self.assertIn("from public,anon,authenticated;",sql)
        self.assertIn("email_confirmed_at is not null",sql)
        for name in ("get","save","members","invite","revoke","leave"):
            part=sql.split("function public.wo9b_"+name+"(",1)[1].split("end; $$;",1)[0]
            self.assertIn("wealth9b.actor()",part)
            self.assertIn("wealth9b.require_scope(",part)
        self.assertIn("coalesce(oldrev,0)<>p_revision",sql)
        self.assertIn("where id=p_invite and recipient_id=u and expires_at>now()",sql)
        self.assertIn("array['owner','editor']",sql)

if __name__=="__main__":unittest.main()
