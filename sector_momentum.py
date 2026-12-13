import pandas as pd
import yfinance as yf

JP = dict(zip("食品 エネルギー資源 建設資材 素材化学 医薬品 自動車輸送機 機械 電機精密 情報通信サービス 電力ガス 運輸物流 商社卸売 小売 銀行 金融除銀行 不動産 鉄鋼非鉄".split(), [f"{n}.T" for n in [1617,1618,1619,1620,1621,1622,1623,1625,1626,1627,1628,1629,1630,1631,1632,1633,1624]]))
US = dict(zip("情報技術 金融 ヘルスケア 一般消費財 通信サービス 資本財 生活必需品 エネルギー 公益 不動産 素材".split(),"XLK XLF XLV XLY XLC XLI XLP XLE XLU XLRE XLB".split()))

def ranking(market):
    universe, benchmark = (JP,"1306.T") if market=="日本" else (US,"SPY")
    raw=yf.download(list(universe.values())+[benchmark],period="3mo",auto_adjust=True,progress=False,threads=False)
    close=raw["Close"]
    today=pd.Timestamp.now(tz="Asia/Tokyo" if market=="日本" else "America/New_York")
    close=close.loc[pd.to_datetime(close.index).date < today.date()]
    b=close[benchmark].dropna()
    if len(b)<26: raise ValueError("ベンチマーク不足")
    date=b.index[-1]
    rows=[]
    for name,ticker in universe.items():
        p=close[ticker].reindex(b.index).tail(26)
        if p.isna().any() or (p<=0).any(): continue
        r5=p.iloc[-1]/p.iloc[-6]-1
        r20=p.iloc[-1]/p.iloc[-21]-1
        rel=r20-(b.iloc[-1]/b.iloc[-21]-1)
        acc=r5-(p.iloc[-6]/p.iloc[-11]-1)
        rows.append(dict(sector=name,code=ticker,return_5d=r5,return_20d=r20,relative_strength=rel,acceleration=acc))
    z=pd.DataFrame(rows)
    if len(z)<max(3,len(universe)*0.8): raise ValueError(f"取得不足 {len(z)}/{len(universe)}")
    z["score"]=sum(z[k].rank(pct=True)*w for k,w in [("return_5d",20),("return_20d",20),("relative_strength",20),("acceleration",10)])/0.7
    z["coverage"]=70
    z["phase"]="未判定"
    z["source"]="Yahoo Finance / 業種ETF代理・暫定"
    z["market"]=market
    z["scope"]="公式業種"
    z["as_of"]=pd.Timestamp(date.date()).tz_localize("Asia/Tokyo" if market=="日本" else "America/New_York")+pd.Timedelta(hours=15,minutes=30 if market=="日本" else 0)+(pd.Timedelta(hours=1) if market=="米国" else pd.Timedelta(0))
    for k in ["return_5d","return_20d","relative_strength","acceleration"]: z[k]=z[k].map(lambda x:f"{x:+.2%}")
    return z


# Fixed illustrative theme membership; equal-weight, not official indices.
THEMES = {
    "日本": {
        "半導体製造装置": {"8035.T":"東京エレクトロン","7735.T":"SCREEN","6146.T":"ディスコ"},
        "半導体検査": {"6857.T":"アドバンテスト","6920.T":"レーザーテック"},
        "半導体基板": {"4062.T":"イビデン","4004.T":"レゾナック（基板材料）"},
        "光通信・電線": {"5803.T":"フジクラ","5801.T":"古河電工","5802.T":"住友電工"},
        "電力設備": {"6501.T":"日立製作所","6508.T":"明電舎","6504.T":"富士電機"},
        "防衛・造船": {"7011.T":"三菱重工","7012.T":"川崎重工","7013.T":"IHI"},
        "FA・ロボット": {"6954.T":"ファナック","6506.T":"安川電機","6861.T":"キーエンス"},
    },
    "米国": {
        "半導体": {"NVDA":"NVIDIA","AMD":"AMD","AVGO":"Broadcom"},
        "半導体製造装置": {"AMAT":"Applied Materials","LRCX":"Lam Research","KLAC":"KLA"},
        "電力・冷却設備": {"VRT":"Vertiv","ETN":"Eaton","GEV":"GE Vernova"},
        "光通信": {"COHR":"Coherent","LITE":"Lumentum","CIEN":"Ciena"},
    },
}
