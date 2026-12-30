"""Synthetic test evidence; never installed as actual snapshots."""
import unittest
import tempfile
from pathlib import Path
from copy import deepcopy
import pandas as pd
import numpy as np
from wealth_os.etf_v43 import joint_vintage as j, market_ingest as m, nrs_vintage as v
from test_phase35 import prospective

NOW=pd.Timestamp('2027-01-08T00:05:00Z')

def fixture():
    old,fp=j._seed()
    def calendar(ex,start,end):
        # Keep the real archived dates; synthetic future schedule only.
        base=old['TWII' if ex=='XTAI' else 'IXIC'].index
        future=pd.bdate_range(max(start,base[-1]+pd.Timedelta(days=1)),end).difference(pd.to_datetime(['2026-12-25','2027-01-01']))
        ix=base[(base>=start)&(base<=end)].union(future)
        tz='Asia/Taipei' if ex=='XTAI' else 'America/New_York'
        opened=(ix+pd.Timedelta(hours=9,minutes=0 if ex=='XTAI' else 30)).tz_localize(tz).tz_convert('UTC')
        return pd.DataFrame({'open':opened,'close':opened+pd.Timedelta(minutes=270 if ex=='XTAI' else 390)},index=ix)
    def fetch(symbol,start,end):
        ix=calendar(m.market(symbol),start,end).index
        if symbol in old:
            q=old[symbol]
            base=q.loc[start:end].copy()
            dates=ix[ix>q.index[-1]]
            # Deterministic values across rolling captures.
            vals=[q.iloc[-1]*(1+.0003*(x-q.index[-1]).days) for x in dates]
            return pd.concat([base,pd.DataFrame(vals,index=dates,columns=q.columns)])
        vals=np.arange(len(ix))*.015+50
        return pd.DataFrame({'Open':vals,'Close':vals+.01,'Adj Close':(vals+.01)*.99,'Stock Splits':0.,'Dividends':0.},index=ix)
    return old,fp,calendar,fetch

class JointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old,cls.fp,cal,fetch=fixture()
        cls.cal=staticmethod(cal);cls.fetch=staticmethod(fetch)
        cls.prep=j.prepare(NOW,[],cls.old,cls.fp,fetch,cal,capture=True)
        cls.packet=j.seal(cls.prep,[],cls.old,NOW+pd.Timedelta(minutes=2),'fixture','fixture','a'*40,'1','1')
    def test_nine_sources_and_hash(self):
        p=self.packet
        self.assertEqual(set(p['markets']),set(m.INDEX));self.assertEqual(set(p['etfs']),set(m.ETF))
        self.assertFalse(p['formal']);self.assertEqual(p['week_end'],'2027-01-14')
        self.assertTrue(all(x['observation']['週末日']=='2027-01-07' for x in p['markets'].values()))
        self.assertTrue(all(len(x['overlap'])==10 for x in p['markets'].values()))
    def test_append_hash_chain_and_idempotency(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=j.append(self.packet,tmp);self.assertIsNotNone(path)
            self.assertIsNone(j.append(self.packet,tmp))
            rows,history,fp=j.load(tmp);self.assertEqual(rows,[self.packet])
            next_at=NOW+pd.Timedelta(days=7)
            prep=j.prepare(next_at,rows,history,fp,self.fetch,self.cal,capture=True)
            x=j.seal(prep,rows,history,next_at+pd.Timedelta(minutes=2),'fixture','fixture','b'*40,'2','1')
            j.append(x,tmp);self.assertEqual(len(j.load(tmp)[0]),2)
            path.unlink()
            with self.assertRaises(ValueError):j.load(tmp)
    def test_probe_not_publishable(self):
        x=j.prepare(NOW,[],self.old,self.fp,self.fetch,self.cal,capture=False)
        self.assertIsNone(x['window'])
        with self.assertRaises(ValueError):j.seal(x,[],self.old,NOW,'fixture','fixture','a'*40,'1','1')
    def test_first_session_only(self):
        self.assertIsNone(j.decision_window(NOW+pd.Timedelta(days=3),self.cal))
        self.assertIsNone(j.decision_window('2027-01-01T00:05Z',self.cal))
        self.assertIsNotNone(j.decision_window('2027-01-04T00:05Z',self.cal))
        self.assertIsNone(j.decision_window('2027-01-08T00:59Z',self.cal))
        self.assertIsNone(j.prepare(NOW,[self.packet],self.old,self.fp,self.fetch,self.cal,capture=True))
    def test_deadline(self):
        with self.assertRaises(ValueError):j.seal(self.prep,[],self.old,'2027-01-08T00:59Z','fixture','fixture','a'*40,'1','1')
    def test_missing_index(self):
        def f(t,a,b):
            q=self.fetch(t,a,b)
            return q.drop(pd.Timestamp('2027-01-07')) if t=='TWII' else q
        with self.assertRaises(j.SourceError):j.prepare(NOW,[],self.old,self.fp,f,self.cal,capture=True)
    def test_etf_missing_action(self):
        def f(t,a,b):
            q=self.fetch(t,a,b);return q.drop(columns='Stock Splits') if t=='0050' else q
        with self.assertRaises(j.SourceError):j.prepare(NOW,[],self.old,self.fp,f,self.cal,capture=True)
    def test_tamper_recompute(self):
        for edit in ('factor','overlap','calendar','etf'):
            x=deepcopy(self.packet)
            if edit=='factor':x['markets']['TWII']['observation']['價格S']+=1
            if edit=='overlap':x['markets']['TWII']['overlap'][0][-1]*=2
            if edit=='calendar':x['markets']['TWII']['calendar']=x['markets']['TWII']['calendar'][:-30]
            if edit=='etf':x['etfs']['0050']['bars'][0][3]*=2
            with self.assertRaises(ValueError):j._validate_record(x,None,dict(self.old),self.fp)
    def test_pair_exact_and_late(self):
        x=prospective()
        x['source_updated_at_utc']='2027-01-07T22:30:00+00:00'
        x['observed_at_utc']='2027-01-08T00:03:00+00:00'
        for r in x['rows']:
            r['metrics']['as_of_date']='2027-01-07'
            r['expected_at_source']=r['expected_at_capture']='2027-01-07'
            r['market_close_utc']='2027-01-07T05:30:00+00:00' if r['metrics']['ticker']=='0050.TW' else '2027-01-07T21:00:00+00:00'
            r['row_sha256']=v.digest(r['metrics'])
        v.validate(x)
        rows=j.joined([self.packet],[x],'2027-01-08T01:10Z')
        self.assertEqual(sum(r['group'] is not None for r in rows),2)
        x['observed_at_utc']='2027-01-08T01:02:00+00:00'
        self.assertEqual(sum(r['group'] is not None for r in j.joined([self.packet],[x],'2027-01-08T01:10Z')),0)
    def test_coverage_no_fake_outcomes(self):
        q=j.coverage([self.packet],[],'2027-01-08T01:10Z',self.cal)
        self.assertEqual(len(q['expected']),2);self.assertEqual(len(q['outcomes']),0)
        self.assertEqual(len(q['groups']),0);self.assertFalse(q['formal']);self.assertFalse(q['evaluated'])
    def test_outcome_exact_four_weeks_and_same_version(self):
        later=deepcopy(self.packet)
        later['observed_at_utc']='2027-02-12T00:05:00+00:00'
        later['week_end']='2027-02-18'
        later['decision_date']='2027-02-12'
        expected=j.expected_decisions('2027-02-12T02:00Z',self.cal)
        last=next(r['decision_date'] for r in expected if r['week_end']=='2027-02-11')
        for item in later['etfs'].values():
            item['bars']=[['2027-01-08',1,1,1,1,0,0,0],[last,1,1,1,1,0,0,0]]
        self.assertEqual(j.outcome_windows([self.packet,later],expected)['2027-01-14']['four_week_end'],last)
        bad=deepcopy(later);bad['provider_version']='different'
        self.assertFalse(j.outcome_windows([self.packet,bad],expected))
        bad=deepcopy(later);bad['etfs']['0050']['bars'].pop()
        self.assertFalse(j.outcome_windows([self.packet,bad],expected))
    def test_no_retroactive_prior_data(self):
        self.assertIsNone(j.decision_window('2026-12-25T00:05Z',self.cal))
        self.assertEqual(len(j.expected_decisions('2026-12-30T01:10Z',self.cal)),0)
