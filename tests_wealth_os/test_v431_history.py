import unittest,json
from pathlib import Path
import numpy as np
import pandas as pd
from wealth_os.etf_v43.v42_lab.engine import load_snapshot
from wealth_os.etf_v43.v43_execution.history import run, metrics, A, L, NAMES
from wealth_os.etf_v43.v43_execution.rotation_charts import figure, allocation_figure
from wealth_os.etf_v43.v43_execution.planner import STEP

class HistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result=run()
        cls.ref=pd.read_csv(Path(__file__).resolve().parents[1]/'wealth_os'/'etf_v43'/'v43_execution/reference_curve.csv',index_col='Date',parse_dates=True)
        cls.curve=cls.result['curves']['v43'];cls.trades=cls.result['trades']

    def test_exact_audited_curve(self):
        cols=['nav','unit','principal','rotation','cost','sell_ratio',*A,'cash','buy_00685L','buy_00670L','sell_00685L','sell_00670L','deposit','drawdown']
        pd.testing.assert_frame_equal(self.curve[cols].loc[self.ref.index],self.ref[cols],check_exact=False,rtol=1e-9,atol=1e-6)
        self.assertEqual(metrics(self.curve.loc[self.ref.index])['rotations'],18)

    def test_rotations_ledger(self):
        t=self.trades[self.trades.kind.isin(['正二輪轉','一般輪轉'])]
        sold=t[t.side=='賣']
        assert set(sold.Date)==set(self.curve.index[self.curve.rotation>0])
        np.testing.assert_allclose(sold.groupby('Date').asset_pct.sum(),self.curve.loc[sorted(set(sold.Date)),'sell_ratio'],atol=1e-10)
        assert sold.asset_pct.groupby(sold.Date).sum().max()<=STEP+1e-10
        np.testing.assert_allclose(sold.realized_pnl,sold.amount-sold.fee-sold.basis_released,atol=1e-8)
        np.testing.assert_allclose(sold.realized_roi,sold.realized_pnl/sold.basis_released,atol=1e-10)
        assert set(self.result['events'].Date)==set(sold.Date)
        assert all(t[(t.side=='賣')&(t.kind=='正二輪轉')].ETF=='00865B')
        assert set(t[(t.side=='買')&(t.ETF.isin([A[i] for i in L]))].kind)=={'正二輪轉'}

    def test_same_cashflows(self):
        for c in self.result['curves'].values():
            pd.testing.assert_series_equal(self.curve.principal,c.principal)
        assert self.result['curves']['pure'].rotation.sum()==0

    def test_charts_json_and_dates(self):
        for ticker in self.result['prices']:
            p,full=self.result['prices'][ticker]
            assert ('High' in p.columns and 'Low' in p.columns)==full
            for period in ['全部','近3年','近1年']:
                for monthly in [False,True]:
                    fig=figure(self.result,ticker,period,monthly)
                    json.dumps(fig,allow_nan=False)
                    assert all(fig['layout'][f'xaxis{i}']['matches']=='x' for i in range(2,8))
                    assert any(t['yaxis']=='y4' for t in fig['data'])
                    # Regression: strict Plotly domain bounds and separated panels.
                    axes=['yaxis']+[f'yaxis{i}' for i in range(2,8)]
                    domains=[fig['layout'][axis]['domain'] for axis in axes]
                    for lo,hi in domains:
                        self.assertTrue(0. <= lo < hi <= 1.,domains)
                    self.assertEqual(domains[0][1],1.)
                    self.assertEqual(domains[-1][0],0.)
                    for upper,lower in zip(domains,domains[1:]):
                        self.assertLess(lower[1],upper[0])
        json.dumps(allocation_figure(np.arange(1,7),np.ones(6)/6,np.arange(2,8)),allow_nan=False)

    def test_exact_display_ma(self):
        p=self.result['prices']['0050'][0]
        pd.testing.assert_series_equal(p.MA20,self.result['ma'].etf_TWII_ma20.reindex(p.index),check_names=False)

    def test_plotly_schema_if_installed(self):
        try:import plotly.graph_objects as go
        except ImportError:self.skipTest('Plotly unavailable in offline validation runtime')
        for t in self.result['prices']:
            for period in ['全部','近3年','近1年']:
                for monthly in [False,True]:
                    with self.subTest(ticker=t,period=period,monthly=monthly):
                        go.Figure(figure(self.result,t,period,monthly))
        go.Figure(allocation_figure(np.ones(6),np.ones(6)/6))

if __name__=='__main__':unittest.main()
