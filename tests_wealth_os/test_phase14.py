"""Regression and boundary tests for pure decision functions."""
import copy,json,unittest
from decimal import Decimal as D
from wealth_os.ledger import (demo_model,base_model,add_event,export_model,import_model,replay,upsert)
from wealth_os.decision import (defaults,planner,decision_snapshot,ladder,save_policy,save_goal,
    remove_goal,mark_review,mark_handover,sample_goals,spend_scenario,committee_snapshot)
from wealth_os.journal import DEMO_CSV,parse_trade_csv,stage_rows,apply_batch
TODAY="2026-12-26"
def goal(**over):
    return dict(dict(id="g1",name="家庭旅行",kind="家庭體驗",date="2027-03-01",
        target="80000",cash="50000",risk="0",status="計畫中",note=""),**over)
def loan(**over):
    return dict(dict(id="p1",name="質押甲",kind="股票質押",balance="10000",rate="2.5",monthly="25",
        date="2026-12-25",collateral="30000"),**over)
class DecisionTests(unittest.TestCase):
    def setUp(self):self.m=demo_model()
    def snap(self,m=None,today=TODAY,**kw):return decision_snapshot(self.m if m is None else m,today,**kw)
    def test_default_demo(self):
        s=self.snap()
        self.assertEqual(s["household"]["registered_net"],D("2674600"))
        self.assertEqual(s["investable_net"],D("674600"))
        self.assertEqual(s["expense"],D(87000))
        self.assertEqual(s["runway"],D(500000)/D(87000))
        self.assertEqual(s["ladder"]["level"],2);self.assertEqual(s["ladder"]["gap"],D(325400))
        self.assertEqual(s["spend_ref"],D("267.46"))
        self.assertEqual(s["status"],"danger");self.assertIsNone(s["spend_cap"])
        self.assertIsNone(s["income_cover"])
    def test_phase13_batch_preservation(self):
        raw=DEMO_CSV.encode("utf-8-sig")
        m=apply_batch(self.m,stage_rows(parse_trade_csv(raw),raw,"CSV","A"),TODAY)
        s=self.snap(m)
        self.assertEqual(s["household"]["registered_net"],D(2674555))
        self.assertEqual(s["investable_net"],D(674555))
        self.assertEqual(s["household"]["investment"]["realized"],D(19965))
    def test_old_backup_roundtrip_no_silent_changes(self):
        raw=export_model(self.m);n=import_model(raw);self.assertEqual(self.m,n)
        self.assertNotIn("decision_plan",n);self.assertEqual(planner(n)["goals"],[])
    def test_plan_roundtrip(self):
        m=save_goal(self.m,goal())
        m=mark_review(m,TODAY,True)
        self.assertEqual(m,import_model(export_model(m)))
        self.assertEqual(replay(m)["nav"],replay(self.m)["nav"])
        self.assertTrue(self.snap(m)["reviewed"])
    def test_cash_goal_never_new_asset(self):
        s=self.snap(save_goal(self.m,goal()))
        self.assertEqual(s["household"]["registered_net"],D(2674600))
        self.assertEqual(s["free_cash"],D(450000))
        self.assertEqual(s["runway"],D(450000)/D(87000))
        self.assertEqual(s["fi_base"],D(624600))
        self.assertEqual(s["urgent_gap"],D(30000))
    def test_goals_overallocated(self):
        m=save_goal(self.m,goal(target="600000",cash="600000"))
        s=self.snap(m);self.assertTrue(s["goal_overallocated"])
        self.assertIsNone(s["runway"]);self.assertIsNone(s["fi_cover"])
    def test_risk_goal_overlap_excluded(self):
        m=save_policy(self.m,{"safe_positions":[{"account":"B","symbol":"DEMO"}]})
        m=save_goal(m,goal(cash="0",risk="10000"))
        s=self.snap(m)
        self.assertTrue(s["goal_overallocated"])
        self.assertIsNone(s["fi_cover"])
    def test_risk_deadline(self):
        m=save_goal(self.m,goal(cash="0",risk="10000"))
        s=self.snap(m);self.assertEqual(s["deadline_risk"],1)
        self.assertIn("GOAL_RISK",{f["code"] for f in s["flags"]})
    def test_sample_no_overwrite(self):
        m=sample_goals(self.m,TODAY)
        self.assertEqual(self.snap(m)["goal_cash"],D(80000))
        self.assertEqual(self.snap(m)["urgent_gap"],D(30000))
        with self.assertRaises(ValueError):sample_goals(m,TODAY)
    def test_completed_not_reserved(self):
        with self.assertRaises(ValueError):save_goal(self.m,goal(status="已完成"))
        m=save_goal(self.m,goal(status="已完成",cash="0"))
        self.assertEqual(self.snap(m)["goal_cash"],0)
    def test_delete_only_plan(self):
        m=save_goal(self.m,goal())
        n=remove_goal(m,"g1")
        self.assertEqual(replay(n)["nav"],replay(m)["nav"])
        self.assertEqual(planner(n)["goals"],[])
    def test_goal_over_target_reject(self):
        with self.assertRaises(ValueError):save_goal(self.m,goal(cash="90000"))
    def test_bad_thresholds(self):
        with self.assertRaises(ValueError):save_policy(self.m,{"thresholds":["1","2","2","3","4"]})
    def test_ladder_boundaries(self):
        th=defaults()["thresholds"]
        self.assertEqual(ladder(D(-10),th)["progress"],0)
        self.assertEqual(ladder(D(300000),th)["level"],2)
        self.assertEqual(ladder(D(3000000000),th)["level"],6)
        self.assertIsNone(ladder(None,th)["level"])
    def test_no_double_dividends(self):
        m=save_policy(self.m,{"portfolio_income":"10000","extra_passive":"2000"})
        s=self.snap(m)
        self.assertEqual(s["income_cover"],D(27000)/D(87000))
        self.assertEqual(s["fi_cover"],(D(17000)+D(674600)*D(".035")/12)/D(87000))
        self.assertEqual(s["fi_need"],D(70000)*12/D(".035"))
    def test_net_pledge_and_weakest_contract(self):
        m=upsert(self.m,"loans",loan(),["id"])
        m=upsert(m,"loans",loan(id="p2",name="質押乙",collateral="20000"),["id"])
        s=self.snap(m)
        self.assertEqual(s["investable_net"],D(654600))
        self.assertEqual(s["pledge_ratio"],D(250))
        self.assertEqual(s["weakest"],D(200))
        self.assertEqual(s["expense"],D(87050))
        self.assertIn("PLEDGE",{f["code"] for f in s["flags"]})
    def test_unknown_pledge(self):
        m=upsert(self.m,"loans",loan(date="2026-12-20"),["id"])
        s=self.snap(m);self.assertIsNone(s["pledge_ratio"]);self.assertIsNone(s["weakest"])
        self.assertIn("PLEDGE_DATA",{f["code"] for f in s["flags"]})
    def test_zero_collateral_unknown(self):
        m=upsert(self.m,"loans",loan(collateral="0"),["id"])
        self.assertIsNone(self.snap(m)["pledge_ratio"])
    def test_safe_selected_haircut(self):
        m=save_policy(self.m,{"safe_positions":[{"account":"B","symbol":"DEMO"}]})
        s=self.snap(m)
        self.assertEqual(s["safe_value"],D(23600));self.assertEqual(s["safe_discounted"],D(22420))
        self.assertEqual(s["pool"],D(522420))
    def test_missing_selected_holding(self):
        m=save_policy(self.m,{"safe_positions":[{"account":"A","symbol":"DEMO"}]})
        self.assertIsNone(self.snap(m)["runway"])
    def test_broker_cash_opt_in(self):
        s=self.snap(save_policy(self.m,{"broker_cash_eligible":True}))
        self.assertEqual(s["cash"],D(651000))
    def test_future_snapshot_invalid(self):
        self.m["assets"][0]["date"]="2026-12-27"
        s=self.snap();self.assertFalse(s["all_fresh"]);self.assertIsNone(s["runway"])
    def test_stale_never_ready(self):
        self.assertFalse(self.snap(today="2027-02-26")["all_fresh"])
        self.assertNotEqual(self.snap(today="2027-02-26")["status"],"ready")
    def test_no_monthly_expense_or_quote(self):
        m=base_model("2026-12-21");s=self.snap(m)
        self.assertIsNone(s["runway"]);self.assertIsNone(s["fi_cover"]);self.assertEqual(s["status"],"unknown")
    def test_missing_quote(self):
        self.m["quotes"]=[q for q in self.m["quotes"] if q["date"]!="2026-12-25"]
        self.m=add_event(self.m,dict(date="2026-12-25",account="B",kind="WATCH",symbol="DEMO"))
        s=self.snap();self.assertIsNone(s["investable_net"]);self.assertIsNone(s["ladder"]["level"])
    def test_red_before_unknown(self):
        s=self.snap()
        self.assertEqual(s["status"],"danger");self.assertIn("unknown",{f["level"] for f in s["flags"]})
    def test_green_needs_review(self):
        m=save_policy(self.m,{"runway_red":"1","runway_green":"2"})
        self.assertEqual(self.snap(m)["status"],"unknown")
        m=mark_review(m,TODAY,True)
        s=self.snap(m);self.assertEqual(s["status"],"ready");self.assertIsNotNone(s["spend_cap"])
        m=save_goal(m,goal(target="1",cash="1",date="2030-01-01"))
        self.assertFalse(self.snap(m)["reviewed"])
        self.assertNotEqual(self.snap(m)["status"],"ready")
    def test_review_invalidated_by_ledger(self):
        m=mark_review(self.m,TODAY,True)
        m=add_event(m,dict(date="2026-12-25",account="B",kind="WATCH",symbol="DEMO"))
        self.assertFalse(self.snap(m)["reviewed"])
    def test_review_must_be_confirmed(self):
        with self.assertRaises(ValueError):mark_review(self.m,TODAY)
    def test_scenario_cash_only(self):
        m=save_goal(self.m,goal())
        s=self.snap(m)
        x=spend_scenario(s,"120000")
        self.assertTrue(x["possible"]);self.assertFalse(x["verified"])
        self.assertEqual(x["free_cash_after"],D(330000))
        self.assertEqual(x["runway_after"],D(330000)/D(87000))
        self.assertFalse(spend_scenario(s,"450001")["possible"])
        self.assertEqual(self.snap(m)["free_cash"],D(450000))
    def test_handover_separate(self):
        m=mark_handover(self.m,TODAY)
        self.assertEqual(self.snap(m)["handover_age"],0)
        self.assertFalse(self.snap(m)["reviewed"])
    def test_committee_json_safe(self):
        m=mark_review(self.m,TODAY,True);s=self.snap(m)
        self.assertEqual(json.loads(json.dumps(committee_snapshot(s)))["facts"]["investable_net"],"674600")
    def test_wrong_basis(self):
        with self.assertRaises(ValueError):self.snap(basis="invalid")
    def test_actual_not_budget(self):
        s=self.snap(basis="actual")
        self.assertIsNone(s["expense"]);self.assertIsNone(s["runway"]);self.assertIsNone(s["fi_cover"])
    def test_invalid_backup_plan(self):
        self.m["decision_plan"]={"policy":{"broker_cash_eligible":"yes"},"goals":[]}
        with self.assertRaises(ValueError):export_model(self.m)
    def test_backward_extension_no_schema_migration(self):
        m=save_goal(self.m,goal())
        self.assertEqual(m["schema_version"],2)
        self.assertEqual(self.m["events"],m["events"])
        self.assertEqual(self.m["budgets"],m["budgets"])

if __name__=="__main__":unittest.main()
