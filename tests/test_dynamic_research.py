import unittest
import json
import numpy as np
import pandas as pd
from nrs_dynamic_study import decision, classify, STATE_TARGETS, MODES, MARKET_CODES, OUT
from nrs_stock_research import FROZEN_DATES

class DynamicResearchTest(unittest.TestCase):
    def synthetic(self,p,v,delta,speed,ret,news,change,held):
        d={}
        for code in MARKET_CODES:
            for name,x in zip(("price_s","volume_s","delta_ratio","speed","ret","news","score_change","held_low"),
                              (p,v,delta,speed,ret,news,change,held)):
                d[f"{code}_{name}"]=[x]
        return pd.DataFrame(d,index=pd.DatetimeIndex(["2024-01-05"]))

    def test_all_six_states_and_group_targets(self):
        fixtures=[
            ("high_stall",(1.5,0,0,0,0,10,-.2,False)),
            ("high",(1.5,0,0,0,.03,10,.2,True)),
            ("middle",(0,0,0,0,.01,0,.2,True)),
            ("low_unconfirmed",(-1.5,1,.2,.2,-.05,-8,-.2,False)),
            ("low_shrink",(-1.5,0,-.2,-.2,.01,0,.2,True)),
            ("low_cold",(-1.5,0,-.2,-.2,.02,-10,.2,True)),
        ]
        for state,row in fixtures:
            s=self.synthetic(*row)
            self.assertEqual(classify(s,MARKET_CODES[0]).iloc[0],state)
            w,states=decision(s,"six_state")
            np.testing.assert_allclose(states[["original","lever","bond"]].iloc[0],STATE_TARGETS[state])
            np.testing.assert_allclose(w.sum(axis=1),1.)
            self.assertTrue(w.ge(0).all().all())

    def test_missing_news_and_ablation_no_cold_or_hot(self):
        s=self.synthetic(-1.5,0,-.2,-.2,.02,np.nan,.2,True)
        self.assertEqual(classify(s,"TWII").iloc[0],"low_shrink")
        s["TWII_news"]=-10
        self.assertEqual(classify(s,"TWII",use_news=False).iloc[0],"low_shrink")

    def test_saved_outputs_no_trade_suspension_and_known_asof(self):
        s=pd.read_csv(OUT/"signals.csv",index_col="Date",parse_dates=True)
        for code in MARKET_CODES:
            used=pd.to_datetime(s[f"{code}_observed_close"],utc=True)
            decision_open=pd.to_datetime(s[f"{code}_decision_open"],utc=True)
            self.assertTrue((used[used.notna()]<decision_open[used.notna()]).all())
        r=json.loads((OUT/"results.json").read_text())
        for mode in MODES:
            d=pd.read_csv(OUT/f"curve_{mode}.csv",index_col="Date",parse_dates=True)
            self.assertEqual(d.principal.iloc[-1],4600000)
            self.assertFalse(d.loc[d.index.intersection(FROZEN_DATES),"rotation"].any())
            self.assertAlmostEqual(d.nav.iloc[-1],r[mode]["full"]["nav"],places=4)

if __name__=="__main__":
    unittest.main()
