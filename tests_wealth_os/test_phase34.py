"""Offline fixtures only; no network or publication."""
import json
import subprocess
import tempfile
import unittest
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import pandas as pd
from wealth_os.etf_v43 import nrs_research as n, nrs_vintage as v

AT='2026-12-26T02:20:00+00:00'
NEXT='2026-12-26T03:20:00+00:00'
# Fixture only: two regular sessions plus Dec24 NY early close, holiday Dec25.
def fake_calendar(exchange,start,end):
    days=pd.bdate_range(start,end).difference(pd.to_datetime(['2026-12-25','2027-01-01']))
    tz='Asia/Taipei' if exchange=='XTAI' else 'America/New_York'
    opens=[];closes=[]
    for d in days:
        op=d+pd.Timedelta(hours=9,minutes=0 if exchange=='XTAI' else 30)
        cl=d+pd.Timedelta(hours=13,minutes=30) if exchange=='XTAI' else d+pd.Timedelta(hours=13 if d==pd.Timestamp('2026-12-24') else 16)
        opens.append(op.tz_localize(tz).tz_convert('UTC'))
        closes.append(cl.tz_localize(tz).tz_convert('UTC'))
    return pd.DataFrame({'open':opens,'close':closes},index=days)

def source():
    status=(n.b.OBS/n.STATUS).read_bytes()
    cfg={'system':{'version':'fixture-v1','formal_signal_allowed':False},'targets':{t:{} for t in v.TICKERS}}
    return {'data/nrs_daily_metrics.csv':(n.b.OBS/n.CSV).read_bytes(),
            'data/nrs_status.json':status,'data/nrs_events.csv':b'fixture-only\n','nrs_config.json':json.dumps(cfg).encode(),
            'nrs_daily_job.py':b'# fixture-only\n'}

def changed(blobs,*,status_at=None,change_metric=False):
    out=deepcopy(blobs)
    status=json.loads(out['data/nrs_status.json'])
    if status_at:status['updated_at_utc']=status_at
    if change_metric:
        x=status['latest_ticker_metrics'][1];x['nrs_pos']=-1.2
        frame=pd.read_csv(BytesIO(out['data/nrs_daily_metrics.csv']))
        frame.loc[(frame.ticker==x['ticker'])&(frame.as_of_date==x['as_of_date']),'nrs_pos']=x['nrs_pos']
        out['data/nrs_daily_metrics.csv']=frame.to_csv(index=False).encode()
    out['data/nrs_status.json']=json.dumps(status).encode()
    return out

class VintageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.blobs=source()
    def make(self,blobs=None,at=AT,mode='daily-tagged',cal=fake_calendar,run='100',trigger='workflow_run'):
        return v.make(blobs or self.blobs,'a'*40,'b'*40,mode,trigger,run,'1',at,'fixture-4.9',cal)

    def test_latest_only_no_formal_permission(self):
        x=self.make()
        self.assertEqual(len(x['rows']),3)
        self.assertEqual({r['metrics']['as_of_date'] for r in x['rows']},{'2026-12-24'})
        self.assertEqual({r['session_status'] for r in x['rows']},{'CURRENT_COMPLETE'})
        self.assertEqual(x['observed_at_utc'],AT)
        self.assertFalse(x['formal_signal_allowed'])
        self.assertEqual(sum(r['research_sample'] for r in v.observations([x])),2)
        self.assertFalse(any(r['formal_eligible'] for r in v.observations([x])))

    def test_same_input_no_new_version_or_timestamp(self):
        with tempfile.TemporaryDirectory() as td:
            a=self.make();path=v.append(a,td)
            original=path.read_bytes()
            self.assertIsNone(v.append(self.make(at=NEXT,run='101'),td))
            self.assertEqual(path.read_bytes(),original)
            self.assertEqual(len(v.load(td)),1)

    def test_changed_input_preserves_first_revision(self):
        with tempfile.TemporaryDirectory() as td:
            a=self.make();p=v.append(a,td);before=p.read_bytes()
            b=self.make(changed(self.blobs,status_at='2026-12-26T03:00:00+00:00',change_metric=True),at=NEXT,run='101')
            q=v.append(b,td);self.assertNotEqual(p,q)
            records=v.load(td)
            self.assertEqual(p.read_bytes(),before)
            rows=v.observations(records)
            self.assertEqual(sum(x['first_observation'] for x in rows),3)
            self.assertEqual(sum(x['changed_revision'] for x in rows),1)
            self.assertEqual(sum(x['research_sample'] for x in rows),2)
            first=v.first_asof(records,'QQQ','2026-12-24','2026-12-26T04:00:00Z')
            self.assertEqual(first['nrs_pos'],-1.2432)
            self.assertEqual(first['observed_at_utc'],AT)
            self.assertEqual(rows[-2]['nrs_pos'],-1.2)
            self.assertFalse(rows[-2]['formal_eligible'])

    def test_no_backdating_and_strict_cutoff(self):
        x=self.make()
        self.assertIsNone(v.first_asof([x],'QQQ','2026-12-24','2026-12-24T22:00:00Z'))
        self.assertIsNone(v.first_asof([x],'QQQ','2026-12-24',AT))
        self.assertIsNotNone(v.first_asof([x],'QQQ','2026-12-24','2026-12-26T02:20:01Z'))
        self.assertIsNone(v.first_asof([x],'QQQ','2026-12-23','2026-12-26T02:20:01Z'))
        with tempfile.TemporaryDirectory() as td:
            v.append(self.make(at=NEXT),td)
            with self.assertRaises(ValueError):v.append(self.make(changed(self.blobs,change_metric=True)),td)

    def test_input_timestamp_future_rejected(self):
        with self.assertRaises(ValueError):self.make(at='2026-12-26T01:00:00Z')

    def test_expired_source_no_research(self):
        x=self.make(at='2026-12-29T23:00:00Z')
        self.assertEqual({r['session_status'] for r in x['rows']},{'STALE'})
        self.assertFalse(any(r['research_sample'] for r in v.observations([x])))

    def test_backfill_and_unknown_are_not_research_samples(self):
        for mode in ('unknown','backfill-tagged'):
            x=self.make(mode=mode)
            self.assertFalse(any(r['research_sample'] for r in v.observations([x])))

    def test_early_close_and_grace(self):
        # Christmas Eve NY closes 18:00Z, grace through 19:00Z.
        a=changed(self.blobs,status_at='2026-12-24T18:59:59+00:00')
        x=self.make(a)
        us=[r for r in x['rows'] if r['metrics']['ticker']!='0050.TW']
        self.assertEqual({r['session_status'] for r in us},{'UNCONFIRMED_SESSION'})
        b=changed(self.blobs,status_at='2026-12-24T19:00:00+00:00')
        self.assertEqual({r['session_status'] for r in self.make(b)['rows']},{'CURRENT_COMPLETE'})

    def test_truncated_calendar_fails(self):
        def trunc(ex,start,end):return fake_calendar(ex,start,end).iloc[:-12]
        with self.assertRaises(ValueError):self.make(cal=trunc)
        def wrong(ex,start,end):
            a=fake_calendar(ex,start,end);a['close']+=pd.Timedelta(days=1);return a
        with self.assertRaises(ValueError):self.make(cal=wrong)

    def test_source_missing_inconsistent_or_version_change(self):
        for mutation in ('missing','latest','version','config','future_flag'):
            x=deepcopy(self.blobs);s=json.loads(x['data/nrs_status.json'])
            if mutation=='missing':x.pop('data/nrs_events.csv')
            elif mutation=='latest':s['latest_ticker_metrics'][0].pop('nrs_pos')
            elif mutation=='version':s['version']='v2'
            elif mutation=='config':
                cfg=json.loads(x['nrs_config.json']);cfg['system']['formal_signal_allowed']=True;x['nrs_config.json']=json.dumps(cfg).encode()
            else:s['formal_signal_allowed']=True
            x['data/nrs_status.json']=json.dumps(s).encode()
            with self.assertRaises(ValueError,msg=mutation):self.make(x)

    def test_tampering_rejected_even_when_json_valid(self):
        with tempfile.TemporaryDirectory() as td:
            x=self.make();p=v.append(x,td)
            y=deepcopy(x);y['rows'][0]['metrics']['nrs_pos']=0
            p.write_bytes(v.canonical(y))
            with self.assertRaises(ValueError):v.load(td)
            y['rows'][0]['row_sha256']=v.digest(y['rows'][0]['metrics'])
            # Recompute row hash still does not match immutable filename.
            p.write_bytes(v.canonical(y))
            with self.assertRaises(ValueError):v.load(td)

    def test_tampered_complete_state_and_formal_flag_rejected(self):
        x=self.make(at='2026-12-29T23:00:00Z')
        x['rows'][0]['session_status']='CURRENT_COMPLETE'
        with self.assertRaises(ValueError):v.validate(x)
        x=self.make();x['formal_signal_allowed']=True
        with self.assertRaises(ValueError):v.validate(x)

    def test_invalid_or_duplicate_records_are_not_displayed(self):
        with tempfile.TemporaryDirectory() as td:
            a=self.make();p=v.append(a,td)
            b=self.make(at=NEXT)
            (Path(td)/v.filename(b)).write_bytes(v.canonical(b))
            with self.assertRaises(ValueError):v.load(td)

    def test_csv_contains_lineage_no_private_data(self):
        x=self.make()
        q=pd.read_csv(BytesIO(v.csv_bytes([x])))
        self.assertEqual(len(q),3)
        self.assertTrue(q['first_observation'].all())
        self.assertFalse(q['formal_eligible'].any())
        self.assertIn('source_commit',q)
        self.assertIn('market_close_utc',q)
        self.assertNotIn('title',q.columns)

    def test_source_mode_matches_original_message(self):
        self.assertEqual(v.mode_from_subject('chore(nrs): update NRS v1.3.0 data (daily) [skip ci]'),'daily-tagged')
        self.assertEqual(v.mode_from_subject('chore(nrs): update NRS v1.3.0 data (backfill) [skip ci]'),'backfill-tagged')
        self.assertEqual(v.mode_from_subject('manual daily correction'),'unknown')

    def test_reads_pinned_git_bytes_not_worktree(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            def git(*args):return subprocess.check_output(['git','-C',td,*args],stderr=subprocess.DEVNULL)
            git('init','-q');git('config','user.email','test@example.invalid');git('config','user.name','Test')
            for rel,raw in self.blobs.items():
                p=root/rel;p.parent.mkdir(exist_ok=True,parents=True);p.write_bytes(raw)
            git('add','.');git('commit','-qm','chore(nrs): update NRS v1.3.0 data (daily) [skip ci]')
            (root/'data/nrs_status.json').write_text('mutable worktree')
            data,commit,status_commit,mode=v.read_git_source(root)
            self.assertEqual(data,self.blobs);self.assertEqual(commit,status_commit)
            self.assertEqual(mode,'daily-tagged')

    def test_first_failed_does_not_get_replaced(self):
        a=self.make(mode='backfill-tagged')
        b=self.make(changed(self.blobs,status_at='2026-12-26T03:00:00+00:00'),at=NEXT)
        rows=v.observations([a,b])
        self.assertFalse(any(r['research_sample'] for r in rows))

    def test_empty_store_never_loads_historical_archive(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(v.load(td),[])
            self.assertEqual(v.observations([]),[])

class VintageUITests(unittest.TestCase):
    def render(self,records):
        import sys
        from unittest.mock import patch
        from test_dwz_render import Recorder,load
        class UI(Recorder):
            def columns(self,n):return [self]*n
            def metric(self,label,value,**kwargs):self.metrics.append((label,value))
        ui=UI(None,session={'unchanged':123})
        with patch.dict(sys.modules,{'streamlit':ui}),patch.object(v,'load',return_value=records):
            page=load('nrs_vintage_ui')
            page.render('2026-12-26T04:00:00Z')
        self.assertEqual(ui.session_state,{'unchanged':123})
        return ui
    def test_empty_page_no_fake_data_or_export(self):
        ui=self.render([])
        self.assertEqual(dict(ui.metrics),{'已封存來源版本':'0','首次觀測市場日':'0','前瞻研究候選':'0','正式訊號可用':'0'})
        self.assertFalse(ui.downloads)
    def test_populated_page_preserves_null_and_export_lineage(self):
        packet=v.make(source(),'a'*40,'b'*40,'daily-tagged','workflow_run','100','1',AT,'fixture',fake_calendar)
        ui=self.render([packet])
        self.assertEqual(dict(ui.metrics),{'已封存來源版本':'1','首次觀測市場日':'3','前瞻研究候選':'2','正式訊號可用':'0'})
        self.assertEqual(len(ui.downloads),1)
        self.assertTrue(pd.isna(ui.tables[0].loc[ui.tables[0]['代理標的'].eq('0050.TW'),'負面 NRS'].iloc[0]))
        q=pd.read_csv(BytesIO(ui.downloads[0][1]))
        self.assertIn('model_code_sha256',q.columns)
        self.assertFalse(q['formal_eligible'].any())
