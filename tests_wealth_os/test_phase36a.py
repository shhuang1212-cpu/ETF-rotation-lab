"""UI interpretation regression: never changes the original model or publishes fixtures."""
import unittest
from unittest.mock import patch
from copy import deepcopy
from datetime import date
import numpy as np
import pandas as pd
from wealth_os.etf_v43 import smart_rotation as s, smart_rotation_explain as x, bridge as b, joint_vintage as j
from wealth_os.etf_v43.v43_execution import planner as p
from wealth_os import smart_rotation_ui as ui
from test_phase36 import evidence, END, MARK
from test_dwz_render import Recorder

class ViewRecorder(Recorder):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw);self.messages=[];self.expanders=[];self.html=[]
    def markdown(self,msg,*a,**kw):self.html.append(msg)
    def write(self,*args,**kw):self.messages.extend(str(a) for a in args)
    def info(self,*args,**kw):self.messages.extend(str(a) for a in args)
    def expander(self,*args,**kw):
        self.expanders.append(args[0]);return super().expander(*args,**kw)

class SummaryTests(unittest.TestCase):
    def result(self,mark=MARK,budget=60000,ev=None,**kwargs):
        return s.compare(ev or evidence(),mark,mark,budget,confirmed=True,**kwargs)
    def test_every_bar_one_hundred(self):
        q=self.result();a=x.summary(MARK,60000,q)
        for c in a['cases']:
            self.assertAlmostEqual(sum(v for _,v,_ in c['mix']),1)
        self.assertEqual(len(a['cases']),3)
        self.assertEqual(a['diff']['rotation'],q['results'][x.B]['rotation'])
        self.assertAlmostEqual(a['diff']['fee'],q['results'][x.B]['fee']-q['results'][x.A]['fee'])
        self.assertEqual(ui.mix_html(a['cases']).count('class="sr-track"'),3)
    def test_cash_denominator_and_fee(self):
        q=self.result();a=x.summary(MARK,60000,q)
        self.assertAlmostEqual(a['invested']+a['cash_fee'],60000)
        self.assertAlmostEqual(sum(r['share'] for r in a['entries']),1)
        self.assertAlmostEqual(sum(r['amount'] for r in a['entries']),a['invested'])
        self.assertIn('conic-gradient',ui.cash_html(a))
        self.assertIn('扣費後',ui.cash_html(a))
    def test_no_made_up_rotation(self):
        q=self.result(last=date(2026,12,1),annual=1);a=x.summary(MARK,60000,q)
        self.assertIsNone(a['diff']);self.assertEqual(len(a['cases']),2)
        self.assertNotIn(x.B,ui.mix_html(a['cases']))
    def test_zero_investment(self):
        q=self.result(budget=0);a=x.summary(MARK,0,q)
        self.assertEqual(a['invested'],0);self.assertNotIn('conic-gradient',ui.cash_html(a))
        self.assertTrue(all(r['share'] is None for r in a['entries']))
    def test_zero_initial_pool(self):
        mark=np.zeros(6);q=self.result(mark=mark);a=x.summary(mark,60000,q)
        self.assertIsNone(a['cases'][0]['mix'])
        self.assertIsNone(a['cases'][0]['stress'][0]['loss_pct'])
        self.assertIn('無配置比重',ui.mix_html(a['cases']))
    def test_no_partial_or_blocked(self):
        for q in ({'blocks':['blocked'],'results':{}},{'blocks':[],'formal':True,'results':{}}):
            with self.assertRaises(ValueError):x.summary(MARK,60000,q)
    def test_ma_not_signal(self):
        e=evidence(gap=(.1,.2));raw,g,states=s.target(e)
        cards=x.market_view(e,raw,g,states)
        self.assertIn('MA 不准新增',cards[0]['lever'])
        self.assertEqual(cards[2]['lever'],'無獨立正二標的')
    def test_low_not_bottom_guarantee(self):
        e=evidence();raw,g,states=s.target(e)
        cards=x.market_view(e,raw,g,states)
        self.assertIn('不代表市場已經落底',cards[0]['why'])
        self.assertIn('研究條件成立',cards[0]['lever'])
    def test_risk_difference_exact(self):
        q=self.result();a=x.summary(MARK,60000,q,.02)
        c,b=a['cases'][1:];self.assertAlmostEqual(a['diff']['shock_pp'],100*(b['stress'][1]['loss_pct']-c['stress'][1]['loss_pct']))
    def test_original_output_not_mutated(self):
        q=self.result();old=deepcopy(q)
        x.summary(MARK,60000,q)
        np.testing.assert_array_equal(q['raw'],old['raw'])
        for name in q['results']:
            for k in ('monthly','after'):np.testing.assert_array_equal(q['results'][name][k],old['results'][name][k])
    def test_risk_can_increase(self):
        # Cash-only and rotation can have either exposure direction, never label
        # a lower-risk outcome automatically just because rotation is available.
        e=evidence(price=(-2.,-2.,2.),gap=(-.2,-.2))
        m=np.array([250000.,0.,250000.,0.,250000.,250000.])
        q=self.result(mark=m,ev=e);a=x.summary(m,60000,q)
        self.assertGreater(a['diff']['exposure_pp'],0)
        self.assertGreater(a['diff']['shock_pp'],0)
        self.assertIn('增加',ui.pp(a['diff']['exposure_pp']))

class RenderTests(unittest.TestCase):
    def render(self,confirm=True,extra=None,e=None,source=ui.HIST):
        overrides={'確認這是虛構金額，只作研究比較':confirm}
        overrides.update(extra or {})
        f=ViewRecorder(source,overrides=overrides)
        model={'fixture':123};before=deepcopy(model)
        with patch.object(b,'load',return_value=(('x',pd.DataFrame(index=[pd.Timestamp('2026-12-18')]),pd.DataFrame(index=[pd.Timestamp('2026-12-18')]),'x','x'),None,'fixture',0)),patch.object(s,'historical',return_value=e or evidence()),patch.object(j,'load',return_value=([],{},'fp')):
            ui.render(model,'2027-01-01',lambda items:f.metrics.extend(items),st=f,now=END)
        self.assertEqual(model,before);return f
    def test_default_unconfirmed(self):
        f=self.render(False)
        self.assertNotIn('3. 看懂這次資金配置與輪動差異',f.sections)
        self.assertNotIn('conic-gradient(',''.join(f.html))
        self.assertTrue(any('勾選上方確認' in m for m in f.messages))
    def test_confirmed_result_and_charts(self):
        f=self.render();html=''.join(f.html)
        self.assertIn('3. 看懂這次資金配置與輪動差異',f.sections)
        self.assertIn('conic-gradient(',html)
        self.assertIn('配置前後比較',html)
        self.assertEqual(len(f.tables),5)
        self.assertTrue(any('下一個完整封存週' in m for m in f.messages))
        self.assertTrue(all(title in f.expanders for title in ['查看價量數據與資料來源','進階：規則、輪轉紀錄與風控（選用）','查看六檔 ETF 與成本明細']))
    def test_blocked_source_no_allocation(self):
        f=self.render(source=ui.LATEST)
        self.assertFalse(any('資金配置與輪動差異' in z for z in f.sections))
        self.assertFalse(f.tables)
        self.assertTrue(any('協議尚未開始' in m for m in f.messages))
    def test_invalid_free_explanation(self):
        f=self.render(extra={'0050 可輪轉額度（元）':1000000000})
        self.assertTrue(any('0050' in w and '修正' in w for w in f.warnings))
        self.assertNotIn('3. 看懂這次資金配置與輪動差異',f.sections)
    def test_historical_source_label(self):
        f=self.render()
        self.assertTrue(any('歷史情境' in w and '不是今日' in w for w in f.warnings))
    def test_no_budget_pie(self):
        f=self.render(extra={'本月新增資金（元）':0})
        self.assertNotIn('conic-gradient(',''.join(f.html))
        self.assertTrue(any('本次新增金額為 0' in h for h in f.html))
