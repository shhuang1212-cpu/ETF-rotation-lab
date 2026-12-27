import unittest,copy
from decimal import Decimal as D
from wealth_os.rotation import *
from wealth_os.ledger import base_model,demo_model,add_event,export_model,import_model,replay,upsert,remove_event
from wealth_os.decision import mark_review
from wealth_os.household import save_asset

NOW="2026-12-27"
class Scores(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p=demo_policy()
        cls.rows=parse_market_csv(demo_market(NOW))
    def test_demo_scores(self):
        sc=market_scores(self.rows,self.p,NOW)
        self.assertTrue(all(x["valid"] for x in sc.values()))
        self.assertAlmostEqual(sc["MOCK1"]["s"],2.043678581959492,places=8)
        self.assertAlmostEqual(sc["MOCK1"]["s"],.65*sc["MOCK1"]["z_w"]+.35*sc["MOCK1"]["z_m"])
    def test_bias_mode(self):
        sc=market_scores(self.rows,dict(self.p,method="BIAS"),NOW)
        self.assertTrue(all(x["valid"] for x in sc.values()))
        self.assertNotAlmostEqual(sc["MOCK1"]["s"],market_scores(self.rows,self.p,NOW)["MOCK1"]["s"])
    def test_no_future_lookahead(self):
        r=copy.deepcopy(self.rows);r.append(dict(r[-1],date="2026-12-28",adj_close="999999",close="999999"))
        self.assertEqual(market_scores(r,self.p,NOW),market_scores(self.rows,self.p,NOW))
    def test_partial_month_excluded(self):
        sc=market_scores(self.rows,self.p,NOW)
        self.assertEqual(sc["MOCK1"]["month_date"],"2026-11-30")
        self.assertEqual(sc["MOCK1"]["week_date"],"2026-12-25")
    def test_missing_recent_week(self):
        r=[x for x in self.rows if not (x["symbol"]=="MOCK1" and "2026-12-21"<=x["date"])]
        self.assertFalse(market_scores(r,self.p,NOW)["MOCK1"]["valid"])
    def test_zero_variance(self):
        r=[dict(x,adj_close="100") if x["symbol"]=="MOCK1" else x for x in self.rows]
        self.assertIsNone(market_scores(r,self.p,NOW)["MOCK1"]["s"])
    def test_raw_adjusted_difference(self):
        r=[dict(x,close="123") if x["symbol"]=="MOCK1" and x["date"]=="2026-12-25" else x for x in self.rows]
        z=market_scores(r,self.p,NOW)["MOCK1"]
        self.assertEqual(z["price"],D(123));self.assertEqual(z["s"],market_scores(self.rows,self.p,NOW)["MOCK1"]["s"])
    def test_no_volume(self):
        r=[dict(x,volume=None) for x in self.rows];z=market_scores(r,self.p,NOW)["MOCK1"]
        self.assertTrue(z["valid"]);self.assertIsNone(z["volume_w"])
    def test_missing_bias_warmup(self):
        r=[x for x in self.rows if x["date"]>"2022-01-01"]
        self.assertFalse(market_scores(r,dict(self.p,method="BIAS"),NOW)["MOCK1"]["valid"])
    def test_csv_leading_zero(self):
        r=parse_market_csv(b"date,symbol,close,adj_close,volume,source\n2026-12-25,0050,100,50,,demo\n")
        self.assertEqual(r[0]["symbol"],"0050")
    def test_duplicate_csv(self):
        with self.assertRaises(ValueError):parse_market_csv(b"date,symbol,close,adj_close,volume,source\n2026-12-25,0050,100,50,,demo\n2026-12-25,0050,100,50,,demo\n")
    def test_schedule(self):
        self.assertEqual(schedule(self.p,NOW)["next_rotation"],"2027-01-07")
        self.assertTrue(schedule(self.p,"2026-12-24")["rotation_due"])
        self.assertFalse(schedule(self.p,NOW)["rotation_due"])
class Rules(unittest.TestCase):
    def setUp(self):
        self.p=demo_policy();self.sc={s:dict(valid=True,s=0.,price=D(100),below_ma=True) for s in DEMO_TICKERS}
        self.qty=dict(MOCK1=4000,MOCK2=2000,MOCKL=0,MOCKB=4000)
    def test_invalid_pool(self):
        p=copy.deepcopy(self.p);p["pool"][0]["target"]="10"
        with self.assertRaises(ValueError):validate_policy(p)
    def test_invalid_weight(self):
        with self.assertRaises(ValueError):validate_policy(dict(self.p,week_weight="30"))
    def test_rotation_hot(self):
        self.sc["MOCK1"]["s"]=2
        self.qty.update(MOCK1=6000,MOCKB=2000)
        out=simulate(self.p,self.sc,self.qty,0,0,"ROTATE")
        self.assertEqual([l["symbol"] for l in out["legs"]],["MOCK1","MOCKB"])
        self.assertTrue(D(out["legs"][0]["gross"])<=D(100000))
        self.assertTrue(out["after_weights"]["MOCK1"]>=20)
    def test_rotation_cold(self):
        self.sc["MOCK2"]["s"]=-2.1
        out=simulate(self.p,self.sc,self.qty,0,0,"ROTATE")
        self.assertEqual([l["symbol"] for l in out["legs"]],["MOCKB","MOCK2"])
        self.assertTrue(D(out["legs"][1]["gross"])+D(out["legs"][1]["cost"])<=D(out["legs"][0]["gross"])-D(out["legs"][0]["cost"]))
    def test_safe_buffer_protected(self):
        self.sc["MOCK2"]["s"]=-2.1
        self.assertFalse(simulate(self.p,self.sc,self.qty,0,0,"ROTATE",sell_block=["MOCKB"])["legs"])
    def test_lock(self):
        self.assertFalse(simulate(self.p,self.sc,self.qty,30000,30000,"DCA",locked=True)["legs"])
    def test_missing_prices_block(self):
        self.sc["MOCKB"]["valid"]=False
        self.assertFalse(simulate(self.p,self.sc,self.qty,30000,30000,"DCA")["legs"])
    def test_dca_cash_cap(self):
        out=simulate(self.p,self.sc,self.qty,5000,30000,"DCA")
        self.assertLessEqual(out["allocated"],D(5000))
        self.assertTrue(all(l["side"]=="BUY" for l in out["legs"]))
    def test_dca_new_account(self):
        out=simulate(self.p,self.sc,{},30000,30000,"DCA",leverage_block=True)
        self.assertTrue(out["legs"]);self.assertLessEqual(out["allocated"],D(20000))
        self.assertNotIn("MOCKL",[l["symbol"] for l in out["legs"]])
    def test_leverage_gate(self):
        self.sc["MOCKL"]["s"]=-2.1;self.sc["MOCK1"]["below_ma"]=False
        out=simulate(self.p,self.sc,self.qty,0,0,"ROTATE")
        self.assertNotIn("MOCKL",[l["symbol"] for l in out["legs"]])
    def test_lev_cap_aggregate(self):
        p=copy.deepcopy(self.p);p["lever_cap"]="1"
        with self.assertRaises(ValueError):validate_policy(p)
    def test_no_signal_hold(self):
        self.assertFalse(simulate(self.p,self.sc,self.qty,0,0,"ROTATE")["legs"])
    def test_boost_not_borrow(self):
        self.sc["MOCK2"]["s"]=-2;self.sc["MOCK1"]["s"]=-2
        out=simulate(self.p,self.sc,self.qty,15000,30000,"DCA")
        self.assertEqual(out["budget"],15000)
    def test_min_trade(self):
        out=simulate(dict(self.p,min_trade="999999"),self.sc,self.qty,30000,30000,"DCA")
        self.assertFalse(out["legs"])
class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=parse_market_csv(demo_market(NOW))
        cls.p=demo_policy()
    def setUp(self):
        m=base_model("2026-12-21")
        m["accounts"]=[dict(id="A",name="示範券商",cash="100000")]
        m=save_asset(m,dict(id="a",name="示範現金",kind="銀行活存",value="3000000",date="2026-12-25",source="虛構"))
        m["budgets"]=[dict(month="2026-12",salary="100000",rent="0",other_income="0",living="30000",other_expense="0",debt_service="0",annual_reserve="0")]
        self.m=mark_review(save_rotation_policy(m,self.p),NOW,True)
    def test_preview_reject_review(self):
        m=demo_model();p=save_rotation_policy(m,self.p)
        self.assertFalse(ledger_preview(p,self.p,self.rows,NOW,"A","DCA","30000",True)["permitted"])
    def test_positive_draft_and_roundtrip(self):
        pre=ledger_preview(self.m,self.p,self.rows,NOW,"A","DCA","30000",True)
        self.assertTrue(pre["permitted"],pre["guard"]+pre["notes"])
        n=save_draft(self.m,self.p,self.rows,NOW,"A","DCA","30000",True)
        self.assertEqual(n["events"],self.m["events"]);self.assertEqual(replay(n)["nav"],replay(self.m)["nav"])
        self.assertEqual(import_model(export_model(n)),n)
        self.assertEqual(n["rotation_plan"]["drafts"][0]["status"],"待執行")
        self.assertFalse(ledger_preview(n,self.p,self.rows,NOW,"A","DCA","30000",True)["permitted"])
    def test_journal_checkin_no_new_event(self):
        n=save_draft(self.m,self.p,self.rows,NOW,"A","DCA","30000",True)
        d=n["rotation_plan"]["drafts"][0];ids=[]
        for i,l in enumerate(d["legs"]):
            eid="actual-"+str(i);ids.append(eid)
            n=add_event(n,dict(id=eid,date=NOW,account="A",kind=l["side"],symbol=l["symbol"],quantity=l["qty"],price=l["price"],fee="0",tax="0"))
        with self.assertRaises(ValueError):reconcile_draft(n,d["id"],["fake"])
        out=reconcile_draft(n,d["id"],ids)
        self.assertEqual(out["events"],n["events"])
        self.assertEqual(out["rotation_plan"]["drafts"][0]["status"],"已核對成交")
        with self.assertRaises(ValueError):remove_event(out,ids[0])
        reopened=reopen_draft(out,d["id"],"更正成交")
        self.assertEqual(len(remove_event(reopened,ids[0])["events"]),len(ids)-1)
    def test_schedule_only(self):
        pre=ledger_preview(self.m,self.p,self.rows,NOW,"A","ROTATE","30000",True)
        self.assertFalse(pre["permitted"])
    def test_pledge_blocks(self):
        n=upsert(self.m,"loans",dict(id="p",name="示範質押",kind="股票質押",balance="1000",rate="2",monthly="0",date=NOW,collateral="5000"),["id"])
        n=mark_review(n,NOW,True)
        pre=ledger_preview(n,self.p,self.rows,NOW,"A","DCA","30000",True)
        self.assertFalse(pre["permitted"]);self.assertTrue(any("質押" in x for x in pre["guard"]))
    def test_cancel_allows_replan(self):
        n=save_draft(self.m,self.p,self.rows,NOW,"A","DCA","30000",True)
        d=n["rotation_plan"]["drafts"][0]
        n=draft_status(n,d["id"],"已取消")
        self.assertTrue(ledger_preview(n,self.p,self.rows,NOW,"A","DCA","30000",True)["permitted"])
    def test_no_confirmation(self):
        self.assertFalse(ledger_preview(self.m,self.p,self.rows,NOW,"A","DCA","30000",False)["permitted"])
    def test_preserve_old_backup(self):
        m=demo_model();self.assertNotIn("rotation_plan",import_model(export_model(m)))
    def test_no_policy_change_without_save(self):
        with self.assertRaises(ValueError):save_draft(self.m,dict(self.p,base_budget="10000"),self.rows,NOW,"A","DCA","30000",True)
