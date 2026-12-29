import unittest, tempfile, shutil, json, sys
from pathlib import Path
from datetime import timedelta, date
from types import ModuleType
from copy import deepcopy
from unittest.mock import patch
import numpy as np
import pandas as pd
from wealth_os.etf_v43 import bridge as b
from wealth_os.etf_v43.v43_execution import history as h,planner as p
from test_dwz_render import Recorder,load

class BridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data,cls.result,cls.fp,cls.err=b.load()
    def test_source_integrity_and_tamper(self):
        self.assertEqual(len(self.fp),64)
        self.assertLess(self.err,1e-6)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'archive';shutil.copytree(b.ROOT,path)
            with (path/'v43_execution/reference.csv').open('a') as f:f.write('modified')
            with self.assertRaises(ValueError):b.verify(path)
    def test_exact_reference_metrics(self):
        v=h.metrics(self.result['curves']['v43'])
        self.assertAlmostEqual(v['cagr'],.1980767540543602)
        self.assertAlmostEqual(v['mdd'],-.1987823571570031)
        self.assertAlmostEqual(v['nav'],9081960.615414876,places=6)
        self.assertEqual(v['principal'],4600000)
        self.assertEqual(v['rotations'],18)
    def test_latest_signal_details(self):
        rows,raw,gate=b.signal_rows(self.data,'2026-12-18')
        self.assertEqual([x['market'] for x in rows],['TWII','IXIC','SOX'])
        self.assertTrue(all(x['component_ok'] for x in rows))
        for r in rows:
            self.assertAlmostEqual(.65*r['week_z']+.35*r['month_z'],r['price'],places=7)
            self.assertAlmostEqual(.65*r['week_volume']+.35*r['month_volume'],r['volume'],places=7)
            self.assertLess(pd.Timestamp(r['observed']),pd.Timestamp(r['open']))
        np.testing.assert_allclose(raw,[.7/3,0,.7/3,0,.7/3,.3])
        self.assertTrue(gate.all())
    def test_archive_nrs_is_not_signal(self):
        rows=b.archived_nrs()
        self.assertEqual({x['標的'] for x in rows},{'0050.TW','QQQ','SOXX'})
        self.assertTrue(all(x['資料日']=='2026-12-24' for x in rows))
        self.assertFalse(any(x['原始正式訊號允許'] for x in rows))
        self.assertIsNone(next(x for x in rows if x['標的']=='0050.TW')['負面反應 NRS'])
    def test_all_dates_selectable(self):
        for d in self.data[2].index:
            rows,w,g=b.signal_rows(self.data,d)
            self.assertEqual(len(rows),3)
            self.assertAlmostEqual(w.sum(),1)
            for r in rows:
                if r['observed'] is not None:self.assertLess(pd.Timestamp(r['observed']),pd.Timestamp(r['open']))
    def test_preview_guards(self):
        mark=np.array([700000/3,0,700000/3,0,700000/3,300000]);d='2026-12-18'
        def preview(**kwargs):
            args=dict(data=self.data,signal_date=d,mark=mark,free=mark,budget=60000,mode='ROTATE',confirmed=True)
            args.update(kwargs);return b.preview(**args)
        for kw in [dict(confirmed=False),dict(veto=True),dict(annual=15),dict(last=date(2026,12,1))]:
            self.assertIsNone(preview(**kw)['result'])
        for kw in [dict(signal_date='2026-12-28'),dict(last=date(2026,12,19)),dict(budget=-1),dict(free=mark+1)]:
            with self.assertRaises(ValueError):preview(**kw)
        frozen=next(x for x in self.data[2].index if x in self.data[-1])
        self.assertIsNone(preview(signal_date=frozen)['result'])
        res=preview()['result'];self.assertIsNotNone(res)
        self.assertAlmostEqual(sum(res['after'])+res['fee'],mark.sum()+60000)
        self.assertEqual(preview(mode='DCA',annual=15,last=date(2026,12,17))['result']['rotation'],0)
    def test_grid_and_no_mutation(self):
        copies=[a.copy(deep=True) for a in self.data[:4]]
        grids=b.grid(self.data,'volume')
        self.assertEqual(len(grids),12)
        self.assertEqual(len({(x['cap'],x['step']) for x in grids}),12)
        base=next(x for x in grids if x['cap']==.15 and x['step']==.10)
        self.assertAlmostEqual(base['full']['cagr'],h.metrics(self.result['curves']['v43'])['cagr'])
        self.assertTrue(all(x['annual_max']<=15 for x in grids))
        self.assertEqual([x['train']['calmar'] for x in grids],sorted([x['train']['calmar'] for x in grids],reverse=True))
        for a,c in zip(self.data[:4],copies):pd.testing.assert_frame_equal(a,c)
        with self.assertRaises(ValueError):b.grid(self.data,'fake NRS')
    def test_variants(self):
        for conf in ('price','full'):
            g=b.grid(self.data,conf)
            self.assertEqual(len(g),12);self.assertTrue(all(x['confirmation']==conf for x in g))

class UIRecorder(Recorder):
    def radio(self,label,options,**kwargs):return self.widget(label,options[0],**kwargs)
    def button(self,label,**kwargs):return self.widget(label,False,**kwargs)
class UIRender(unittest.TestCase):
    def render(self,page,overrides=None):
        ui=UIRecorder(None,overrides=overrides)
        go=ModuleType("plotly.graph_objects");go.Figure=lambda spec:spec
        plotly=ModuleType("plotly");plotly.graph_objects=go
        with patch.dict(sys.modules,{'streamlit':ui,'plotly':plotly,'plotly.graph_objects':go}):
            mod=load('etf_v43_ui')
            getattr(mod,page)('2026-12-28',lambda items:ui.metrics.extend(items))
        return ui
    def test_original_rotation_default(self):
        ui=self.render('rotation_page')
        self.assertEqual(dict(ui.metrics)['模型正二原始目標'],'0.00%')
        self.assertIn('NRS 真實歷史檔｜獨立觀察，不作買賣觸發',ui.sections)
        self.assertFalse(ui.downloads)
    def test_hypothetical_rotation(self):
        ui=self.render('rotation_page',{'確認僅使用虛構歷史情境':True,'歷史預演模式':'ROTATE'})
        self.assertEqual(len(ui.figures),1)
        self.assertEqual(len(ui.downloads),1)
        json.dumps(ui.figures[0],allow_nan=False)
    def test_veto(self):
        ui=self.render('rotation_page',{'確認僅使用虛構歷史情境':True,'家庭風控暫停（情境）':True})
        self.assertFalse(ui.downloads);self.assertFalse(ui.figures)
    def test_lab_and_doe(self):
        ui=self.render('lab_page',{'執行 12 組歷史敏感度':True})
        self.assertEqual(dict(ui.metrics)['原版年化 TWR'],'19.81%')
        self.assertEqual(dict(ui.metrics)['最大回撤'],'-19.88%')
        self.assertEqual(len(ui.figures),1);json.dumps(ui.figures[0],allow_nan=False)
        self.assertEqual(len(ui.downloads),2)
        self.assertTrue(any(len(t)==12 and '訓練區排名' in t.columns for t in ui.tables))
