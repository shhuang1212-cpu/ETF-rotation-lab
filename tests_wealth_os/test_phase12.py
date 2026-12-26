import unittest
from decimal import Decimal as D
from copy import deepcopy
import json,time
from uuid import UUID
from wealth_os.ledger import *
from wealth_os.household import *
from wealth_os.ocr import apply_draft,parse_draft
from wealth_os.legacy import migration_checklist
from wealth_os.secure_backup import available,encrypt_backup,decrypt_backup
from wealth_os.cloud_store import CloudStore,Login,Conflict,StoreError,SessionExpired,validate_config

class HouseholdTests(unittest.TestCase):
    def setUp(self): self.m=demo_model()
    def link(self,m,kind,amount,ref="",acct="A",when="2026-12-25"):
        return add_event(m,dict(date=when,account=acct,kind=kind,amount=str(amount),cash_asset_id="bank-demo",ref=ref))
    def test_household_demo_balances(self):
        h=household_summary(self.m)
        self.assertEqual(h["registered_gross"],D(5674600))
        self.assertEqual(h["registered_debt"],D(3000000))
        self.assertEqual(h["registered_net"],D(2674600))
        self.assertEqual(h["financial_gross"],D(674600))
    def test_collateral_not_counted_again(self):
        m=deepcopy(self.m);m["loans"][0]["collateral"]="7000000"
        self.assertEqual(household_summary(m)["registered_net"],household_summary(self.m)["registered_net"])
    def test_bank_broker_deposit_neutral(self):
        n=self.link(self.m,"DEPOSIT",20000)
        h=household_summary(n)
        self.assertEqual(h["bank_cash"],D(480000))
        self.assertEqual(h["investment"]["cash"],D(171000))
        self.assertEqual(h["registered_net"],household_summary(self.m)["registered_net"])
        self.assertEqual(h["investment"]["pnl"],replay(self.m)["pnl"])
    def test_bank_broker_withdraw_neutral(self):
        n=self.link(self.m,"WITHDRAW",20000)
        h=household_summary(n)
        self.assertEqual(h["bank_cash"],D(520000))
        self.assertEqual(h["investment"]["cash"],D(131000))
        self.assertEqual(h["registered_net"],household_summary(self.m)["registered_net"])
    def test_bank_insufficient_atomic(self):
        before=deepcopy(self.m)
        with self.assertRaisesRegex(ValueError,"銀行現金不足"): self.link(self.m,"DEPOSIT",600000)
        self.assertEqual(self.m,before)
    def test_broker_insufficient_atomic(self):
        with self.assertRaisesRegex(ValueError,"現金不足"): self.link(self.m,"WITHDRAW",130000)
    def test_bank_snapshot_date_guard(self):
        with self.assertRaisesRegex(ValueError,"早於"):self.link(self.m,"DEPOSIT",100,when="2026-12-24")
    def test_link_duplicate_guard(self):
        n=self.link(self.m,"DEPOSIT",100)
        with self.assertRaisesRegex(ValueError,"重複"):self.link(n,"DEPOSIT",100)
    def test_link_legitimate_same_amount_distinct_ref(self):
        n=self.link(self.m,"DEPOSIT",100,"BANK1")
        n=self.link(n,"DEPOSIT",100,"BANK2")
        self.assertEqual(household_summary(n)["bank_cash"],D(499800))
    def test_link_to_nonbank_blocked(self):
        with self.assertRaisesRegex(ValueError,"活存"):
            add_event(self.m,dict(date="2026-12-25",account="A",kind="DEPOSIT",amount="1",cash_asset_id="home-demo"))
    def test_link_event_delete_blocked(self):
        n=self.link(self.m,"DEPOSIT",100)
        with self.assertRaisesRegex(ValueError,"不可直接刪除"):remove_event(n,n["events"][-1]["id"])
    def test_link_snapshot_overwrite_blocked(self):
        n=self.link(self.m,"DEPOSIT",100)
        with self.assertRaisesRegex(ValueError,"不能覆蓋"):save_asset(n,dict(n["assets"][0],value="111"))
        with self.assertRaises(ValueError):remove_asset(n,"bank-demo")
    def test_bank_manual_adjustment(self):
        n=add_cash_adjustment(self.m,dict(asset_id="bank-demo",date="2026-12-25",direction="OUT",amount="10000",source="虛構單號1"))
        self.assertEqual(household_summary(n)["registered_net"],D(2664600))
        self.assertEqual(replay(n)["cash"],replay(self.m)["cash"])
        with self.assertRaisesRegex(ValueError,"重複"):add_cash_adjustment(n,dict(asset_id="bank-demo",date="2026-12-25",direction="OUT",amount="10000",source="虛構單號1"))
    def test_missing_quote_blocks_household_net(self):
        n=upsert(self.m,"quotes",dict(date="2026-12-26",symbol="OTHER",price="1",source="測試"),["date","symbol"])
        self.assertIsNone(household_summary(n)["registered_net"])
    def test_budget_actual_reserve_not_paid(self):
        b=dict(self.m["budgets"][0])
        h=actual_summary(b)
        self.assertEqual(h["remaining"],D(48000));self.assertEqual(h["actual_cash_flow"],D(54000))
        n=upsert(self.m,"actuals",b,["month"])
        self.assertEqual(len(n["actuals"]),1)
        self.assertEqual(household_summary(n)["registered_net"],household_summary(self.m)["registered_net"])
    def test_budget_loan_month_snapshot_immutable(self):
        old=deepcopy(self.m["budgets"])
        n=upsert(self.m,"loans",dict(self.m["loans"][0],monthly="27000"),["id"])
        self.assertEqual(n["budgets"],old)
        self.assertEqual(household_summary(n)["monthly_debt"],D(27000))
    def test_duplicate_asset_name(self):
        with self.assertRaisesRegex(ValueError,"重複"):save_asset(self.m,dict(self.m["assets"][0],id="different"))
    def test_v1_migration_no_guesses(self):
        old=deepcopy(self.m)
        old["schema_version"]=1
        for k in ("assets","actuals","cash_adjustments"):old.pop(k)
        n=import_model(json.dumps(old).encode())
        self.assertEqual(n["schema_version"],2);self.assertEqual(n["assets"],[])
        self.assertEqual(n["events"],old["events"]);self.assertEqual(replay(n)["nav"],D(174600))
        self.assertEqual(replay(n)["twr"],replay(self.m)["twr"])
        self.assertEqual(old["schema_version"],1)
    def test_legacy_candidates_no_auto_entries(self):
        p=migration_checklist(json.dumps({"salary_monthly":12,"holdings":[{"代號":"0050","持有張數":1.5,"平均成本":30}],
              "mortgages":[{"名稱":"房貸","原始貸款(萬)":100}],"investment_journal":[{}]}).encode())
        self.assertEqual(D(p["holding_candidates"][0]["候選股數"]),D(1500))
        self.assertIsNone(p["loan_candidates"][0]["候選本金餘額(TWD)"]);self.assertEqual(p["journal_count"],1)
    def test_asset_ocr_requires_confirmation_fields(self):
        draft=[dict(name="虛構保單",kind="保單解約價值",value=None,date="2026-12-25")]
        with self.assertRaisesRegex(ValueError,"缺少"):apply_draft(self.m,"家庭資產",draft,digest(b"demo"))
        draft[0]["value"]="50000"
        n=apply_draft(self.m,"家庭資產",draft,digest(b"demo"))
        self.assertEqual(household_summary(n)["registered_net"],D(2724600))
        self.assertEqual(len(self.m["assets"]),2)
        with self.assertRaisesRegex(ValueError,"相同截圖"):apply_draft(n,"家庭資產",draft,digest(b"demo"))
    def test_ocr_numeric_ticker_is_missing_not_guessed(self):
        rows=parse_draft('[{"symbol":50,"quantity":1000,"cost":20,"price":25}]',"期初持股")
        self.assertIsNone(rows[0]["symbol"])
    def test_actual_ocr_uses_separate_table(self):
        n=apply_draft(self.m,"實際收支",[self.m["budgets"][0]],digest(b"test"))
        self.assertEqual(len(n["actuals"]),1);self.assertEqual(n["budgets"],self.m["budgets"])
    def test_backup_includes_links(self):
        n=self.link(self.m,"DEPOSIT",123)
        self.assertEqual(import_model(export_model(n)),n)
    @unittest.skipUnless(available(),"optional cryptography")
    def test_encrypted_backup_roundtrip(self):
        n=self.link(self.m,"DEPOSIT",100)
        raw=encrypt_backup(n,"fictional-password-123")
        self.assertNotIn(b"schema_version",raw);self.assertEqual(decrypt_backup(raw,"fictional-password-123"),n)
        self.assertNotEqual(raw,encrypt_backup(n,"fictional-password-123"))
    @unittest.skipUnless(available(),"optional cryptography")
    def test_encrypted_backup_wrong_password_tamper(self):
        raw=encrypt_backup(self.m,"fictional-password-123")
        for bad,password in [(raw,"wrong-password-999"),(raw[:-1]+bytes([raw[-1]^1]),"fictional-password-123")]:
            with self.assertRaisesRegex(ValueError,"密語錯誤"):decrypt_backup(bad,password)
        with self.assertRaises(ValueError):encrypt_backup(self.m,"short")

class MockSupabase:
    """Simulated response contract ONLY; actual Postgres RLS tested after setup."""
    def __init__(self):self.rows={};self.requests=[]
    def __call__(self,method,path,headers,body):
        self.requests.append((method,path,headers,body))
        user=headers.get("Authorization","").replace("Bearer ","")
        if method=="GET":
            return [deepcopy(self.rows[user])] if user in self.rows else []
        if method=="POST":
            if user in self.rows:raise Conflict("duplicate")
            self.rows[user]=deepcopy(body);return [deepcopy(body)]
        if method=="PATCH":
            if user not in self.rows or f"revision=eq.{self.rows[user]['revision']}" not in path:return []
            self.rows[user].update(deepcopy(body));return [deepcopy(self.rows[user])]
        raise AssertionError(method)
class CloudTests(unittest.TestCase):
    def setUp(self):
        self.fake=MockSupabase()
        self.a="00000000-0000-0000-0000-000000000001"
        self.b="00000000-0000-0000-0000-000000000002"
        self.s=CloudStore("https://fictional.supabase.co","sb_publishable_fictional_test_key",self.fake)
        self.la=Login(self.a,self.a,time.time()+1000);self.lb=Login(self.b,self.b,time.time()+1000)
    def test_config_rejects_secret_arbitrary_url(self):
        for url,key in [("https://evil.example",self.s.key),("http://fictional.supabase.co",self.s.key),
                        (self.s.url,"sb_secret_sample"),(self.s.url,"not-a-key"),("https://fictional.supabase.co@evil.example",self.s.key)]:
            with self.assertRaises(StoreError):validate_config(url,key)
    def test_cloud_save_load_restart_contract(self):
        self.assertIsNone(self.s.load(self.la))
        self.assertEqual(self.s.save(self.la,demo_model(),None),1)
        later=CloudStore(self.s.url,self.s.key,self.fake)
        self.assertEqual(later.load(self.la),(demo_model(),1))
        req=self.fake.requests[-1]
        self.assertIn("owner_id=eq."+self.a,req[1]);self.assertEqual(req[2]["Authorization"],"Bearer "+self.a)
    def test_cloud_conflict_preserves_latest(self):
        self.s.save(self.la,demo_model(),None)
        n=add_event(demo_model(),dict(date="2026-12-25",account="A",kind="DEPOSIT",amount="100"))
        self.assertEqual(self.s.save(self.la,n,1),2)
        with self.assertRaises(Conflict):self.s.save(self.la,demo_model(),1)
        self.assertEqual(self.s.load(self.la),(n,2))
    def test_cloud_distinct_user_request_identity(self):
        self.s.save(self.la,demo_model(),None)
        self.assertIsNone(self.s.load(self.lb))
        self.s.save(self.lb,base_model("2026-12-25"),None)
        self.assertNotEqual(self.s.load(self.la),self.s.load(self.lb))
        self.assertNotIn(self.a,self.fake.requests[-1][1])
    def test_wrong_owner_response_rejected(self):
        fake=lambda *args:[{"owner_id":self.b,"revision":1,"ledger":demo_model()}]
        bad=CloudStore(self.s.url,self.s.key,fake)
        with self.assertRaisesRegex(StoreError,"身份"):bad.load(self.la)
    def test_expired_session_no_request(self):
        with self.assertRaises(SessionExpired):self.s.load(Login(self.a,"x",time.time()-1))
        self.assertEqual(self.fake.requests,[])
    def test_signin_identity_verified(self):
        calls=[]
        def fake(method,path,headers,body):
            calls.append((method,path,headers,body))
            if "token?" in path:return dict(user={"id":self.a},access_token="fictional-jwt",expires_in=3600)
            return {"id":self.a}
        s=CloudStore(self.s.url,self.s.key,fake)
        login=s.signin("demo@example.test","dummy")
        self.assertEqual(login.user_id,self.a)
        self.assertEqual(calls[1][2]["Authorization"],"Bearer fictional-jwt")
        self.assertNotIn("fictional-jwt",repr(login))
    def test_signin_identity_mismatch(self):
        def fake(method,path,headers,body):
            if "token?" in path:return dict(user={"id":self.a},access_token="fictional-jwt",expires_in=3600)
            return {"id":self.b}
        with self.assertRaises(StoreError):CloudStore(self.s.url,self.s.key,fake).signin("demo@example.test","dummy")

if __name__=="__main__":unittest.main()
