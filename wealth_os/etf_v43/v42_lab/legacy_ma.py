"""V4.1 controlled 20-week MA gate research; run python backtest_ma.py --source input --out results.
Price estimates are historical snapshots. No order execution.
"""
from pathlib import Path
import argparse, itertools, json, hashlib
import numpy as np
import pandas as pd
from .legacy_optimize import A,M,L,B,INITIAL,MONTHLY,TRAIN,TEST,FROZEN,load,base,targets,persistent_targets,metrics,Simulator

def daily(source,ticker):
    name=ticker if ticker in M else ticker+'.TW'
    d=pd.read_csv(source/'data/index_volume'/f'{name}.csv',index_col='Date',parse_dates=True).sort_index()
    assert d.index.is_unique and d.Close.notna().all() and d.Close.gt(0).all()
    if ticker=='00662':
        ratio=d.loc['2026-11-09','Close']/d.loc['2026-11-06','Close']
        if .14<ratio<.28:
            assert abs(d.loc['2026-11-10','Close']-23.56)<.02
            d.loc[:'2026-11-06',['Open','Close']]/=5
    # Remove stale (not tradable) artificial marks from the ETF's own MA observations.
    if ticker=='0050':d=d.drop(FROZEN[:5],errors='ignore')
    if ticker=='00662':d=d.drop(FROZEN[-4:],errors='ignore')
    return d

def ma_observations(source,s):
    """Use W-THU closes in signal's observed completed week; MA includes that close.
    Select real final trade date, ensure time strictly before the Taiwan opening decision.
    Full market closure weeks contribute no weekly close. Never fill missing MA.
    """
    result=pd.DataFrame(index=s.index)
    proof=[]
    for m,etf,tz in [('TWII','0050','Asia/Taipei'),('IXIC','00662','America/New_York')]:
        observed=pd.to_datetime(s[m+'_observed_close'],utc=True)
        opened=pd.to_datetime(s[m+'_decision_open'],utc=True)
        obs_day=observed.dt.tz_convert(tz).dt.tz_localize(None).dt.normalize()
        periods=obs_day.dt.to_period('W-THU')
        for typ,t in [('index',m),('etf',etf)]:
            d=daily(source,t)
            w=d.Close.groupby(d.index.to_period('W-THU')).agg(['last','count'])
            w['last_date']=pd.Series(d.index,index=d.index).groupby(d.index.to_period('W-THU')).last()
            w['ma']=w['last'].rolling(20,min_periods=20).mean()
            w['gap']=w['last']/w['ma']-1
            sel=w.reindex(pd.PeriodIndex(periods,freq='W-THU')).set_axis(s.index)
            if typ=='index':
                # The source must match the exact observation date; if not, no new lever entry.
                same=sel.last_date.eq(obs_day)&observed.notna()&(observed<opened)
                available=observed
            else:
                available=pd.to_datetime(sel.last_date).dt.tz_localize('Asia/Taipei').add(pd.Timedelta(hours=13,minutes=30)).dt.tz_convert('UTC')
                same=observed.notna()&available.notna()&(available<opened)
            gap=sel.gap.where(same)
            valid=gap.notna()
            assert (available[valid]<opened[valid]).all()
            assert (sel['last_date'][valid]<=s.index.to_series()[valid]).all()
            assert (sel['last'][valid]>0).all() and (sel.ma[valid]>0).all()
            np.testing.assert_allclose(gap[valid],sel['last'][valid]/sel.ma[valid]-1,rtol=1e-12)
            result[f'{typ}_{m}_close']=sel['last'].where(same)
            result[f'{typ}_{m}_ma20']=sel.ma.where(same)
            result[f'{typ}_{m}_gap']=gap
            result[f'{typ}_{m}_price_date']=sel.last_date.where(same)
            result[f'{typ}_{m}_available_utc']=available.where(same)
            result[f'{m}_decision_open_utc']=opened
            result[f'{m}_source_observed_utc']=observed
            proof.append({'source':typ,'market':m,'ticker':t,'weeks':len(s),'available':int(valid.sum()),'unavailable':int((~valid).sum()),'first_ready':str(gap.first_valid_index().date()),'max_gap_age_days':float((s.index.to_series()-sel.last_date).dt.days[valid].max())})
    return result,pd.DataFrame(proof)

class MASimulator(Simulator):
    """Copy the V4 accounting, modify only permitted leverage buys or targets."""
    def run_ma(self,desired,allowed,policy='entry',step=.05,cool=28,band=.025,fee_mult=1.,until=None):
        if policy not in ('entry','target'):raise ValueError(policy)
        buy=.0015*fee_mult;sell=.0025*fee_mult
        N=self.n if until is None else self.date.searchsorted(pd.Timestamp(until),side='right')
        out=np.zeros((N,22));h=np.zeros(6);cash=INITIAL;prev=INITIAL;unit=1.;principal=INITIAL;last=-100000;last_year=-1;annual=0
        tm=desired.to_numpy()[self.bin]; gates=allowed.to_numpy(dtype=bool)[self.bin]
        def target_for(raw,allow,mark,total):
            q=raw.copy()
            for k,g in zip(L,allow):
                if not g:
                    before=q[k]
                    # Entry-only: keep the existing holdings if V4 still wishes to hold,
                    # but disallow any positive purchase. Target mode: set target to zero.
                    q[k]=min(before,mark[k]/total) if policy=='entry' else 0.
                    q[B]+=before-q[k]
            assert abs(q.sum()-1)<1e-9 and (q>=-1e-10).all()
            return q
        for i in range(N):
            mark=h*self.oa[i]; pre=mark.sum()+cash;dep=MONTHLY if self.month[i] else 0.;cash+=dep;principal+=dep;total=pre+dep
            raw=tm[i];allowed_i=gates[i];cost=0.;rot=0;sr=0.; buys=np.zeros(6);sells=np.zeros(6)
            year=self.date[i].year
            if year!=last_year:annual=0;last_year=year
            if not self.freeze[i]:
                if i==0:
                    target=target_for(raw,allowed_i,mark,total)
                    val=cash/(1+buy);mark=target*val;buys=mark.copy();cost=cash-val;cash=0.
                else:
                    if cash>0:
                        target=target_for(raw,allowed_i,mark,total)
                        gap=np.maximum(target*total-mark,0.)
                        for k,g in zip(L,allowed_i):
                            if not g:gap[k]=0.
                        frac=gap/gap.sum() if gap.sum()>1e-8 else target.copy()
                        for k,g in zip(L,allowed_i):
                            if not g:frac[B]+=frac[k];frac[k]=0.
                        val=cash/(1+buy);added=frac*val;mark+=added;buys+=added;cost+=cash-val;cash=0.
                    tot=mark.sum();wt=mark/tot
                    target=target_for(raw,allowed_i,mark,tot)
                    diff=target-wt
                    if self.signal[i] and self.day[i]-last>=cool and annual<15 and np.max(np.abs(diff))>=band:
                        neg=np.maximum(-diff,0.);pos=np.maximum(diff,0.)
                        for k,g in zip(L,allowed_i):
                            if not g:pos[B]+=pos[k];pos[k]=0.
                        size=min(step,neg.sum())
                        if size>1e-8 and pos.sum()>0:
                            amount=size*tot;removed=amount*neg/neg.sum();mark-=removed;sells+=removed
                            net=amount*(1-sell)/(1+buy);added=net*pos/pos.sum();mark+=added;buys+=added
                            cost+=amount-net;rot=1;sr=size
                        if rot:last=self.day[i];annual+=1
            assert all(g or buys[k]<1e-7 for k,g in zip(L,allowed_i)), f'blocked lever purchase {self.date[i]}'
            h=mark/self.oa[i];nav=(h*self.ca[i]).sum()+cash;unit*=pre/prev*nav/total;prev=nav
            out[i]=[nav,unit,principal,rot,cost,sr,*((h*self.ca[i])/nav),cash/nav,buys[1],buys[3],sells[1],sells[3],float(allowed_i[0]),float(allowed_i[1]),raw[1],raw[3],dep]
        cols=['nav','unit','principal','rotation','cost','sell_ratio',*A,'cash','buy_00685L','buy_00670L','sell_00685L','sell_00670L','gate_TWII','gate_IXIC','raw_target_00685L','raw_target_00670L','deposit']
        frame=pd.DataFrame(out,index=self.date[:N],columns=cols);frame['drawdown']=frame.unit/frame.unit.cummax().clip(lower=1)-1
        assert np.isfinite(frame.to_numpy()).all() and (frame[A]>=-1e-10).all().all() and np.allclose(frame[A].sum(axis=1)+frame.cash,1)
        assert frame.principal.iloc[-1]==INITIAL+frame.deposit.sum()
        assert not frame.loc[frame.index.intersection(FROZEN),'rotation'].any()
        dates=frame.index[frame.rotation.eq(1)];assert (dates.to_series().diff().dropna()>=pd.Timedelta(days=cool)).all()
        assert frame.groupby(frame.index.year).rotation.sum().max()<=15 and frame.sell_ratio.max()<=step+1e-10
        return frame

def summarize(z):
    q={}
    for stage,begin,end in [('full',None,None),('train',None,TRAIN),('check',TEST,None)]:
        x=z.loc[begin:end];q.update({stage+'_'+k:v for k,v in metrics(z,begin,end).items()})
        q[f'{stage}_lever_buy_days']=int(x[['buy_00685L','buy_00670L']].sum(axis=1).gt(1e-7).sum())
        q[f'{stage}_lever_buys_twd']=float(x[['buy_00685L','buy_00670L']].sum().sum())
        q[f'{stage}_lever_sell_days']=int(x[['sell_00685L','sell_00670L']].sum(axis=1).gt(1e-7).sum())
    u=z.unit.groupby(z.index.year).last();q.update({f'year_{y}':v for y,v in (u/u.shift(fill_value=1)-1).items()})
    return q

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--source',type=Path,required=True);ap.add_argument('--out',type=Path,default=Path('results'));args=ap.parse_args()
    out=args.out;out.mkdir(parents=True,exist_ok=True)
    op,cl,s=load(args.source);old=Simulator(op,cl,s);sim=MASimulator(op,cl,s)
    ma,proof=ma_observations(args.source,s);ma.to_csv(out/'ma_signal_audit.csv',index_label='Date');proof.to_csv(out/'ma_coverage.csv',index=False)
    all_true=pd.DataFrame(True,index=s.index,columns=['TWII','IXIC'])
    models={}; rows=[]; baseline_cols=['nav','unit','principal','rotation','cost','sell_ratio',*A,'cash','drawdown'];active=[]
    # Exact named V4 baseline params: 3 profiles, price/volume/quantity; matched four-indicator variants.
    # Persistence 4/8 weeks is exploratory, separately labeled, not conflated with adding MA.
    profiles=[.60,.70,.80]; modes=['volume','full']; holds=[0,4,8]
    for o,mode,hold in itertools.product(profiles,modes,holds):
        if hold==0:w,states=targets(s,o,0,.15,-1.2,1.8,mode,True)
        else:w,states=persistent_targets(s,o,0,.15,-1.2,1.8,mode,True,hold)
        # Prior winners have no active cross-original rotation, retain V4 exact logic.
        key=f'core{int(o*100)}_{mode}_hold{hold}'
        z=sim.run_ma(w,all_true)
        ref=old.run(w)
        pd.testing.assert_frame_equal(z[baseline_cols],ref,check_exact=False,rtol=1e-10,atol=1e-8)
        config=dict(core=o,lever_base=0.,buffer=1-o,tilt=.15,mode=mode,hold=hold,ma_source='none',threshold=0.,policy='none')
        n=key+'_baseline';models[n]=(w,all_true,'entry')
        r={'model':n,**config,**summarize(z),'active_target_market_weeks':int(w.iloc[:,L].gt(1e-9).sum().sum()),'blocked_target_market_weeks':0}
        rows.append(r)
        if mode=='volume' and hold==0:
            z.to_csv(out/f'curve_{n}.csv',index_label='Date')
            for j,m in enumerate(['TWII','IXIC']):
                for date in w.index[w.iloc[:,L[j]].gt(1e-9)]:
                    active.append({'profile':o,'date':date,'market':m,'target':float(w.loc[date,A[L[j]]]),'index_gap':ma.loc[date,f'index_{m}_gap'],'etf_gap':ma.loc[date,f'etf_{m}_gap'],'price_s':s.loc[date,m+'_price_s'],'volume_s':s.loc[date,m+'_volume_s'],'delta_ratio':s.loc[date,m+'_delta_ratio'],'news_proxy':s.loc[date,m+'_news']})
        for typ,th,pol in itertools.product(['etf','index'],[0.,.05,.10],['entry','target']):
            gates=pd.DataFrame({m:ma[f'{typ}_{m}_gap'].le(-th)&ma[f'{typ}_{m}_gap'].notna() for m in ['TWII','IXIC']},index=s.index)
            # Strictly lower than MA for the zero threshold, exact equality not eligible.
            if th==0.:
                gates=pd.DataFrame({m:ma[f'{typ}_{m}_gap'].lt(0) for m in ['TWII','IXIC']},index=s.index)
            n=f'{key}_{typ}_{int(th*100)}_{pol}';models[n]=(w,gates,pol)
            z=sim.run_ma(w,gates,pol)
            blocked=int((w.iloc[:,L].to_numpy().astype(float)>1e-9).__and__(~gates.to_numpy()).sum())
            q={'model':n,**config,'ma_source':typ,'threshold':th,'policy':pol,**summarize(z),'active_target_market_weeks':r['active_target_market_weeks'],'blocked_target_market_weeks':blocked};rows.append(q)
            if mode=='volume' and hold==0:
                z.to_csv(out/f'curve_{n}.csv',index_label='Date')
        print(f'{key}: baseline verified and twelve alternatives complete',flush=True)
    # Three fixed controls, and reference PDF proxy using unchanged V4 approximation.
    for o in profiles:
        w=pd.DataFrame(np.tile(base(o,0),(len(s),1)),index=s.index,columns=A);n=f'fixed_{int(o*100)}';z=sim.run_ma(w,all_true)
        rows.append({'model':n,'core':o,'lever_base':0.,'buffer':1-o,'mode':'fixed','hold':0,'ma_source':'none','threshold':0.,'policy':'none',**summarize(z),'active_target_market_weeks':0,'blocked_target_market_weeks':0});z.to_csv(out/f'curve_{n}.csv',index_label='Date');models[n]=(w,all_true,'entry')
    pd.DataFrame(active).to_csv(out/'v4_positive_target_weeks.csv',index=False)
    comp=pd.DataFrame(rows);comp.to_csv(out/'comparison.csv',index=False,encoding='utf-8-sig')
    # Predefined primary test: ETF price MA, current V4 volume signal, no persistence.
    primary=comp.query("mode=='volume' and hold==0 and (ma_source=='etf' or ma_source=='none')").copy()
    primary.to_csv(out/'matched_primary.csv',index=False,encoding='utf-8-sig')
    # Training-only choice per profile: choose best CAGR subject to each profile's original DD budget;
    # no selection on check period. Baseline must be allowed, tied metrics prefer simpler gate.
    choices={}
    for o,cap in [(.60,.20),(.70,.20),(.80,.25)]:
        p=primary[primary.core.eq(o)&primary.train_mdd.ge(-cap)]
        if len(p):
            p=p.assign(gate_complex=p.ma_source.ne('none').astype(int)).sort_values(['train_cagr','gate_complex','threshold'],ascending=[False,True,True])
            name=p.iloc[0].model;choices[f'primary_{int(o*100)}']=name
    # Exploratory choose best MA plus persistent changes by training, separate from primary.
    for o,cap in [(.60,.20),(.70,.20),(.80,.25)]:
        p=comp[comp.core.eq(o)&comp.train_mdd.ge(-cap)]
        if len(p):
            p=p.assign(gate_complex=p.ma_source.ne('none').astype(int)).sort_values(['train_cagr','gate_complex','hold','threshold'],ascending=[False,True,True,True])
            choices[f'exploratory_{int(o*100)}']=p.iloc[0].model
    # Stress matched primary choices: fee double, gate and target delayed by one weekly observation.
    stress=[]
    for group,name in choices.items():
        w,g,pol=models[name];z=sim.run_ma(w,g,pol);z.to_csv(out/f'curve_selected_{group}.csv',index_label='Date')
        pd.concat([w,g.add_prefix('gate_')],axis=1).to_csv(out/f'target_selected_{group}.csv',index_label='Date')
        for label,ww,gg,fee in [('double_cost',w,g,2.),('one_week_delay',w.shift(1).fillna(pd.Series(base(float(comp.loc[comp.model.eq(name),'core'].iloc[0]),0),index=A)),g.shift(1,fill_value=False),1.)]:
            variant=sim.run_ma(ww,gg,pol,fee_mult=fee);stress.append({'group':group,'model':name,'test':label,**summarize(variant)})
    pd.DataFrame(stress).to_csv(out/'stress.csv',index=False)
    (out/'selections.json').write_text(json.dumps(choices,indent=2),encoding='utf-8')
    (out/'validation.txt').write_text('PASS: latest completed W-THU observation timestamp before decision; original exact signal date; 20 actual weekly observations; 00662 split / known stale marks; exact V4 simulator reproduction for 18 baselines; no positive leveraged purchases when gate closed incl monthly deposits; finite nonnegative weights; equal capital; 5pp sell cap; cooldown, yearly rotation and suspensions. Historical validation only.\n',encoding='utf-8')
    print('CASES',len(comp),'CHOICES',choices,flush=True)
    print(primary[['model','full_cagr','full_mdd','full_nav','full_rotations_per_year','full_lever_buy_days','blocked_target_market_weeks','train_cagr','check_cagr']].to_string(index=False),flush=True)
if __name__=='__main__':main()
