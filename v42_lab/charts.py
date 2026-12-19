"""Six aligned Plotly panels with true-data-only K bars and trade hover details."""
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from .engine import A,M,L,weekly_bars,ASSET_LABELS
ASSET_COLORS=dict(zip(A,['#78baff','#f2c85b','#a5a1fa','#ffab67','#e891c1','#63d9c5']))
MODEL_COLORS={'V4.2 優選':'#63e6be','情境試算':'#63e6be','固定80/20':'#8cb7ff','純0050':'#c8d1df','純00685L':'#f1b65a'}
def annualized(d):
    t=(d.index-d.index[0]).days/365.25
    return pd.Series(np.where(t>=1,(d.unit**(1/np.maximum(t,1/365.25))-1)*100,np.nan),index=d.index)
def transition_text(g):
    return '<br>'.join(f'{r.source} → {r.destination}：{r.net_buy:,.0f} 元' for r in g.itertuples())
def figure(source,ticker,result,curves):
    d=result['curve'];s=result['signals'];t=result['trades'];p=result['transfers']
    week,full=weekly_bars(source,ticker,d.index[-1])
    week=week.loc[d.index[0]:]
    # A partial final W-THU period is not represented as completed K line.
    week=week.loc[week.index<=d.index[-1]]
    title=(ticker+' 週 K 線（真實 OHLC）') if full else (ticker+' 週開收盤 K 棒（無高低資料，不畫影線）')
    f=make_subplots(rows=6,cols=1,shared_xaxes=True,vertical_spacing=.042,
        row_heights=[.30,.14,.17,.14,.14,.11],
        subplot_titles=(title+' ＋ 20週MA ＋ 輪轉標記','價格 S（市場指數）','買賣軌跡（占資產%；下方賣出色階為已實現報酬）','累積 TWR 報酬率','年化 TWR（滿一年起繪）','每日回撤'))
    # Use explicit body-only bar for ETFs; missing high/low is not silently manufactured.
    if full:
        f.add_candlestick(x=week.index,open=week.Open,high=week.High,low=week.Low,close=week.Close,
            increasing_line_color='#e66d75',decreasing_line_color='#39a78e',name='完整週K',row=1,col=1)
    else:
        f.add_bar(x=week.index,y=(week.Close-week.Open),base=week.Open,width=4*86400000,
            marker_color=np.where(week.Close>=week.Open,'#e66d75','#39a78e'),name='週開收盤實體',
            customdata=week[['Open','Close']].to_numpy(),hovertemplate='%{x|%Y-%m-%d}<br>開盤 %{customdata[0]:.2f}<br>收盤 %{customdata[1]:.2f}<extra></extra>',row=1,col=1)
    f.add_scatter(x=week.index,y=week.MA20,name='20週MA',line=dict(color='#a9b9ce',dash='dash',width=1.4),row=1,col=1)
    src=pd.read_csv(Path(source)/'data/index_volume'/f'{ticker+(".TW" if ticker in A else "")}.csv',index_col='Date',parse_dates=True)
    # 00662 split/display alignment uses the exact source normalizer used by the model.
    from .legacy_ma import daily
    src=daily(Path(source),ticker)
    events={'債券 → 正二':([],[],'#f6d16c','triangle-up'),
            '原型／債券 → 正二':([],[],'#f0a95d','triangle-up'),
            '正二 → 原型／債券':([],[],'#f789a4','triangle-down'),
            '其他輪轉':([],[],'#8cb7ff','diamond')}
    display={}
    for dt,q in p.groupby('Date'):
        dst=q.destination.isin(['00685L','00670L']);srclev=q.source.isin(['00685L','00670L'])
        if dst.any():key='債券 → 正二' if q.loc[dst,'source'].eq('00865B').all() else '原型／債券 → 正二'
        elif srclev.any():key='正二 → 原型／債券'
        else:key='其他輪轉'
        y=src.loc[:dt,'Close'].iloc[-1]
        events[key][0].append(dt);events[key][1].append(y);display[dt]=transition_text(q)
    for name,(x,y,color,symbol) in events.items():
        if x:
            f.add_scatter(x=x,y=y,mode='markers',name=name,marker=dict(symbol=symbol,color=color,size=12,line=dict(width=.6,color='#121b29')),
                customdata=[display[z] for z in x],hovertemplate='%{x|%Y-%m-%d}<br>'+name+'<br>%{customdata}<extra></extra>',row=1,col=1)
            # permanent labels only for leveraged rotations, compact dates to avoid overcrowding
            if name!='其他輪轉':
                for i,(dt,yy) in enumerate(zip(x,y)):
                    f.add_annotation(x=dt,y=yy,text=dt.strftime('%m/%d')+' '+name,showarrow=True,arrowhead=1,arrowcolor=color,ax=0,ay=-27-22*(i%2),font=dict(size=10,color=color),bgcolor='rgba(15,23,42,.83)',row=1,col=1)
    for m,color,name in [('TWII','#8cbcff','台股 S'),('IXIC','#b3a1f0','NASDAQ S'),('SOX','#92cdbd','費半 S')]:
        f.add_scatter(x=s.index,y=s[m+'_price_s'],mode='lines',name=name,line=dict(width=1.25,color=color),
                      customdata=s[[m+'_volume_s',m+'_delta_ratio',m+'_news']].to_numpy(),
                      hovertemplate='%{y:.2f}<br>量能S %{customdata[0]:.2f}<br>差量比 %{customdata[1]:.2%}<br>新聞代理 %{customdata[2]:.2f}pp<extra>%{fullData.name}</extra>',row=2,col=1)
    for value,color in [(-1.2,'#e7c36a'),(0,'#7b8fa6'),(1.8,'#e99aa1')]:f.add_hline(y=value,line=dict(color=color,dash='dot',width=1),row=2,col=1)
    # Explicit base stacking: week bodies use base, all trade bars stack independently through cumulative bases.
    monthly=t[t.kind=='月存'].groupby('Date').asset_pct.sum()*100
    f.add_bar(x=monthly.index,y=monthly,base=0,marker_color='rgba(155,165,180,.38)',width=3*86400000,name='月存占比',row=3,col=1)
    pos={};neg={}
    for tk in A:
        b=t[(t.kind=='轉換')&(t.side=='買')&(t.ETF==tk)];y=b.asset_pct*100;base=[pos.get(dt,0) for dt in b.Date]
        for dt,v,old in zip(b.Date,y,base):pos[dt]=old+v
        f.add_bar(x=b.Date,y=y,base=base,width=8*86400000,name=ASSET_LABELS[tk],marker_color=ASSET_COLORS[tk],customdata=b[['amount','fee']].to_numpy(),
            hovertemplate='買入 '+tk+'<br>%{y:.2f}%<br>金額 %{customdata[0]:,.0f}<br>費用 %{customdata[1]:,.0f}<extra></extra>',row=3,col=1)
        sold=t[(t.kind=='轉換')&(t.side=='賣')&(t.ETF==tk)];y=-sold.asset_pct*100;base=[neg.get(dt,0) for dt in sold.Date]
        for dt,v,old in zip(sold.Date,y,base):neg[dt]=old+v
        f.add_bar(x=sold.Date,y=y,base=base,width=8*86400000,name='賣出 '+tk,showlegend=False,
            marker=dict(color=sold.realized_roi*100,colorscale=[[0,'#25835e'],[30/290,'#f6f0c2'],[1,'#cc4652']],cmin=-30,cmax=260,
                        showscale=bool(len(sold)) and tk==next((a for a in A if len(t[(t.side=='賣')&(t.ETF==a)])),None),colorbar=dict(title='賣出 ROI %',len=.16,y=.48)),
            customdata=sold[['amount','realized_roi','realized_pnl']].to_numpy(),hovertemplate='賣出 '+tk+'<br>%{y:.2f}%<br>金額 %{customdata[0]:,.0f}<br>已實現ROI %{customdata[1]:.2%}<br>損益 %{customdata[2]:,.0f}<extra></extra>',row=3,col=1)
    for name,q in curves.items():
        color=MODEL_COLORS.get(name,'#8cb7ff');primary=name in ('V4.2 優選','情境試算')
        for row,y in [(4,(q.unit-1)*100),(5,annualized(q)),(6,q.drawdown*100)]:
            f.add_scatter(x=q.index,y=y,mode='lines',name=name,legendgroup=name,showlegend=row==4,
                line=dict(color=color,width=2.5 if primary else 1.3,dash='solid' if primary else 'dot'),
                hovertemplate='%{y:.2f}%<extra>%{fullData.name}</extra>',row=row,col=1)
    for row,name in enumerate(('調整價／指數','S 值','資產 %','累積 %','年化 %','回撤 %'),1):
        f.update_yaxes(title_text=name,row=row,col=1,gridcolor='rgba(155,173,192,.12)',zerolinecolor='#8a9aad')
    f.update_layout(template='plotly_dark',paper_bgcolor='#111827',plot_bgcolor='#131d2b',height=1440,
        margin=dict(l=65,r=75,t=100,b=45),legend=dict(orientation='h',y=1.065,font=dict(size=10)),hovermode='x unified',barmode='overlay',dragmode='zoom')
    f.update_xaxes(rangeslider_visible=False,showgrid=False,showspikes=True,spikemode='across+toaxis',spikecolor='#8bc3f5',spikedash='dot',spikesnap='cursor',range=[d.index[0],d.index[-1]])
    return f
