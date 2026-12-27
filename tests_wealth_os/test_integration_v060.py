"""Verify old insurance and rotation extensions coexist without destructive mutations."""
import unittest,copy
from pathlib import Path
from decimal import Decimal as D
from wealth_os.ledger import base_model,demo_model,export_model,import_model,replay,add_event
from wealth_os.insurance import load_sample,snapshot,plan,save_policy,mark_review as insurance_review
from wealth_os.rotation import (demo_policy,demo_market,parse_market_csv,save_rotation_policy,ledger_preview,
    save_draft,ledger_hash,reconcile_draft,rotation_state)
from wealth_os.decision import decision_snapshot,mark_review
from wealth_os.household import save_asset
NOW="2026-12-27"
class IntegratedRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p=demo_policy();cls.rows=parse_market_csv(demo_market(NOW))
    def base(self):
        m=base_model("2026-12-21")
        m["accounts"]=[dict(id="A",name="虛構券商",cash="100000")]
        m=save_asset(m,dict(id="a",name="虛構現金",kind="銀行活存",value="3000000",date="2026-12-25",source="虛構"))
        m["budgets"]=[dict(month="2026-12",salary="100000",rent="0",other_income="0",living="30000",other_expense="0",debt_service="0",annual_reserve="0")]
        m=insurance_review(load_sample(m,NOW),NOW,True)
        return mark_review(save_rotation_policy(m,self.p),NOW,True)
    def test_insurance_only_backup_preserved(self):
        m=insurance_review(load_sample(demo_model(),NOW),NOW,True)
        before=copy.deepcopy(m)
        n=save_rotation_policy(import_model(export_model(m)),self.p)
        self.assertEqual(n["insurance_plan"],before["insurance_plan"])
        self.assertEqual(snapshot(n,NOW),snapshot(m,NOW))
        self.assertEqual(replay(n),replay(m))
        self.assertEqual(decision_snapshot(n,NOW),decision_snapshot(m,NOW))
    def test_combined_backup_and_trade_roundtrip(self):
        m=self.base();p=ledger_preview(m,self.p,self.rows,NOW,"A","DCA","30000",True)
        self.assertTrue(p["permitted"],p["guard"])
        n=save_draft(m,self.p,self.rows,NOW,"A","DCA","30000",True)
        self.assertEqual(n["insurance_plan"],m["insurance_plan"])
        self.assertEqual(n["events"],m["events"])
        self.assertEqual(replay(n),replay(m))
        d=n["rotation_plan"]["drafts"][0];ids=[]
        for i,l in enumerate(d["legs"]):
            key="confirmed-"+str(i);ids.append(key)
            n=add_event(n,dict(id=key,date=NOW,account="A",kind=l["side"],symbol=l["symbol"],quantity=l["qty"],price=l["price"],fee="0",tax="0"))
        out=reconcile_draft(n,d["id"],ids)
        self.assertEqual(out["events"],n["events"])
        self.assertEqual(out["insurance_plan"],m["insurance_plan"])
        self.assertEqual(import_model(export_model(out)),out)
    def test_insurance_edit_stales_draft(self):
        m=self.base();n=save_draft(m,self.p,self.rows,NOW,"A","DCA","30000",True)
        draft=n["rotation_plan"]["drafts"][0];p=plan(n)["policies"][0]
        p["annual_premium"]="25000";out=save_policy(n,p)
        self.assertNotEqual(draft["ledger_hash"],ledger_hash(out))
        self.assertEqual(out["rotation_plan"],n["rotation_plan"])
        self.assertEqual(replay(out),replay(n))
    def test_both_extensions_validated(self):
        m=self.base()
        x=copy.deepcopy(m);x["insurance_plan"]["policies"][0]["annual_premium"]="-1"
        with self.assertRaises(ValueError):export_model(x)
        x=copy.deepcopy(m);x["rotation_plan"]["policy"]["week_weight"]="1"
        with self.assertRaises(ValueError):export_model(x)
    def test_no_personal_learning_in_ui(self):
        root=Path(__file__).resolve().parents[1]
        src=(root/"wealth_os/insurance_ui.py").read_text()
        for label in ("年度健檢與學習","2027 專業學習與產品路線","人身保險業務員"):
            self.assertNotIn(label,src)
        self.assertIn("保單與保障資料核對",src)
        self.assertIn("90 日內保障截止日",src)
