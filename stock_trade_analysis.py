"""Pure, long-only scenario analysis. No orders, no fabricated market observations."""
import math
import numpy as np
import pandas as pd

CAPITAL, LOT, LOSS = 500_000, 100, 7_500
OHLCV = ["Open", "High", "Low", "Close", "Volume"]

def clean(frame):
    x = frame.copy()
    if not set(OHLCV).issubset(x.columns):
        raise ValueError("OHLCVが不足")
    x = x[OHLCV].apply(pd.to_numeric, errors="coerce")
    x.index = pd.DatetimeIndex(x.index)
    if x.index.hasnans or x.index.has_duplicates:
        raise ValueError("日時の欠損・重複")
    x = x.sort_index()
    valid = np.isfinite(x[OHLCV[:4]]).all(axis=1) & (x[OHLCV[:4]] > 0).all(axis=1)
    valid &= (x.Low <= x[["Open","Close"]].min(axis=1)) & (x.High >= x[["Open","Close"]].max(axis=1))
    x.loc[~valid, OHLCV[:4]] = np.nan
    x.Volume = x.Volume.where(np.isfinite(x.Volume) & (x.Volume >= 0))
    return x

def jst_index(frame):
    x = frame.copy()
    x.index = pd.DatetimeIndex(x.index)
    x.index = x.index.tz_localize("Asia/Tokyo") if x.index.tz is None else x.index.tz_convert("Asia/Tokyo")
    return x

def closed_bars(frame, mode, now):
    x = jst_index(clean(frame))
    now = pd.Timestamp(now)
    now = now.tz_localize("Asia/Tokyo") if now.tzinfo is None else now.tz_convert("Asia/Tokyo")
    if mode == "swing":
        # Deliberately exclude same-day daily bars even after close.
        x = x[x.index.date < now.date()]
        x.index = x.index.normalize()
        if x.index.has_duplicates:
            raise ValueError("日足の日付重複")
    else:
        clock = x.index.hour*60+x.index.minute
        # 5-minute bar starts, excluding the trading break and future/open bars.
        x = x[((clock>=540)&(clock<690) | (clock>=750)&(clock<930)) &
              (x.index.minute%5==0) & (x.index.weekday<5) &
              (x.index+pd.Timedelta(minutes=5)<=now)]
    return x

def finite(v):
    try:
        return float(v) if math.isfinite(float(v)) else None
    except (TypeError, ValueError):
        return None

def last(s):
    return finite(s.iloc[-1]) if len(s) else None

def n_wave(x):
    """Most recent confirmed A(low), B(high), C(higher low), no look-ahead."""
    pivots=[]
    for i in range(2,len(x)-2):
        h,l=x.High.iloc[i],x.Low.iloc[i]
        wh,wl=x.High.iloc[i-2:i+3],x.Low.iloc[i-2:i+3]
        hi=wh.notna().all() and h==wh.max() and (wh==h).sum()==1
        lo=wl.notna().all() and l==wl.min() and (wl==l).sum()==1
        if hi==lo: continue
        p=("H" if hi else "L", i, float(h if hi else l))
        if pivots and pivots[-1][0]==p[0]:
            if (p[2]>pivots[-1][2] if hi else p[2]<pivots[-1][2]):
                pivots[-1]=p
        else: pivots.append(p)
    # Latest three pivots must be L-H-L, or L-H-L-H (completed projection).
    triple=pivots[-3:] if pivots and pivots[-1][0]=="L" else pivots[-4:-1]
    if len(triple)!=3 or [p[0] for p in triple]!=["L","H","L"]: return None
    a,b,c=triple
    if not a[2]<c[2]<b[2] or x.Low.iloc[c[1]+1:].min()<c[2]: return None
    return dict(A=a[2],B=b[2],C=c[2],target=c[2]+b[2]-a[2],
                dates=[x.index[p[1]].isoformat() for p in triple])

def risk_plan(entry, support, atr):
    # Analytical levels in yen, NOT exchange-valid order ticks.
    entry=math.ceil(entry*10)/10
    stop=math.floor((support-0.25*atr)*10)/10
    if not 0<stop<entry: return None
    risk=round(entry-stop, 2)
    cost=round(entry*LOT,2); loss=round(risk*LOT,2)
    return dict(entry=entry, stop=stop, tp1=round(entry+risk,1), tp2=round(entry+2*risk,1),
                cost=cost, loss=loss, capital_ok=cost<=CAPITAL, loss_ok=loss<=LOSS,
                fit=cost<=CAPITAL and loss<=LOSS)

def analyze(stock, benchmark, mode, now, fundamentals=None):
    if mode not in ("swing","day"): raise ValueError("分析方式が不正")
    x=closed_bars(stock,mode,now)
    b=closed_bars(benchmark,mode,now) if benchmark is not None and len(benchmark) else None
    now=pd.Timestamp(now)
    now=now.tz_localize("Asia/Tokyo") if now.tzinfo is None else now.tz_convert("Asia/Tokyo")
    out=dict(mode=mode, metrics={}, checks=[], warnings=[], plans={}, wave=None, as_of=None, status="判定保留")
    if not len(x):
        out["warnings"].append("確定足なし"); return out
    stamp=x.index[-1]; out["as_of"]=stamp.isoformat()
    if b is not None and len(b):
        # Keep benchmark sessions including missing stock observations.
        x=x.reindex(b.index.union(x.index).sort_values())
    session=x[x.index.date==stamp.date()] if mode=="day" else x
    required=78 if mode=="swing" else 35
    m=out["metrics"]
    c,h,l,v=x.Close,x.High,x.Low,x.Volume
    m["終値"]=last(c)
    fresh=b is not None and len(b)>0 and b.index[-1]==stamp and last(b.Close) is not None
    if mode=="swing":
        # Weekend tolerance; longer closures are conservatively held.
        fresh=fresh and 1 <= (now.date()-stamp.date()).days <= 4
    else:
        fresh=fresh and stamp.date()==now.date() and pd.Timedelta(minutes=5)<=now-stamp<=pd.Timedelta(minutes=20)
        fresh=fresh and ((540<=now.hour*60+now.minute<690) or (750<=now.hour*60+now.minute<930))
    if not fresh: out["warnings"].append("最新性を確認できない／取引時間外：価格シナリオは保留")
    if len(x)<required or x[OHLCV[:4]].tail(required).isna().any().any():
        out["warnings"].append(f"連続確定OHLC {required}本が不足"); return out
    price=last(c)
    spans=(5,25,75) if mode=="swing" else (5,20,60)
    for n in spans: m[f"MA{n}"]=last(c.rolling(n).mean())
    delta=c.diff()
    up=delta.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    down=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    rsi=100-100/(1+up/down)
    m["RSI14"]=last(rsi.where((up+down)>0,50))
    macd=c.ewm(span=12,adjust=False,min_periods=12).mean()-c.ewm(span=26,adjust=False,min_periods=26).mean()
    sig=macd.ewm(span=9,adjust=False,min_periods=9).mean()
    m["MACD"]=last(macd); m["MACDシグナル"]=last(sig)
    tr=pd.concat([h-l,(h-c.shift()).abs(),(l-c.shift()).abs()],axis=1).max(axis=1)
    atr=last(tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean())
    m["ATR14"]=atr
    volavg=v.shift().rolling(20).mean()
    m["出来高"]=last(v); m["出来高比（前20本）"]=last(v/volavg.where(volavg>0))
    m["上昇足出来高比率（20本・需給代理）"]=None
    if v.tail(20).notna().all() and v.tail(20).sum()>0:
        m["上昇足出来高比率（20本・需給代理）"]=float(v.tail(20)[(c>x.Open).tail(20)].sum()/v.tail(20).sum()*100)
    for n in (5,20,60) if mode=="swing" else (5,20):
        rs=None
        if b is not None and len(x)>n:
            bc=b.Close.reindex(x.index)
            if c.iloc[-n-1:].notna().all() and bc.iloc[-n-1:].notna().all() and bc.iloc[-n-1]>0:
                rs=finite(100*(c.iloc[-1]/c.iloc[-n-1]-bc.iloc[-1]/bc.iloc[-n-1]))
        m[f"対TOPIX ETF RS{n}（pt）"]=rs
    fundamentals=fundamentals or {}
    for label in ("予想PER","実績PER","PBR","信用買残","信用売残"):
        val=finite(fundamentals.get(label))
        m[label]=val if val is not None and (val>=0 if "残" in label else val>0) else None
    buy,sell=m["信用買残"],m["信用売残"]
    m["信用倍率"]=buy/sell if buy is not None and sell is not None and sell>0 else None
    if mode=="swing":
        pe=m["予想PER"] or m["実績PER"]
        m["益回り（予想PER優先・%）"]=100/pe if pe else None
        if pe is None or m["PBR"] is None:
            out["warnings"].append("PER/PBRの一部または全部が未取得：割安性は判定保留")
        if m["信用倍率"] is None:
            out["warnings"].append("信用需給の実測値不足：出来高代理と区別")
        elif m["信用倍率"]>1:
            out["warnings"].append("信用買残が売残を上回る：将来の売り圧力に注意（倍率単独では判断しない）")
    if mode=="swing":
        ten=(h.rolling(9).max()+l.rolling(9).min())/2
        kij=(h.rolling(26).max()+l.rolling(26).min())/2
        sa=last(((ten+kij)/2).shift(26))
        sb=last(((h.rolling(52).max()+l.rolling(52).min())/2).shift(26))
        t,k=last(ten),last(kij)
        cloud=max(sa,sb)
        m.update({"転換線":t,"基準線":k,"雲上限":cloud,"雲下限":min(sa,sb),"遅行スパン比較・26日前終値":float(c.iloc[-27])})
        out["wave"]=n_wave(x.tail(100))
        if out["wave"]: m["N波動目標"]=out["wave"]["target"]
        high=float(h.iloc[-21:-1].max())
        supports=[z for z in (t,k,m["MA25"],cloud) if z<price]
        resistance=max(high,cloud)
        out["checks"] += [("雲上",price>cloud),("転換線 > 基準線",t>k),("遅行スパンが26日前終値より上",price>c.iloc[-27])]
    else:
        # No Ichimoku or N waves in day-trade mode.
        if len(session)<4 or session[OHLCV].isna().any().any() or session.Volume.sum()<=0:
            out["warnings"].append("当日5分足／出来高不足"); return out
        # Reject missing 5-minute slots inside the observed session, including missing opening bars.
        observed=session.index
        open_at=stamp.normalize()+pd.Timedelta(hours=9)
        expected=pd.date_range(open_at,stamp,freq="5min")
        minute=expected.hour*60+expected.minute
        expected=expected[((minute>=540)&(minute<690))|((minute>=750)&(minute<930))]
        if not observed.equals(expected):
            out["warnings"].append("当日5分足の途中欠測：VWAP・価格判定保留"); return out
        vw=float((((session.High+session.Low+session.Close)/3)*session.Volume).sum()/session.Volume.sum())
        m["当日VWAP（5分足近似）"]=vw
        high=float(session.High.iloc[:-1].max())
        supports=[z for z in (vw,m["MA20"]) if z is not None and z<price]
        resistance=max(high,vw)
        out["checks"].append(("当日VWAPより上",price>vw))
    m["直近高値（判定足除外）"]=high
    m["突破監視水準"]=resistance
    medium=m["MA25" if mode=="swing" else "MA20"]
    out["checks"] += [("短期MA > 中期MA",None if medium is None else m["MA5"]>medium),
        ("RSI 50〜70",None if m["RSI14"] is None else 50<=m["RSI14"]<=70),
        ("MACD > シグナル",None if m["MACDシグナル"] is None else m["MACD"]>m["MACDシグナル"]),
        ("出来高比 ≥ 1.2",None if m["出来高比（前20本）"] is None else m["出来高比（前20本）"]>=1.2),
        ("RS20 > 0",None if m["対TOPIX ETF RS20（pt）"] is None else m["対TOPIX ETF RS20（pt）"]>0)]
    if not fresh or atr is None or atr<=0 or price is None or any(ok is None for _,ok in out["checks"]):
        out["warnings"].append("必須指標不足または鮮度未確認：価格は提示しません"); return out
    # Avoid claiming a confirmation on a threshold already crossed; wait for retest or fresh high.
    entry=max(resistance,price)+0.1*atr
    support=max(supports) if supports else min(float(session.Low.tail(5).min()),resistance)
    out["plans"]["高値突破"]=risk_plan(entry,support,atr)
    if supports:
        pull=max(supports)
        lower=[z for z in supports if z<pull-0.1*atr]
        stopbase=max(lower) if lower else min(pull-0.5*atr,float(session.Low.tail(5).min()))
        out["plans"]["押し目反発"]=risk_plan(pull+0.1*atr,stopbase,atr)
    if mode=="swing" and out["wave"]:
        for p in out["plans"].values():
            if p:
                target=out["wave"]["target"]
                p["n_target"]=target
                p["n_rr"]=(target-p["entry"])/(p["entry"]-p["stop"])
                if p["n_rr"]<1:
                    out["warnings"].append("N波動目標までの余地が1R未満のシナリオあり：追い買いに注意")
    out["status"]="条件を満たすまで監視"
    if all(ok for _,ok in out["checks"]) and any(p and p["fit"] and p.get("n_rr",2)>=1 for p in out["plans"].values()):
        out["status"]="テクニカル条件達成・価格条件の確認待ち"
    elif not any(p and p["fit"] for p in out["plans"].values()):
        out["status"]="予算不適合・見送り"
    return out
