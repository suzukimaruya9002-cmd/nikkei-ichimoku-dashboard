import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import yfinance as yf

st.set_page_config(page_title="株価｜一目均衡表", page_icon="📈", layout="wide")
st.markdown("""<style>
html, body, [data-testid="stAppViewContainer"], [data-testid="stHeader"], [data-testid="stSidebar"] {background-color:#050505!important;color:#f4f4f4!important}
[data-testid="stAppViewContainer"] {background: #050505!important}
[data-testid="stMetric"] {background:#0b0b0b;border:1px solid #292b35;border-radius:7px;padding:7px 9px}
[data-testid="stMetricValue"] {color:#f5f5f5!important}
[data-testid="stMetricDelta"] {color:#f5c400!important}
[data-testid="stExpander"] {background:#0b0b0b;border-color:#292b35!important}
[data-testid="stCaptionContainer"] {color:#a5a6b3!important}
button[kind="primary"] {background:#f4c400!important;color:#080808!important}

.block-container {padding: 4.5rem 0.8rem 3rem;max-width:1200px}
h1 {font-size:1.5rem!important;margin-bottom:.25rem!important}
h2 {font-size:1.15rem!important}
[data-testid="stMetricValue"] {font-size:1.35rem}
[data-testid="stMetricLabel"] {font-size:.75rem}
div[data-testid="stHorizontalBlock"] {gap:.4rem}
@media(max-width:700px) {
.block-container {padding:4.5rem .55rem 2rem}
[data-testid="stMetricValue"] {font-size:1.15rem}
[data-testid="stMetricDelta"] {font-size:.7rem}
}
</style>""",unsafe_allow_html=True)

st.markdown("""<style>
.block-container {padding-top: 5rem !important;}
@media(max-width:700px){.block-container {padding-top: 5.5rem !important;}}
</style>""", unsafe_allow_html=True)
st.title("株価｜一目均衡表")
@st.cache_data(ttl=60,show_spinner=False)
def gold_spot_quote():
    import json
    from urllib.request import urlopen, Request
    with urlopen(Request("https://xaus.com/api/v1/spot?compact=1",headers={"User-Agent":"GoldResearchDashboard/1.0"}),timeout=12) as response:
        data=json.load(response)
    state=data.get("data_state",{})
    stamp=pd.to_datetime(state.get("as_of") or data.get("updated_at"),utc=True,errors="coerce")
    price=float(data["spot_usd_oz"])
    if not np.isfinite(price) or price<=0 or pd.isna(stamp):
        raise ValueError("価格または配信時刻が不正")
    age=(pd.Timestamp.now(tz="UTC")-stamp).total_seconds()
    fresh=state.get("status")=="fresh" and 0<=age<=600
    return price,stamp,fresh,state.get("source","不明")

@st.cache_data(ttl=86400,show_spinner=False,max_entries=128)
def gold_archive_closed(kind, start):
    return gold_archive(kind, start)

@st.cache_data(ttl=3600,show_spinner=False,max_entries=128)
def gold_archive(kind, start):
    import lzma, struct
    from urllib.request import urlopen, Request
    from urllib.error import HTTPError
    path=f"{start.year}/{start.month-1:02d}"
    path+=f"/{start.day:02d}/BID_candles_min_1.bi5" if kind=="minute" else "/BID_candles_hour_1.bi5"
    url="https://datafeed.dukascopy.com/datafeed/XAUUSD/"+path
    try:
        with urlopen(Request(url,headers={"User-Agent":"GoldResearchDashboard/1.0"}),timeout=15) as response:
            raw=response.read()
    except HTTPError as e:
        if e.code==404 and kind=="minute" and start.weekday()>=5: return []
        raise
    if not raw: return []
    data=lzma.decompress(raw)
    if len(data)%24: raise ValueError("Dukascopy record size mismatch")
    rows=[]
    for sec,o,c,l,h,v in struct.iter_unpack(">IIIIIf",data):
        if not (0<l<=min(o,c)<=max(o,c)<=h and 0<=sec<(86400 if kind=="minute" else 32*86400)): raise ValueError("Invalid OHLC")
        rows.append((start+pd.Timedelta(seconds=sec),o/1000,h/1000,l/1000,c/1000,v))
    return rows

@st.cache_data(ttl=300,show_spinner=False)
def biquote_candles(interval):
    import json
    from urllib.request import urlopen
    limit, minimum, age, step = (288,80,1200,300) if interval=="5m" else (500,250,345600,86400)
    now=pd.Timestamp.now(tz="UTC")
    with urlopen(f"https://biquote.io/api/XAUUSD/ohlc?interval={interval}&limit={limit}",timeout=20) as response:
        data=json.load(response)
    if data["symbol"]!="XAUUSD" or data["interval"]!=interval: raise ValueError("biquote symbol/interval mismatch")
    rows=[]
    for b in data["bars"]:
        if b["isOpen"] is not False: continue
        t=pd.to_datetime(b["openTime"],utc=True)
        o,h,l,c=[float(b[k]) for k in ("open","high","low","close")]
        if not (np.isfinite([o,h,l,c]).all() and 0<l<=min(o,c)<=max(o,c)<=h): raise ValueError("biquote invalid OHLC")
        if pd.isna(t) or t+pd.Timedelta(seconds=step)>now: raise ValueError("biquote invalid closed bar time")
        rows.append((t,o,h,l,c,0.0))
    d=pd.DataFrame(rows,columns=["Date","Open","High","Low","Close","Volume"]).set_index("Date").sort_index()
    if len(d)<minimum or d.index.has_duplicates: raise ValueError("biquote insufficient or duplicate history")
    if not 0<=(now-d.index[-1]).total_seconds()<=age: raise ValueError(f"biquote stale history: last_open={d.index[-1].isoformat()}, checked_at={now.isoformat()}, max_age_seconds={age}")
    d.attrs["gold_source"]="biquote MID"
    return d

@st.cache_data(ttl=300,show_spinner=False)
def gold_candles(interval,years=1):
    if years==1:
        try:
            return biquote_candles(interval)
        except Exception as primary_error:
            try:
                return dukascopy_candles(interval,years)
            except Exception as fallback_error:
                raise RuntimeError(
                    f"XAUUSD {interval}: biquote {type(primary_error).__name__}: {primary_error}; "
                    f"Dukascopy {type(fallback_error).__name__}: {fallback_error}"
                ) from fallback_error
    return dukascopy_candles(interval,years)

@st.cache_data(ttl=300,show_spinner=False)
def dukascopy_candles(interval,years=1):
    now=pd.Timestamp.now(tz="UTC")
    if interval=="5m":
        starts=pd.date_range(now.normalize()-pd.Timedelta(days=7),now.normalize(),freq="D")
        kind="minute"; rule="5min"; step=pd.Timedelta(minutes=5)
    else:
        first=(now-pd.DateOffset(years=years)).normalize().replace(day=1)
        starts=pd.date_range(first,now.normalize().replace(day=1),freq="MS")
        kind="hour"; rule="1D"; step=pd.Timedelta(days=1)
    rows=[]
    for start in starts:
        # Keep completed archive periods separate from mutable recent data.
        cutoff=now.normalize()-pd.Timedelta(days=2)
        end=start+ (pd.Timedelta(days=1) if kind=="minute" else pd.offsets.MonthBegin(1))
        loader=gold_archive_closed if end<=cutoff else gold_archive
        rows.extend(loader(kind,start))
    if not rows: raise ValueError("Dukascopy data unavailable")
    d=pd.DataFrame(rows,columns=["Date","Open","High","Low","Close","Volume"]).set_index("Date").sort_index()
    d=d[~d.index.duplicated(keep="last")]
    d=d[d.Volume>0]
    d=d.resample(rule).agg({"Open":"first","High":"max","Low":"min","Close":"last","Volume":"sum"}).dropna()
    d=d[d.index+step<=now]
    if len(d)<80: raise ValueError("Dukascopy history insufficient")
    d.attrs["gold_source"]="Dukascopy BID"
    return d

def gold_history_test(d,hold,cost):
    c=d.Close; h=d.High; l=d.Low
    t=(h.rolling(9).max()+l.rolling(9).min())/2
    k=(h.rolling(26).max()+l.rolling(26).min())/2
    a=((t+k)/2).shift(26); b=((h.rolling(52).max()+l.rolling(52).min())/2).shift(26)
    m=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
    sig=m.ewm(span=9,adjust=False).mean()
    bull=(c>a)&(c>b)&(t>k)&(c>c.shift(26))&(m>sig)&(c>c.rolling(20).mean())
    bear=(c<a)&(c<b)&(t<k)&(c<c.shift(26))&(m<sig)&(c<c.rolling(20).mean())
    out=[]; i=max(80,int(len(d)*.7))
    while i+hold-1<len(d):
        j=i+hold-1
        side=1 if bull.iloc[i-1] else -1 if bear.iloc[i-1] else 0
        if not side: i+=1; continue
        out.append(side*(float(c.iloc[j])/float(d.Open.iloc[i])-1)-cost/100)
        i=j+1
    return pd.Series(out,dtype=float)

def normalize_jp_daily(frame):
    frame=frame.copy()
    if frame.empty: return pd.DataFrame(columns=["Open","High","Low","Close","Volume"],index=pd.DatetimeIndex([]))
    if isinstance(frame.columns,pd.MultiIndex):
        frame.columns=frame.columns.get_level_values(0)
    idx=pd.DatetimeIndex(frame.index)
    if idx.tz is not None: idx=idx.tz_convert("Asia/Tokyo").tz_localize(None)
    frame.index=idx.normalize()
    return frame.sort_index().dropna(subset=["Open","High","Low","Close"]).loc[lambda d:~d.index.duplicated(keep="last")]

@st.cache_data(ttl=60,show_spinner=False)
def swing_daily(sym):
    if sym=="XAUUSD=X": return gold_candles("1d")
    now=pd.Timestamp.now(tz="Asia/Tokyo")
    expected=now.normalize() if now.hour>=16 else now.normalize()-pd.Timedelta(days=1)
    while expected.weekday()>=5: expected-=pd.Timedelta(days=1)
    acquisition_errors=[]
    def fetch_history(period):
        try:
            return yf.Ticker(sym).history(period=period,interval="1d",auto_adjust=False,timeout=20)
        except Exception as exc:
            acquisition_errors.append(period+": "+type(exc).__name__)
            return pd.DataFrame()
    raw_recent=fetch_history("1mo")
    raw_hist=fetch_history("1y")
    recent=normalize_jp_daily(raw_recent)
    hist=normalize_jp_daily(raw_hist)
    def raw_status(d):
        if d.empty: return "なし"
        row=d.iloc[-1]
        missing=[k for k in ["Open","High","Low","Close"] if k not in row.index or pd.isna(row[k])]
        return str(d.index[-1])+(" 欠損:"+",".join(missing) if missing else " OHLC欠損なし")

    x=pd.concat([hist,recent]).sort_index()
    x=x[~x.index.duplicated(keep="last")]
    x=x[x.index.date<=expected.date()]
    # A single-day request can restore the completed index session omitted by longer requests.
    # Never accept the current intraday session or a row with invalid OHLC.
    if sym=="^N225" and (x.empty or x.index[-1].date()<expected.date()):
        try:
            single=normalize_jp_daily(fetch_history("1d"))
            target=single[single.index.date==expected.date()]
            if len(target)==1:
                row=target.iloc[0]
                if np.isfinite([row.Open,row.High,row.Low,row.Close]).all() and 0<float(row.Low)<=min(float(row.Open),float(row.Close))<=max(float(row.Open),float(row.Close))<=float(row.High):
                    x=pd.concat([x,target]).sort_index()
                    x=x[~x.index.duplicated(keep="last")]
                    x.attrs["daily_source"]="Yahoo period=1d (completed session date; same provider)"
        except Exception as exc:
            acquisition_errors.append("1d normalization: "+type(exc).__name__)
    # The pandas comparison showed that repair=True restores missing index sessions.
    if sym=="^N225" and (x.empty or x.index[-1].date()<expected.date()):
        try:
            repaired=normalize_jp_daily(yf.Ticker(sym).history(period="1mo",interval="1d",auto_adjust=False,repair=True,timeout=20))
            target=repaired[repaired.index.date==expected.date()]
            acquisition_errors.append(f"repair target rows={len(target)}, normalized latest={repaired.index[-1] if not repaired.empty else None}")
            if len(target)==1:
                row=target.iloc[0]
                if np.isfinite([row.Open,row.High,row.Low,row.Close]).all() and 0<float(row.Low)<=min(float(row.Open),float(row.Close))<=max(float(row.Open),float(row.Close))<=float(row.High):
                    x=pd.concat([x,target]).sort_index()
                    x=x[~x.index.duplicated(keep="last")]
                    x.attrs["daily_source"]="Yahoo repair=True (same provider; reconstructed values)"
        except Exception as exc:
            acquisition_errors.append("repair normalization: "+type(exc).__name__+": "+str(exc)[:160])
    # Request the completed session explicitly: multi-day Yahoo responses can omit Close.
    if x.empty or x.index[-1].date()<expected.date():
        start=expected.strftime("%Y-%m-%d")
        end=(expected+pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        q=yf.Ticker(sym)
        exact=normalize_jp_daily(q.history(start=start,end=end,interval="1d",auto_adjust=False,timeout=20))
        if len(exact)==1 and exact.index[0].date()==expected.date():
            row=exact.iloc[0]
            md=q.history_metadata
            stamp=pd.to_datetime(md.get("regularMarketTime"),unit="s",utc=True,errors="coerce")
            price=md.get("regularMarketPrice")
            local_stamp=stamp.tz_convert("Asia/Tokyo") if pd.notna(stamp) else None
            verified=(local_stamp is not None and local_stamp.date()==expected.date()
                and local_stamp.hour*60+local_stamp.minute>=930
                and price is not None and abs(float(price)-float(row.Close))<=0.011)
            source="Yahoo explicit session + closing quote metadata (same provider)"
            # During the next session the quote metadata no longer describes the completed day.
            # Corroborate the exact daily close with the completed session's final five-minute bar.
            if not verified and local_stamp is not None and local_stamp.date()>expected.date():
                try:
                    bars=yf.Ticker(sym).history(start=start,end=end,interval="5m",auto_adjust=False,timeout=20)
                    if not bars.empty and bars.index.tz is not None:
                        bars=bars.tz_convert("Asia/Tokyo").sort_index()
                        last=bars[(bars.index.date==expected.date()) & (bars.index.hour*60+bars.index.minute==925)]
                        verified=len(last)==1 and abs(float(last.iloc[0].Close)-float(row.Close))<=0.011
                        if verified: source="Yahoo explicit session + final five-minute close (same provider)"
                except Exception:
                    verified=False
            if (verified and 0<float(row.Low)<=min(float(row.Open),float(row.Close))<=max(float(row.Open),float(row.Close))<=float(row.High)):
                x=pd.concat([x,exact]).sort_index()
                x=x[~x.index.duplicated(keep="last")]
                x.attrs["daily_source"]=source
    if x.empty or x.index[-1].date()<expected.date():
        raise ValueError(f"日足未更新：必要日 {expected:%Y/%m/%d}、短期取得日 {recent.index[-1].date() if not recent.empty else 'なし'}、長期取得日 {hist.index[-1].date() if not hist.empty else 'なし'}。元データ短期 {raw_status(raw_recent)} / 長期 {raw_status(raw_hist)} / JST {now:%H:%M:%S} / 補完診断 {acquisition_errors}")
    if acquisition_errors:
        x.attrs["daily_acquisition_errors"]=" / ".join(acquisition_errors)
    if len(x)<52:
        raise ValueError(f"日足履歴不足：{len(x)}本（最低52本必要）。取得例外：{acquisition_errors}")
    return x
from datetime import datetime as swing_datetime
from zoneinfo import ZoneInfo as swing_zone
import math as swing_math
swing_now=swing_datetime.now(swing_zone("Asia/Tokyo"))
@st.cache_data(ttl=60,show_spinner=False)
def daytrade_data(sym):
    if sym=="XAUUSD=X": return gold_candles("5m").tz_convert("Asia/Tokyo")
    x=yf.download(sym,period="5d",interval="5m",auto_adjust=False,progress=False,multi_level_index=False)
    if isinstance(x.columns,pd.MultiIndex):
        x.columns=x.columns.get_level_values(0)
    x=x.sort_index().dropna(subset=["Open","High","Low","Close"])
    if x.index.tz is None:
        x.index=x.index.tz_localize("Asia/Tokyo")
    else:
        x.index=x.index.tz_convert("Asia/Tokyo")
    return x[x.index+pd.Timedelta(minutes=5)<=pd.Timestamp.now(tz="Asia/Tokyo")]
def confirmed_n_wave(x):
    # Two completed bars on either side; no unconfirmed endpoint.
    h=x.High.to_numpy(); l=x.Low.to_numpy(); piv=[]
    for i in range(2,len(x)-2):
        hi=h[i]>max(h[i-2:i]) and h[i]>max(h[i+1:i+3])
        lo=l[i]<min(l[i-2:i]) and l[i]<min(l[i+1:i+3])
        if hi==lo: continue
        kind=1 if hi else -1; v=float(h[i] if hi else l[i])
        if piv and piv[-1][2]==kind:
            if kind*v>kind*piv[-1][1]: piv[-1]=(i,v,kind)
        else: piv.append((i,v,kind))
    # Search recent confirmed triples, but never revive an invalidated or completed target.
    for end in range(len(piv)-1,max(1,len(piv)-12),-1):
        a,b,c=piv[end-2:end+1]; direction=b[2]
        if not (0<direction*(c[1]-a[1])<direction*(b[1]-a[1])): continue
        # Equal-leg timing is a provisional hypothesis; do not show expired scenarios as forecasts.
        if c[0]+(b[0]-a[0]) < len(x): continue
        target=c[1]+b[1]-a[1]
        if direction>0:
            if (l[c[0]+1:]<c[1]).any() or (h[c[0]+1:]>=target).any(): continue
        else:
            if (h[c[0]+1:]>c[1]).any() or (l[c[0]+1:]<=target).any(): continue
        return a,b,c,target,direction
    return None

def time_price_journal(x, sym, unit, up, down, remaining, origin, n, allow=True):
    import sqlite3
    from pathlib import Path
    from datetime import datetime, timezone
    st.markdown("**仮説の記録・検証結果**")
    if not allow:
        st.info("参考データのため新規記録・結果確定を保留")
        return
    # Local runtime storage only; never commit market data to GitHub.
    db=Path(".time_price_journal.sqlite3")
    day=x.index[-1].strftime("%Y-%m-%d")
    dates=x.index.strftime("%Y-%m-%d")
    if not x.index.is_monotonic_increasing or dates.duplicated().any() or x[["High","Low","Close"]].isna().any().any():
        st.warning("日足品質不足：記録保留")
        return
    try:
        with sqlite3.connect(str(db),timeout=10) as con:
            con.execute("""CREATE TABLE IF NOT EXISTS hypotheses
                (symbol TEXT, created TEXT, start TEXT, days INTEGER, up REAL, down REAL,
                 origin TEXT, basic INTEGER, end TEXT, high REAL, low REAL, close REAL,
                 result TEXT, PRIMARY KEY(symbol,start))""")
            rows=con.execute("SELECT * FROM hypotheses WHERE symbol=? ORDER BY start",(sym,)).fetchall()
            for row in rows:
                if row[8] is not None: continue
                if row[2] not in dates: continue
                future=x.loc[dates>row[2]]
                if len(future)<row[3]: continue
                window=future.iloc[:row[3]]
                u=bool((window.Close>row[4]).any()); d=bool((window.Close<row[5]).any())
                result="両条件成立・方向保留" if u and d else "上昇条件成立" if u else "下降条件成立" if d else "両条件未達・揉み合い候補"
                con.execute("UPDATE hypotheses SET end=?,high=?,low=?,close=?,result=? WHERE symbol=? AND start=? AND end IS NULL",
                    (window.index[-1].strftime("%Y-%m-%d"),float(window.High.max()),float(window.Low.min()),float(window.Close.iloc[-1]),result,sym,row[2]))
            active=con.execute("SELECT * FROM hypotheses WHERE symbol=? AND end IS NULL",(sym,)).fetchone()
            if active is None:
                con.execute("INSERT OR IGNORE INTO hypotheses VALUES (?,?,?,?,?,?,?,?,NULL,NULL,NULL,NULL,NULL)",
                    (sym,datetime.now(timezone.utc).isoformat(),day,int(remaining),float(up),float(down),str(origin),int(n)))
            rows=con.execute("SELECT * FROM hypotheses WHERE symbol=? ORDER BY start DESC",(sym,)).fetchall()
        for row in rows:
            if row[8] is None:
                elapsed=int((dates>row[2]).sum())
                st.markdown(f"""**現在の固定仮説**
- 設定時刻（UTC）：{row[1]}
- 基準足：{row[2]} ／ 期限：以後{row[3]}取引足（残り{max(0,row[3]-elapsed)}本）
- 上昇条件：終値 {row[4]:,.2f}{unit} 超え
- 下降条件：終値 {row[5]:,.2f}{unit} 割れ
- 根拠：{row[6]} 起算 {row[7]}本目
- 結果：判定待ち""")
        finished=[row for row in rows if row[8] is not None]
        st.markdown(f"**過去の検証結果（{len(finished)}件）**")
        if not finished: st.caption("期限到来済みの記録なし")
        for row in finished:
            st.markdown(f"""- 設定基準足：{row[2]} → 判定日：{row[8]}
- 当初条件：上昇 {row[4]:,.2f}{unit} ／ 下降 {row[5]:,.2f}{unit}
- 実績：最高値 {row[9]:,.2f} ／ 最安値 {row[10]:,.2f} ／ 終値 {row[11]:,.2f}{unit}
- 結果：**{row[12]}**
- 考察：期間内の終値突破条件で判定。方向予測の的中率や因果関係は未検証。""")
        import csv, io
        buf=io.StringIO()
        writer=csv.writer(buf)
        writer.writerow(["symbol","created_utc","start","days","up","down","origin","basic","end","high","low","close","result"])
        writer.writerows(rows)
        st.download_button("仮説履歴CSV（個人控え）",buf.getvalue(),file_name="time_price_"+sym.replace("^","").replace("=","")+".csv",mime="text/csv",key="journal_"+sym)
        st.caption("期限は取得済み取引足数で判定。欠落営業日・配信元の訂正は未照合。記録はサーバー内SQLiteのみで、再起動・再デプロイ時の永続性は保証されません。画面を開いた時に更新。")
    except Exception as e:
        st.warning(f"仮説記録の更新失敗：{type(e).__name__}: {e}")

def time_price_panel(x, unit, sym, allow=True):
    """Independent, unvalidated daily time/price scenario; confirmed pivots only."""
    st.markdown("**時間・価格による転換判定（一目・日足）**")
    h=x.High.to_numpy(); l=x.Low.to_numpy(); piv=[]
    for i in range(2,len(x)-2):
        hi=h[i]>max(h[i-2:i]) and h[i]>max(h[i+1:i+3])
        lo=l[i]<min(l[i-2:i]) and l[i]<min(l[i+1:i+3])
        if hi!=lo: piv.append((i,float(h[i] if hi else l[i]),1 if hi else -1))
    highs=[p for p in piv if p[2]==1]; lows=[p for p in piv if p[2]==-1]
    if not highs or not lows:
        st.info("確定高安不足：期限判定保留")
        return
    peak=highs[-1]; trough=lows[-1]; up=peak[1]; down=trough[1]
    if up<=down:
        st.info("高安の順序・価格不整合：判定保留")
        return
    basic=[9,17,26,33,42,65,76,97,129,172,226]
    candidates=[]
    for i,v,k in (peak,trough):
        elapsed=len(x)-i
        for n in basic:
            if n>elapsed:
                candidates.append((n-elapsed,i,n,k))
                break
    if not candidates:
        st.info("次の基本数値候補なし")
        return
    remaining,i,n,k=min(candidates)
    p=float(x.Close.iloc[-1])
    st.caption(f"確定足 {x.index[-1]:%Y/%m/%d} ｜ 起点を1本目とする。左右2本で極値確定。")
    st.write(f"高値 {up:,.2f}{unit}（{x.index[peak[0]]:%Y/%m/%d}）｜安値 {down:,.2f}{unit}（{x.index[trough[0]]:%Y/%m/%d}）")
    deadline=pd.Timestamp(x.index[-1])+pd.offsets.BDay(remaining)
    weekday="月火水木金土日"[deadline.weekday()]
    deadline_label=f"{deadline:%Y/%m/%d}（{weekday}）"
    st.write(f"次の変化候補：**{deadline_label}（概算）｜あと {remaining}取引日**（{'高値' if k==1 else '安値'} {x.index[i]:%Y/%m/%d} 起算 {n}本目）")
    st.caption("日付は最新確定足から平日換算した概算。祝日・市場固有の休場日は未補正。")
    st.write(f"上昇仮説：期限までに終値 {up:,.2f}{unit} 超え。未達なら上昇仮説を弱める。")
    st.write(f"下降仮説：期限までに終値 {down:,.2f}{unit} 割れ。未達なら下降仮説を弱める。")
    st.write("両方未達：揉み合い候補。両方到達：方向保留。期限未達だけで逆方向を確定しない。")
    w=x.tail(30); j=list(range(len(w))); end=j[-1]+remaining
    fig=go.Figure()
    fig.add_scatter(x=j,y=w.Close,mode="lines",name="確定終値",line=dict(color="#cbd5e1"))
    fig.add_hline(y=up,line_color="#22c55e",line_dash="dash")
    fig.add_hline(y=down,line_color="#ef4444",line_dash="dash")
    fig.add_vline(x=end,line_color="#eab308",line_dash="dash")
    fig.add_scatter(x=[j[-1],end],y=[p,up],mode="lines",name="上昇条件（仮説）",line=dict(color="#22c55e",dash="dot"))
    fig.add_scatter(x=[j[-1],end],y=[p,down],mode="lines",name="下降条件（仮説）",line=dict(color="#ef4444",dash="dot"))
    fig.update_layout(template="plotly_dark",height=260,margin=dict(l=8,r=8,t=10,b=35),xaxis=dict(tickmode="array",tickvals=[0,j[-1],end],ticktext=[w.index[0].strftime("%m/%d"),"最新確定足",f"{deadline:%m/%d} (+{remaining}日)"]),legend=dict(orientation="h"),dragmode=False)
    st.plotly_chart(fig,use_container_width=True,config={"staticPlot":True,"displayModeBar":False})
    wave=confirmed_n_wave(x)
    if wave:
        a,b,c,target,direction=wave
        st.caption(f"N値 {target:,.2f}{unit} ｜ V値 {2*b[1]-c[1]:,.2f} ｜ E値 {2*b[1]-a[1]:,.2f} ｜ NT値 {2*c[1]-a[1]:,.2f}")
    st.caption("点線は価格条件の図示であり予測経路ではありません。期限の有効性・勝率未検証。対等数値・分足は未実装。")
    time_price_journal(x,sym,unit,up,down,remaining,x.index[i].strftime("%Y-%m-%d"),n,allow)

def swing_vwap_series(x, sym):
    # Daily typical-price approximation; no synthetic volume for index/spot.
    if sym not in ("4062.T","5803.T") or "Volume" not in x:
        return []
    v=pd.to_numeric(x.Volume,errors="coerce")
    p=(x.High+x.Low+x.Close)/3
    valid=v.notna() & (v>0) & p.notna()
    out=[]
    if len(x)>=20 and valid.tail(20).all():
        vv=v.where(valid)
        out.append(("20日VWAP", (p*vv).rolling(20).sum()/vv.rolling(20).sum(), "#38bdf8", "直近20取引日"))
    h=x.High.to_numpy(); l=x.Low.to_numpy()
    for kind,name,col in [(1,"高値起点AVWAP","#f97316"),(-1,"安値起点AVWAP","#a78bfa")]:
        ids=[i for i in range(2,len(x)-2) if (h[i]>max(h[i-2:i]) and h[i]>max(h[i+1:i+3])) if kind==1] if kind==1 else [i for i in range(2,len(x)-2) if l[i]<min(l[i-2:i]) and l[i]<min(l[i+1:i+3])]
        if not ids: continue
        i=ids[-1]
        if not valid.iloc[i:].all(): continue
        vv=v.iloc[i:]; series=((p.iloc[i:]*vv).cumsum()/vv.cumsum()).reindex(x.index)
        # The anchor becomes knowable only after two further completed bars.
        series.iloc[:i+2]=float("nan")
        out.append((name,series,col,x.index[i].strftime("%Y/%m/%d")))
    return out

def strategy_chart(x,levels,intraday=False,sym=None,between=None):
    unit=" USD/oz" if sym=="XAUUSD=X" else "円"
    chart_key="strategy_"+sym+("_day" if intraday else "_swing")
    options=[12,24,48,78] if intraday else [15,30,60]
    n=st.radio("表示本数",options,index=1,horizontal=True,key=chart_key+"_window_v29")
    indicator_history=x.Close.astype(float).copy()
    if intraday and sym!="XAUUSD=X":
        x=x[x.index.date==x.index[-1].date()]
    w=x.tail(n)
    labels=list(w.index.strftime("%m/%d %H:%M" if intraday else "%m/%d"))
    f=go.Figure(go.Candlestick(x=labels,open=w.Open,high=w.High,low=w.Low,close=w.Close,increasing_line_color="#ef5350",decreasing_line_color="#26a69a",showlegend=False))
    lo=float(w.Low.min()); hi=float(w.High.max())
    pad=max((hi-lo)*.15,abs(float(w.Close.iloc[-1]))*.001,1)
    bottom=lo-pad; top=hi+pad
    wave=None
    vwaps=[]
    if not intraday:
        vwaps=swing_vwap_series(x,sym)
        for name,series,col,origin in vwaps:
            f.add_scatter(x=labels,y=series.reindex(w.index),mode='lines',name=name,line=dict(color=col,width=2),connectgaps=False)

        h=x.High; l=x.Low
        t=(h.rolling(9).max()+l.rolling(9).min())/2
        k=(h.rolling(26).max()+l.rolling(26).min())/2
        sa=((t+k)/2).shift(26).reindex(w.index)
        sb=((h.rolling(52).max()+l.rolling(52).min())/2).shift(26).reindex(w.index)
        f.add_scatter(x=labels,y=sa,line=dict(color="#86efac",width=1),name="先行A",hoverinfo="skip")
        f.add_scatter(x=labels,y=sb,line=dict(color="#fca5a5",width=1),fill="tonexty",fillcolor="rgba(148,163,184,0.25)",name="先行B",hoverinfo="skip")
        wave=confirmed_n_wave(x)
        if wave and wave[0][0]<len(x)-len(w):
            st.caption("N波動のA点が表示範囲外です。表示本数を増やすと全体を確認できます。")
            wave=None
        if wave:
            a,b,c,target,direction=wave
            pts=[(j,v,label) for (j,v,_),label in zip((a,b,c),("A","B","C")) if j>=len(x)-len(w)]
            if pts:
                f.add_scatter(x=[labels[j-len(x)+len(w)] for j,v,label in pts],y=[v for j,v,label in pts],text=[label for j,v,label in pts],mode="lines+markers+text",textposition="top center",line=dict(color="#fbbf24",width=2),name="N波動候補")
            # Equal elapsed trading-bar intervals A→B and C→D.
            dsteps=b[0]-a[0]
            di=c[0]+dsteps
            if di<len(x):
                ddate=x.index[di]
                dlabel=ddate.strftime("%m/%d")
                dstatus="経過済み"
            else:
                future=pd.bdate_range(start=x.index[-1]+pd.Timedelta(days=1),periods=di-len(x)+1)
                ddate=future[-1]
                dlabel=ddate.strftime("%m/%d")
                dstatus="概算・祝日未補正"
            chart_dates=labels+([d.strftime("%m/%d") for d in future] if di>=len(x) else [])
            f.update_xaxes(categoryorder="array",categoryarray=chart_dates)
            f.add_shape(type="line",xref="x",yref="paper",x0=dlabel,x1=dlabel,y0=0,y1=1,line=dict(color="#fbbf24",dash="dash",width=0.7))
            f.add_annotation(x=dlabel,y=0,yref="paper",text=f"{ddate:%m/%d}",showarrow=False,yanchor="bottom",font=dict(color="#fbbf24",size=12))
            if c[0]>=len(x)-len(w):
                f.add_scatter(x=[labels[c[0]-len(x)+len(w)],dlabel],y=[c[1],target],mode="lines+markers+text",text=["",f"D（予想） {target:,.1f}"],textposition="top left",line=dict(color="#fbbf24",width=2,dash="dot"),marker=dict(symbol="diamond-open",size=8),name="N値予想")
            else:
                f.add_scatter(x=[dlabel],y=[target],mode="markers+text",text=[f"D（予想） {target:,.1f}"],textposition="top left",marker=dict(color="#fbbf24",symbol="diamond-open",size=8),name="N値予想")
            bottom=min(bottom,target-pad)
            top=max(top,target+pad)
            levels=list(levels)+[("D（予想・N値目標）",target,"#fbbf24")]
    visible=[]
    for name,val,col in levels:
        if bottom<=float(val)<=top:
            f.add_hline(y=float(val),line_color=col,line_dash="dash",line_width=1.4)
            visible.append(name)
    ticks=sorted(set(round(j*(len(w)-1)/4) for j in range(5)))
    f.update_layout(template="plotly_dark",height=350,margin=dict(l=4,r=8,t=12,b=30),showlegend=False,xaxis_rangeslider_visible=False,xaxis=dict(type="category",tickmode="array",tickvals=list(dict.fromkeys([labels[j] for j in ticks]+([dlabel] if wave else []))),ticktext=list(dict.fromkeys([labels[j] for j in ticks]+([dlabel] if wave else []))) if wave else [w.index[j].strftime("%H:%M" if intraday else "%m/%d") for j in ticks],tickangle=0,fixedrange=True),yaxis=dict(side="right",tickformat=",.1f",nticks=6,range=[bottom,top],fixedrange=True),paper_bgcolor="#0b1020",plot_bgcolor="#0b1020",dragmode=False,hovermode=False)
    st.plotly_chart(f,use_container_width=True,config={"displayModeBar":False,"staticPlot":True,"scrollZoom":False,"doubleClick":False},key=chart_key+"_fixed_v29_"+str(n))
    st.caption("表示範囲はローソク足に合わせて自動調整。遠い価格は下に表示。")
    for name,val,col in levels:
        delta=(float(val)/float(w.Close.iloc[-1])-1)*100
        direction="↑ 画面外" if val>top else "↓ 画面外" if val<bottom else "━"
        st.markdown(f'<div style="display:flex;justify-content:space-between;gap:6px;font-size:14px"><span style="color:{col}">{direction} {name}</span><b>{val:,.1f}{unit} ({delta:+.2f}%)</b></div>',unsafe_allow_html=True)
    if not intraday:
        st.markdown("**一目均衡表の雲**")
        st.markdown('<span style="color:#86efac">━ 先行スパンA</span>：転換線と基準線の平均を26期間先に表示。<br><span style="color:#fca5a5">━ 先行スパンB</span>：過去52期間の高値・安値の中間値を26期間先に表示。',unsafe_allow_html=True)
        st.caption("灰色帯は両スパンの間。株価が雲の上なら上昇優勢、下なら下降優勢、内部なら方向不明瞭の目安。雲は支持・抵抗帯の候補であり、厚さだけで強さは確定しない。")
        if pd.notna(sa.iloc[-1]) and pd.notna(sb.iloc[-1]):
            cloud_lo,cloud_hi=sorted([float(sa.iloc[-1]),float(sb.iloc[-1])])
            close=float(w.Close.iloc[-1])
            position="雲の上" if close>cloud_hi else "雲の下" if close<cloud_lo else "雲の中"
            st.write(f"現在の株価：{position} ｜ 雲下限 {cloud_lo:,.1f}{unit} ～ 上限 {cloud_hi:,.1f}{unit}")
        else:
            st.caption("現在位置の雲は履歴不足のため判定不可。")
        st.caption("黄色ABC：確定ピボットによるN波動候補。")
        if wave:
            a,b,c,target,direction=wave
            st.write(f"N波動候補：{'上昇' if direction>0 else '下降'} ｜ A {a[1]:,.1f} → B {b[1]:,.1f} → C {c[1]:,.1f} → D（予想） {target:,.1f}{unit}")
            st.caption("N値＝C＋B−A。左右2本で確定した直近最大11組の転換点候補を探索。C突破・目標到達済みは除外する暫定抽出法。黄色点線C→Dは価格・時間の仮説。目標到達は未確定。");
            st.caption(f"D予想日：{ddate:%Y/%m/%d}（{dstatus}）。A→BとC→Dの間隔を同じ{dsteps}取引日間隔と仮定。将来日は平日換算で休場日未補正。")
        else: st.caption("有効なN波動候補なし：確定転換点不足、押し・戻り条件不成立、C突破による無効化、N値到達済み、予想期限経過、または表示範囲不足。")
    if not intraday:
        st.markdown("**VWAP・AVWAP（総合分析用）**")
        if not vwaps:
            st.caption("指数・金スポットは実約定出来高がないため非表示。株式は有効な出来高不足時も非表示。")
        for name,series,col,origin in vwaps:
            value=float(series.iloc[-1])
            delta=(float(x.Close.iloc[-1])/value-1)*100
            st.markdown(f'<div style="margin:8px 0"><span style="color:{col};font-weight:600">━ {name}</span>：{value:,.2f}{unit}（株価乖離 {delta:+.2f}%）｜起点：{origin}</div>',unsafe_allow_html=True)
        if vwaps:
            st.caption("日足の典型価格（高値＋安値＋終値）÷3を出来高加重した近似値。高安は左右2本で確定。既存の一目単独・売買条件には混ぜず、参考表示のみ。")
    if between is not None: between()
    # Calculate on full available history, then align to the visible candles.
    c=indicator_history
    rsi,rci=oscillator_series(c)
    macd=c.ewm(span=12,adjust=False,min_periods=12).mean()-c.ewm(span=26,adjust=False,min_periods=26).mean()
    signal=macd.ewm(span=9,adjust=False,min_periods=9).mean()
    hist=macd-signal
    for kind in ("RSI","MACD","RCI"):
        p=go.Figure()
        if kind=="RSI":
            p.add_scatter(x=labels,y=rsi.reindex(w.index),name="RSI 14",line=dict(color="#c084fc"))
            for threshold in (30,70): p.add_hline(y=threshold,line_dash="dash",line_color="#888888")
            p.update_yaxes(range=[0,100],tickvals=[0,30,50,70,100])
        elif kind=="RCI":
            p.add_scatter(x=labels,y=rci.reindex(w.index),name="RCI 9",line=dict(color="#38bdf8"))
            for threshold in (-100,100): p.add_hline(y=threshold,line_dash="solid",line_color="#64748b",line_width=1)
            for threshold in (-80,80): p.add_hline(y=threshold,line_dash="dash",line_color="#fbbf24",line_width=1.5)
            p.add_hline(y=0,line_dash="dot",line_color="#94a3b8",line_width=1)
            p.update_yaxes(range=[-108,108],tickmode="array",tickvals=[-100,-80,0,80,100],ticktext=["−100","−80","0","+80","+100"],tickfont=dict(size=12),showgrid=False,automargin=True)
        else:
            hv=hist.reindex(w.index)
            p.add_bar(x=labels,y=hv,name="Histogram",marker_color=["#26a69a" if v>=0 else "#ef5350" for v in hv])
            p.add_scatter(x=labels,y=macd.reindex(w.index),name="MACD",line=dict(color="#38bdf8"))
            p.add_scatter(x=labels,y=signal.reindex(w.index),name="Signal",line=dict(color="#f59e0b"))
            p.add_hline(y=0,line_color="#888888")
        p.update_layout(template="plotly_dark",height=180,margin=dict(l=4,r=8,t=28,b=25),title=dict(text="RSI (14)" if kind=="RSI" else "RCI (9)" if kind=="RCI" else "MACD (12,26,9)",font=dict(size=13)),showlegend=kind=="MACD",legend=dict(orientation="h",y=1.02,x=0),paper_bgcolor="#0b1020",plot_bgcolor="#0b1020",xaxis=dict(type="category",categoryorder="array",categoryarray=labels,tickmode="array",tickvals=[labels[j] for j in ticks],ticktext=[w.index[j].strftime("%H:%M" if intraday else "%m/%d") for j in ticks],fixedrange=True),yaxis=dict(side="right",fixedrange=True))
        if kind=="RCI":
            p.update_layout(height=290,margin=dict(l=4,r=18,t=30,b=30))
        st.plotly_chart(p,use_container_width=True,config={"displayModeBar":False,"staticPlot":True},key=chart_key+"_"+kind+"_"+str(n))
        if kind=="RSI":
            st.markdown("**RSI：値上がり・値下がりの勢いを見る指標**")
            v=rsi.reindex(w.index).iloc[-1]; prev=rsi.reindex(w.index).iloc[-2] if len(w)>1 else float("nan")
            if pd.notna(v) and pd.notna(prev):
                st.write(f"現在のRSI：{v:.1f}（前足 {prev:.1f}）")
                st.write(("売られすぎ圏" if v<=30 else "買われすぎ圏" if v>=70 else "中間圏")+"。勢いは"+("上向き" if v>prev else "下向き" if v<prev else "横ばい")+"。")
            else: st.caption("現在値の判定に必要な履歴が不足。")
            st.markdown("**RSI単独のエントリー候補**")
            st.markdown("🟢 買い：30を下から上抜け（反転）、または50を上抜け（上昇の勢い）。")
            st.markdown("🔴 売り：70を上から下抜け（反転）、または50を下抜け（下降の勢い）。")
            st.caption("見送り：30以下で下落中、70以上で上昇中、50付近で方向不明。")
        elif kind=="RCI":
            st.markdown("**RCI：価格と時間の順位の相関を見る指標**")
            v=rci.reindex(w.index).iloc[-1]; prev=rci.reindex(w.index).iloc[-2] if len(w)>1 else float("nan")
            if pd.notna(v) and pd.notna(prev):
                st.write(f"現在のRCI：{v:.1f}（前足 {prev:.1f}）")
                st.write(("高値圏" if v>=80 else "安値圏" if v<=-80 else "中間圏")+"。前足より"+("上昇" if v>prev else "下降" if v<prev else "横ばい")+"。")
            else: st.caption("現在値の判定に必要な履歴が不足。")
            st.markdown("**RCI単独のエントリー候補**")
            st.markdown("🟢 買い：−80以下から上向きに反転、または0を上抜け。")
            st.markdown("🔴 売り：+80以上から下向きに反転、または0を下抜け。")
            st.caption("極端な水準だけでは逆張りしない。方向判定は0を境界とする。")
        else:
            st.markdown("**MACD：トレンドの方向と勢いの変化を見る指標**")
            m=macd.reindex(w.index).iloc[-1]; v=hist.reindex(w.index).iloc[-1]; prev=hist.reindex(w.index).iloc[-2] if len(w)>1 else float("nan")
            if pd.notna(m) and pd.notna(v) and pd.notna(prev):
                st.write(f"現在のMACD：{m:.2f}／ヒストグラム：{v:.2f}")
                st.write("青線は橙線の"+("上" if v>0 else "下" if v<0 else "同水準")+"。ヒストグラムは前足より"+("上昇" if v>prev else "下降" if v<prev else "横ばい")+"。")
            else: st.caption("現在値の判定に必要な履歴が不足。")
            st.markdown("**MACD単独のエントリー候補**")
            st.markdown("🟢 買い：青線が橙線を上抜け。0より下は反転、上は上昇継続候補。")
            st.markdown("🔴 売り：青線が橙線を下抜け。0より上は反転、下は下降継続候補。")
            st.caption("見送り：線が接近し交差を繰り返す場合。")
        st.caption("確定足で判断する参考条件。勝率未検証。")

def oscillator_series(c):
    d=c.diff()
    def wilder(v):
        v=v.dropna()
        if len(v)<14: return pd.Series(float("nan"),index=c.index)
        seeded=pd.concat([pd.Series([v.iloc[:14].mean()],index=v.index[13:14]),v.iloc[14:]])
        return seeded.ewm(alpha=1/14,adjust=False).mean().reindex(c.index)
    gain=wilder(d.clip(lower=0))
    loss=wilder(-d.clip(upper=0))
    rsi=(100-100/(1+gain/loss)).mask((gain==0)&(loss==0),50)
    def rank_corr(v):
        ranks=pd.Series(v).rank()
        return ranks.corr(pd.Series(range(len(v))))*100 if ranks.nunique()>1 else 0.0
    rci=c.rolling(9).apply(rank_corr,raw=True)
    return rsi,rci

def oscillator_checks(c):
    rsi,rci=oscillator_series(c)
    rv=float(rsi.iloc[-1]); cv=float(rci.iloc[-1])
    return [(f"RSI(14) {rv:.1f}",rv>50,rv<50),(f"RCI(9) {cv:.1f}",cv>0,cv<0)]

def regime_panel(x, reference=None, actionable=False, details_only=False):
    c=x.Close.astype(float); h=x.High.astype(float); l=x.Low.astype(float)
    if len(c)<80:
        st.info("相場環境：履歴不足")
        return
    def smooth(v):
        v=v.dropna()
        if len(v)<14: return pd.Series(float("nan"),index=c.index)
        seed=pd.concat([pd.Series([v.iloc[:14].mean()],index=v.index[13:14]),v.iloc[14:]])
        return seed.ewm(alpha=1/14,adjust=False).mean().reindex(c.index)
    tr=pd.concat([h-l,(h-c.shift()).abs(),(l-c.shift()).abs()],axis=1).max(axis=1)
    atr=smooth(tr); up=h.diff(); dn=-l.diff()
    plus=100*smooth(up.where((up>dn)&(up>0),0))/atr
    minus=100*smooth(dn.where((dn>up)&(dn>0),0))/atr
    den=plus+minus
    adx=smooth((100*(plus-minus).abs()/den).mask(den==0,0))
    rsi,rci=oscillator_series(c)
    ma=c.rolling(20).mean(); sd=c.rolling(20).std(ddof=0)
    upper=ma+2*sd; lower=ma-2*sd
    width=(upper-lower)/ma
    span=h.rolling(14).max()-l.rolling(14).min()
    k=100*(c-l.rolling(14).min())/span
    d=k.rolling(3).mean()
    macd=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
    hist=macd-macd.ewm(span=9,adjust=False).mean()
    p=float(c.iloc[-1]); av=float(adx.iloc[-1]); rv=float(rsi.iloc[-1])
    if any(pd.isna(v) for v in [av,rv,rci.iloc[-1],k.iloc[-1],d.iloc[-1],atr.iloc[-1]]):
        st.info("相場環境：指標不足")
        return
    slope=(ma.iloc[-1]-ma.iloc[-6])/max(float(atr.iloc[-1]),1e-12)
    rising=av>=25 and plus.iloc[-1]>minus.iloc[-1] and slope>0
    falling=av>=25 and minus.iloc[-1]>plus.iloc[-1] and slope<0
    flat=av<20 and abs(slope)<0.5
    high=h.shift(1).rolling(20).max().iloc[-1]; low=l.shift(1).rolling(20).min().iloc[-1]
    squeeze=width.shift(1).iloc[-1]<=width.shift(1).rolling(40).quantile(.25).iloc[-1]
    expanding=width.iloc[-1]>width.iloc[-2]
    ref=float(reference) if reference is not None else float(ma.iloc[-1])
    tenkan=(h.rolling(9).max()+l.rolling(9).min())/2
    kijun=(h.rolling(26).max()+l.rolling(26).min())/2
    sa=((tenkan+kijun)/2).shift(26)
    sb=((h.rolling(52).max()+l.rolling(52).min())/2).shift(26)
    tv,kv,ca,cb=map(float,[tenkan.iloc[-1],kijun.iloc[-1],sa.iloc[-1],sb.iloc[-1]])
    ich_valid=all(pd.notna(v) for v in [tv,kv,ca,cb,h.iloc[-27],l.iloc[-27]])
    ich_buy=[p>max(ca,cb),tv>kv,p>h.iloc[-27]]
    ich_sell=[p<min(ca,cb),tv<kv,p<l.iloc[-27]]
    strategies={}
    for side in (1,-1):
        buy=side==1
        direction="買い" if buy else "売り"
        trend=rising if buy else falling
        priortrend=slope<0 if buy else slope>0
        rturn=rsi.iloc[-1]>rsi.iloc[-2] if buy else rsi.iloc[-1]<rsi.iloc[-2]
        cturn=rci.iloc[-1]>rci.iloc[-2] if buy else rci.iloc[-1]<rci.iloc[-2]
        extreme=rci.iloc[-3:-1].min()<=-80 if buy else rci.iloc[-3:-1].max()>=80
        cross=k.iloc[-1]>d.iloc[-1] and k.iloc[-2]<=d.iloc[-2] if buy else k.iloc[-1]<d.iloc[-1] and k.iloc[-2]>=d.iloc[-2]
        momentum=hist.iloc[-1]>hist.iloc[-2] if buy else hist.iloc[-1]<hist.iloc[-2]
        above=p>ref if buy else p<ref
        breakout=p>high if buy else p<low
        strategies[("トレンド継続",direction)]=[("方向一致のトレンド",trend),("RSI押し目・戻りから反転",rturn and (40<=rv<=60)),("RCI極値から反転",extreme and cturn),("基準価格回復",above),("MACD改善",momentum)]
        strategies[("レンジ逆張り",direction)]=[("横ばい環境",flat),("RSI極値から反転",rturn and (rsi.iloc[-3:-1].min()<=30 if buy else rsi.iloc[-3:-1].max()>=70)),("RCI極値から反転",extreme and cturn),("ストキャス交差",cross),("バンドから内側へ反発",c.iloc[-2]<=lower.iloc[-2] and p>lower.iloc[-1] if buy else c.iloc[-2]>=upper.iloc[-2] and p<upper.iloc[-1])]
        strategies[("トレンド転換",direction)]=[("逆方向のMA傾き",priortrend),("RSI反転",rturn and (rv<50 if buy else rv>50)),("RCI極値から反転",extreme and cturn),("MACD改善",momentum),("直近5本高安突破",p>h.shift(1).rolling(5).max().iloc[-1] if buy else p<l.shift(1).rolling(5).min().iloc[-1])]
        strategies[("レンジ突破",direction)]=[("直前バンド収縮",squeeze),("20本高安突破",breakout),("バンド拡大",expanding),("ADX上昇",av>adx.iloc[-2]),("MACD改善",momentum)]
    def score(items): return sum(bool(v) for _,v in items)
    names=["トレンド継続","レンジ逆張り","トレンド転換","レンジ突破"]
    best={n:max([(n,"買い"),(n,"売り")],key=lambda q:score(strategies[q])) for n in names}
    breakout_ready=any(all(bool(v) for _,v in strategies[("レンジ突破",d0)][:2]) for d0 in ("買い","売り"))
    reversal_ready=any(score(strategies[("トレンド転換",d0)])>=4 for d0 in ("買い","売り"))
    regime="レンジ突破候補" if breakout_ready else "トレンド転換候補" if reversal_ready else "上昇トレンド" if rising else "下降トレンド" if falling else "横ばい" if flat else "移行期・不明"
    chosen={"レンジ突破候補":"レンジ突破","トレンド転換候補":"トレンド転換","上昇トレンド":"トレンド継続","下降トレンド":"トレンド継続","横ばい":"レンジ逆張り"}.get(regime)
    if details_only:
        with st.expander("チャートの読み解き・答え合わせ（詳細）"):
            st.markdown("**チャートの読み解き・答え合わせ**")
            st.markdown("**RSI：値上がり・値下がりの勢いを見る指標**")
            st.caption("70以上は買われすぎ、30以下は売られすぎの目安。反転の有無も確認する。")
            st.write(f"現在 {rv:.1f}："+("買われすぎ圏" if rv>=70 else "売られすぎ圏" if rv<=30 else "中間圏")+"。前足より"+("上昇" if rv>rsi.iloc[-2] else "下降" if rv<rsi.iloc[-2] else "横ばい")+"。")
            st.markdown("**RCI：価格と時間の順位の相関を見る指標**")
            st.caption("±80付近からの反転や0の突破に注目。極値への張り付きだけでは反転と判断しない。")
            st.write(f"現在 {rci.iloc[-1]:.1f}：前足より"+("上昇" if rci.iloc[-1]>rci.iloc[-2] else "下降" if rci.iloc[-1]<rci.iloc[-2] else "横ばい")+"。")
            st.markdown("**MACD：トレンドの方向と勢いの変化を見る指標**")
            st.caption("MACD線とシグナル線の交差、0との位置関係、ヒストグラムの変化に注目。")
            st.write(f"ヒストグラム {hist.iloc[-1]:.3f}：前足より"+("上昇" if hist.iloc[-1]>hist.iloc[-2] else "下降" if hist.iloc[-1]<hist.iloc[-2] else "変化なし")+"。")
            st.markdown("**ADX：トレンドの強さを見る指標**")
            st.caption("20未満は弱い、25以上は強い目安。上昇・下降の方向はDIなどで確認する。")
            st.write(f"現在 {av:.1f}："+("強い水準" if av>=25 else "弱い水準" if av<20 else "移行帯")+"。")
            st.markdown("**移動平均線：価格の平均的な方向を見る指標**")
            st.write("MA20は"+("上向き" if slope>0 else "下向き" if slope<0 else "横ばい")+"。終値はMA20の"+("上" if p>ma.iloc[-1] else "下" if p<ma.iloc[-1] else "同水準")+"。")
            st.markdown("**ボリンジャーバンド：価格のばらつきと変動幅を見る指標**")
            st.caption("バンドの収縮・拡大、外側から内側への反発に注目。")
            st.write("バンド幅は前足より"+("拡大" if expanding else "拡大していない")+"。")
            st.markdown("**ストキャスティクス：直近高安の中での終値の位置を見る指標**")
            st.caption("20・80の水準や%Kと%Dの交差に注目。")
            st.write(f"%K {k.iloc[-1]:.1f} / %D {d.iloc[-1]:.1f}。")
            st.markdown("**相場判定の根拠**")
            st.write(("直前のバンド収縮と20本高安突破" if breakout_ready else "転換条件が4つ以上成立" if reversal_ready else "ADX・DI・MA傾きが上昇方向で一致" if rising else "ADX・DI・MA傾きが下降方向で一致" if falling else "ADX20未満かつMA傾きが小さい" if flat else "明確な環境条件が成立していない")+"。")
        return
    with st.container(border=True):
        st.subheader("現在の相場："+regime)
        a,b=st.columns(2)
        a.metric("ADX (14)",f"{av:.1f}")
        a.caption("トレンドが強い" if av>=25 else "トレンドが弱い" if av<20 else "移行帯")
        b.metric("RSI (14)",f"{rv:.1f}")
        b.caption("売られすぎ圏" if rv<=30 else "買われすぎ圏" if rv>=70 else "中間圏")
        st.divider()
        st.markdown("**相場別戦略の成立状況**")
        for n in names:
            q=best[n]; count=score(strategies[q])
            tied=score(strategies[(n,"買い")])==score(strategies[(n,"売り")])
            direction="中立" if tied else q[1]
            st.markdown(f"**{n}（{direction}）**　{count}/5")
            color="#94a3b8" if tied else "#22c55e" if q[1]=="買い" else "#ef4444"
            blocks="".join(f'<span style="flex:1;height:9px;border-radius:5px;background:{color if j<count else "#34343c"}"></span>' for j in range(5))
            st.markdown(f'<div style="display:flex;gap:4px;margin-bottom:10px">{blocks}</div>',unsafe_allow_html=True)
        st.divider()
        st.markdown("**適用戦略："+(chosen or "未確定")+"**")
        peak=max(score(strategies[q]) for q in best.values())
        candidates=[q for q in best.values() if score(strategies[q])==peak]
        q=best[chosen] if chosen else candidates[0]
        if regime in ("上昇トレンド","下降トレンド"): q=(chosen,"買い" if rising else "売り")
        items=strategies[q]; count=score(items)
        tied=score(strategies[(q[0],"買い")])==score(strategies[(q[0],"売り")])
        conflict=not chosen and len({v[1] for v in candidates})>1
        if not chosen:
            st.write("最有力戦略："+ "、".join(v[0] for v in candidates))
        decision="中立（方向同点・競合）" if tied or conflict else "見送り" if count<3 else q[1]+"準備" if count==3 else q[1]+"監視" if count==4 else q[1]+"エントリー候補"
        st.markdown("**"+decision+"**")
        st.write("条件成立："+str(count)+"/5")
        for candidate in ([q] if chosen else candidates):
            directions=("買い","売り") if score(strategies[(candidate[0],"買い")])==score(strategies[(candidate[0],"売り")]) else (candidate[1],)
            for direction in directions:
                missing=[n for n,v in strategies[(candidate[0],direction)] if not v]
                st.markdown("**"+candidate[0]+"｜"+direction+"**")
                st.markdown("**不足条件**")
                for label in missing:
                    st.markdown("- "+label)
                if not missing: st.write("なし")
        opposed=False
        if reference is None:
            st.divider()
            st.markdown("**一目均衡表との重ね合わせ**")
            ib=sum(ich_buy); isell=sum(ich_sell)
            if ich_valid:
                st.write(f"買い {ib}/3 ｜ 売り {isell}/3")
                for label,u,v in zip(["雲の上下","転換線と基準線","遅行線と26本前の高安"],ich_buy,ich_sell):
                    st.write(label+"："+("買い" if u else "売り" if v else "中立"))
                st.write(f"転換線 {tv:,.2f} ｜ 基準線 {kv:,.2f}")
                st.write(f"雲の上限 {max(ca,cb):,.2f} ｜ 下限 {min(ca,cb):,.2f}")
                st.caption("遅行線は26本前の高安との比較。雲は現在位置に対応する先行スパン。")
            else: st.write("一目均衡表：履歴不足")
            aligned=ich_valid and (ib>isell if q[1]=="買い" else isell>ib)
            opposed=ich_valid and (isell>ib if q[1]=="買い" else ib>isell)
            wave=confirmed_n_wave(x)
            if wave:
                a,b,c,target,wd=wave
                st.write(f"N波動候補：{'上昇' if wd>0 else '下降'} ｜ N値 {target:,.2f}")
                st.caption("戦略方向と"+("一致" if (wd>0)==(q[1]=="買い") else "不一致")+"。参考情報であり注文条件には未追加。")
            st.write("総合判断："+("方向競合・中立" if tied or conflict else "一目と方向一致" if aligned else "一目と逆方向・注意" if opposed else "一目の方向未確定"))
        reasons=[]
        if opposed and q[0] in ("トレンド継続","レンジ突破"): reasons.append("一目均衡表と方向不一致")
        if not chosen: reasons.append("相場環境の適用条件未成立")
        if tied or conflict: reasons.append("方向同点・競合")
        if count<5: reasons.append("全5条件未成立")
        if not actionable: reasons.append("参考分析・新規判断不可")
        st.divider()
        st.markdown("**実際の注文判断**")
        st.write("保留" if reasons else q[1]+"エントリー候補（注文未実行）")
        if reasons:
            st.caption("保留理由")
            for reason in reasons: st.markdown("- "+reason)
        st.caption("0〜2：見送り／3：準備／4：監視／5：候補。相場環境・データ品質の制約は別途適用。")
        with st.expander("各戦略の買い・売り条件詳細"):
            for (n,direction),items in strategies.items():
                st.write(n+"・"+direction)
                for label,v in items: st.write(("✓ " if v else "○ ")+label)
            st.caption(f"RCI(9) {rci.iloc[-1]:.1f} ｜ Stoch %K {k.iloc[-1]:.1f} / %D {d.iloc[-1]:.1f} ｜ BB ±2σ {lower.iloc[-1]:.1f}〜{upper.iloc[-1]:.1f}")
        st.caption("確定足ベースの暫定ルール。成立数は勝率ではない。バックテスト未実施。")

def render_daytrade(sym):
    try:
        z=daytrade_data(sym)
        if z.empty: raise ValueError("5分足なし")
        gold=sym=="XAUUSD=X"
        unit=" USD/oz" if gold else "円"
        dates=(z.index.tz_convert("America/New_York")+pd.Timedelta(hours=6)).date if gold else z.index.date
        session=dates[-1]
        today=z[dates==session]
        prior=z[dates<session]
        if len(z)<80 or len(today)<1 or (not gold and len(prior)<80): raise ValueError("履歴不足")
        pdays=(prior.index.tz_convert("America/New_York")+pd.Timedelta(hours=6)).date if gold else prior.index.date
        prev=prior[pdays==pdays[-1]] if len(prior) else prior
        p=float(today.Close.iloc[-1])
        up=float(prev.High.max()); down=float(prev.Low.min())
        if gold: st.caption("ローソク足取得元："+z.attrs.get("gold_source","不明"))
        c=z.Close; h=z.High; l=z.Low
        t=(h.rolling(9).max()+l.rolling(9).min())/2
        k=(h.rolling(26).max()+l.rolling(26).min())/2
        a=((t+k)/2).shift(26); b=((h.rolling(52).max()+l.rolling(52).min())/2).shift(26)
        m=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
        sig=m.ewm(span=9,adjust=False).mean()
        vol=today.Volume if "Volume" in today else pd.Series(0,index=today.index)
        vwap=float((((today.High+today.Low+today.Close)/3)*vol).sum()/vol.sum()) if vol.sum()>0 else None
        ref=vwap if vwap is not None else float(c.rolling(20).mean().iloc[-1])
        bull=[p>max(a.iloc[-1],b.iloc[-1]),t.iloc[-1]>k.iloc[-1],p>c.iloc[-27],m.iloc[-1]>sig.iloc[-1],p>ref]
        bear=[p<min(a.iloc[-1],b.iloc[-1]),t.iloc[-1]<k.iloc[-1],p<c.iloc[-27],m.iloc[-1]<sig.iloc[-1],p<ref]
        osc=oscillator_checks(c)
        nb=sum(map(int,bull))+sum(int(u) for _,u,v in osc); ns=sum(map(int,bear))+sum(int(v) for _,u,v in osc)
        st.caption(f"5分足開始 {today.index[-1]:%m/%d %H:%M} JST｜終値 {p:,.1f}{unit}")
        age=(pd.Timestamp.now(tz="Asia/Tokyo")-(today.index[-1]+pd.Timedelta(minutes=5))).total_seconds()/60
        now=pd.Timestamp.now(tz="Asia/Tokyo")
        clock=now.hour*60+now.minute
        active=now.weekday()<5 and (540<=clock<690 or 750<=clock<930)
        fresh=active and session==now.date() and 0<=age<=15
        if gold:
            fresh=False
            st.caption("NY時間18時を取引日境界とする参考集計。取引所の休日・短縮取引・配信遅延は未確認。")
        if not fresh: st.warning("場外またはデータ遅延：新規判断保留。過去足の参考表示。")
        recent=today.tail(12)
        levels=[("直近60分高値（最大12本）",float(recent.High.max()),"#22c55e"),("最新足終値",p,"#f5c400"),("直近60分安値（最大12本）",float(recent.Low.min()),"#ef4444"),("前営業日高値",up,"#86b99a"),("前営業日安値",down,"#d9a0a0")]
        if gold:
            levels=[v for v in levels if not v[0].startswith("前営業日")]
            st.caption("前営業日全体の履歴を保証できないため前日高安は非表示。")
        if vwap is not None: levels.append(("当日VWAP",vwap,"#38bdf8"))
        strategy_chart(z,levels,True,sym=sym,between=lambda: regime_panel(z,reference=ref,actionable=fresh))
        regime_panel(z,reference=ref,actionable=fresh,details_only=True)
        with st.expander("従来の7条件判定（比較用）"):
            st.caption('追加指標：'+' ｜ '.join(f'{label}：'+('買い' if u else '売り' if v else '中立') for label,u,v in osc))
            st.caption('旧5条件：買い '+str(sum(bull))+'/5、売り '+str(sum(bear))+'/5')
            st.write("**"+("買い監視" if nb>=5 and nb>ns else "売り監視" if ns>=5 and ns>nb else "見送り")+"（参考方向）**")
            st.progress(nb/7,text=f"買い条件 {nb}/7")
            st.progress(ns/7,text=f"売り条件 {ns}/7")
        st.caption("前営業日高安の突破を監視。5分足の一目・MACD・RSI・RCI・VWAP（出来高なしはMA20）による暫定判定。当日完結。勝率未検証。")
    except Exception as e:
        st.warning(f"デイトレ判定保留：{e}")
def render_strategy_symbol(swing_sym,swing_name,strategy_mode):
    swing_now=swing_datetime.now(swing_zone("Asia/Tokyo"))
    with st.container(border=True):
        st.markdown(f"**{swing_name}**")
        if swing_sym=="XAUUSD=X":
            st.markdown("[TradingView XAUUSD（ICE）で価格確認](https://jp.tradingview.com/symbols/XAUUSD/)")
            gp=None; gfresh=False
            try:
                gp,gt,gfresh,gsource=gold_spot_quote()
                st.metric("XAUS スポット参考価格",f"{gp:,.2f} USD/oz")
                st.caption("配信時刻 "+gt.tz_convert("Asia/Tokyo").strftime("%m/%d %H:%M:%S JST")+" ｜ "+str(gsource))
                if not gfresh: st.warning("価格遅延・鮮度未確認：新規判断保留")
            except Exception as e:
                st.warning(f"XAUS価格取得不可：{type(e).__name__}: {e}｜新規判断保留")
            st.caption("ローソク足：biquote MID優先、Dukascopy BID代替。XAUSとは混合しません。UTC日足。参考分析。")
            with st.expander("価格照合・長期過去検証"):
                tv=st.number_input("TradingViewの同時刻価格（手入力）",min_value=0.0,value=0.0,step=0.1)
                if tv>0 and gp is not None and gfresh:
                    st.write(f"XAUSとの差 {gp-tv:+.2f} USD/oz ({(gp/tv-1):+.3%})")
                    st.caption("同時刻かは利用者確認。自動照合ではありません。")
                years=st.selectbox("日足履歴（年）",[1,3,5],index=1)
                hold=st.selectbox("保有営業日",[2,5,10,20],index=1)
                cost=st.number_input("往復費用（%）",min_value=0.0,value=0.1,step=0.01,key="gold_bt_cost")
                if st.button("長期検証を実行",key="gold_bt_run"):
                    try:
                        d=gold_candles("1d",years)
                        v=gold_history_test(d,hold,cost)
                        st.caption(f"取得期間 {d.index[0]:%Y/%m/%d}〜{d.index[-1]:%Y/%m/%d}｜後半30%検証")
                        if v.empty: st.info("取引なし")
                        else:
                            eq=(1+v).cumprod()
                            st.metric("勝率",f"{(v>0).mean():.1%}")
                            st.metric("平均純収益率",f"{v.mean():+.3%}")
                            st.metric("取引件数",len(v))
                            st.line_chart((eq-1)*100)
                        st.caption("固定保有・取得元 "+d.attrs.get("gold_source","不明")+"・固定費用。欠損、スプレッド、金利、実注文未検証。")
                    except Exception as e: st.warning(f"検証保留：{e}")
        if strategy_mode=="デイトレ":
            render_daytrade(swing_sym)
            return
        try:
            manual=False
            try:
                x=swing_daily(swing_sym).copy()
                if swing_sym=="XAUUSD=X": st.caption("ローソク足取得元："+x.attrs.get("gold_source","不明"))
            except Exception:
                x=st.session_state.get("emergency_daily_"+swing_sym)
                if x is None and swing_sym!="XAUUSD=X":
                    verified=st.session_state.get("emergency_close_"+swing_sym,0.0)
                    verified_date=st.session_state.get("emergency_close_date")
                    if verified>0 and verified_date is not None and st.session_state.get("emergency_close_confirm",False):
                        raw=yf.Ticker(swing_sym).history(period="1y",interval="1d",auto_adjust=False,timeout=20)
                        idx=pd.DatetimeIndex(raw.index)
                        if idx.tz is not None: idx=idx.tz_convert("Asia/Tokyo").tz_localize(None)
                        raw.index=idx.normalize()
                        dt=pd.Timestamp(verified_date)
                        if dt not in raw.index or raw.index.duplicated().any(): raise ValueError("補完対象の日足が存在しないか重複しています")
                        row=raw.loc[dt]
                        if not pd.isna(row.Close): raise ValueError("終値欠損以外の問題は手入力で補完しません")
                        if not 0<float(row.Low)<=min(float(row.Open),verified)<=max(float(row.Open),verified)<=float(row.High): raise ValueError("入力終値と取得OHLCが不整合")
                        raw.loc[dt,"Close"]=verified
                        x=normalize_jp_daily(raw)
                        x.attrs["reference_source"]="利用者入力の確定終値で欠損を補完（参考）"

                if x is None or swing_sym=="XAUUSD=X": raise
                x=x.copy()
                manual=True
                st.warning("利用者提供CSVによる参考分析。配信元と確定値は未独立検証。")
            if x.attrs.get("daily_source"): st.caption(x.attrs["daily_source"]+"｜独立配信元との照合未実施")
            recovered=x.attrs.get("reference_source")
            if recovered:
                manual=True
                st.warning(recovered+"：参考分析のみ。確定終値は証券会社等で照合してください。")
            gold=swing_sym=="XAUUSD=X"
            unit=" USD/oz" if gold else "円"
            if gold:
                ny=pd.Timestamp.now(tz="America/New_York")
                cutoff=ny.date() if ny.hour>=18 else (ny-pd.Timedelta(days=1)).date()
                x=x[x.index.date<=cutoff]
            if not gold and not x.empty and x.index[-1].date()==swing_now.date() and swing_now.hour<16:
                x=x.iloc[:-1]
            if len(x)<80:
                raise ValueError("確定日足の履歴不足")
            expected=swing_now.date() if swing_now.hour>=16 else (pd.Timestamp(swing_now.date())-pd.Timedelta(days=1)).date()
            while expected.weekday()>=5:
                expected=(pd.Timestamp(expected)-pd.Timedelta(days=1)).date()
            if not gold and x.index[-1].date()!=expected:
                raise ValueError(f"最新営業日の確認不可（取得日 {x.index[-1]:%Y/%m/%d}、祝日も要確認）")
            c=x.Close; h=x.High; l=x.Low
            t=(h.rolling(9).max()+l.rolling(9).min())/2
            k=(h.rolling(26).max()+l.rolling(26).min())/2
            a=((t+k)/2).shift(26); b=((h.rolling(52).max()+l.rolling(52).min())/2).shift(26)
            m=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
            sig=m.ewm(span=9,adjust=False).mean()
            atr=pd.concat([h-l,(h-c.shift()).abs(),(l-c.shift()).abs()],axis=1).max(axis=1).rolling(14).mean().iloc[-1]
            p=float(c.iloc[-1]); top=max(a.iloc[-1],b.iloc[-1]); bot=min(a.iloc[-1],b.iloc[-1])
            bull=p>top and t.iloc[-1]>k.iloc[-1] and p>c.iloc[-27]
            bear=p<bot and t.iloc[-1]<k.iloc[-1] and p<c.iloc[-27]
            buy=bull and m.iloc[-1]>sig.iloc[-1] and p>c.rolling(20).mean().iloc[-1]
            sell=bear and m.iloc[-1]<sig.iloc[-1] and p<c.rolling(20).mean().iloc[-1]
            st.caption(f"確定日足候補 {x.index[-1]:%Y/%m/%d} ｜ 終値 {p:,.1f}{unit}")
            up=float(h.tail(5).max()); down=float(l.tail(5).min())
            levels=[("上抜け監視",up,"#22c55e"),("確定終値",p,"#f5c400"),("下抜け監視",down,"#ef4444")]
            strategy_chart(x,levels,sym=swing_sym,between=lambda: regime_panel(x,actionable=not gold and not manual))
            regime_panel(x,actionable=not gold and not manual,details_only=True)
            time_price_panel(x,unit,swing_sym,allow=not manual and not gold)
            with st.expander("従来の7条件判定（比較用）"):
                st.write("一目均衡表："+("上昇" if bull else "下落" if bear else "混在"))
                checks=[("雲",p>top,p<bot),("転換線・基準線",t.iloc[-1]>k.iloc[-1],t.iloc[-1]<k.iloc[-1]),("遅行スパン（簡易）",p>c.iloc[-27],p<c.iloc[-27]),("MACD",m.iloc[-1]>sig.iloc[-1],m.iloc[-1]<sig.iloc[-1]),("20日移動平均",p>c.rolling(20).mean().iloc[-1],p<c.rolling(20).mean().iloc[-1])]
                st.caption(f'旧5条件：買い {sum(int(u) for _,u,v in checks)}/5、売り {sum(int(v) for _,u,v in checks)}/5')
                checks+=oscillator_checks(c)
                nb=sum(int(u) for _,u,v in checks); ns=sum(int(v) for _,u,v in checks)
                buy=nb>=5 and nb>ns
                sell=ns>=5 and ns>nb
                diff=nb-ns
                level=3+(3 if diff>=5 else 2 if diff>=3 else 1 if diff>=1 else -3 if diff<=-5 else -2 if diff<=-3 else -1 if diff<=-1 else 0)
                names=["強い売り候補","売り候補","売り準備","中立","買い準備","買い候補","強い買い候補"]
                colors=["#b91c1c","#ef4444","#d9a0a0","#777777","#86b99a","#22c55e","#15803d"]
                cells="".join(f'<div style="flex:1;text-align:center;min-width:0"><div style="height:12px;background:{col};border-radius:3px;opacity:{1 if j==level else .42};outline:{ "2px solid white" if j==level else "none"}"></div><div style="font-size:13px;height:18px">{ "▲" if j==level else "&nbsp;"}</div></div>' for j,col in enumerate(colors))
                st.markdown(f'<div style="font-size:20px;font-weight:700;color:{colors[level]}">{names[level]}</div><div style="display:flex;gap:4px;margin-top:10px">{cells}</div><div style="display:flex;justify-content:space-between;font-size:12px"><span>売り</span><span>中立</span><span>買い</span></div>',unsafe_allow_html=True)
                for label,count,col in [("買い条件",nb,"#22c55e"),("売り条件",ns,"#ef4444")]:
                    blocks="".join(f'<span style="flex:1;height:9px;border-radius:3px;background:{col if j<count else "#34343c"}"></span>' for j in range(len(checks)))
                    st.markdown(f'<div style="display:flex;justify-content:space-between;font-size:13px"><span>{label}</span><b>{count}/7</b></div><div style="display:flex;gap:4px;margin:4px 0 10px">{blocks}</div>',unsafe_allow_html=True)
                if gold: st.caption("金スポットの確定・最新営業日は取引所と未照合。以下は参考方向のみ。")
                st.markdown("**"+("参考判断：" if gold or manual else "注文判断：")+("買い監視" if buy else "売り監視" if sell else "見送り")+"**")
                with st.expander("条件別の判定・不足条件"):
                    for label,u,v in checks:
                        st.write(f"{label}：{'🟢 買い' if u else '🔴 売り' if v else '⚪ 中立'}")
                    st.caption("買い不足："+("、".join(label for label,u,v in checks if not u) or "なし"))
                    st.caption("売り不足："+("、".join(label for label,u,v in checks if not v) or "なし"))
                st.caption("方向性は買い条件数−売り条件数による暫定7段階。確率・勝率ではありません。注文判断は7条件中5以上の暫定監視候補。勝率未検証。RSIは50、RCIは0を方向判定の境界とする。")
            with st.expander("従来型の仮想入口・損切り・利確（比較用）"):
                if buy or sell:
                    entry=up if buy else down
                    risk=max(atr,1)
                    stop=entry-risk if buy else entry+risk
                    target=entry+2*risk if buy else entry-2*risk
                    st.write(f"仮想入口 {entry:,.1f}{unit}")
                    st.write(f"損切り {stop:,.1f}{unit} ｜ 利確 {target:,.1f}{unit}")
                    if swing_sym not in ["^N225","XAUUSD=X"]:
                        shares=100*swing_math.floor(7500/(risk*100))
                        st.caption(f"損失予算7,500円での株数上限（費用前）: {shares}株")
                        if shares==0: st.warning("100株では予算超過：見送り")
                    else: st.caption("参考水準。実際の注文価格・契約数量・証拠金は取引商品ごとに異なります。")
                    st.caption("次の営業日の突破確認が条件。仮説の保有期限10営業日。")
            st.caption("信用需給・決算・海外市場・費用は未反映。勝率未検証。自動発注なし。")
        except Exception as e:
            st.warning(f"判定保留：{e}")

page=st.radio("画面を選択",["デイトレ戦略","スイング戦略","自由分析","仮想売買・戦略検証","セクターモメンタム"],horizontal=True,key="dashboard_page")
if page=="セクターモメンタム":
    st.header("セクターモメンタム")
    st.caption("日米セクター・投資テーマの強さと順位変化。自動分析の保存結果を表示する専用画面。")
    market=st.radio("市場",["日本","米国"],horizontal=True,key="momentum_market")
    scope=st.radio("分類",["公式業種","投資テーマ"],horizontal=True,key="momentum_scope")
    from pathlib import Path
    if scope=="投資テーマ":
        from sector_momentum import THEMES
        st.subheader("投資テーマ・構成企業")
        st.caption("暫定の固定構成。順位ではありません。株価・売買戦略は検証済みデータ取得後に表示します。")
        for theme, members in THEMES[market].items():
            with st.expander(theme):
                st.dataframe(pd.DataFrame([{"企業名":name,"証券コード":code.removesuffix(".T")} for code,name in members.items()]),hide_index=True,use_container_width=True)
    try:
        path=Path(__file__).resolve().parent/"data"/"sector_momentum.csv"
        if path.exists():
            m=pd.read_csv(path)
        elif scope=="公式業種":
            st.caption("保存データ未連携のためETF代理ランキングを暫定計算。日本17分類・米国11分類。東証33業種そのものではありません。売買代金・上昇銘柄比率は未評価。")
            from sector_momentum import ranking
            cached_ranking=st.cache_data(ttl=3600,show_spinner="直近確定日足を取得・計算中")(ranking)
            m=cached_ranking(market)
        else:
            raise FileNotFoundError("テーマ構成・保存データ未連携")
        required=["as_of","market","scope","sector","score","coverage","phase","return_5d","return_20d","relative_strength","source"]
        if not set(required).issubset(m.columns): raise ValueError("必要列が不足")
        m=m[m.market.eq(market)&m.scope.eq(scope)].copy()
        m["as_of"]=pd.to_datetime(m.as_of,utc=True,errors="coerce")
        m=m.dropna(subset=["as_of"])
        if m.empty:
            st.info("この分類の分析結果はまだ保存されていません。")
        else:
            times=sorted(m.as_of.unique(),reverse=True)
            z=m[m.as_of.eq(times[0])].copy()
            z["score"]=pd.to_numeric(z.score,errors="coerce")
            z["coverage"]=pd.to_numeric(z.coverage,errors="coerce")
            z=z[z.score.between(0,100)&z.coverage.between(0,100)].sort_values("score",ascending=False)
            st.caption("取得基準時刻："+pd.Timestamp(times[0]).tz_convert("Asia/Tokyo").strftime("%Y/%m/%d %H:%M JST")+"｜過去の保存結果。リアルタイムではありません。")
            if z.empty: st.info("有効なスコアなし")
            for complete,label in [(True,"完全スコア"),(False,"暫定スコア（欠測あり）")]:
                q=z[z.coverage.eq(100) if complete else z.coverage.lt(100)]
                if q.empty: continue
                st.subheader(label)
                for rank,(_,v) in enumerate(q.head(10).iterrows(),1):
                    st.markdown(f"**{rank}位 {v.sector} ｜ {v.score:.1f}点**")
                    st.progress(float(v.score)/100)
                    st.caption(f"{v.phase} ｜ 5日 {v.return_5d} ｜ 20日 {v.return_20d} ｜ 相対強度 {v.relative_strength} ｜ 網羅率 {v.coverage:.0f}%")
                    st.caption(f"出典: {v.source}")
            st.dataframe(z,hide_index=True,use_container_width=True)
    except FileNotFoundError:
        st.info("自動分析の保存データがまだ連携されていません。架空のランキングは表示しません。")
    except Exception as e:
        st.warning(f"保存結果の読込保留: {e}")
    with st.expander("評価方法・分析予定"):
        st.write("5日騰落率20点、20日騰落率20点、相対強度20点、売買代金増加20点、上昇銘柄比率10点、加速10点（暫定）。")
        st.write("初動・加速・成熟・失速を分類。朝6時・昼12時・夕18時の自動分析とのデータ連携が必要です。")
        st.caption("売買代金の増加は純資金流入を意味しません。配点の有効性は未検証。")
    st.stop()
if page=="仮想売買・戦略検証":
    st.caption("事前提案の決済実績・勝率・損益を比較します。過去検証とは区別します。")
    st.subheader("提案実績｜デイトレ vs スイング")
    with st.expander("集計条件",expanded=False):
        st.caption("朝の事前提案に対する仮想取引のみ。過去検証とは別。決済済みのみ勝率・損益に集計。指数は実売買と分離。")
        st.caption("各方式の初期資金50万円。累積利益率＝純損益合計÷50万円。評価基準30決済以上は暫定で、統計的優位性を保証しません。")
    try:
        from pathlib import Path
        ledger=pd.read_csv(Path(__file__).resolve().parent/"data"/"proposal_results.csv")
        method=st.radio("分析方式",["総合分析","一目均衡表単独"],horizontal=True,key="ledger_method")
        scope=st.selectbox("実績対象",["個別株合計","イビデン","フジクラ","日経平均（仮想指数）","ゴールド（仮想）"],key="ledger_scope")
        symbols={"個別株合計":["4062","5803"],"イビデン":["4062"],"フジクラ":["5803"],"日経平均（仮想指数）":["N225"],"ゴールド（仮想）":["GOLD"]}
        ledger=ledger[ledger.method.eq("total" if method=="総合分析" else "ich") & ledger.symbol.astype(str).isin(symbols[scope])].copy()
        ledger=ledger.drop_duplicates("proposal_id",keep="last")
        ledger["net_pnl_jpy"]=pd.to_numeric(ledger.net_pnl_jpy,errors="coerce")
        ledger["entry_notional_jpy"]=pd.to_numeric(ledger.entry_notional_jpy,errors="coerce")
        ledger["closed_at"]=pd.to_datetime(ledger.closed_at,errors="coerce",utc=True)
        stats={}; curves={}
        for mode,label in [("day","デイトレ"),("swing","スイング")]:
            z=ledger[ledger["mode"].eq(mode)]
            v=z[z.status.eq("closed") & z.net_pnl_jpy.notna() & z.closed_at.notna() & z.entry_notional_jpy.gt(0)].sort_values("closed_at")
            p=v.net_pnl_jpy
            with st.container(border=True):
                st.markdown("**"+label+"**")
                st.caption(f"提案 {len(z)}件 ｜ 保有中 {sum(z.status.eq('open'))}件 ｜ 判定不能 {sum(z.status.eq('unknown'))}件")
                if v.empty:
                    st.info("決済実績なし：勝率・利益率は未集計")
                    continue
                rate=float((p>0).mean()); gain=float(p.sum()/500000)
                eq=500000+p.cumsum(); dd=float((eq/eq.cummax().clip(lower=500000)-1).min())
                pf=float(p[p>0].sum()/(-p[p<0].sum())) if (p<0).any() else None
                c1,c2=st.columns(2)
                c1.metric("勝率",f"{rate:.1%}")
                c2.metric("累積利益率",f"{gain:+.2%}")
                st.progress(rate)
                c1.metric("決済件数",len(v))
                c2.metric("純損益",f"{p.sum():+,.0f}円")
                c1.metric("平均取引利益率",f"{(p/v.entry_notional_jpy).mean():+.3%}")
                c2.metric("最大下落率（決済ベース）",f"{dd:.2%}")
                c1.metric("PF",f"{pf:.2f}" if pf is not None else "—")
                c2.metric("平均保有日数",f"{pd.to_numeric(v.holding_days,errors='coerce').mean():.1f}")
                stats[mode]=(len(v),gain,dd)
                curves[label]=pd.Series((eq.values/500000-1)*100,index=v.closed_at)
        if curves:
            fig=go.Figure()
            for label,series in curves.items():
                fig.add_trace(go.Scatter(x=series.index,y=series.values,name=label,mode="lines+markers"))
            fig.add_hline(y=0,line_color="#888")
            fig.update_layout(template="plotly_dark",height=260,margin=dict(l=5,r=5,t=25,b=25),legend=dict(orientation="h"),xaxis=dict(fixedrange=True),yaxis=dict(fixedrange=True,ticksuffix="%",side="right"))
            st.plotly_chart(fig,use_container_width=True,config={"staticPlot":True,"displayModeBar":False})
        if len(stats)<2 or min(v[0] for v in stats.values())<30:
            st.info("利用価値：判定保留（両方式の決済実績が不足）")
        else:
            d,s=stats["day"],stats["swing"]
            if d[1]>0 and d[1]>s[1] and d[2]>=s[2]:
                st.write("利用価値：デイトレが暫定優位（利益率・決済ベース下落率）")
            elif s[1]>0 and s[1]>d[1] and s[2]>=d[2]:
                st.write("利用価値：スイングが暫定優位（利益率・決済ベース下落率）")
            else:
                st.write("利用価値：優劣保留（収益性またはリスクに課題）")
        st.caption("決済ベースの集計で、含み損・監視負担・資金拘束は別途評価。記録の更新は定期分析によるGitHub保存と公開アプリへの反映が必要です。")
    except Exception as e:
        st.warning("提案実績を取得できません："+str(e))

    st.stop()
if page in ("デイトレ戦略","スイング戦略"):
    strategy_mode="デイトレ" if page=="デイトレ戦略" else "スイング"
    st.session_state["strategy_style"]=strategy_mode
    st.caption("当日完結。5分足の方向・監視価格・損切り候補を確認。" if strategy_mode=="デイトレ" else "数日〜数週間。確定日足の方向・監視価格・損切り候補を確認。")
    st.subheader("今日の売買戦略｜4対象 v3.15")
    st.caption("12/7の報告を初期掲載。下の自動判定は別の簡易モデルで、朝夕のChatGPT報告とは区別します。")
    with st.expander("12/7報告・固定検証記録",expanded=False):
        st.markdown("**イビデン：見送り**｜5,692円割れ・6,052円回復を監視。")
        st.markdown("**フジクラ：戻り売り監視**｜2,400円付近で失速確認後、仮想売建2,400円、損切り2,470円、利確2,240円。新規期限12/10。")
        st.markdown("**日経平均：見送り**｜59,329円割れ・60,738円回復を監視。")
        st.caption("2026/12/7時点の仮説。現在の注文指示ではありません。")
    if st.button("最新データ再取得（全対象）",key="day_refresh"):
        daytrade_data.clear()
        swing_daily.clear()
        gold_spot_quote.clear()
        gold_candles.clear()
    st.toggle("日本株・日経平均を1分ごとに自動更新",value=True,key="strategy_autorefresh")
    with st.expander("緊急用：欠損した確定終値だけを入力"):
        st.caption("証券会社の現物市場の確定終値を確認して入力。日付・高安の整合性を検証し、欠損時だけ補完。セッション内の参考分析です。")
        st.date_input("確定日足の日付",value=(pd.Timestamp.now(tz="Asia/Tokyo")-pd.Timedelta(days=1)).date(),key="emergency_close_date")
        for cs,cn in [("4062.T","イビデン"),("5803.T","フジクラ"),("^N225","日経平均")]:
            st.number_input(cn+" 確定終値",min_value=0.0,value=0.0,step=0.01,key="emergency_close_"+cs)
        st.checkbox("日付・銘柄・確定終値を証券会社等で確認した",key="emergency_close_confirm")
    with st.expander("緊急用：確定日足CSVを読み込む（自動取得障害時）"):
        st.caption("証券会社等から利用可能な未調整日足CSVを用意。列名 Date,Open,High,Low,Close（Volume任意）。80営業日以上。ファイルはセッション内で使用し、GitHubには保存しません。")
        for csv_sym,csv_name in [("4062.T","イビデン"),("5803.T","フジクラ"),("^N225","日経平均")]:
            uploaded=st.file_uploader(csv_name+" 日足CSV",type=["csv"],key="emergency_csv_"+csv_sym)
            st.session_state["emergency_daily_"+csv_sym]=None
            if uploaded is not None:
                try:
                    d=pd.read_csv(uploaded)
                    d=d.rename(columns={"日付":"Date","始値":"Open","高値":"High","安値":"Low","終値":"Close","出来高":"Volume"})
                    d["Date"]=pd.to_datetime(d["Date"],errors="raise")
                    for col in ["Open","High","Low","Close"]:
                        d[col]=pd.to_numeric(d[col].astype(str).str.replace(",","",regex=False),errors="raise")
                    d=normalize_jp_daily(d.set_index("Date"))
                    valid=(d.Low>0)&(d.Low<=d[["Open","Close"]].min(axis=1))&(d.High>=d[["Open","Close"]].max(axis=1))
                    if len(d)<80 or not valid.all(): raise ValueError("80本以上の正常なOHLCが必要")
                    st.session_state["emergency_daily_"+csv_sym]=d
                    st.caption(f"{csv_name}：{len(d)}本、最新 {d.index[-1]:%Y/%m/%d}。提供元・銘柄・確定値は利用者確認。")
                except Exception as e: st.warning(f"CSV読込不可：{e}")

    @st.fragment(run_every="60s" if st.session_state.strategy_autorefresh else None)
    def refresh_japan_strategy():
        st.caption("分析画面の最終実行 "+pd.Timestamp.now(tz="Asia/Tokyo").strftime("%Y/%m/%d %H:%M:%S JST")+" ｜ 最新足の日付とは別")
        for sym,name in [("4062.T","イビデン"),("5803.T","フジクラ"),("^N225","日経平均")]:
            render_strategy_symbol(sym,name,st.session_state.strategy_style)
    refresh_japan_strategy()
    render_strategy_symbol("XAUUSD=X","ゴールド（XAUUSD）",strategy_mode)
    st.caption("ゴールドの履歴は配信元のアクセス制限を尊重し、1分ごとの自動再取得対象外。")
    st.stop()
st.subheader("自由分析")
st.caption("銘柄・時間足を選び、個別に分析します。15分足で方向、5分足で候補、1分足でタイミングを確認する使い方もあります（未検証）。")
if st.radio("分析モード", ["総合分析", "一目均衡表"], horizontal=True, key="main_analysis_mode") == "総合分析":
    import streamlit as st
    import pandas as pd
    import numpy as np
    import yfinance as yf
    import plotly.graph_objects as go
    
    st.title("統合株式分析 v2.3")
    st.caption("研究用・自動発注なし。Yahoo Financeの遅延・欠損に注意。")
    symbol=st.selectbox("銘柄",["4062.T","5803.T","^N225","任意"])
    if symbol=="任意":
        symbol=st.text_input("Yahoo Finance シンボル","7203.T").strip()
    interval=st.selectbox("足種",["5m","1m","15m","1d","1wk"])
    mode=st.radio("分析方式",["総合","一目均衡表"],horizontal=True)
    if st.button("データ更新"):
        st.cache_data.clear()
    @st.cache_data(ttl=60)
    def load(s,i):
        if i=="1d" and s in ["4062.T","5803.T","^N225"]:
            return swing_daily(s).copy()
        p={"1m":"7d","5m":"60d","15m":"60d","1d":"5y","1wk":"5y"}[i]
        d=yf.download(s,period=p,interval=i,auto_adjust=True,progress=False,multi_level_index=False)
        if d.empty: raise ValueError("データなし")
        return d.sort_index().dropna(subset=["Open","High","Low","Close"])
    def calc(d):
        d=d.copy()
        for n,k in [(9,"転換線"),(26,"基準線"),(52,"先行B原値")]:
            d[k]=(d.High.rolling(n).max()+d.Low.rolling(n).min())/2
        d["先行A"]=((d["転換線"]+d["基準線"])/2).shift(26)
        d["先行B"]=d["先行B原値"].shift(26)
        d["MACD"]=d.Close.ewm(span=12,adjust=False).mean()-d.Close.ewm(span=26,adjust=False).mean()
        d["Signal"]=d.MACD.ewm(span=9,adjust=False).mean()
        ch=d.Close.diff()
        gain=ch.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
        loss=(-ch.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
        d["RSI"]=100-100/(1+gain/loss)
        d["MA20"]=d.Close.rolling(20).mean()
        d["ATR"] = pd.concat([d.High-d.Low,(d.High-d.Close.shift()).abs(),(d.Low-d.Close.shift()).abs()],axis=1).max(axis=1).rolling(14).mean()
        d["ich"]=np.sign(d["転換線"]-d["基準線"])+np.where(d.Close>d[["先行A","先行B"]].max(axis=1),1,np.where(d.Close<d[["先行A","先行B"]].min(axis=1),-1,0))+np.sign(d.Close-d.Close.shift(26))
        d["total"]=d.ich+np.sign(d.MACD-d.Signal)+np.sign(d.Close-d.MA20)
        d.loc[d[["先行A","先行B","基準線"]].isna().any(axis=1),["ich","total"]]=np.nan
        return d
    try:
        d=calc(load(symbol,interval))
    except Exception as e:
        st.error(str(e)); st.stop()
    # Exclude potentially unfinished final bar from research signals.
    verified_daily=interval=="1d" and symbol in ["4062.T","5803.T","^N225"]
    q=d.copy() if verified_daily else d.iloc[:-1].copy()
    if len(q)<80: st.warning("履歴不足"); st.stop()
    last=q.iloc[-1]
    st.caption(f"最新取得足: {d.index[-1]} / 判定対象: {q.index[-1]}（確定日足取得経路を使用）" if verified_daily else f"最新取得足: {d.index[-1]} / 判定対象: {q.index[-1]}（末尾足を保守的に除外）")
    a,b,c=st.columns(3)
    a.metric("取得終値（調整後）",f"{d.Close.iloc[-1]:,.2f}")
    b.metric("転換線",f"{last['転換線']:,.2f}")
    c.metric("基準線",f"{last['基準線']:,.2f}")
    key="total" if mode=="総合" else "ich"
    threshold=4 if key=="total" else 3
    st.metric("仮説スコア",f"{last[key]:.0f}", "上昇候補" if last[key]>=threshold else "下落候補" if last[key]<=-threshold else "見送り")
    st.caption("未検証のルールスコア。勝率ではない。信用需給・ニュース等は未接続。")
    from plotly.subplots import make_subplots
    st.caption("株価・RSI・MACD｜共通時間軸")
    count=st.select_slider("表示本数",options=[30,60,100,150,300],value=60)
    z=d.tail(count)
    x=[str(t) for t in z.index]
    fig=make_subplots(rows=3,cols=1,shared_xaxes=True,vertical_spacing=0.025,row_heights=[0.56,0.21,0.23])
    fig.add_trace(go.Candlestick(x=x,open=z.Open,high=z.High,low=z.Low,close=z.Close,name="株価",increasing_line_color="#ff5030",decreasing_line_color="#20c765"),row=1,col=1)
    overlays=st.multiselect("株価に重ねる線",["移動平均","一目均衡表"],default=["移動平均"])
    if "移動平均" in overlays:
        for n,color in [(5,"#eac440"),(20,"#ff7043"),(60,"#45b9c5")]:
            fig.add_trace(go.Scatter(x=x,y=d.Close.rolling(n).mean().tail(count),name=f"MA{n}",line=dict(color=color,width=1.3)),row=1,col=1)
    if "一目均衡表" in overlays:
        for k,color in [("転換線","#eac440"),("基準線","#45b9c5"),("先行A","#74ad86"),("先行B","#aa7585")]:
            fig.add_trace(go.Scatter(x=x,y=z[k],name=k,line=dict(color=color,width=1),fill="tonexty" if k=="先行B" else None,fillcolor="rgba(120,160,140,.15)"),row=1,col=1)
    fig.add_trace(go.Scatter(x=x,y=z.RSI,name="RSI",line=dict(color="#ff7043",width=1.7)),row=2,col=1)
    for level in [30,50,70]:
        fig.add_hline(y=level,line_dash="dot",line_color="#777",row=2,col=1)
    hist=z.MACD-z.Signal
    fig.add_trace(go.Bar(x=x,y=hist,name="ヒストグラム",marker_color=["#f04e65" if v>=0 else "#349bd1" for v in hist]),row=3,col=1)
    for k,color in [("MACD","#44cf80"),("Signal","#eac440")]:
        fig.add_trace(go.Scatter(x=x,y=z[k],name=k,line=dict(color=color,width=1.5)),row=3,col=1)
    fig.add_hline(y=0,line_color="#888",row=3,col=1)
    fig.update_xaxes(type="category",showgrid=True,gridcolor="#303644",rangeslider_visible=False,nticks=5)
    fig.update_xaxes(showticklabels=False,row=1,col=1)
    fig.update_xaxes(showticklabels=False,row=2,col=1)
    fig.update_xaxes(showticklabels=True,tickangle=0,tickfont=dict(size=10),tickmode="array",tickvals=[x[j] for j in sorted(set([0,len(x)//3,2*len(x)//3,len(x)-1]))],ticktext=[z.index[j].strftime("%H:%M" if interval in ["1m","5m","15m"] else "%m/%d") for j in sorted(set([0,len(x)//3,2*len(x)//3,len(x)-1]))],row=3,col=1)
    fig.update_yaxes(side="right",gridcolor="#303644",nticks=5,tickfont=dict(size=10))
    fig.update_yaxes(range=[0,100],tickvals=[0,30,50,70,100],row=2,col=1)
    fig.update_layout(template="plotly_dark",height=680,margin=dict(l=3,r=5,t=15,b=35),showlegend=False,plot_bgcolor="#0b1020",paper_bgcolor="#0b1020",dragmode="pan")
    for label,y in [(f"RSI {z.RSI.iloc[-1]:.1f}",.43),(f"MACD {z.MACD.iloc[-1]:.1f} / Signal {z.Signal.iloc[-1]:.1f}",.20)]:
        fig.add_annotation(x=0,y=y,xref="paper",yref="paper",text=label,showarrow=False,xanchor="left",bgcolor="#0b1020",font=dict(size=11,color="#f5c75b"))
    fig.update_xaxes(fixedrange=True)
    fig.update_yaxes(fixedrange=True)
    st.plotly_chart(fig,use_container_width=True,config={"displayModeBar":False,"staticPlot":True,"scrollZoom":False})
    st.caption("赤：上昇足／緑：下落足。RSI 30・70は目安。MACD棒はMACDとシグナルの差。欠損足・休場は横軸から省略。")
    st.subheader("時間論：確定局所極値")
    peaks=[]
    for i in range(5,len(q)-5):
        w=q.iloc[i-5:i+6]
        for k,kind in [("High","高値"),("Low","安値")]:
            v=q[k].iloc[i]
            if (v==w[k].max() if k=="High" else v==w[k].min()) and (w[k]==v).sum()==1:
                peaks.append((i,kind,v))
    rows=[]
    for j,(i,k,v) in enumerate(peaks):
        for p,t,pv in peaks[max(0,j-8):j]:
            rows.append({"起点":str(q.index[p]),"終点":str(q.index[i]),"種類":t+"→"+k,"両端含む本数":i-p+1})
    with st.expander("過去の転換点・計算根拠（詳細）",expanded=False):
        st.dataframe(pd.DataFrame(rows).tail(100),hide_index=True,use_container_width=True)
    candidates={}
    for i,k,v in peaks[-12:]:
        for n in [9,17,26,33,42,65,76,129,172,226]:
            at=i+n-1
            if at>=len(q):
                candidates.setdefault(at-len(q)+1,[]).append(f"{q.index[i]} {k} / {n}")
    st.markdown("**次に注意する変化候補**")
    st.caption("最新判定足："+q.index[-1].strftime("%m/%d %H:%M")+" ｜ 時間論は方向を予測しません。")
    near=sorted(candidates.items())[:8]
    if near:
        for steps,roots in near[:3]:
            with st.container(border=True):
                st.markdown(f"**{steps}本先** ｜ 根拠 {len(roots)}件")
                if interval in ["1m","5m","15m"]:
                    mins=steps*int(interval[:-1])
                    st.caption(f"取引時間換算 約{mins}分先（昼休み・休場・欠損足を除く。時計時刻ではない）")
                elif interval=="1d":
                    st.caption(f"約{steps}営業日先")
                else:
                    st.caption(f"約{steps}週先")
                st.write("監視：高値・安値の更新、転換線と基準線の関係。時間到達だけでは売買しない。")
        tf=go.Figure(go.Bar(x=[str(k)+"本先" for k,v in near],y=[len(v) for k,v in near],marker_color="#eac440",text=[len(v) for k,v in near],textposition="outside"))
        tf.update_layout(template="plotly_dark",height=220,margin=dict(l=5,r=5,t=20,b=25),showlegend=False,dragmode=False,yaxis=dict(title="根拠数",rangemode="tozero",dtick=1,fixedrange=True),xaxis=dict(fixedrange=True))
        st.plotly_chart(tf,use_container_width=True,config={"staticPlot":True,"displayModeBar":False})
    else:
        st.info("変化候補なし")
    with st.expander("全候補・起点の詳細",expanded=False):
        st.dataframe(pd.DataFrame([{"今後の取引足":k,"重複数":len(v),"起点":"; ".join(v)} for k,v in sorted(candidates.items())[:30]]),hide_index=True,use_container_width=True)
    st.caption("根拠数は確率・信頼度ではありません。局所極値は右5本経過後に確定する独自モデルです。")
    st.subheader("売買戦略の過去検証")
    st.caption("固定シグナルの参考検証。データ後半30%を使用。実際の監視価格・損切りルールとは別の検証です。")
    cost=st.number_input("往復コスト（%）",min_value=0.0,max_value=5.0,value=0.1,step=0.01,key="bt_cost_pct")
    if interval in ["1m","5m","15m","1d"]:
        intratest=interval in ["1m","5m","15m"]
        hold=st.selectbox("保有本数（分足）" if intratest else "保有営業日数",[1,3,6,12] if intratest else [2,3,5,10,20],index=0,key="bt_hold")
        st.caption("デイトレ検証：同一営業日内で完結" if intratest else "スイング検証：日足で複数営業日保有")
        split=int(len(q)*0.7)
        curves={}
        for k,t,name in [("ich",3,"一目均衡表単独"),("total",4,"簡易総合分析")]:
            records=[]
            i=max(1,split)
            while i+hold-1<len(q):
                score=q[k].iloc[i-1]
                side=1 if score>=t else -1 if score<=-t else 0
                j=i+hold-1
                if not side or (intratest and (q.index[i-1].date()!=q.index[i].date() or q.index[i].date()!=q.index[j].date())):
                    i+=1
                    continue
                op=float(q.Open.iloc[i]); cl=float(q.Close.iloc[j])
                if op>0 and np.isfinite(op) and np.isfinite(cl):
                    records.append((q.index[j],side,side*(cl/op-1)-cost/100))
                i=j+1
            tr=pd.DataFrame(records,columns=["決済","方向","収益率"])
            with st.container(border=True):
                st.markdown("**"+name+"**")
                if tr.empty:
                    st.info("検証取引なし")
                    continue
                v=tr["収益率"]
                wins=v[v>0]; losses=v[v<0]
                eq=(1+v).cumprod()
                peak=eq.cummax().clip(lower=1)
                dd=(eq/peak-1).min()
                pf=wins.sum()/(-losses.sum()) if len(losses) else None
                streak=worst=0
                for rr in v:
                    streak=streak+1 if rr<0 else 0
                    worst=max(worst,streak)
                st.markdown("**"+("平均収益プラス（追加検証が必要）" if v.mean()>0 else "平均収益ゼロ以下：改善が必要")+"**")
                c1,c2=st.columns(2)
                c1.metric("取引回数",str(len(v))+"回")
                c2.metric("勝率",f"{(v>0).mean():.1%}")
                st.progress(float((v>0).mean()))
                c1.metric("平均収益率",f"{v.mean():+.3%}")
                c2.metric("最大資産下落率",f"{dd:.2%}")
                c1.metric("PF",f"{pf:.2f}" if pf is not None else "算出不可")
                c2.metric("最大連敗",f"{worst}回")
                c1.metric("平均利益率",f"{wins.mean():+.3%}" if len(wins) else "—")
                c2.metric("平均損失率",f"{losses.mean():+.3%}" if len(losses) else "—")
                st.metric("累積収益率（全額再投資仮定）",f"{eq.iloc[-1]-1:+.2%}")
                for side,label in [(1,"買い"),(-1,"空売り")]:
                    vv=tr.loc[tr["方向"]==side,"収益率"]
                    st.write(f"{label}：{len(vv)}回 ｜ 勝率 {(vv>0).mean():.1%} ｜ 平均 {vv.mean():+.3%}" if len(vv) else label+"：取引なし")
                curves[name]=pd.Series((eq.values-1)*100,index=tr["決済"])
        if curves:
            cf=go.Figure()
            for name,series in curves.items():
                cf.add_trace(go.Scatter(x=series.index,y=series.values,mode="lines",name=name))
            cf.add_hline(y=0,line_color="#888")
            cf.update_layout(template="plotly_dark",height=300,margin=dict(l=5,r=5,t=10,b=30),legend=dict(orientation="h",y=1.12),yaxis=dict(ticksuffix="%",side="right",fixedrange=True),xaxis=dict(fixedrange=True,nticks=4),dragmode=False)
            st.markdown("**累積収益率の比較**")
            st.plotly_chart(cf,use_container_width=True,config={"staticPlot":True,"displayModeBar":False})
        st.caption("前足確定シグナル→次足始値→指定保有本数の終値。重複建玉なし。費用は固定率。逆日歩・信用規制・資金制約・損切り・窓開け時の注文執行は未モデル化。指数は参考値。")
    else:
        st.info("過去検証は分足または日足を選択してください。")
    with st.expander("追加分析・市場環境",expanded=False):
        intraday=interval in ["1m","5m","15m"]
        if intraday and "Volume" in d and d.Volume.sum()>0:
            day=pd.Series(d.index.date,index=d.index)
            v=d.Volume
            vw=(((d.High+d.Low+d.Close)/3)*v).groupby(day).cumsum()/v.groupby(day).cumsum().replace(0,np.nan)
            st.metric("当日概算VWAP",f"{vw.iloc[-1]:,.2f}")
            st.line_chart(pd.DataFrame({"株価":d.Close,"VWAP":vw}).tail(60))
        else:
            st.info("有効な分足出来高がないためVWAPは判定しません。")
        st.metric("ATR(14)",f"{last.ATR:,.2f}")
        sd=q.Close.rolling(20).std(ddof=0)
        st.line_chart(pd.DataFrame({"終値":q.Close,"上限":q.MA20+2*sd,"下限":q.MA20-2*sd}).tail(60))
        if st.button("市場環境を取得"):
            for market in ["^N225","^TOPX","^GSPC","JPY=X","^VIX","^TNX"]:
                try:
                    m=load(market,"1d")
                    st.write(market,str(m.index[-1]),round(float(m.Close.iloc[-1]),2),round(float(m.Close.pct_change().iloc[-1])*100,2))
                except Exception:
                    st.write(market,"取得不可")
        st.caption("市場環境は参考表示。未検証の相関をスコアに加えません。")
        st.markdown("[JPX 信用取引情報](https://www.jpx.co.jp/markets/statistics-equities/margin/index.html) / [空売り残高](https://www.jpx.co.jp/markets/public/short-selling/index.html) / [適時開示](https://www.release.tdnet.info/inbs/I_main_00.html)")
        st.caption("信用・空売り・開示の自動取得は未接続。")
    with st.expander("時間論の固定ルール検証"):
        nums=[9,17,26,33,42,65,76,129,172,226]
        actual={i for i,k,v in peaks}
        predicted={i+n-1 for i,k,v in peaks for n in nums if i+n-1>i+5}
        lo=max(80,int(len(q)*.7))
        hi=len(q)-9
        eligible=set(range(lo,max(lo,hi+1)))
        tested=predicted & eligible
        out=[]
        for tol in [0,1,3]:
            hits=lambda seq:sum(any(i+j in actual for j in range(-tol,tol+1)) for i in seq)
            out.append({"許容本数":tol,"予測件数":len(tested),"適中件数":hits(tested),"適中率":hits(tested)/len(tested) if tested else None,"無条件頻度":hits(eligible)/len(eligible) if eligible else None})
        st.dataframe(pd.DataFrame(out))
        st.caption("後半30%・固定基本数値候補・重複予測日を統合。取得足基準。欠損検証と対等数値の外部検証は未実装。")
    with st.expander("ADX・価格帯別出来高・波動論"):
        up=q.High.diff()
        down=-q.Low.diff()
        tr=pd.concat([q.High-q.Low,(q.High-q.Close.shift()).abs(),(q.Low-q.Close.shift()).abs()],axis=1).max(axis=1)
        smooth=lambda x:x.ewm(alpha=1/14,adjust=False,min_periods=14).mean()
        plus=100*smooth(up.where((up>down)&(up>0),0))/smooth(tr).replace(0,np.nan)
        minus=100*smooth(down.where((down>up)&(down>0),0))/smooth(tr).replace(0,np.nan)
        adx=smooth(100*(plus-minus).abs()/(plus+minus).replace(0,np.nan))
        st.metric("ADX(14)",f"{adx.iloc[-1]:.1f}")
        st.line_chart(pd.DataFrame({"ADX":adx,"+DI":plus,"-DI":minus}).tail(60))
        if "Volume" in q and q.Volume.tail(60).sum()>0 and q.Close.tail(60).nunique()>1:
            w=q.tail(60).copy()
            w["帯"]=pd.cut((w.High+w.Low+w.Close)/3,20,duplicates="drop").astype(str)
            st.bar_chart(w.groupby("帯").Volume.sum())
            st.caption("各足の代表価格に全出来高を配分した近似。約定別分布ではない。")
        else:
            st.info("価格帯別出来高を算出できません。")
        turns=[]
        for i,k,v in peaks:
            if turns and turns[-1][0]==i:
                continue
            if turns and turns[-1][1]==k:
                if (k=="高値" and v>turns[-1][2]) or (k=="安値" and v<turns[-1][2]):
                    turns[-1]=(i,k,v)
            else:
                turns.append((i,k,v))
        if len(turns)>=3:
            aa,bb,cc=turns[-3:]
            A,B,C=aa[2],bb[2],cc[2]
            st.write({"A":A,"B":B,"C":C,"N":C+B-A,"V":2*B-C,"E":2*B-A,"NT":2*C-A})
            st.caption("交互局所極値による機械的ABC候補。正式な波動認定ではない。")
            st.line_chart(pd.Series([v for i,k,v in turns[-20:]],index=[q.index[i] for i,k,v in turns[-20:]]))
    with st.expander("信用需給・空売り・企業情報"):
        st.caption("公表日付きデータのみ使用。JPX原本CSVを入力する方式とYahoo企業情報の取得。")
        uploaded=st.file_uploader("信用・空売りCSV（date,buy,sell,short）",type=["csv"])
        if uploaded:
            try:
                f=pd.read_csv(uploaded)
                f["date"]=pd.to_datetime(f.date,errors="raise")
                f=f.sort_values("date").drop_duplicates("date")
                f=f[f.date<=pd.Timestamp.now(tz="Asia/Tokyo").tz_localize(None).normalize()]
                for col in ["buy","sell","short"]:
                    f[col]=pd.to_numeric(f[col],errors="raise")
                f["信用倍率"]=f.buy/f.sell.replace(0,np.nan)
                st.dataframe(f.tail(8))
                st.line_chart(f.set_index("date")[["buy","sell","short"]])
                st.caption("入力元・公表日・単位は利用者が確認。自動取得ではない。")
            except Exception as e:
                st.error(str(e))
        if st.button("企業情報・ニュースを取得"):
            try:
                t=yf.Ticker(symbol)
                info=t.get_info()
                st.write({k:info.get(k) for k in ["longName","marketCap","trailingPE","forwardPE","revenueGrowth","earningsGrowth"]})
                for item in (t.news or [])[:10]:
                    c=item.get("content",item)
                    st.write(c.get("pubDate",c.get("providerPublishTime","時刻不明")),c.get("title",""))
                    url=(c.get("canonicalUrl") or {}).get("url") or c.get("link")
                    if url and url.startswith("https://"): st.write(url)
                st.caption("見出し・財務指標の参考表示。ニュースの方向判定は未検証。")
            except Exception as e:
                st.warning("企業情報取得不可: "+str(e))
    with st.expander("自己改善：時系列検証"):
        st.caption("過去の区間で閾値を選び、次の区間だけで評価。自動売買や永続的なモデル変更は行いません。")
        results=[]
        for k in ["ich","total"]:
            for start in range(max(100,len(q)//2),len(q)-20, max(20,len(q)//10)):
                end=min(len(q),start+max(20,len(q)//10))
                def returns(t):
                    pos=pd.Series(np.where(q[k]>=t,1,np.where(q[k]<=-t,-1,0)),index=q.index).shift(1)
                    ret=pos*(q.Close/q.Open-1)-pos.abs()*cost/10000
                    return ret.where(pos!=0)
                choices=[]
                for t in ([1,2,3] if k=="ich" else [2,3,4,5]):
                    rr=returns(t).iloc[:start].dropna()
                    if len(rr)>=30: choices.append((rr.mean(),t))
                if not choices: continue
                _,t=max(choices)
                rr=returns(t).iloc[start:end].dropna()
                if len(rr):
                    results.append({"方式":k,"検証開始":str(q.index[start]),"閾値":t,"件数":len(rr),"勝率":(rr>0).mean(),"平均収益":rr.mean(),"PF":rr[rr>0].sum()/(-rr[rr<0].sum()) if (rr<0).any() else None})
        st.dataframe(pd.DataFrame(results))
        st.download_button("検証結果CSV",pd.DataFrame(results).to_csv(index=False).encode("utf-8-sig"),"walk_forward.csv")
    st.subheader("資金管理（現物買い）")
    capital=st.number_input("資金 円",min_value=0,value=450000)
    risk=st.slider("許容損失 %",0.5,3.0,1.0)
    entry=st.number_input("購入価格",min_value=0.01,value=float(last.Close))
    stop=st.number_input("損切り価格",min_value=0.01,value=max(0.01,float(last.Close-last.ATR)))
    qty=int(min(capital/entry,capital*risk/100/(entry-stop))//100*100) if entry>stop else 0
    st.metric("購入可能株数（100株単位）",qty)
    st.download_button("分析CSV",d.to_csv().encode("utf-8-sig"),"analysis.csv")
    
    
    st.stop()

st.caption("日経平均・東証個別銘柄 / 日足・週足・分足 / Yahoo Finance提供（遅延あり）")
ticker_options={"日経平均":"^N225","トヨタ自動車（7203）":"7203.T","イビデン（4062）":"4062.T","ソフトバンクグループ（9984）":"9984.T","任意の東証銘柄":"custom"}
choice=st.selectbox("分析対象",list(ticker_options),key="ticker_choice")
custom_code=st.text_input("証券コード（4桁）",value="7203",max_chars=4,key="custom_ticker") if choice=="任意の東証銘柄" else ""
if choice=="任意の東証銘柄":
    if not (custom_code.isascii() and custom_code.isdigit() and len(custom_code)==4):
        st.error("東証の4桁の証券コードを入力してください。")
        st.stop()
    ticker=f"{custom_code}.T"
    ticker_label=f"東証 {custom_code}"
else:
    ticker=ticker_options[choice]
    ticker_label=choice
st.caption(f"分析対象：{ticker_label}｜Yahoo Financeシンボル：{ticker}")

@st.cache_data(ttl=900,show_spinner=False)
def load_prices(symbol):
    d=yf.download(symbol,start="2024-01-01",auto_adjust=False,progress=False,multi_level_index=False)
    if d is None or d.empty:
        raise RuntimeError("株価データを取得できません")
    d.index=pd.to_datetime(d.index).tz_localize(None).normalize()
    return d[["Open","High","Low","Close"]].dropna().sort_index()

def calc(d):
    d=d.copy()
    d["tenkan"]=(d.High.rolling(9).max()+d.Low.rolling(9).min())/2
    d["kijun"]=(d.High.rolling(26).max()+d.Low.rolling(26).min())/2
    d["a_raw"]=(d.tenkan+d.kijun)/2
    d["b_raw"]=(d.High.rolling(52).max()+d.Low.rolling(52).min())/2
    d["cloud_a"]=d.a_raw.shift(26)
    d["cloud_b"]=d.b_raw.shift(26)
    return d

try:
    daily=load_prices(ticker)
except Exception as exc:
    st.error(f"データ取得エラー：{exc}")
    st.stop()

with st.container():
    x1,x2=st.columns(2)
    with x1:
        timeframe=st.segmented_control("時間軸",["日足","週足"],default="日足")
    with x2:
        period=st.selectbox("表示期間",["直近1か月","直近3か月","2026/6/22以降"],index=1)
    with st.expander("表示する線・追加設定",expanded=False):
        show_tenkan=st.checkbox("転換線（黄）",False)
        show_kijun=st.checkbox("基準線（水色）",True)
        show_cloud=st.checkbox("雲（緑・赤）",False)
        show_chikou=st.checkbox("遅行スパン（紫）",False)
        show_markers=st.checkbox("直近の高値・安値マーカー",False)
        if st.button("最新株価を再取得"):
            load_prices.clear()
            st.rerun()

if timeframe=="週足":
    base=daily.resample("W-FRI").agg({"Open":"first","High":"max","Low":"min","Close":"last"}).dropna()
else:
    base=daily
d=calc(base)
end=d.index[-1]
start={"直近1か月":end-pd.Timedelta(days=35),"直近3か月":end-pd.Timedelta(days=95),"2026/6/22以降":pd.Timestamp("2026-06-22")}[period]
v=d.loc[d.index>=start]
if v.empty:
    st.warning("選択期間のデータがありません")
    st.stop()
last=d.iloc[-1]
prev=d.iloc[-2]
delta=last.Close-prev.Close
m1,m2,m3=st.columns(3)
m1.metric("終値",f"{last.Close:,.0f}",f"{delta:+,.0f}円")
m2.metric("転換線",f"{last.tenkan:,.0f}")
m3.metric("基準線",f"{last.kijun:,.0f}")
st.caption(f"データ最終日：{end:%Y/%m/%d}（{timeframe}）｜取引所の休場・配信遅延に注意")

fig=go.Figure()
if show_cloud:
    # 26本先への雲投影。日足の未来日付は平日ベースで日本の祝日は未考慮。
    future=(pd.bdate_range(d.index[-1]+pd.offsets.BDay(1),periods=26)
            if timeframe=="日足" else
            pd.date_range(d.index[-1]+pd.Timedelta(days=7),periods=26,freq="W-FRI"))
    cloud_dates=d.index.append(future)
    a=pd.Series(float("nan"),index=cloud_dates)
    b=a.copy()
    a.loc[d.index]=d.cloud_a
    b.loc[d.index]=d.cloud_b
    a.loc[future]=d.a_raw.tail(26).to_numpy()
    b.loc[future]=d.b_raw.tail(26).to_numpy()
    cx=cloud_dates[cloud_dates>=v.index[0]]
    fig.add_trace(go.Scatter(x=cx,y=a.loc[cx],name="先行A",line=dict(color="rgba(45,181,106,.58)",width=1.0),
        hovertemplate="%{x|%Y/%m/%d}<br>先行A %{y:,.0f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=cx,y=b.loc[cx],name="先行B",line=dict(color="rgba(241,108,105,.58)",width=1.0),
        fill="tonexty",fillcolor="rgba(43,170,98,.045)",
        hovertemplate="%{x|%Y/%m/%d}<br>先行B %{y:,.0f}<extra></extra>"))
if show_tenkan:
    fig.add_trace(go.Scatter(x=v.index,y=v.tenkan,name="転換線",line=dict(color="rgba(249,208,0,.82)",width=1.45)))
if show_kijun:
    fig.add_trace(go.Scatter(x=v.index,y=v.kijun,name="基準線",line=dict(color="rgba(36,198,207,.82)",width=1.45)))
if show_chikou:
    # 終値を26本前の日付にプロット（最新26本を含む）
    chikou_dates=d.index[:-26]
    chikou_values=d.Close.iloc[26:].to_numpy()
    lag=pd.Series(chikou_values,index=chikou_dates)
    lag=lag.loc[lag.index>=v.index[0]]
    fig.add_trace(go.Scatter(x=lag.index,y=lag,name="遅行スパン",line=dict(color="#ae86f5",width=1.6,dash="dot")))

high_date=v.High.idxmax()
low_date=v.Low.idxmin()
if show_markers:
    fig.add_trace(go.Scatter(x=[high_date,low_date],y=[v.High.max(),v.Low.min()],
        mode="markers",name="高値・安値",marker=dict(size=9,color=["#f9d000","#24c6cf"],symbol=["triangle-down","triangle-up"]),
        text=[f"高値 {v.High.max():,.0f}円",f"安値 {v.Low.min():,.0f}円"],
        hovertemplate="%{x|%Y/%m/%d}<br>%{text}<extra></extra>"))

fig.add_hline(y=float(last.Close),line_color="#f5c400",line_width=1.3,line_dash="dash",opacity=.9,
    annotation_text=f"{last.Close:,.0f}",annotation_position="right",annotation_font_color="#f5c400")

# ローソク足は最後に描画し、雲や線の手前に表示する。
fig.add_trace(go.Candlestick(x=v.index,open=v.Open,high=v.High,low=v.Low,close=v.Close,
    name="ローソク足",increasing_line_color="#00d34f",decreasing_line_color="#ff3b20",line=dict(width=1.3),
    increasing_fillcolor="#00d34f",decreasing_fillcolor="#ff3b20"))

fig.update_layout(
    template="plotly_dark",height=510,margin=dict(l=0,r=4,t=14,b=5),
    xaxis_rangeslider_visible=False,hovermode="x unified",
    paper_bgcolor="#050505",plot_bgcolor="#050505",font=dict(color="#e5e5e5",size=12),
    legend=dict(orientation="h",y=-.18,x=0,font=dict(size=10)),
    xaxis=dict(showgrid=True,gridcolor="rgba(145,145,160,.30)",tickformat="%m/%d",nticks=5,zeroline=False),
    yaxis=dict(title=None,side="right",tickformat=",.0f",nticks=6,showgrid=True,
               gridcolor="rgba(145,145,160,.30)",zeroline=False),
    dragmode="pan")
fig.update_layout(dragmode=False,hovermode=False)
fig.update_xaxes(fixedrange=True,autorange=True)
fig.update_yaxes(fixedrange=True,autorange=True)
st.plotly_chart(fig,use_container_width=True,key="main_fixed_v32_"+ticker+"_"+timeframe+"_"+period,config={"staticPlot":True,"displayModeBar":False,"scrollZoom":False,"doubleClick":False})
st.caption("ローソク足を最前面に表示。雲・転換線・遅行スパンは「表示する線・追加設定」で切り替えられます。黄色の破線＝最新終値。")

st.subheader("重要価格")
high,low=st.columns(2)
high.metric("期間高値",f"{v.High.max():,.0f} 円")
high.caption(f"到達日：{high_date:%Y/%m/%d}")
low.metric("期間安値",f"{v.Low.min():,.0f} 円")
low.caption(f"到達日：{low_date:%Y/%m/%d}")

top=max(last.cloud_a,last.cloud_b)
bottom=min(last.cloud_a,last.cloud_b)
above=last.Close>top
below=last.Close<bottom
tk=last.tenkan>last.kijun
# 遅行スパンは最新終値を26本前の日付へ描くため、比較対象は26本前の終値。
lag_bull=last.Close>d.Close.iloc[-27]
state="三役好転（簡易）" if above and tk and lag_bull else "三役逆転（簡易）" if below and not tk and not lag_bull else "混在"
st.subheader("現在の判定")
st.write(f"**{state}**｜株価：{'雲の上' if above else '雲の下' if below else '雲の中'}｜転換線：{'基準線より上' if tk else '基準線以下'}｜遅行：{'強気' if lag_bull else '弱気'}")
st.caption("遅行スパンは26本前の終値との比較による簡易判定で、ローソク足の高安との関係は含みません。")

with st.expander("長期時間論・統計検証",expanded=True):
    st.caption("独自の検証モデル：左右5本の局所極値を右5本経過後に確定。日足は実取引日、週足は週で計測。細田氏本人の手法と同一とは限りません。")
    basic=[9,17,26,33,42,65,76,97,129,172,226]
    q=d.copy()
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _zi
    if timeframe=="日足" and q.index[-1].date()==_dt.now(_zi("Asia/Tokyo")).date() and _dt.now(_zi("Asia/Tokyo")).hour<16:
        q=q.iloc[:-1]
    if timeframe=="週足":
        q=q[q.index < pd.Timestamp(_dt.now(_zi("Asia/Tokyo")).date())]
    peaks=[]
    for i in range(5,len(q)-5):
        h=q.High.iloc[i-5:i+6]
        l=q.Low.iloc[i-5:i+6]
        if q.High.iloc[i]==h.max() and (h==h.max()).sum()==1:
            peaks.append((i,"高値",float(q.High.iloc[i])))
        if q.Low.iloc[i]==l.min() and (l==l.min()).sum()==1:
            peaks.append((i,"安値",float(q.Low.iloc[i])))
    rows=[]
    for j,(i,k,p) in enumerate(peaks):
        same=next((x for x in reversed(peaks[:j]) if x[1]==k and x[0]<i),None)
        prior=next((x for x in reversed(peaks[:j]) if x[0]<i),None)
        rows.append({"起点":q.index[i].strftime("%Y/%m/%d"),"種類":k,"価格":round(p,2),"確定日":q.index[i+5].strftime("%Y/%m/%d"),"最新まで":len(q)-i,"同種間隔":i-same[0]+1 if same else None,"前転換点から":i-prior[0]+1 if prior else None})
    st.markdown("**時間論チャート｜スマホ表示 v2.4**")
    nview=st.selectbox("表示本数",[30,60,90,180,365],index=1,key="time_mobile_window")
    labels=st.checkbox("経過本数をチャートに表示（直近4点）",value=False,key="time_mobile_labels")
    w=q.tail(nview)
    chart=go.Figure(go.Candlestick(x=w.index,open=w.Open,high=w.High,low=w.Low,close=w.Close,name="実測",increasing_line_color="#ef5350",decreasing_line_color="#26a69a"))
    visible=[x for x in peaks if x[0]>=len(q)-len(w)]
    for k,col in [("高値","#f5c400"),("安値","#27d6e4")]:
        pp=[x for x in visible if x[1]==k]
        chart.add_trace(go.Scatter(x=[q.index[x[0]] for x in pp],y=[x[2] for x in pp],mode="markers",text=[str(len(q)-x[0])+"本" for x in pp],hovertemplate="%{x|%m/%d}<br>%{y:,.0f}円<br>%{text}<extra></extra>",marker=dict(color=col,size=8),name=k))
    if labels:
        for i,k,p in visible[-4:]:
            chart.add_annotation(x=q.index[i],y=p,text=str(len(q)-i)+"本",showarrow=False,yshift=14 if k=="高値" else -14,font=dict(size=10))
    chart.update_layout(template="plotly_dark",height=360,showlegend=False,xaxis_rangeslider_visible=False,margin=dict(l=4,r=8,t=12,b=25),xaxis=dict(type="category",nticks=5,tickformat="%m/%d"),yaxis=dict(side="right",tickformat=",.0f",nticks=5),dragmode="pan")
    chart.update_xaxes(type="date",rangebreaks=[dict(bounds=["sat","mon"])],tickformat="%m/%d",nticks=5)
    chart.update_layout(dragmode=False,hovermode=False)
    chart.update_xaxes(fixedrange=True)
    chart.update_yaxes(fixedrange=True)
    st.plotly_chart(chart,use_container_width=True,config={"staticPlot":True,"displayModeBar":False,"scrollZoom":False,"doubleClick":False})
    st.caption("黄色＝高値、青色＝安値。経過本数は下の一覧または表示設定で確認できます。表示本数は分析計算に影響しません。")
    for item in rows[-3:][::-1]:
        st.write(f"**{item['起点']} {item['種類']}**　{item['価格']:,.0f}円 ｜ {item['最新まで']}本")
    if st.checkbox("転換点の詳細表を表示",key="time_mobile_table"):
        st.dataframe(pd.DataFrame(rows).tail(30).iloc[::-1],hide_index=True,use_container_width=True)
    # Forecasts are generated only when the anchor and comparison interval are known.
    forecasts={}
    for j,(i,k,p) in enumerate(peaks):
        prior=[x for x in peaks[:j] if x[0]<i]
        same=next((x for x in reversed(prior) if x[1]==k),None)
        prev=prior[-1] if prior else None
        nums=[("基本",n) for n in basic]
        nums += [("対等",i-x[0]+1) for x in (same,prev) if x is not None]
        for typ,n in set(nums):
            t=i+n-1
            if t>i+5:
                forecasts.setdefault(t,set()).add((i,typ,n))
    upcoming=[]
    for t,fs in sorted(forecasts.items()):
        if len(q)-1<=t<=len(q)+65:
            upcoming.append({"最新足から":t-len(q)+1,"重複起点数":len(set(x[0] for x in fs)),"根拠":" / ".join(f"{q.index[i]:%m/%d} {typ}{n}" for i,typ,n in sorted(fs))})
    st.write("変化候補（将来の取引日付は未確定のため本数表示）")
    for item in upcoming[:5]:
        st.write(f"**{item['最新足から']}本先** ｜ {item['重複起点数']}起点")
        st.caption(item["根拠"])
    if st.checkbox("全変化候補を表示",key="time_mobile_candidates"):
        st.dataframe(pd.DataFrame(upcoming),hide_index=True,use_container_width=True)
    actual=set(i for i,k,p in peaks)
    # Holdout is fixed at the last 30% of available history; no tuning on it.
    cut=int(len(q)*0.7)
    stats=[]
    for tol in (0,1,3):
        eligible=set(range(max(cut,tol),max(cut,len(q)-5-tol)))
        truth={t for t in eligible if any(t+a in actual for a in range(-tol,tol+1))}
        for label in ("基本","対等","複数起点"):
            pred={t for t,fs in forecasts.items() if t in eligible and (len(set(x[0] for x in fs))>=2 if label=="複数起点" else any(x[1]==label for x in fs))}
            hits=len(pred & truth)
            stats.append({"方式":label,"許容±本":tol,"予測日数":len(pred),"一致日数":hits,"一致率%":round(100*hits/len(pred),1) if pred else None,"無条件頻度%":round(100*len(truth)/len(eligible),1) if eligible else None,"評価日数":len(eligible)})
    st.write("時系列ホールドアウト検証（後半30%・予測日単位）")
    st.dataframe(pd.DataFrame(stats),hide_index=True,use_container_width=True)
    st.caption("転換の方向や売買収益は評価していません。重複予測日は1件。許容幅が広いほど偶然一致も増えます。検証結果は銘柄・足種・取得履歴に依存します。")

with st.expander("時間論・転換点",expanded=False):
    turns=[]
    for i in range(5,len(d)-5):
        if d.High.iloc[i]==d.High.iloc[i-5:i+6].max():
            turns.append((d.index[i],float(d.High.iloc[i]),"高値",i))
        if d.Low.iloc[i]==d.Low.iloc[i-5:i+6].min():
            turns.append((d.index[i],float(d.Low.iloc[i]),"安値",i))
    turns.sort(key=lambda x:x[0])
    if turns:
        dt,price,kind,idx=turns[-1]
        st.write(f"直近の確定転換点：**{dt:%Y/%m/%d} {kind} {price:,.0f}円**")
        st.write(f"起点を1本目として、現在 **{len(d)-idx}本目**")
        rows=[{"基本数値":n,"到達日":d.index[idx+n-1].strftime("%Y/%m/%d") if idx+n-1<len(d) else "未到達"} for n in (9,17,26,33,42,65,76,129)]
        st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
    st.caption("転換点は前後5本から機械的に抽出。直近5本は未確定です。")

with st.expander("値幅観測論（3点入力）",expanded=False):
    st.caption("下落波動A高値→B安値→C戻り高値。値は参考計算です。")
    A=st.number_input("A：高値",min_value=0.0,value=float(v.High.max()))
    B=st.number_input("B：安値",min_value=0.0,value=float(v.Low.min()))
    C=st.number_input("C：戻り高値",min_value=0.0,value=float(last.Close))
    if A<=B or C<=B:
        st.warning("下落波動では通常A>B、C>Bの3点を選択してください。")
    targets={"N":C-(A-B),"E":B-(A-B),"V":B-(C-B),"NT":C-(A-C)}
    st.dataframe(pd.DataFrame([{"観測値":k,"価格（円）":f"{value:,.0f}"} for k,value in targets.items()]),hide_index=True,use_container_width=True)

with st.expander("データのダウンロード",expanded=False):
    st.download_button("CSVを保存",d.loc[d.index>=pd.Timestamp("2026-06-22")].to_csv(index_label="Date").encode("utf-8-sig"),
        file_name=f"{ticker.replace(chr(94),'index_').replace('.','_')}_ichimoku.csv",mime="text/csv")
st.caption("免責：投資判断の参考資料です。場中の高安値到達時刻は日足データからは特定できません。")


st.divider()
st.subheader("分単位の時間・価格分析")
st.caption("日足・週足の一目均衡表とは別に、場中の価格到達時刻を調べます。時刻は日本時間（JST）です。")
intraday_interval=st.segmented_control("分足",["1分足","5分足","15分足"],default="5分足")
period_options={"1分足":["直近1日","直近5日"],"5分足":["直近1日","直近5日","直近1か月"],"15分足":["直近1日","直近5日","直近1か月"]}
intraday_period=st.selectbox("分足の取得期間",period_options[intraday_interval],index=period_options[intraday_interval].index("直近5日"),key=f"intraday_period_{ticker}_{intraday_interval}")
interval_code={"1分足":"1m","5分足":"5m","15分足":"15m"}[intraday_interval]
period_code={"直近1日":"1d","直近5日":"5d","直近1か月":"1mo"}[intraday_period]

@st.cache_data(ttl=55,show_spinner=False)
def load_intraday(symbol,interval,period):
    z=yf.download(symbol,period=period,interval=interval,auto_adjust=False,progress=False,multi_level_index=False,prepost=False)
    if z is None or z.empty:
        return pd.DataFrame()
    z=z[[c for c in ["Open","High","Low","Close","Volume"] if c in z.columns]].dropna(subset=["Open","High","Low","Close"]).sort_index()
    idx=pd.to_datetime(z.index)
    if idx.tz is None:
        idx=idx.tz_localize("Asia/Tokyo")
    else:
        idx=idx.tz_convert("Asia/Tokyo")
    z.index=idx
    return z

from datetime import datetime, time as clock_time, timedelta
from zoneinfo import ZoneInfo

st.subheader("価格・期限の自動判定")
st.caption("例：日経平均が当日11:00までに59,200円を上抜ける。判定は選択銘柄の1分足を使用します。")
rule_price=st.number_input("突破価格（円）",min_value=0.01,value=59200.0 if ticker=="^N225" else round(float(daily.Close.iloc[-1]),2),step=10.0,format="%.2f",key=f"rule_price_{ticker}")
rule_deadline=st.time_input("判定期限（日本時間）",value=clock_time(11,0),step=60,key="rule_deadline")
rule_direction=st.radio("判定条件",["上抜け（高値が指定価格を超える）","下抜け（安値が指定価格を下回る）"],horizontal=True,key="rule_direction")
st.caption("判定対象は最新の取引日。期限ちょうどに始まる足は対象外です。場中データには遅延・欠損の可能性があります。")

st.toggle("分足チャートを1分ごとに自動更新",value=True,key="intraday_autorefresh",help="画面を開いている間、60秒ごとに分足の取得・チャート表示を更新します。データ配信の遅延は解消しません。")
if st.button("分足データを今すぐ再取得",key="force_intraday_refresh"):
    load_intraday.clear()

@st.fragment(run_every="60s" if st.session_state.intraday_autorefresh else None)
def render_intraday_live():
    with st.spinner("分足を取得しています"):
        intraday=load_intraday(ticker,interval_code,period_code)
    # Use 1-minute data regardless of the selected chart interval.
    minute=intraday if interval_code=="1m" else load_intraday(ticker,"1m","5d")
    now_jst=datetime.now(ZoneInfo("Asia/Tokyo"))
    if minute.empty:
        st.warning("転換条件：1分足を取得できず判定不能です。")
    else:
        today=now_jst.strftime("%Y-%m-%d")
        minute_today=minute[minute.index.strftime("%Y-%m-%d")==today].sort_index()
        if minute_today.empty:
            st.info("転換条件：本日分の1分足がありません。休場日・寄り付き前・データ未配信の可能性があります。")
        else:
            deadline_dt=datetime.combine(now_jst.date(),rule_deadline,tzinfo=ZoneInfo("Asia/Tokyo"))
            eligible=minute_today[minute_today.index<deadline_dt]
            rising=rule_direction.startswith("上抜け")
            hits=eligible[eligible.High>rule_price] if rising else eligible[eligible.Low<rule_price]
            last_bar=minute_today.index[-1].to_pydatetime()
            if not hits.empty:
                first=hits.index[0]
                extreme=hits.iloc[0].High if rising else hits.iloc[0].Low
                st.success(f"条件成立：{first:%H:%M} JST開始の1分足で{'上抜け' if rising else '下抜け'}（足の{'高値' if rising else '安値'} {extreme:,.2f}円）。")
            elif now_jst<deadline_dt:
                st.info(f"判定待ち：{rule_deadline:%H:%M}までに{rule_price:,.2f}円を{'上抜け' if rising else '下抜け'}する条件は、取得済みの1分足では未確認です。")
            elif last_bar>=deadline_dt-timedelta(minutes=1) and (now_jst-last_bar).total_seconds()<1200:
                expected=pd.date_range(start=minute_today.index.min(),end=deadline_dt-timedelta(minutes=1),freq="min")
                # Missing bars may be exchange breaks; do not claim complete tick coverage.
                st.warning(f"期限到来・未達：{rule_deadline:%H:%M}までに条件成立を確認できませんでした（取得済み1分足に基づく暫定判定）。")
            else:
                st.warning("期限到来。ただし1分足が期限直前まで揃っていないため、未達と断定できません。")
            st.caption(f"判定データ最終足：{last_bar:%Y/%m/%d %H:%M} JST｜現在：{now_jst:%H:%M} JST。画面を閉じている間の通知は行いません。")
    if intraday.empty:
        st.warning("この期間の分足データは取得できませんでした。期間や足種を変更してお試しください。")
    else:
        last_intraday=intraday.iloc[-1]
        checked_at=datetime.now(ZoneInfo("Asia/Tokyo"))
        data_lag=(checked_at-intraday.index[-1].to_pydatetime()).total_seconds()/60
        st.caption(f"取得確認：{checked_at:%Y/%m/%d %H:%M:%S} JST｜データの最終足：{intraday.index[-1]:%H:%M} JST｜足の開始から約{max(0,data_lag):.0f}分")
        if data_lag>20:
            st.warning("取得した価格データが20分以上前のものです。リアルタイム価格として利用しないでください。")
        st.caption(f"最終取得足：{intraday.index[-1]:%Y/%m/%d %H:%M} JST（足の開始時刻）｜配信遅延の可能性あり")
        hidx=intraday.High.idxmax()
        lidx=intraday.Low.idxmin()
        cc1,cc2=st.columns(2)
        cc1.metric("期間高値",f"{intraday.High.max():,.2f} 円")
        cc1.caption(f"{hidx:%m/%d %H:%M} JST の足")
        cc2.metric("期間安値",f"{intraday.Low.min():,.2f} 円")
        cc2.caption(f"{lidx:%m/%d %H:%M} JST の足")

        target=st.number_input("追跡する重要価格（円）",min_value=0.0,value=round(float(last.Close),2),step=10.0,format="%.2f",key=f"intraday_target_{ticker}")
        touched=intraday[(intraday.Low<=target)&(intraday.High>=target)]
        above_target=intraday[intraday.High>=target]
        below_target=intraday[intraday.Low<=target]
        event_rows=[]
        for label,frame in [("指定価格を含む足（初回）",touched),("指定価格以上の高値（初回）",above_target),("指定価格以下の安値（初回）",below_target)]:
            if not frame.empty:
                ix=frame.index[0]
                event_rows.append({"条件":label,"日時（JST・足開始）":ix.strftime("%Y/%m/%d %H:%M"),"安値":f"{frame.iloc[0].Low:,.2f}","高値":f"{frame.iloc[0].High:,.2f}"})
        if event_rows:
            st.dataframe(pd.DataFrame(event_rows),hide_index=True,use_container_width=True)
        else:
            st.info("取得期間中に指定価格へ到達した足はありません。")

        # Continuous trading-bar categories: no overnight or lunch-break gaps.
        available_days=sorted(intraday.index.strftime("%Y-%m-%d").unique(),reverse=True)
        day_count=st.segmented_control("分足チャートの表示範囲",["当日","直近2営業日","直近5営業日"],default="直近2営業日",key=f"chart_range_{ticker}_{interval_code}")
        requested={"当日":1,"直近2営業日":2,"直近5営業日":5}[day_count]
        display_days=set(available_days[:requested])
        chart_bars=intraday[intraday.index.strftime("%Y-%m-%d").isin(display_days)].copy()
        st.caption(f"表示：{len(display_days)}営業日・{len(chart_bars)}本｜夜間・昼休みは詰めて表示。チャートを指で左右に移動・拡大できます。")
        if requested>len(available_days):
            st.info("指定した営業日数を表示するには、取得期間を「直近5日」以上にしてください。")
        show_intraday_ichimoku=st.checkbox("分足の一目均衡表・雲を表示",value=True,key=f"intraday_ichimoku_{ticker}")
        show_intraday_cloud=st.checkbox("先行スパン1・2の雲",value=True,key=f"intraday_cloud_{ticker}",disabled=not show_intraday_ichimoku)
        show_intraday_volume=st.checkbox("出来高を表示（個別株）",value=True,key=f"intraday_volume_{ticker}",disabled=ticker=="^N225")
        from plotly.subplots import make_subplots
        use_volume=show_intraday_volume and ticker!="^N225" and "Volume" in intraday.columns
        intraday_fig=make_subplots(rows=2 if use_volume else 1,cols=1,shared_xaxes=True,
            row_heights=[0.77,0.23] if use_volume else [1],vertical_spacing=0.035)
        xs=chart_bars.index.strftime("%m/%d %H:%M").tolist()
        if show_intraday_ichimoku:
            full_ichi=calc(intraday)
            ichi=full_ichi.loc[chart_bars.index]
            if show_intraday_cloud:
                # Shifted cloud is plotted at its observed bar positions; future projection is not fabricated.
                cloud_a=ichi.cloud_a
                cloud_b=ichi.cloud_b
                intraday_fig.add_trace(go.Scatter(x=xs,y=cloud_a,name="先行スパン1",
                    line=dict(color="rgba(50,193,105,.60)",width=1),hoverinfo="skip"),row=1,col=1)
                intraday_fig.add_trace(go.Scatter(x=xs,y=cloud_b,name="先行スパン2",
                    line=dict(color="rgba(255,92,92,.60)",width=1),
                    fill="tonexty",fillcolor="rgba(70,170,120,.12)",hoverinfo="skip"),row=1,col=1)
            intraday_fig.add_trace(go.Scatter(x=xs,y=ichi.tenkan,name="転換線（9）",
                line=dict(color="#f5d000",width=1.4)),row=1,col=1)
            intraday_fig.add_trace(go.Scatter(x=xs,y=ichi.kijun,name="基準線（26）",
                line=dict(color="#27d6e4",width=1.5)),row=1,col=1)
        intraday_fig.add_trace(go.Candlestick(x=xs,open=chart_bars.Open,high=chart_bars.High,
            low=chart_bars.Low,close=chart_bars.Close,name=f"{ticker_label}（{intraday_interval}）",
            increasing_line_color="#00d34f",decreasing_line_color="#ff3b20",
            increasing_fillcolor="#00d34f",decreasing_fillcolor="#ff3b20"),row=1,col=1)
        session_low=float(chart_bars.Low.min())
        session_high=float(chart_bars.High.max())
        session_span=max(session_high-session_low,session_high*0.002,1.0)
        if session_low-0.5*session_span <= target <= session_high+0.5*session_span:
            intraday_fig.add_hline(y=target,line_color="#f5c400",line_dash="dash",
                line_width=1.2,row=1,col=1)
        if use_volume:
            colors=["#00d34f" if c>=o else "#ff3b20" for o,c in zip(chart_bars.Open,chart_bars.Close)]
            intraday_fig.add_trace(go.Bar(x=xs,y=chart_bars.Volume,name="出来高",
                marker_color=colors,opacity=.8),row=2,col=1)
            intraday_fig.update_yaxes(side="right",row=2,col=1)
        intraday_fig.update_yaxes(range=[session_low-0.12*session_span,session_high+0.12*session_span],
            side="right",tickformat=",.0f",gridcolor="rgba(145,145,160,.22)",row=1,col=1)
        tickstep=max(1,len(xs)//6)
        intraday_fig.update_xaxes(type="category",tickmode="array",
            tickvals=xs[::tickstep],ticktext=xs[::tickstep],
            showgrid=True,gridcolor="rgba(145,145,160,.16)")
        intraday_fig.update_layout(template="plotly_dark",height=620 if use_volume else 530,
            margin=dict(l=0,r=8,t=12,b=12),paper_bgcolor="#050505",
            plot_bgcolor="#050505",font=dict(color="#eeeeee",size=12),
            xaxis_rangeslider_visible=False,hovermode="x unified",
            legend=dict(orientation="h",y=-.16,x=0,font=dict(size=10)),
            dragmode="pan")
        intraday_fig.update_layout(dragmode=False,hovermode=False)
        intraday_fig.update_xaxes(fixedrange=True)
        intraday_fig.update_yaxes(fixedrange=True)
        st.plotly_chart(intraday_fig,use_container_width=True,
            key=f"intraday_fixed_v32_{ticker}_{interval_code}",
            config={"staticPlot":True,"displayModeBar":False,"scrollZoom":False,"doubleClick":False})
        st.caption("雲は実測済みの足に対応する先行スパン1・2を表示。将来26本先の予測雲は表示していません。")
        st.caption("価格到達時刻は足の開始時刻です。足の中で実際に約定した秒・分までは特定できません。5分足なら最大5分、15分足なら最大15分の幅があります。")
        st.caption("指定価格を含む足はOHLCの範囲判定です。ギャップや気配・データ欠損などで実際の取引成立を保証しません。")
        st.download_button("分足CSV（JST）を保存",intraday.to_csv(index_label="JST").encode("utf-8-sig"),file_name=f"{ticker.replace(chr(94),'index_').replace('.','_')}_{interval_code}_jst.csv",mime="text/csv")

render_intraday_live()
st.caption("Yahoo Financeの直近分足を表示。GitHub Actionsによる継続保存は日経平均のみ対象で、個別銘柄はまだ保存していません。")

from pathlib import Path
archive_index = Path(__file__).parent / "data" / "daily_extrema.csv"
st.subheader("蓄積した日経平均の1分足データ")
if archive_index.exists():
    extrema = pd.read_csv(archive_index)
    if not extrema.empty:
        st.metric("保存済み営業日数", len(extrema))
        st.caption(f"保存期間：{extrema.date_jst.iloc[0]} ～ {extrema.date_jst.iloc[-1]}")
        st.dataframe(extrema.sort_values("date_jst", ascending=False), hide_index=True, use_container_width=True)
        dates = extrema.date_jst.astype(str).tolist()
        chosen = st.selectbox("保存済みの1分足を表示", list(reversed(dates)))
        file = Path(__file__).parent / "data" / "1m" / f"{chosen}.csv"
        if file.exists():
            archived = pd.read_csv(file)
            st.dataframe(archived.tail(500), hide_index=True, use_container_width=True)
            st.download_button("保存済み1分足CSVをダウンロード", file.read_bytes(), file_name=f"nikkei_1m_{chosen}.csv", mime="text/csv")
    else:
        st.info("保存データはまだありません。")
else:
    st.info("保存データはまだありません。GitHub Actionsの初回実行後に表示されます。")
st.caption("記録した高値・安値の時刻は1分足の開始時刻であり、約定の正確な秒数ではありません。")
