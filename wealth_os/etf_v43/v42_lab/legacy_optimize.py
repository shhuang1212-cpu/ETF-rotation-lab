"""Research only; Python 3 + numpy/pandas. Run: python optimize.py --source /path/to/unzipped_input --out results
Real ETF snapshots supplied by user; no API calls or order execution.
"""
import argparse, itertools, json
from pathlib import Path
import numpy as np
import pandas as pd
A=['0050','00685L','00662','00670L','00830','00865B']; M=['TWII','IXIC','SOX']; O=[0,2,4]; L=[1,3]; B=5
INITIAL=1_000_000; MONTHLY=60_000; TRAIN='2024-12-31'; TEST='2025-01-01'; START='2021-12-20'; END='2026-12-18'
FROZEN=pd.to_datetime(['2025-06-11','2025-06-12','2025-06-13','2025-06-16','2025-06-17','2026-07-01','2026-07-02','2026-07-03','2026-07-06','2026-11-11','2026-11-12','2026-11-13','2026-11-16'])

def load(source):
    frames=[]
    for t in A:
        d=pd.read_csv(source/'data/index_volume'/f'{t}.TW.csv',index_col='Date',parse_dates=True).sort_index()
        if t=='00662':
            ratio=d.loc['2026-11-09','Close']/d.loc['2026-11-06','Close']
            if .14<ratio<.28:
                assert abs(d.loc['2026-11-10','Close']-23.56)<.02
                d.loc[:'2026-11-06',['Open','Close']]/=5
        assert d.index.is_unique and d[['Open','Close']].gt(0).all().all()
        assert d.Close.pct_change().abs().max()<.45
        frames.append(d)
    assert all(f.index.equals(frames[0].index) for f in frames)
    op=pd.concat([f.Open.rename(t) for t,f in zip(A,frames)],axis=1).loc[START:END]
    cl=pd.concat([f.Close.rename(t) for t,f in zip(A,frames)],axis=1).loc[START:END]
    s=pd.read_csv(source/'dynamic_research/signals.csv',index_col='Date',parse_dates=True).sort_index()
    assert s.index.is_unique and s.index.isin(op.index).all() and s.index[0]==op.index[0]
    for m in M:
        before=pd.to_datetime(s[m+'_observed_close'],utc=True); at=pd.to_datetime(s[m+'_decision_open'],utc=True)
        assert (before.dropna()<at[before.notna()]).all()
        assert (at.dt.tz_convert('Asia/Taipei').dt.tz_localize(None).dt.normalize()==s.index).all()
    assert np.isfinite(op).all().all() and np.isfinite(cl).all().all()
    return op,cl,s

def base(o,l):
    x=np.zeros(6);x[O]=o/3;x[L]=l/2;x[B]=1-o-l;return x

def targets(s,o,l,tilt,low,high,mode,rotation=True):
    # Per-market core original target floor o/3 - .05 (satellite transfer is only 5pp total).
    # Leverage adjustment is funded only by the buffer (target minimum 10%, max leveraged 30%).
    p=np.column_stack([s[m+'_price_s'] for m in M]); v=np.column_stack([s[m+'_volume_s'] for m in M]); d=np.column_stack([s[m+'_delta_ratio'] for m in M]); a=np.column_stack([s[m+'_speed'] for m in M]); r=np.column_stack([s[m+'_ret'] for m in M]); n=np.column_stack([s[m+'_news'] for m in M]); ch=np.column_stack([s[m+'_score_change'] for m in M]); held=np.column_stack([s[m+'_held_low'].eq(True) for m in M]);
    valid=np.isfinite(p)&np.isfinite(r)&np.isfinite(ch); vok=np.isfinite(v)&np.isfinite(d)&np.isfinite(a)
    lowp=valid&(p<=low); highp=valid&(p>=high)
    steady=held&(r>=0); stall=(r<=.005)&(ch<=0)
    shrink=vok&(d<0)&(a<0)&(v<=.5)
    expand=vok&(d>0)&(a>0)&(v>=.5)
    selling=expand&(r<-.015); bounce=expand&(r>=.015)
    if mode=='price':
        up=lowp&steady; down=highp&stall; crisis=(p<0)&(r<-.025)
    else:
        up=lowp&steady&(shrink|bounce); down=highp&stall&(selling|shrink); crisis=(p<0)&selling
        if mode=='full':
            # NRS proxy: direction of news contrasted with price reaction; no imputation.
            up |= lowp&steady&vok&~selling&(n<=-5)
            down |= highp&stall&vok&(n>=5)
    down|=crisis
    w=np.tile(base(o,l),(len(s),1)); states=np.full(p.shape,'neutral',dtype=object)
    states[lowp]='low_unconfirmed';states[highp]='high_trend';states[up]='low_confirmed';states[down]='risk_reduce'
    for i in range(len(s)):
        for j,k in enumerate(L):
            # A confirmed low opens a new tilt; high trend does NOT trigger a sale.
            w[i,k]=max(0,l/2+tilt/2*(int(up[i,j])-int(down[i,j])))
        # A small additional leg is permitted when the SOX cue flags stress, but no synthetic SOX leveraged fund.
        if down[i,2]: w[i,L]*=.75
        lever_limit=min(.3,1-o-.10)
        if w[i,L].sum()>lever_limit: w[i,L]*=lever_limit/w[i,L].sum()
        w[i,B]=1-o-w[i,L].sum()
        if rotation:
            # Only 5pp of original tactical sleeve, from relatively high to confirmed low.
            candidates=np.flatnonzero(up[i]); donors=np.flatnonzero(valid[i])
            if len(candidates) and len(donors):
                j=candidates[np.argmin(p[i,candidates])]; k=donors[np.argmax(p[i,donors])]
                if j!=k and p[i,k]-p[i,j]>=1.25:
                    w[i,O[k]]-=.05;w[i,O[j]]+=.05
    assert (w>=-1e-10).all() and np.allclose(w.sum(axis=1),1) and (w[:,B]>=.10-1e-10).all()
    return pd.DataFrame(w,index=s.index,columns=A),pd.DataFrame(states,index=s.index,columns=M)

def persistent_targets(s,o,l,tilt,low,high,mode,rotation=True,hold=8):
    """Stateful recovery sleeve. Entry is confirmed; expiry/renewed selling stops it.
    Rank only the small unlevered satellite; allow a less extreme relative-value entry.
    """
    w0,states=targets(s,o,l,tilt,low,high,mode,False)
    p=np.column_stack([s[m+'_price_s'] for m in M]);v=np.column_stack([s[m+'_volume_s'] for m in M]);d=np.column_stack([s[m+'_delta_ratio'] for m in M]);a=np.column_stack([s[m+'_speed'] for m in M]);r=np.column_stack([s[m+'_ret'] for m in M]);ch=np.column_stack([s[m+'_score_change'] for m in M]);news=np.column_stack([s[m+'_news'] for m in M])
    valid=np.isfinite(p)&np.isfinite(r)&np.isfinite(ch);vok=np.isfinite(v)&np.isfinite(d)&np.isfinite(a)
    selling=vok&(v>=.5)&(d>0)&(a>0)&(r<-.015)
    gentle=vok&(((d<0)&(a<0)&(v<=.5))|((d>0)&(a>0)&(v>=.5)&(r>=.015)))
    relative=valid&(p<=.2)&(r>=0)&(ch>0)
    if mode!='price':relative &= gentle|((mode=='full')&vok&~selling&(news<=-5))
    w=np.tile(base(o,l),(len(s),1));expires=np.full(2,-1); rank_to=rank_from=-1;rank_end=-1
    for i in range(len(s)):
        for j,k in enumerate(L):
            st=states.iloc[i,j]
            if not valid[i,j] or p[i,j]>=.75 or st=='risk_reduce' or selling[i,j]:expires[j]=-1
            elif st=='low_confirmed' and expires[j]<i:expires[j]=i+hold-1
            active=expires[j]>=i
            w[i,k]=max(0,l/2+tilt/2*int(active)-tilt/2*int(st=='risk_reduce'))
        if states.iloc[i,2]=='risk_reduce': w[i,L]*=.75
        limit=min(.30,1-o-.10)
        if w[i,L].sum()>limit:w[i,L]*=limit/w[i,L].sum()
        w[i,B]=1-o-w[i,L].sum()
        if rotation:
            if rank_end>=i and (not valid[i,rank_to] or not valid[i,rank_from] or p[i,rank_from]-p[i,rank_to]<.25 or selling[i,rank_to] or r[i,rank_to]<-.03):rank_end=-1
            c=np.flatnonzero(relative[i]); donors=np.flatnonzero(valid[i])
            if rank_end<i and len(c) and len(donors):
                j=c[np.argmin(p[i,c])];k=donors[np.argmax(p[i,donors])]
                if j!=k and p[i,k]-p[i,j]>=.75:
                    rank_to,rank_from,rank_end=j,k,i+hold-1
            if rank_end>=i:
                w[i,O[rank_to]]+=.05; w[i,O[rank_from]]-=.05
    assert (w>=-1e-10).all() and np.allclose(w.sum(axis=1),1) and (w[:,B]>=.10-1e-10).all()
    return pd.DataFrame(w,index=s.index,columns=A),states

def metrics(curve,begin=None,end=None):
    d=curve.loc[begin:end]; prior=curve.loc[curve.index<d.index[0]]; u=prior.unit.iloc[-1] if len(prior) else 1.; start=prior.index[-1] if len(prior) else d.index[0]; span=(d.index[-1]-start).days/365.25
    x=d.unit/u; mdd=(x/x.cummax().clip(lower=1)-1).min(); cagr=x.iloc[-1]**(1/span)-1
    return {'cagr':float(cagr),'mdd':float(mdd),'calmar':float(cagr/max(-mdd,.005)),'nav':float(d.nav.iloc[-1]),'principal':float(d.principal.iloc[-1]),'rotations':int(d.rotation.sum()),'rotations_per_year':float(d.rotation.sum()/span),'cost':float(d.cost.sum()),'turnover':float(d.sell_ratio.sum()/span),'lever_mean':float((d['00685L']+d['00670L']).mean()),'lever_peak':float((d['00685L']+d['00670L']).max()),'min_buffer':float(d['00865B'].min()),'max_annual_rotations':int(d.groupby(d.index.year).rotation.sum().max())}

class Simulator:
    def __init__(self,op,cl,s):
        self.op=op;self.cl=cl;self.s=s;self.date=op.index;self.oa=op.to_numpy();self.ca=cl.to_numpy(); self.n=len(op);self.month=np.r_[False,self.date[1:].month!=self.date[:-1].month];self.freeze=self.date.isin(FROZEN);self.signal=self.date.isin(s.index);self.day=self.date.values.astype('datetime64[D]').astype(int);self.bin=np.searchsorted(s.index.values,self.date.values,side='right')-1
        self.ps=np.column_stack([s[m+'_price_s'] for m in M]);self.rr=np.column_stack([s[m+'_ret'] for m in M]);
    def run(self,desired,step=.05,cool=28,band=.025,pdf=False,monthly_only=False,fee_mult=1.,until=None):
        buy=.0015*fee_mult;sell=.0025*fee_mult; N=self.n if until is None else self.date.searchsorted(pd.Timestamp(until),side='right'); out=np.zeros((N,13)); h=np.zeros(6);cash=INITIAL;prev=INITIAL;unit=1.;principal=INITIAL;last=-100000; last_year=-1; annual=0
        tm=desired.to_numpy()[self.bin]
        for i in range(N):
            mark=h*self.oa[i]; pre=mark.sum()+cash;dep=MONTHLY if self.month[i] else 0.;cash+=dep;principal+=dep;total=pre+dep;target=tm[i];cost=0.;rot=0; sr=0.
            year=self.date[i].year
            if year!=last_year: annual=0;last_year=year
            if not self.freeze[i]:
                if i==0:
                    val=cash/(1+buy);mark=target*val;cost=cash-val;cash=0.
                else:
                    # New contributions first; use deficits rather than sell for rebalancing.
                    if cash>0:
                        if pdf:
                            p=self.ps[self.bin[i]]; dd=np.zeros(6)
                            for j,orig,lev in ((0,0,1),(1,2,3)):
                                if p[j]>1.2: dd[B]+=.5
                                elif p[j]<=.5: dd[lev]+=.5
                                else:
                                    dd[orig]+=.5 if j==0 else .25
                                    if j==1:dd[4]+=.25
                            frac=dd
                        else:
                            gap=np.maximum(target*total-mark,0.);frac=gap/gap.sum() if gap.sum()>0 else target
                        val=cash/(1+buy);mark+=frac*val;cost+=cash-val;cash=0.
                    tot=mark.sum(); wt=mark/tot; diff=target-wt
                    if self.signal[i] and self.day[i]-last>=cool and annual<15 and not monthly_only:
                        if pdf:
                            # PDF proxy: thresholds as printed, one 5pp transfer per eligible biweek, prioritize extreme.
                            p=self.ps[self.bin[i]]; action=None
                            for j in range(2):
                                orig,lev=(0,1) if j==0 else (2,3)
                                if p[j]>=2.2 and wt[B]<.20: cand=(lev,B,min(.05,max(0.,.20-wt[B]),max(0.,wt[lev]-.05)),abs(p[j]))
                                elif p[j]<=-1.8 and wt[B]>.05: cand=(B,lev,min(.05,wt[B]-.05),abs(p[j]))
                                elif p[j]>=1.8: cand=(lev,orig,min(.05,max(0.,wt[lev]-.05)),abs(p[j]))
                                elif p[j]<=-1.2: cand=(B,lev,min(.05,wt[B]-.05),abs(p[j])) if wt[B]>.20 else (orig,lev,min(.05,max(0.,wt[orig]-.075)),abs(p[j]))
                                else:continue
                                if cand[2]>1e-5 and (action is None or cand[3]>action[3]):action=cand
                            if action:
                                f,t,size,_=action; amount=tot*size;mark[f]-=amount;net=amount*(1-sell)/(1+buy);mark[t]+=net;cost+=amount-net;rot=1;sr=size
                        elif np.max(np.abs(diff))>=band:
                            neg=np.maximum(-diff,0.);pos=np.maximum(diff,0.);size=min(step,neg.sum());
                            if size>1e-8 and pos.sum()>0:
                                amount=size*tot;mark-=amount*neg/neg.sum();net=amount*(1-sell)/(1+buy);mark+=net*pos/pos.sum();cost+=amount-net;rot=1;sr=size
                        if rot: last=self.day[i];annual+=1
            h=mark/self.oa[i]; nav=(h*self.ca[i]).sum()+cash;unit*=pre/prev*nav/total;prev=nav
            out[i]=[nav,unit,principal,rot,cost,sr,*((h*self.ca[i])/nav),cash/nav]
        frame=pd.DataFrame(out,index=self.date[:N],columns=['nav','unit','principal','rotation','cost','sell_ratio',*A,'cash']);frame['drawdown']=frame.unit/frame.unit.cummax().clip(lower=1)-1
        assert np.isfinite(frame.to_numpy()).all() and (frame[A]>=-1e-10).all().all() and np.allclose(frame[A].sum(axis=1)+frame.cash,1)
        return frame

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--source',type=Path,required=True);parser.add_argument('--out',type=Path,default=Path('results'));args=parser.parse_args();out=args.out;out.mkdir(parents=True,exist_ok=True)
    op,cl,s=load(args.source);sim=Simulator(op,cl,s); trials=[]; specs={}; curves={};des={}
    def put(name,w,params,**kw):
        d=sim.run(w,until=TRAIN,**kw);q=metrics(d);trials.append({'model':name,**params,**q});specs[name]=(w,kw,params)
    fixes=[(1,0),(.7,0),(.8,0),(.6,0),(.7,.1),(.6,.1),(.6,.2),(.5,.3),(.4,.4),(.2,.6),(0,1),(.8,.1)]
    for o,l in fixes:
        w=pd.DataFrame(np.tile(base(o,l),(len(s),1)),index=s.index,columns=A);put(f'fixed_{int(o*100)}_{int(l*100)}',w,{'mode':'fixed','o':o,'l':l,'tilt':0,'low':None,'high':None,'rank':False})
    pdf=pd.DataFrame(np.tile(base(.4,.4),(len(s),1)),index=s.index,columns=A);put('pdf_proxy',pdf,{'mode':'pdf_proxy'},pdf=True,cool=14)
    for o,l in [(.6,0),(.6,.1),(.6,.2),(.7,0),(.7,.1),(.8,0)]:
        for tilt,(lo,hi),mode,rank in itertools.product([.05,.10,.15],[(-1,1.2),(-1.2,1.8)],['price','volume','full'],[True,False]):
            w,_=targets(s,o,l,tilt,lo,hi,mode,rank); name=f'{mode}_{int(o*100)}_{int(l*100)}_{int(tilt*100)}_{abs(lo)}_{hi}_r{int(rank)}';put(name,w,{'mode':mode,'o':o,'l':l,'tilt':tilt,'low':lo,'high':hi,'rank':rank})
    for o,l in [(.6,0),(.6,.1),(.6,.2),(.7,0),(.7,.1),(.8,0)]:
        for tilt,hold,mode,rank in itertools.product([.05,.10,.15],[4,8],['price','volume','full'],[True,False]):
            lo,hi=-1.2,1.8
            w,_=persistent_targets(s,o,l,tilt,lo,hi,mode,rank,hold)
            name=f'hold{hold}_{mode}_{int(o*100)}_{int(l*100)}_{int(tilt*100)}_r{int(rank)}'
            put(name,w,{'mode':mode,'o':o,'l':l,'tilt':tilt,'low':lo,'high':hi,'rank':rank,'hold':hold})
    tr=pd.DataFrame(trials);tr.to_csv(out/'training_trials.csv',index=False)
    selections={}
    for cap in [.20,.25,.30]:
        for label,modes in [('all',['fixed','price','volume','full']),('full',['full']),('fixed',['fixed']),('price',['price']),('volume',['volume'])]:
            g=tr[tr['mode'].isin(modes)&tr.mdd.ge(-cap)&tr.max_annual_rotations.le(15)].sort_values(['cagr','calmar'],ascending=False)
            if len(g):selections[f'{label}_mdd{int(cap*100)}']=g.iloc[0].model
    # Report training-declared best Calmar plus constraint frontier. No re-selection on check.
    best=tr[tr['mode'].isin(['fixed','price','volume','full'])].sort_values(['calmar','cagr'],ascending=False).iloc[0].model;selections['best_calmar']=best
    show=set(selections.values())|{n for n in specs if n.startswith('fixed_')}|{'pdf_proxy'}
    # Matched ablation at training-selected full model under MDD 25% (otherwise 30%), not on check.
    chosen=selections.get('full_mdd25',selections.get('full_mdd30',selections.get('full_mdd20')))
    if chosen:
        w,kw,p=specs[chosen]; builder=persistent_targets if p.get('hold') else targets; extra={'hold':p['hold']} if p.get('hold') else {};
        for mode,rank in [('price',p['rank']),('volume',p['rank']),('full',False)]:
            name=f'ablation_{mode}_r{int(rank)}'; ww,_=builder(s,p['o'],p['l'],p['tilt'],p['low'],p['high'],mode,rank,**extra);specs[name]=(ww,{},dict(p,mode=mode,rank=rank));show.add(name)
        specs['ablation_monthly_only']=(w,{'monthly_only':True},p);show.add('ablation_monthly_only');specs['ablation_double_cost']=(w,{'fee_mult':2},p);show.add('ablation_double_cost')
        delayed=w.shift(1);delayed.iloc[0]=base(p['o'],p['l']);specs['ablation_delay_week']=(delayed,{},p);show.add('ablation_delay_week')
        _,states=builder(s,p['o'],p['l'],p['tilt'],p['low'],p['high'],'full',p['rank'],**extra);states.to_csv(out/'selected_states.csv');w.to_csv(out/'selected_targets.csv')
    for cap in (20,25,30):
        selected=selections.get(f'all_mdd{cap}')
        if not selected:continue
        w,kw,p=specs[selected]
        if p.get('mode') not in ('price','volume','full'):continue
        builder=persistent_targets if p.get('hold') else targets; extra={'hold':p['hold']} if p.get('hold') else {}
        for label,mode,rank in [('price','price',p['rank']),('volume','volume',p['rank']),('full','full',p['rank']),('no_rank',p['mode'],False)]:
            n=f'cap{cap}_{label}';ww,_=builder(s,p['o'],p['l'],p['tilt'],p['low'],p['high'],mode,rank,**extra);specs[n]=(ww,{},dict(p,mode=mode,rank=rank));show.add(n)
        w.to_csv(out/f'cap{cap}_targets.csv',index_label='Date')
        for n,ww,kw2 in [(f'cap{cap}_double_cost',w,{'fee_mult':2}),(f'cap{cap}_monthly_only',w,{'monthly_only':True})]:
            specs[n]=(ww,kw2,p);show.add(n)
        delayed=w.shift(1);delayed.iloc[0]=base(p['o'],p['l']);n=f'cap{cap}_delay_week';specs[n]=(delayed,{},p);show.add(n)
    rows=[]
    for name in sorted(show):
        w,kw,p=specs[name];d=sim.run(w,**kw);d.to_csv(out/f'curve_{name}.csv',index_label='Date');curves[name]=d
        q={'model':name,**p};
        for stage,begin,end in [('full',None,None),('train',None,TRAIN),('check',TEST,None)]:q.update({stage+'_'+k:v for k,v in metrics(d,begin,end).items()})
        u=d.unit;yearly=u.groupby(u.index.year).last();yr=yearly/yearly.shift(fill_value=1)-1;q.update({f'year_{y}':z for y,z in yr.items()});rows.append(q)
    summary=pd.DataFrame(rows);summary.to_csv(out/'comparison.csv',index=False,encoding='utf-8-sig');(out/'selections.json').write_text(json.dumps({'selections':selections,'chosen_full':chosen,'trial_count':len(tr),'coverage':{m:float(s[m+'_news'].notna().mean()) for m in M}},indent=2));print(json.dumps(selections,indent=2));print(summary[['model','full_cagr','full_mdd','full_nav','full_rotations_per_year','train_cagr','train_mdd','check_cagr','check_mdd']].to_string(index=False))
if __name__=='__main__':main()
