import unittest
from decimal import Decimal as D
from copy import deepcopy
import json
from wealth_os.ledger import *
from wealth_os.ocr import parse_draft,apply_draft
from wealth_os.legacy import preview_legacy

class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.m=base_model("2026-12-21")
        self.m["accounts"]=[dict(id="a",name="A",cash="100000"),dict(id="b",name="B",cash="50000")]
    def event(self,kind,day="2026-12-21",account="a",**kw):
        self.m=add_event(self.m,dict(date=day,account=account,kind=kind,**kw))
    def quote(self,date,price,sym="0050"):
        self.m=upsert(self.m,"quotes",dict(date=date,symbol=sym,price=str(price),source="synthetic"),["date","symbol"])
    def buy(self,**kw):
        self.event("BUY",symbol="0050",quantity="1000",price="100",**kw)
    def test_full_sale_cash_and_twr(self):
        self.buy();self.quote("2026-12-21",100)
        self.event("SELL","2026-12-22",symbol="0050",quantity="1000",price="120")
        r=replay(self.m,"a")
        self.assertEqual(r["nav"],D(120000))
        self.assertEqual(r["cash"],D(120000))
        self.assertEqual(r["realized"],D(20000))
        self.assertEqual(r["pnl"],D(20000))
        self.assertEqual(r["twr"],D(".2"))
        self.assertEqual(r["trades"][1]["roi"],D(20))
    def test_sell_without_holdings_blocked(self):
        with self.assertRaisesRegex(ValueError,"超過"):self.event("SELL",symbol="0050",quantity="1",price="120")
        self.assertEqual(self.m["events"],[])
    def test_sell_wrong_account_blocked(self):
        self.buy()
        with self.assertRaisesRegex(ValueError,"超過"):self.event("SELL","2026-12-22",account="b",symbol="0050",quantity="1",price="120")
    def test_cash_insufficient_and_atomic(self):
        original=deepcopy(self.m)
        with self.assertRaisesRegex(ValueError,"現金不足"):self.event("BUY",symbol="0050",quantity="1001",price="100")
        self.assertEqual(original,self.m)
    def test_actual_crash_not_split(self):
        self.buy();self.quote("2026-12-21",100);self.quote("2026-12-22",50);self.quote("2026-12-23",55)
        r=replay(self.m,"a")
        self.assertEqual([x["nav"] for x in r["curve"]],[D(100000),D(50000),D(55000)])
        self.assertEqual(r["mdd"],D("-.5"))
    def test_explicit_split_keeps_total_cost(self):
        self.buy();self.quote("2026-12-21",100)
        self.event("SPLIT","2026-12-22",symbol="0050",ratio="2")
        self.quote("2026-12-22",50)
        r=replay(self.m,"a")
        self.assertEqual(r["nav"],D(100000));self.assertEqual(r["positions"][0]["quantity"],D(2000))
        self.assertEqual(r["positions"][0]["cost"],D(100000));self.assertEqual(r["positions"][0]["avg_cost"],D(50))
        self.assertIsNone(r["trades"][0]["price_change"])
    def test_no_future_price(self):
        self.buy();self.quote("2026-12-22",110)
        r=replay(self.m,"a")
        self.assertIsNone(r["curve"][0]["nav"]);self.assertEqual(r["nav"],D(110000))
        self.assertIsNone(r["twr"]);self.assertIsNone(r["mdd"])
    def test_withdraw_alone_not_loss(self):
        self.event("WITHDRAW",amount="50000")
        r=replay(self.m,"a")
        self.assertEqual(r["nav"],D(50000));self.assertEqual(r["pnl"],D(0));self.assertEqual(r["twr"],D(0))
    def test_deposit_not_profit(self):
        self.event("DEPOSIT",amount="20000")
        r=replay(self.m,"a");self.assertEqual(r["pnl"],D(0));self.assertEqual(r["twr"],D(0))
    def test_transfer_is_internal(self):
        self.event("TRANSFER",amount="10000",to="b")
        r=replay(self.m)
        self.assertEqual(r["nav"],D(150000));self.assertEqual(r["curve"][0]["external_flow"],D(0))
        self.assertEqual(replay(self.m,"a")["cash"],D(90000));self.assertEqual(replay(self.m,"b")["cash"],D(60000))
    def test_fee_and_tax(self):
        self.event("BUY",symbol="0050",quantity="100",price="100",fee="10")
        self.quote("2026-12-21",100)
        self.event("SELL","2026-12-22",symbol="0050",quantity="100",price="120",fee="10",tax="12")
        r=replay(self.m,"a")
        self.assertEqual(r["realized"],D(1968));self.assertEqual(r["fees"],D(32));self.assertEqual(r["cash"],D(101968))
    def test_dividend_counted_once(self):
        self.event("DIVIDEND",amount="1000")
        r=replay(self.m,"a")
        self.assertEqual(r["cash"],D(101000));self.assertEqual(r["dividends"],D(1000));self.assertEqual(r["pnl"],D(1000))
    def test_same_day_event_order(self):
        self.m["accounts"][0]["cash"]="0"
        self.event("DEPOSIT",amount="100000");self.buy();self.quote("2026-12-21",100)
        self.assertEqual(replay(self.m,"a")["nav"],D(100000))
    def test_ref_duplicate(self):
        self.event("BUY",symbol="0050",quantity="2",price="100",ref="ABC")
        with self.assertRaisesRegex(ValueError,"序號重複"):
            self.event("BUY",symbol="0050",quantity="1",price="100",ref="ABC")
    def test_delete_breaks_replay(self):
        self.buy();self.event("SELL","2026-12-22",symbol="0050",quantity="1000",price="120")
        with self.assertRaises(ValueError):remove_event(self.m,self.m["events"][0]["id"])
    def test_backup_round_trip(self):
        m=demo_model();self.assertEqual(import_model(export_model(m)),m)
        self.assertEqual(replay(m)["nav"],replay(import_model(export_model(m)))["nav"])
    def test_bad_backup_version(self):
        self.m["schema_version"]=99
        with self.assertRaises(ValueError):import_model(json.dumps(self.m).encode())
    def test_nan_invalid(self):
        with self.assertRaises(ValueError):self.event("DEPOSIT",amount="NaN")
    def test_account_cost_isolation(self):
        self.event("BUY",symbol="0050",quantity="100",price="100")
        self.event("BUY",account="b",symbol="0050",quantity="100",price="200")
        self.quote("2026-12-21",150)
        self.event("SELL","2026-12-22",account="b",symbol="0050",quantity="100",price="150")
        self.quote("2026-12-22",150)
        self.assertEqual(replay(self.m,"b")["realized"],D(-5000))
        self.assertEqual(replay(self.m,"a")["positions"][0]["avg_cost"],D(100))
    def test_ocr_is_draft_and_requires_fields(self):
        sha=digest(b"fictional screen")
        rows=parse_draft('[{"date":"2026-12-21","kind":"BUY","symbol":"0050","quantity":100,"price":100}]',"交易")
        with self.assertRaisesRegex(ValueError,"缺少"):
            apply_draft(self.m,"交易",rows,sha,"a")
        self.assertEqual(self.m["events"],[])
        rows[0]["fee"]=0;rows[0]["tax"]=0
        new=apply_draft(self.m,"交易",rows,sha,"a")
        self.assertEqual(len(new["events"]),1);self.assertEqual(len(self.m["events"]),0)
        with self.assertRaisesRegex(ValueError,"相同截圖"):
            apply_draft(new,"交易",rows,sha,"a")
        with self.assertRaisesRegex(ValueError,"疑似重複"):
            apply_draft(new,"交易",rows,digest(b"cropped"),"a")
    def test_independent_sessions(self):
        a=demo_model();b=demo_model()
        a["accounts"][0]["cash"]="0"
        self.assertNotEqual(a["accounts"],b["accounts"])
    def test_legacy_preview_units_no_write(self):
        d={"salary_monthly":15,"cash_reserve":170,"holdings":[{"代號":"0050"}]}
        p=preview_legacy(json.dumps(d).encode())
        self.assertEqual(D(p["monthly"]["salary_monthly"]),D(150000));self.assertEqual(p["holdings"][0]["代號"],"0050")
    def test_budget_budget_not_account_cash(self):
        m=demo_model();r=replay(m)
        b=m["budgets"][0];self.assertEqual(budget_summary(b)["remaining"],D(48000))
        self.assertEqual(r["cash"],D(151000))
    def test_invalid_loan_rate(self):
        l=dict(id="L",name="test",kind="房貸",balance="100",rate="101",monthly="10",date="2026-12-21",collateral="100")
        with self.assertRaises(ValueError):upsert(self.m,"loans",l,["id"])

if __name__=="__main__":unittest.main()
