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
    close = close.where((close > 0) & (close < float("inf")))
    if close.empty or close[BENCH].isna().any() or close.index.has_duplicates:
        raise ValueError("各営業日の1306.Tと重複のない確定日足が必要です")
    changes = {n: (close / close.shift(n)-1)*100 for n in PERIODS}
    return close.index[-1], pd.DataFrame({n:x.iloc[-1] for n,x in changes.items()}), changes


def rank(data, days):
    means = pd.DataFrame({t:data.reindex(list(m)).mean(skipna=False)
                          for t,m in THEMES.items()}).T
    return means.sort_values(days, ascending=False, kind="stable")


def pct(x, unit="%"):
    return "—" if pd.isna(x) else f"{x:+.2f}{unit}"


def show_theme_rs(history, chosen):
    import streamlit as st
    import plotly.graph_objects as go

    base = "TOPIX連動ETF（1306）"
    with st.expander("全テーマのRS比較・並べ替え"):
        st.caption("テーマの騰落率 − 同期間の市場ETFの騰落率（pt）。プラスは市場を上回り、マイナスは下回ります。現地当日を除く収録終値を使用。")
        period = st.radio("変化を調べる期間", [5, 20, 60], index=1,
                          format_func=lambda n: f"{n}日RS", horizontal=True, key="rs_window")
        selected = history[period]
        table = pd.DataFrame({f"{n}日": h.iloc[-1] for n, h in history.items()})
        for lag, label in [(1, "前日差"), (5, "前週差")]:
            table[label] = selected.diff(lag).iloc[-1]
        order = st.radio("大きい順に表示", [f"{period}日", "前日差", "前週差"],
                         horizontal=True, key=f"rs_sort_{period}")
        table = table.sort_values(order, ascending=False)
        st.caption(f"前日差・前週差は{period}日RSの1・5営業日前からの変化。緑はプラス、橙はマイナス、— はデータ不足。")
        def cell(x):
            if pd.isna(x):
                return '<td style="color:#b1b7c3">—</td>'
            x = round(float(x), 2) + 0.0
            rgb = "63,219,177" if x > 0 else "255,151,94" if x < 0 else "170,180,200"
            return (f'<td style="color:rgb({rgb});background:rgba({rgb},{min(.32, abs(x)*.03):.2f})">'
                    f'{x:+.2f}</td>')
        header = "".join(f"<th>{k}</th>" for k in table.columns)
        rows = "".join("<tr><th>" + name + "</th>" + "".join(cell(x) for x in row) + "</tr>"
                       for name, row in table.iterrows())
        st.html(f"""<style>
        #rs-grid {{width:100%;font-variant-numeric:tabular-nums;background:#10141b;color:#f2f5fa}}
        #rs-grid th,#rs-grid td {{font-size:clamp(11px,3vw,15px);padding:6px 2px;text-align:right;
        white-space:nowrap;border:1px solid #28303a}}
        #rs-grid th:first-child {{text-align:left;white-space:normal;width:24%;overflow-wrap:anywhere}}
        #rs-grid thead th {{color:#c2cfde;background:#192430}}
        </style><div style="overflow-x:auto"><table id="rs-grid"><thead><tr><th>テーマ</th>{header}</tr></thead>
        <tbody>{rows}</tbody></table></div>""")

    name = chosen
    st.markdown(f"**{name} ｜ 相対強度の推移**")
    st.caption(f"対 {base}　·　直近60営業日　·　0より上で市場を上回る")
    fig = go.Figure()
    for (n, frame), color in zip(history.items(), ["#50d9ce", "#ffce55", "#b79aff"]):
        fig.add_scatter(x=frame.index.strftime("%Y/%m/%d"), y=frame[name], mode="lines",
                        name=f"{n}日RS", line=dict(color=color, width=3 if n == period else 1.6),
                        connectgaps=False, hovertemplate="%{y:+.2f} pt<extra>%{fullData.name}</extra>")
    fig.update_layout(height=310, margin=dict(l=52,r=23,t=42,b=32), hovermode="x unified",
                      paper_bgcolor="#090d13", plot_bgcolor="#090d13", font_color="#e1e7ef",
                      legend=dict(orientation="h",y=1.03,yanchor="bottom"),
                      yaxis=dict(automargin=True,ticksuffix=" pt",gridcolor="#283342",zerolinecolor="#aab6c4"),
                      xaxis=dict(automargin=True,type="category",tickvals=frame.index.strftime("%Y/%m/%d")[::-15][::-1],
                                 ticktext=frame.index.strftime("%m/%d")[::-15][::-1],showgrid=False))
    st.plotly_chart(fig, use_container_width=True, theme=None, config={"displayModeBar":False})


STAGES = [
    ("低迷","#aebed4","市場に対して弱い"),
    ("初動","#ffda8a","短期が先行して改善"),
    ("上昇転換","#68eed0","20日RSがプラスに転換"),
    ("上昇継続","#8bc9ff","短期・中期とも市場を上回る"),
    ("減速・失速","#ff9989","優位が縮小・消失"),
]


def analyze_themes(data, history):
    from sector_momentum import assess_momentum
    returns = rank(data, 5)
    rs = {}
    if history is not None:
        for n in (5,20,60):
            x = history[n].tail(60)
            frame = pd.DataFrame({t:x[list(m)].mean(axis=1,skipna=False)-x[BENCH]
                                  for t,m in THEMES.items()})
            frame.index = pd.to_datetime(frame.index)
            rs[n] = frame
    rows = {}
    for theme, values in returns.iterrows():
        def lag(n,k=0):
            return rs[n][theme].iloc[-1-k] if rs and len(rs[n])>k else float("nan")
        a,b,c,y,w = lag(5),lag(20),lag(60),lag(20,1),lag(20,5)
        gain = values[5]
        phase,priority,checks,early = assess_momentum(a,b,c,y,w,gain)
        acc = float("nan")
        if rs and len(history[5])>5:
            acc = gain-history[5].iloc[-6][list(THEMES[theme])].mean(skipna=False)
        rows[theme] = dict(phase=phase,priority=priority,checks=checks,emerging=early,
                           short=a,medium=b,long=c,prev=w,daily=b-y,weekly=b-w,
                           gain=gain,month=values[20],acc=acc)
    scores = pd.DataFrame.from_dict(rows,orient="index")[["gain","month","medium","acc"]].dropna()
    points = scores.rank(pct=True).mul([20,20,20,10]).sum(axis=1)/0.7
    for t,r in rows.items():
        r["score"] = points.get(t,float("nan"))
    return rows,rs


def saved_comparison(data):
    """Non-overlapping windows from the same dated snapshot, never a TOPIX signal."""
    x = data[[5,20]].copy()
    x = x.where((x > -100) & (x < float("inf"))).dropna()
    universe = {t:list(m) for t,m in THEMES.items() if set(m)<=set(x.index)}
    codes = sorted({c for members in universe.values() for c in members})
    if len(universe)<2:
        return {},0
    x = x.loc[codes]
    x[15] = 100*((100+x[20])/(100+x[5])-1)
    baseline = x.mean()
    out = {}
    for theme,members in universe.items():
        diff = x.loc[members].mean()-baseline
        a,b,c = diff[5],diff[15],diff[20]
        if a>0 and c<=0:
            k=1
        elif a>0:
            k=2 if b<=0 else 3
        else:
            k=4 if b>0 or c>0 else 0
        out[theme]=(k,a,b,c)
    return out,len(codes)


REFERENCE = [
    ("低迷","直近5日・先行15日・20日とも平均以下"),
    ("初動候補","直近5日は平均超え、20日は平均以下"),
    ("転換候補","先行15日は平均以下、直近5日・20日は平均超え"),
    ("継続候補","直近5日・先行15日・20日とも平均超え"),
    ("減速候補","直近5日は平均以下、先行15日か20日は平均超え"),
]


def theme_style(st):
    tints = "".join(f"""
    .st-key-band_{i} button{{border-top:3px solid {tone}!important}}
    .st-key-band_{i} button p{{color:{tone}!important}}
    .st-key-band_{i} button[kind=primary]{{background:{tone}25!important;box-shadow:inset 0 0 0 1px {tone}}}
    """ for i,(_,tone,_) in enumerate(STAGES))
    st.html("""<style>
    .st-key-momentum_ui{gap:10px!important}
    .st-key-momentum_ui [data-testid=stTextInput] [data-baseweb=input],.st-key-momentum_ui [data-testid=stTextInput] input{background:#101d2b!important;color:#ecf5ff!important;border-radius:10px;font-size:16px}
    .st-key-momentum_ui input::placeholder{color:#abc1d8!important}
    .st-key-jp_view,.st-key-market_pick,[data-testid=stElementContainer]:has(.st-key-jp_view),[data-testid=stElementContainer]:has(.st-key-market_pick){width:100%!important;max-width:100%!important}
    :is(.st-key-jp_view,.st-key-market_pick) [role=radiogroup]{display:grid!important;grid-template-columns:repeat(4,1fr);gap:5px!important;width:100%!important}
    .st-key-jp_view [role=radiogroup]{grid-template-columns:1fr 1.7fr 1fr!important}
    :is(.st-key-jp_view,.st-key-market_pick) [role=radiogroup] label{width:100%!important;min-height:42px!important;justify-content:center!important;white-space:nowrap}
    .st-key-momentum_ui [role=radiogroup]{flex-wrap:nowrap!important}
    [class*="st-key-tmrow_"] button [data-testid=stMarkdownContainer]{width:100%!important}
    .tmhead>span{text-align:center}
    .st-key-momentum_ui [data-testid=stTextInput] [data-baseweb=input]{border:1px solid #405a73!important}
    .st-key-momentum_ui [data-testid=stTextInput] [data-baseweb=input]:focus-within{border-color:#91ceff!important}
    .st-key-momentum_ui [role=radiogroup] label{min-height:42px!important;padding-inline:1px!important}
    .st-key-momentum_ui [role=radiogroup] label p{white-space:nowrap;font-weight:600}
    .st-key-momentum_ui button:focus-visible{outline:2px solid #90d4ff!important}
    .st-key-phases{display:grid!important;grid-template-columns:repeat(5,minmax(0,1fr));gap:5px!important}
    .st-key-phases button{padding:6px 0!important;min-height:68px!important}
    .st-key-phases button p{font-size:clamp(11px,3.1vw,14px)!important;line-height:1.35!important;white-space:nowrap}
    .st-key-phases strong{display:block;font-size:22px;line-height:1.3;font-variant-numeric:tabular-nums}
    [class*="st-key-blockjp_"]{border:1px solid #283a4c;border-radius:14px;overflow:hidden;background:#101c2a;gap:0!important}
    [class*="st-key-tmrow_"]{display:grid!important;grid-template-columns:41% 59%;align-items:center;gap:0!important;border-top:1px solid #26384a}
    [class*="st-key-tmrow_"]:hover,[class*="st-key-tmrow_"]:has(button[kind=primary]){background:#1b3549}
    [class*="st-key-tmrow_"] button{min-height:50px!important;padding:7px 3px 7px 10px!important;background:transparent!important;border:0!important;justify-content:flex-start!important;text-align:left!important}
    [class*="st-key-tmrow_"] button p{color:#a1d6ff!important;font-size:clamp(13px,3.5vw,16px)!important;line-height:1.4!important;text-align:left!important;font-weight:600}
    [class*="st-key-openjp_"]{border-left:3px solid #80caff;padding:12px;background:#0a1522;gap:9px!important}
    .jpTitle{display:flex;justify-content:space-between;align-items:center;gap:8px;font-weight:700;font-size:18px}
    .jpDate{font-size:13px;font-weight:500;color:#bfd0df;font-variant-numeric:tabular-nums}
    .jpStatus{border-radius:10px;padding:9px 12px;background:#29261f;color:#ffde87;font-size:13px;line-height:1.55}
    .jpBand{padding:10px 12px;background:#152638;border-left:3px solid var(--tone)}
    .jpBand b{color:var(--tone);font-size:16px}
    .jpBand small{display:block;color:#c1d2e2;font-size:13px;margin-top:3px}
    .jpBand span{float:right;font-size:13px;color:#d0dfed;background:#223a4e;border-radius:7px;padding:2px 8px}
    .tmnums{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));text-align:center;font-size:clamp(12px,3.35vw,15px);font-variant-numeric:tabular-nums;color:#dceaf7;font-weight:600}
    .tmhead{display:grid;grid-template-columns:41% 59%;align-items:center;background:#101d2b;padding:8px 0}
    .tmhead,.tmhead .tmnums{color:#b2c7da;font-size:clamp(11px,3vw,13px);font-weight:500}
    .jpMeta{font-size:13px;color:#bed1e4;line-height:1.6}
    @media(max-width:365px){.tmnums{font-size:11px}.st-key-phases{gap:3px!important}.st-key-phases button p{font-size:10px!important}}
    """+tints+"</style>")


def overview(st,rows,rs,names,days,ranked,preview,size,detail):

    valid = [t for t in names if rows[t]["checks"]]
    early = sorted([t for t in valid if rows[t]["emerging"]],
                   key=lambda t:(all(ok for _,ok in rows[t]["checks"]),rows[t]["weekly"],rows[t]["short"]),reverse=True)
    groups = {k:sorted([t for t in valid if rows[t]["phase"] in k.split("・")],
                      key=lambda t:-rows[t]["medium"]) for k,_,_ in STAGES}
    pending = [t for t in names if t not in valid]
    proxy = [t for t in names if t in preview]
    if preview:
        bands=[sorted([t for t in proxy if preview[t][0]==i],key=lambda t:-preview[t][1]) for i in range(5)]
        display=[(REFERENCE[i][0],len(bands[i])) for i in range(5)]
    else:
        display=[(label if i!=4 else "減速・失速",len(groups[label]) if valid else "—") for i,(label,_,_) in enumerate(STAGES)]
    state=st.session_state
    def choose(i):
        state["jp_band"]=None if state.get("jp_band")==i else i
        state["jp_view"]=0
        state["jp_selected"]=None
    def switch():
        state["jp_band"]=None
        state["jp_selected"]=None
    def select(t):
        state["jp_selected"]=None if state.get("jp_selected")==t else t
    with st.container(key="phases"):
        for i,(label,num) in enumerate(display):
            st.button(f"{label} **{num}**",key=f"band_{i}",type="primary" if state.get("jp_band")==i else "secondary",
                      use_container_width=True,on_click=choose,args=(i,),disabled=not num or num=="—")
    def table(key,label,color,hint,items,cols,values):
        if not items:
            return
        with st.container(key="blockjp_"+key):
            st.html(f'<div class="jpBand" style="--tone:{color}"><span>{len(items)} 件</span><b>{label}</b><small>{hint}</small></div>')
            st.html('<div class="tmhead"><span style="padding-left:10px">テーマ名</span><div class="tmnums">'+''.join(f'<span>{x}</span>' for x in cols)+'</div></div>')
            for i,t in enumerate(items):
                opened=state.get("jp_selected")==t and key==state.get("jp_block")
                def toggle(theme,block):
                    if state.get("jp_block")!=block:
                        state["jp_selected"]=None
                    state["jp_block"]=block
                    select(theme)
                with st.container(key=f"tmrow_{key}_{i}"):
                    st.button(t+(" ▾" if opened else " ›"),key=f"focus_{key}_{t}",type="primary" if opened else "secondary",on_click=toggle,args=(t,key),use_container_width=True)
                    cells=""
                    for v in values(t):
                        ink="#ffe479" if v in ("初動","上昇転換","5/5") else "#72e2c4" if v.startswith("+") else "#ffa794" if v.startswith("-") else "#cfdeed"
                        cells+=f'<span style="color:{ink}">{v}</span>'
                    st.html(f'<div class="tmnums">{cells}</div>')
                if opened:
                    with st.container(key=f"openjp_{key}_{i}"):
                        detail(t)
                        st.button("詳細を閉じる ︿",key="close_jp",on_click=select,args=(t,),use_container_width=True)
    def flags(t):
        r=rows[t]
        return [pct(r["gain"]),pct(r["month"]),f'{data_count[t]}/{len(THEMES[t])}']
    data_count = {t:int(ranked.loc[t,"available"]) for t in names}
    refcols=["5日","20日","取得数"]
    available=[t for t in pending if pd.notna(rows[t]["gain"]) and pd.notna(rows[t]["month"])]
    rebound=[t for t in available if rows[t]["gain"]>0 and rows[t]["month"]<=0]
    trend=[t for t in available if rows[t]["gain"]>0 and rows[t]["month"]>0]
    middle=f"初動・転換候補 {len(bands[1])+len(bands[2])}" if preview else f"初動・転換 {len(early) if valid else '—'}"
    modes=["局面別",middle,"強さ順"]
    view=st.radio("一覧の表示",[0,1,2],format_func=lambda i:modes[i],key="jp_view",horizontal=True,label_visibility="collapsed",on_change=switch)
    band=state.get("jp_band")
    if band is not None and not display[band][1]:
        state["jp_band"]=band=None
    if band is not None:
        st.button(display[band][0]+" のみ表示　× 解除",key="clear_phase",on_click=switch,use_container_width=True)
    def ref_table(i,prefix):
        label,hint=REFERENCE[i]
        table(prefix+str(i),label,STAGES[i][1],hint,bands[i],["直近5日","先行15日","20日"],
              lambda t:[pct(v,"") for v in preview[t][1:]])
    if view==0:
        if valid:
            st.caption("局面ごとに20日RSの高い順。前週差は20日RSの5営業日前からの変化（pt）。")
            for i,(label,color,hint) in enumerate(STAGES):
                if band is not None and i!=band: continue
                table(str(i),label,color,hint,groups[label],["5日RS","20日RS","前週差"],
                      lambda t:[pct(rows[t][k],"") for k in ("short","medium","weekly")])
        if preview:
            st.html(f'<div class="jpMeta">{size}銘柄平均との差（pt）　·　直近5日差の大きい順</div>')
            for i in (1,2,3,4,0):
                if bands[i] and band in (None,i):
                    ref_table(i,"snapshot")
            if len(proxy)<len(names) and band is None:
                with st.expander(f"データ不足　{len(names)-len(proxy)}テーマ", expanded=not proxy):
                    table("missing","データ不足","#afc1d4","欠損銘柄は詳細に表示",[t for t in names if t not in proxy],refcols,flags)
        elif pending and band is None:
            st.markdown("**局面保留 ｜ 騰落率による参考分類**")
            for i,(label,hint,items) in enumerate([
                ("短期反発","5日プラス・20日ゼロ以下",rebound),
                ("短中期とも上昇","5日・20日プラス",trend),
                ("短期一服","5日ゼロ以下・20日プラス",[t for t in available if rows[t]["gain"]<=0<rows[t]["month"]]),
                ("短中期とも弱い","5日・20日ゼロ以下",[t for t in available if max(rows[t]["gain"],rows[t]["month"])<=0]),
                ("データ不足","欠損銘柄は詳細に表示",[t for t in pending if t not in available])]):
                if items:
                    table("ref"+str(i),label,STAGES[[1,3,4,0,0][i]][1],hint,items,refcols,flags)
    elif view==1:
        if valid:
            st.caption("初動・上昇転換のうち20日RS前日差と5日騰落率がプラス。5条件達成を優先し、前週差の大きい順。")
            if not early: st.info("条件に合うテーマはありません。")
            table("early","初動・上昇転換","#ffe479","20日RS前週差（pt）",early,["局面","前週差","条件"],
                  lambda t:[rows[t]["phase"],pct(rows[t]["weekly"],""),str(sum(ok for _,ok in rows[t]["checks"]))+"/5"])
        if preview:
            st.caption(f"参考候補 ｜ {size}銘柄平均との差（pt）。対TOPIXの初動・転換5条件は未判定です。")
            if not bands[1]+bands[2]: st.info("現在の絞り込みに該当候補はありません。")
            for i in (1,2):
                ref_table(i,"watch")
        elif pending and band is None:
            st.caption("保留分は参考表示。短期反発から初動を確定するには市場との比較が必要です。")
            table("watch","反発候補","#ffda8a","5日プラス・20日ゼロ以下",rebound,refcols,flags)
            table("watch2","上昇候補","#8bc9ff","転換・継続の区別は保留",trend,refcols,flags)
    else:
        scored=sorted([t for t in names if pd.notna(rows[t]["score"])],key=lambda t:-rows[t]["score"])
        if scored:
            st.caption("旧版と同じ暫定点。5日・20日騰落率、20日RS、5日騰落率の前週差の百分位を20・20・20・10で加重し100点換算。")
            table("score","強さ順","#68eed0","算出可能分",scored,["局面","暫定点","優先度"],
                  lambda t:[rows[t]["phase"],f'{rows[t]["score"]:.1f}',rows[t]["priority"].split("・")[0]])
        else:
            st.caption("RS・加速の履歴不足で暫定点は保留。騰落率順で表示します。")
        ordered=[t for t in ranked.index if t in names and pd.notna(ranked.at[t,days])]
        positions=ranked[days].rank(ascending=False,method="min")
        table("rank",f"{days}日騰落率順","#8bc9ff","全体順位",ordered,["順位",f"{days}日","RS差pt"],
              lambda t:[str(int(positions[t]))+"位",pct(ranked.at[t,days]),pct(ranked.at[t,"rel"],"")])



def render():
    import streamlit as st
    from market_compare import SNAP
    from stock_trade_ui import stock_row, _permitted

    @st.cache_data(ttl=1800, show_spinner=False)
    def download(symbols):
        import yfinance as yf
        return yf.download(list(symbols), period="6mo", interval="1d", auto_adjust=True,
                           threads=4, progress=False, timeout=10)["Close"]

    theme_style(st)
    with st.container(key="momentum_ui"):
        render_main(st,SNAP,stock_row,_permitted,download)


def render_main(st,SNAP,stock_row,_permitted,download):
    def reset_view():
        st.session_state["jp_band"]=None
        st.session_state["jp_selected"]=None
        st.session_state["jp_view"]=0
    def reset_filters():
        reset_view()
        st.session_state["jp_group"]="すべて"
        st.session_state["jp_query"]=""
    sources = ["保存値（3D比較）", "許諾済み日足CSV"]
    if _permitted():
        sources.insert(0, "Yahoo Finance（許諾済み環境）")
    title=st.empty()
    notice=st.empty()
    with st.expander("絞り込み・比較期間・データ設定"):
        group=st.selectbox("大分類",["すべて",*dict.fromkeys(GROUP.values())],key="jp_group",on_change=reset_view)
        src = st.selectbox("集計データ", sources,on_change=reset_view)
        history = None
        data = snapshot(SNAP)
        date = "2026-12-28"
        if src.startswith("保存"):
            st.caption("先行15日は20営業日前から5営業日前まで。直近5日とは重なりません。")
            st.caption("出典　既存の3D比較（Yahoo!ファイナンス・Yahoo Finance・IR BANK）")
            with st.container():
                st.markdown("**参考分類の計算方法と正式判定の違い**")
                st.write("5日・20日の値が全社分あるテーマから重複を除き、銘柄ごとに等金額で平均。検索しても比較対象は固定です。各列はテーマ平均からこの平均を引いた差（pt）。")
                st.write("先行15日（%）＝100 × ((100＋20日騰落率) ÷ (100＋5日騰落率) − 1)。各銘柄の丸め済み保存値から逆算した概算です。")
                for label,hint in REFERENCE:
                    st.write(label+" ｜ "+hint)
                st.write("参考分類から20日RSの前週差や転換5条件は判定できません。正式判定には各社と1306.Tの61営業日以上の許諾済み日足が必要です。")
        else:
            data = data * float("nan")
            date = "未取得"
            close = None
            try:
                if src.startswith("許諾"):
                    st.html('<span style="color:#8bd1ff;background:#101927">1306.Tを含む連続した全営業日の日足CSVを選択してください。局面判定には61営業日以上が必要です。Symbol（5803.T等）,Datetime（日本日付）,Interval（1d）,Close</span>')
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
            st.caption("当日を除外。1306.Tの収録日を営業日として終値で計算。Yahooは調整後終値。CSVの調整前価格は分割等の影響を受けます。")
        days=st.radio("騰落率・個別比較の期間",[5,20] if history is None else [5,20,1,60],
                      format_func=lambda n:f"{n}日",horizontal=True)
        st.caption("独自選定・等金額。全社が揃う期間のみ集計。RSは1306.Tとの差。")
    preview,size=saved_comparison(data) if src.startswith("保存") else ({},0)
    rows,rs=analyze_themes(data,history)
    ranked=rank(data,days)
    ranked["available"]=[data.loc[list(THEMES[t]),days].count() for t in ranked.index]
    ranked["rel"]=ranked[days]-data.at[BENCH,days]
    title.html(f'<div class="jpTitle">日本株 · {len(THEMES)}テーマ<span class="jpDate">{date} 基準</span></div>')
    if preview:
        notice.html(f'<div class="jpStatus"><b>保存値・参考分類</b>　{len(preview)}/43 件　·　不足 {43-len(preview)} 件<br>最新値ではありません。20日は一部概算、対TOPIX判定は保留。</div>')
    else:
        count=sum(bool(r["checks"]) for r in rows.values())
        notice.html(f'<div class="jpStatus">対TOPIX連動ETF　·　判定 {count}/43　·　保留 {43-count}<br>各社と1306.Tの61営業日以上の日足を使用</div>')
    query=st.text_input("テーマ・銘柄名・コードで検索",placeholder="検索　例　電線、フジクラ、5803",key="jp_query",label_visibility="collapsed",on_change=reset_view).strip().casefold()
    names=[t for t in rows if (group=="すべて" or GROUP[t]==group)
           and query in " ".join([GROUP[t],t,*THEMES[t],*THEMES[t].values()]).casefold()]
    if group!="すべて" or query:
        st.button(f"{group}　·　{len(names)}件　× 絞り込み解除",on_click=reset_filters,use_container_width=True)
    if not names:
        st.info("該当するテーマはありません。")
        return
    def detail(chosen):
        row=ranked.loc[chosen]
        r=rows[chosen]
        phase=r["phase"]
        members=THEMES[chosen]
        sub=data.loc[list(members)].sort_values(days,ascending=False)
        st.caption(f"{GROUP[chosen]} ｜ 各社 {100/len(members):.2f}% ｜ "+"　".join(f"{n}日 {pct(ranked.at[chosen,n])}" for n in PERIODS if pd.notna(row[n])))
        if chosen in preview:
            i,a,b,c=preview[chosen]
            label,hint=REFERENCE[i]
            st.warning(f"参考分類　{label} ｜ {hint}")
            st.caption(f"{size}銘柄平均との差 ｜ 直近5日 {a:+.2f}pt ／ 先行15日 {b:+.2f}pt ／ 20日 {c:+.2f}pt。対TOPIX判定は保留。")
        elif not r["checks"]:
            st.caption("局面・転換条件は履歴不足で判定保留。")
        else:
            draw_card(chosen,r,phase)
        missing=[members[c] for c in sub.index[sub[days].isna()]]
        if missing:
            st.warning(f"{days}日データ不足　"+"・".join(missing))
        st.caption("銘柄名をタップして売買分析。先行・出遅れはテーマ平均との比較。")
        for code, values in sub.iterrows():
            v = values[days]
            tag = "未取得" if pd.isna(v) else "順位保留" if missing else "先行" if v>row[days] else "出遅れ" if v<row[days] else "平均並み"
            detail = f"{tag} ｜ {days}日 {pct(v)} ｜ 寄与 {pct(v/len(members),'pt')} ｜ RS {pct(v-data.at[BENCH,days],'pt')}"
            stock_row(code,members[code],f"jp_{list(THEMES).index(chosen)}_{code}",detail)
            if values[5]>=5:
                st.html('<span style="background:#101927;color:#ffe479">短期上昇に注意（5日で＋5%以上）</span>')
        if rs and rs[5][chosen].notna().any():
            show_theme_rs(rs,chosen)
    overview(st,rows,rs,names,days,ranked,preview,size,detail)


def draw_card(chosen,r,phase):
    import streamlit as st
    guidance = {
        "上昇転換": "20日RSがプラスに転換。5日RSがプラスを保つ間に、個別株の高値突破か押し目からの反発を確認。",
        "初動": "短期は市場を上回る一方、20日RSはまだ0以下。5日RSを維持し、20日RSが0を超えるまで監視。",
        "上昇継続": "5日・20日とも市場を上回っています。個別株の押し目で安値が切り上がるか確認。",
        "減速": "20日RSはプラスでも、短期の優位か週単位の改善が弱まっています。5日RSと20日RS前週差がともにプラスになるまで待機。",
        "失速": "20日RSは0以下。新規買いを見送り、保有中は直近の押し安値と撤退条件を再確認。",
        "低迷": "20日RSは0以下。5日RSと20日RS前週差がともにプラスになるまで見送り。",
    }
    lead = "60日でも市場を上回る上昇再開候補。" if phase=="上昇転換" and r["long"]>0 else ""
    stats="".join(f"""<div><small>{n}日RS · pt</small><b style="color:{'#68e2bf' if v>=0 else '#ff997c'}">{v:+.2f}</b></div>""" for n,v in [(5,r["short"]),(20,r["medium"]),(60,r["long"])])
    count=sum(bool(ok) for _,ok in r["checks"])
    caution=f"5日で{r['gain']:+.2f}%の急伸。追い買いを避け、押し目を優先。" if r["gain"]>=5 else ""
    headline="買いを前向きに検討" if count==5 else {"中・押し目待ち":"押し目を待つ","監視":"監視を継続"}.get(r["priority"],"新規買いは見送り")
    color="#64f4ce" if count==5 else "#ffda8a" if r["priority"]!="見送り" else "#c1cddd"
    st.html(f"""<div class="mn-card" style="border-top:3px solid {color}">
    <div class="mn-row"><small>{chosen}　／　{phase}</small><b style="color:{color}">上昇転換　{count} / 5</b></div>
    <div style="font-size:clamp(22px,5.8vw,30px);font-weight:750;color:{color};margin:5px 0">{headline}</div>
    <div style="display:flex;gap:5px">{''.join(f'<span style="flex:1;background:{color if i<count else "#34445b"};height:5px;border-radius:3px"></span>' for i in range(5))}</div>
    <div class="mn-note" style="color:#ffda8a;font-weight:650">{caution}</div>
    <div class="mn-note">{lead}{guidance[phase]}</div>
    <div class="mn-grid">{stats}</div><small style="margin-top:8px">テーマの転換条件です。個別株の条件は下で確認。</small></div>""")
    if r["weekly"] > 0 and r["short"] <= 0:
        st.warning("前週差は改善しても、直近5日は市場を上回っていません。比較期間の入れ替わりでも前週差は改善します。")
    if r["gain"] <= 0:
        st.write("テーマ自体は直近5日で上昇していません。価格の反発を待ちます。")
    with st.expander(f"上昇転換の条件　{count} / 5　・　見送りの目安"):
        st.write(f"20日RS　前週 {r['prev']:+.2f} → 現在 {r['medium']:+.2f} pt（前日差 {r['daily']:+.2f} pt）")
        st.write(f"5日騰落率　{r['gain']:+.2f}%")
        for label,ok in r["checks"]:
            st.write(("✓　" if ok else "未達　")+label.replace("テーマETF","テーマ").replace("業種ETF","テーマ"))
        st.write("スコア対象外 ｜ 上昇銘柄比率60%以上・売買代金が20日平均の1.2倍以上。どちらも判定対象外です。")
        st.markdown("**個別株で確認すること**")
        st.write("候補では日足が雲の上にあり、転換線が基準線を上回るか確認。出来高を伴う直近高値の終値突破、または基準線付近からの反発を待ちます。")
        st.write("5日・20日RSがともに0以下、または個別株が直近の押し安値を割れば買いの想定を撤回。事前に損切り位置と次の上値までの値幅を確認します。発注は行いません。")
