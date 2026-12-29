import unittest,json,hashlib,zipfile,sys
from io import BytesIO
from datetime import datetime,timezone
from unittest.mock import patch
from copy import deepcopy
from types import ModuleType
import pandas as pd
import numpy as np
from wealth_os.etf_v43 import market_ingest as m,bridge as b
from test_dwz_render import Recorder,load

NOW=pd.Timestamp('2027-01-02T12:00:00Z')
# All post-archive rows are synthetic fixtures, never displayed by deployed UI.
def make_fixture():
    old,fp=m.archived()
    def calendar(exchange,start,end):
        symbol='TWII' if exchange=='XTAI' else 'IXIC'
        dates=old[symbol].index
        past=dates[(dates>=start)&(dates<=end)]
        future=pd.bdate_range(dates[-1]+pd.Timedelta(days=1),end).difference(pd.to_datetime(['2026-12-25','2027-01-01']))
        idx=past.union(future)
        opened=idx.tz_localize('UTC')+pd.Timedelta(hours=1 if exchange=='XTAI' else 14,minutes=0 if exchange=='XTAI' else 30)
        closed=opened+pd.Timedelta(minutes=270 if exchange=='XTAI' else 390)
        return pd.DataFrame({'open':opened,'close':closed},index=idx)
    def fetch(symbol,start,end):
        frame=old[symbol].loc[start:end].copy()
        sch=calendar(m.market(symbol),start,end)
        dates=sch.index[sch.index>frame.index[-1]]
        cols=m.BASE if symbol in m.ETF else m.OHLC+['Volume']
        initial=frame[cols].iloc[-1]
        added=pd.DataFrame([initial*(1+.001*(i+1)) for i in range(len(dates))],index=dates)
        frame=pd.concat([frame[cols],added])
        if symbol in m.ETF:
            frame['Adj Close']=frame.Close;frame['Dividends']=0.;frame['Stock Splits']=0.
        return frame
    return old,fp,calendar,fetch

class CandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        old,fp,cal,f=make_fixture()
        cls.old=old;cls.fp=fp;cls.cal=staticmethod(cal);cls.fetch=staticmethod(f)
    def build(self,fetch=None,now=NOW,synthetic=True):
        return m.build_candidate(now,fetch or self.fetch,self.cal,synthetic=synthetic)
    def test_archive_independent_z_and_observation(self):
        for t in m.INDEX:
            w=m.baseline_check(t,'weekly');mo=m.baseline_check(t,'monthly')
            o=m.observe(t,w,mo)
            self.assertAlmostEqual(o['價格S'],w.iloc[-1].price_s,places=7)
            self.assertAlmostEqual(o['量能S'],w.iloc[-1].volume_s,places=7)
    def test_all_nine_pass_and_exact_append(self):
        r=self.build()
        self.assertTrue(r.passed,r.errors)
        self.assertEqual(set(r.frames),set(m.SYMBOLS))
        self.assertTrue(all(a['校驗']=='PASS' for a in r.audit))
        for t,f in r.frames.items():
            self.assertGreater(f.index.min(),self.old[t].index[-1])
            self.assertEqual(str(f.index[-1].date()),'2026-12-31')
        for obs in r.observations:
            self.assertEqual(obs['週末日'],'2026-12-31')
            self.assertEqual(obs['月末日'],'2026-12-31')
    def test_pending_week_month_excluded(self):
        r=self.build(now=pd.Timestamp('2026-12-22T12:00:00Z'))
        self.assertTrue(r.passed,r.errors)
        for x in r.observations:
            self.assertEqual(x['週末日'],'2026-12-17')
            self.assertEqual(x['月末日'],'2026-11-30')
        self.assertEqual(str(r.frames['IXIC'].index[-1].date()),'2026-12-21')
        self.assertEqual(str(r.frames['TWII'].index[-1].date()),'2026-12-22')
    def assert_block(self,symbol,change,reason):
        def fetch(t,a,z):
            q=self.fetch(t,a,z)
            return change(q) if t==symbol else q
        result=self.build(fetch)
        self.assertFalse(result.passed)
        self.assertFalse(result.frames)
        self.assertFalse(result.observations)
        self.assertTrue(any(reason in x for x in result.errors),result.errors)
        with self.assertRaises(ValueError):result.packet()
    def test_missing_session(self):
        self.assert_block('TWII',lambda q:q.drop(pd.Timestamp('2026-12-23')),'缺漏')
    def test_bad_volume_and_ohlc(self):
        def zero(q):
            q.loc['2026-12-23','Volume']=0;return q
        self.assert_block('SOX',zero,'非正值')
        def high(q):
            q.loc['2026-12-23','High']=1;return q
        self.assert_block('IXIC',high,'OHLC')
    def test_invalid_actions(self):
        def dividend(q):
            q.loc['2026-12-23','Dividends']=.2;return q
        self.assert_block('00865B',dividend,'除權息')
        self.assert_block('0050',lambda q:q.drop(columns='Stock Splits'),'分割欄')
    def test_inconsistent_overlap_scale(self):
        def edit(q):
            for c in ['Open','High','Low','Close']:q.loc['2026-12-15',c]*=1.02
            return q
        self.assert_block('TWII',edit,'重疊價格')
        def volume(q):
            q.loc['2026-12-15','Volume']*=1.1;return q
        self.assert_block('SOX',volume,'重疊成交量')
    def test_etf_small_scale_alignment(self):
        def f(t,a,z):
            q=self.fetch(t,a,z)
            if t=='0050':q[['Open','Close','Adj Close']]*=1.01
            return q
        r=self.build(f);self.assertTrue(r.passed,r.errors)
        a=next(x for x in r.audit if x['標的']=='0050')
        self.assertAlmostEqual(a['價格尺度係數'],1/1.01,places=8)
        np.testing.assert_allclose(r.frames['0050'],self.build().frames['0050'])
    def test_duplicate_and_unscheduled_date(self):
        self.assert_block('TWII',lambda q:pd.concat([q,q.iloc[[-1]]]),'重複')
        def weekend(q):
            q.loc[pd.Timestamp('2026-12-26')]=q.iloc[-1];return q
        self.assert_block('SOX',weekend,'日曆外')
    def test_unsettled_current_etf_bar_ignored(self):
        def fetch(t,a,z):
            q=self.fetch(t,a,z)
            if t=='0050':q.loc['2026-12-22','Adj Close']=np.nan
            return q
        r=self.build(fetch,now=pd.Timestamp('2026-12-22T04:00:00Z'))
        self.assertTrue(r.passed,r.errors)
        self.assertEqual(str(r.frames['0050'].index[-1].date()),'2026-12-21')
    def test_provider_failure_no_leak(self):
        def f(t,a,z):
            if t=='SOX':raise RuntimeError('https://secret.example/?key=secret')
            return self.fetch(t,a,z)
        r=self.build(f);self.assertFalse(r.passed);self.assertNotIn('secret',str(r.errors))
    def test_packet_checksums_no_synthetic_export(self):
        with self.assertRaises(ValueError):self.build().packet()
        # Test serialization independently with a candidate marked non-synthetic only in the unit test.
        r=self.build(synthetic=False);self.assertTrue(r.passed,r.errors)
        with zipfile.ZipFile(BytesIO(r.packet())) as z:
            man=json.loads(z.read('manifest.json'))
            self.assertEqual(man['status'],'candidate_only_not_released')
            self.assertEqual(man['archive_fingerprint'],self.fp)
            self.assertEqual(len(man['sha256']),15)
            for k,v in man['sha256'].items():self.assertEqual(hashlib.sha256(z.read(k)).hexdigest(),v)
    def test_archive_unchanged_and_excessive_window(self):
        before=b.verify();self.build();self.assertEqual(before,b.verify())
        r=self.build(now=pd.Timestamp('2027-12-31T00:00:00Z'));self.assertFalse(r.passed)
        self.assertIn('延展區間',r.errors[0])
    def test_truncated_calendar_cannot_complete_period(self):
        def f(ex,a,z):return self.cal(ex,a,z).loc[:'2026-12-22']
        r=m.build_candidate(pd.Timestamp('2026-12-22T12:00Z'),self.fetch,f,synthetic=True)
        self.assertFalse(r.passed);self.assertIn('交易日曆',r.errors[0])
    def test_calendar_uncertainty_block(self):
        def f(*args):raise RuntimeError('unavailable')
        r=m.build_candidate(NOW,self.fetch,f,synthetic=True)
        self.assertFalse(r.passed);self.assertIn('交易日曆',r.errors[0])

class UIRecorder(Recorder):
    def button(self,label,**kwargs):return self.widget(label,False,**kwargs)
class UIRender(unittest.TestCase):
    def test_default_no_network(self):
        ui=UIRecorder(None)
        with patch.dict(sys.modules,{'streamlit':ui}),patch.object(m,'live_fetch',side_effect=AssertionError('unexpected network')):
            page=load('market_ingest_ui');page.render()
        self.assertIn('公開行情候選擷取',ui.sections)
        self.assertFalse(ui.downloads)
    def test_success_and_failed_refresh(self):
        old,fp,cal,f=make_fixture()
        res=m.build_candidate(NOW,f,cal,synthetic=True)
        self.assertTrue(res.passed,res.errors)
        ui=UIRecorder(None,overrides={'擷取並校驗最新完整行情':True})
        with patch.dict(sys.modules,{'streamlit':ui}),patch.object(m,'build_candidate',return_value=res):
            page=load('market_ingest_ui');page.render(NOW)
        self.assertIn('最近完整週／月｜三市場研究分數',ui.sections)
        self.assertFalse(ui.downloads)
        with patch.dict(sys.modules,{'streamlit':ui}),patch.object(m,'build_candidate',side_effect=RuntimeError('private URL')):
            page=load('market_ingest_ui');ui.keys.clear();ui.sections.clear();page.render(NOW)
        self.assertNotIn('最近完整週／月｜三市場研究分數',ui.sections)
        self.assertEqual(ui.session_state[page.KEY],{'error':'候選擷取中止（RuntimeError）'})
