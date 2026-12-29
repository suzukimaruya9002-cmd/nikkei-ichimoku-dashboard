"""Fixed Japanese equity baskets. Never mix snapshots or reweight missing names."""
import pandas as pd

BASKETS = """半導体 前工程 8035東京エレクトロン 7735SCREEN
半導体 後工程 6146ディスコ 6315TOWA
半導体 検査装置 6857アドバンテスト 6920レーザーテック
半導体 基板・基板材料 4062イビデン 6787メイコー 4004レゾナック
半導体 半導体材料 4063信越化学 3436SUMCO 4186東京応化
半導体 半導体設計 6526ソシオネクスト 6723ルネサス
AIインフラ 光通信・電線 5803フジクラ 5801古河電工 5802住友電工
AIインフラ 電力ケーブル 5805SWCC 5802住友電工 5801古河電工
AIインフラ 冷却・空調 6367ダイキン 6458新晃工業 1969高砂熱学
AIインフラ 変圧器・受配電 6622ダイヘン 6508明電舎 6501日立製作所
AIインフラ 電源・UPS 6504富士電機 6503三菱電機
AIインフラ データセンター運営 3778さくらインターネット 9432NTT
電子部品 コンデンサ・受動部品 6981村田製作所 6762TDK 6976太陽誘電
電子部品 コネクタ 6806ヒロセ電機 6807日本航空電子
防衛・重工 防衛・航空宇宙 7011三菱重工 7012川崎重工 7013IHI
防衛・重工 造船 7014名村造船所 7018内海造船
防衛・重工 舶用機器 6016ジャパンエンジン 7003三井E&S
FA・ロボット 産業用ロボット 6954ファナック 6506安川電機
FA・ロボット FA・センサー 6861キーエンス 6645オムロン
FA・ロボット 精密減速機 6268ナブテスコ 6324ハーモニック
FA・ロボット 工作機械 6103オークマ 6141DMG森精機
資源 鉄鋼 5401日本製鉄 5411JFE 5406神戸製鋼所
資源 銅・非鉄金属 5016JX金属 5713住友金属鉱山 5706三井金属
資源 石油・天然ガス 1605INPEX 1662石油資源開発
資源 石油精製 5020ENEOS 5019出光興産
資源 総合商社 8058三菱商事 8031三井物産 8001伊藤忠
エネルギー 原子力 7011三菱重工 6501日立製作所 6378木村化工機
エネルギー 蓄電池 6674GSユアサ 6752パナソニックHD
エネルギー 再生可能エネルギー 9519レノバ 9517イーレックス
次世代技術 宇宙 9348ispace 464AQPSHD 290ASynspective
次世代技術 量子技術 6702富士通 6701NEC
次世代技術 自動運転 7203トヨタ 6902デンソー
次世代技術 サイバーセキュリティ 4704トレンドマイクロ 3692FFRI
金融 メガバンク 8306三菱UFJ 8316三井住友FG 8411みずほFG
金融 地方銀行 8331千葉銀行 7186横浜FG
金融 損害保険 8766東京海上 8725MS&AD 8630SOMPO
金融 証券 8604野村HD 8601大和証券
内需 不動産開発 8802三菱地所 8801三井不動産 8830住友不動産
内需 ゼネコン 1812鹿島 1802大林組 1801大成建設
内需 インバウンド・百貨店 8233高島屋 3099三越伊勢丹
内需 鉄道・観光 9020JR東日本 9022JR東海 9021JR西日本
医薬品 大手製薬 4502武田薬品 4568第一三共 4503アステラス
医薬品 バイオ創薬 4587ペプチドリーム 4565ネクセラファーマ"""

GROUP, THEMES = {}, {}
for line in BASKETS.splitlines():
    group, theme, *names = line.split()
    GROUP[theme] = group
    THEMES[theme] = {s[:4]+".T": s[4:] for s in names}
BENCH = "1306.T"
CODES = sorted({BENCH}.union(*THEMES.values()))
PERIODS = [1, 5, 20, 60]


def snapshot(groups):
    data = {code+".T": {5:r5, 20:r20} for rows in groups.values()
            for _,code,_,_,r5,r20,*rest in rows}
    return pd.DataFrame.from_dict(data, orient="index").reindex(index=CODES, columns=PERIODS)


def daily(close, today):
    close = close.sort_index().reindex(columns=CODES)
    close = close.loc[close.index < today].apply(pd.to_numeric, errors="coerce")
    close = close.where((close > 0) & (close < float("inf"))).dropna(how="all")
    if close.empty or close[BENCH].isna().any() or close.index.has_duplicates:
        raise ValueError("各営業日の1306.Tと重複のない確定日足が必要です")
    changes = {n: (close / close.shift(n)-1)*100 for n in PERIODS}
    return close.index[-1], pd.DataFrame({n:x.iloc[-1] for n,x in changes.items()}), changes[20]


def rank(data, days):
    means = pd.DataFrame({t:data.reindex(list(m)).mean(skipna=False)
                          for t,m in THEMES.items()}).T
    return means.sort_values(days, ascending=False, kind="stable")


def pct(x, unit="%"):
    return "—" if pd.isna(x) else f"{x:+.2f}{unit}"


def render():
    import streamlit as st
    from market_compare import SNAP
    from stock_trade_ui import stock_row, _permitted
    from sector_momentum import assess_momentum

    @st.cache_data(ttl=1800, show_spinner=False)
    def download(symbols):
        import yfinance as yf
        return yf.download(list(symbols), period="6mo", interval="1d", auto_adjust=False,
                           threads=4, progress=False, timeout=10)["Close"]

    st.subheader(f"国内{len(THEMES)}テーマ ｜ 騰落率ランキング")
    sources = ["保存値（3D比較）", "許諾済み日足CSV"]
    if _permitted():
        sources.insert(0, "Yahoo Finance（許諾済み環境）")
    src = st.selectbox("集計データ", sources)
    history = None
    data = snapshot(SNAP)
    date = "2026-12-28"
    if src.startswith("保存"):
        st.html('<div style="background:#101927;color:#ffe479;padding:10px">2026/12/28の保存値のみ。最新値ではありません。20日騰落率は一部概算、RSは未取得。</div>')
        st.caption("出典　既存の3D比較（Yahoo!ファイナンス・Yahoo Finance・IR BANK）")
    else:
        data = data * float("nan")
        date = "未取得"
        close = None
        try:
            if src.startswith("許諾"):
                st.html('<span style="color:#8bd1ff;background:#101927">1306.Tを含む連続した全営業日の日足CSVを選択してください。Symbol（5803.T等）,Datetime（日本日付）,Interval（1d）,Close</span>')
                file = st.file_uploader("テーマ用CSV", type="csv")
                if file and st.checkbox("この環境での利用許諾を確認済み"):
                    df = pd.read_csv(file)
                    if not df.Interval.eq("1d").all():
                        raise ValueError("日足のみ対応")
                    df["date"] = pd.to_datetime(df.Datetime).dt.date
                    close = df.pivot(index="date", columns="Symbol", values="Close")
            else:
                close = download(tuple(CODES))
                close.index = close.index.date
            if close is not None:
                date, data, history = daily(close, pd.Timestamp.now(tz="Asia/Tokyo").date())
        except Exception as exc:
            st.warning("集計保留 ｜ "+str(exc)[:120])
        st.caption("当日を除外。1306.Tの収録日を営業日として終値で計算。調整前価格は分割等の影響を受けます。")
    days = st.radio("期間", [5,20] if src.startswith("保存") else [5,20,1,60],
                    format_func=lambda n:f"{n}日", horizontal=True)
    ranked = rank(data, days)
    st.caption(f"基準日 {date} ｜ 集計 {ranked[days].count()}/{len(THEMES)} ｜ 独自選定・等金額。銘柄の重複あり。全社の値が揃わない場合は順位保留。RSは1306.Tとの差。")
    group = st.selectbox("大分類", ["すべて", *dict.fromkeys(GROUP.values())])
    query = st.text_input("テーマ・銘柄名・コードで検索").strip().casefold()
    ranks = ranked[days].rank(ascending=False, method="min")
    shown = 0
    for theme, row in ranked.iterrows():
        members = THEMES[theme]
        if group != "すべて" and GROUP[theme] != group:
            continue
        if query not in " ".join([GROUP[theme], theme, *members, *members.values()]).casefold():
            continue
        shown += 1
        sub = data.loc[list(members)].sort_values(days, ascending=False)
        missing = [members[c] for c in sub.index[sub[days].isna()]]
        pos = "保留" if missing else f"{int(ranks[theme])}位"
        rs = row - data.loc[BENCH]
        title = f"{pos}　{theme}　{pct(row[days])} ｜ {GROUP[theme]}"
        if missing:
            title += " ｜ 不足 " + "・".join(missing)
        with st.expander(title):
            st.write("　".join(f"{n}日 {pct(row[n])}" for n in PERIODS if not data[n].isna().all()))
            st.caption(f"{days}日RS {pct(rs[days],'pt')}　｜　各社 {100/len(members):.2f}%　｜　銘柄をタップして売買分析")
            if history is not None and len(history)>=26:
                past = history[list(members)].mean(axis=1, skipna=False) - history[BENCH]
                phase, priority, checks, _ = assess_momentum(rs[5],rs[20],rs[60],past.iloc[-2],past.iloc[-6],row[5])
                st.write(f"{phase} ｜ {priority}" + (f" ｜ 転換条件 {sum(ok for _,ok in checks)}/5" if checks else ""))
            for code, values in sub.iterrows():
                v = values[days]
                tag = "未取得" if pd.isna(v) else "順位保留" if missing else "先行" if v>row[days] else "出遅れ" if v<row[days] else "平均並み"
                detail = f"{tag} ｜ {days}日 {pct(v)} ｜ 寄与 {pct(v/len(members),'pt')} ｜ RS {pct(v-data.at[BENCH,days],'pt')}"
                stock_row(code,members[code],f"jp_{list(THEMES).index(theme)}_{code}",detail)
                if values[5]>=5:
                    st.html('<span style="background:#101927;color:#ffe479">短期上昇に注意（5日で＋5%以上）</span>')
    if not shown:
        st.info("該当するテーマはありません。")
