import json
from pathlib import Path
import pandas as pd
import streamlit as st

if not globals().get("EMBEDDED"):
    st.set_page_config(page_title="仮想売買", layout="wide")
st.title("仮想売買")
root = Path(__file__).resolve().parents[1] / "data"
orders = []
errors = []
for path in sorted((root / "paper_orders").glob("*.json")):
    try:
        row = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(row, dict):
            raise ValueError("invalid order")
        for new, old in {"proposal_id":"id","proposed_at":"registered_at","direction":"side","expires_at":"expires","force_exit":"force_close","round_trip_cost_jpy":"fee_jpy","min_fill":"entry_min","max_fill":"entry_max"}.items():
            if not row.get(new) and old in row:
                row[new] = row[old]
        if not row.get("proposal_id"):
            raise ValueError("proposal_id missing")
        row["mode"] = {"day":"daytrade"}.get(row.get("mode"),row.get("mode"))
        row["direction"] = {"long":"buy","short":"sell"}.get(row.get("direction"),row.get("direction"))
        orders.append(row)
    except Exception:
        errors.append(path.name)
try:
    results = pd.read_csv(root / "proposal_results.csv")
except Exception:
    results = pd.DataFrame()
    st.warning("決済結果ファイルを読み込めません")
df = pd.DataFrame(orders)
if errors:
    st.warning("読み込み失敗: " + ", ".join(errors))
st.caption("GitHub保存済み注文・決済結果のみ。別台帳との同期は未確認。バックテストは含めません。")
if df.empty:
    st.info("保存済み注文なし")
    st.stop()
df = df.drop_duplicates("proposal_id", keep="last")
mode = st.radio("取引期間", ["すべて", "daytrade", "swing"], horizontal=True, format_func=lambda x: {"daytrade":"デイトレ","swing":"スイング"}.get(x,x))
if mode != "すべて":
    df = df[df.get("mode", pd.Series(index=df.index,dtype=str)) == mode]
symbols = sorted(df.get("symbol",pd.Series(dtype=str)).dropna().astype(str).unique())
selected = st.multiselect("銘柄（空欄は全銘柄）", symbols)
if selected:
    df = df[df["symbol"].astype(str).isin(selected)]
if not results.empty and "proposal_id" in results:
    results = results[results["proposal_id"].isin(df["proposal_id"])].drop_duplicates("proposal_id",keep="last")
    status_map = results.set_index("proposal_id")["status"] if "status" in results else pd.Series(dtype=str)
    df["status"] = df["proposal_id"].map(status_map).fillna(df.get("status","unknown"))
closed = results[results["status"].astype(str).str.lower().isin(["closed","settled","completed"])].copy() if not results.empty and {"status","net_pnl_jpy"}.issubset(results.columns) else pd.DataFrame()
if not closed.empty:
    closed["net_pnl_jpy"] = pd.to_numeric(closed["net_pnl_jpy"],errors="coerce")
    closed = closed.dropna(subset=["net_pnl_jpy"])
a,b = st.columns(2)
a.metric("保存済み注文",len(df))
b.metric("損益確定件数",len(closed))
a,b = st.columns(2)
a.metric("累積純損益",f'{closed["net_pnl_jpy"].sum():+,.0f} 円' if len(closed) else "未集計")
b.metric("勝率",f'{(closed["net_pnl_jpy"]>0).mean():.1%}' if len(closed) else "未集計")
st.subheader("累積損益・戦略別")
if len(closed) and {"closed_at","method","symbol","mode"}.issubset(closed.columns):
    closed["closed_at"] = pd.to_datetime(closed["closed_at"],errors="coerce",utc=True)
    valid = closed.dropna(subset=["closed_at"]).sort_values("closed_at")
    if len(valid):
        valid["戦略"] = valid[["symbol","mode","method"]].astype(str).agg(" / ".join,axis=1)
        chart = valid.pivot_table(index="closed_at",columns="戦略",values="net_pnl_jpy",aggfunc="sum").fillna(0).cumsum()
        st.line_chart(chart)
        for name, group in valid.groupby("戦略"):
            pnl = group["net_pnl_jpy"]
            equity = pnl.cumsum()
            dd = (equity.cummax().clip(lower=0)-equity).max()
            st.write(name, f"件数 {len(group)} / 純損益 {pnl.sum():+,.0f}円 / 最大DD {dd:,.0f}円")
else:
    st.info("確定決済データがないため、損益グラフ・最大DDは未集計です。")
st.subheader("注文履歴")
st.caption("保存時の注文状態を表示。約定・決済未確認の注文は損益に含めません。")
names = {"5803":"フジクラ","4062":"イビデン","N225":"日経平均","XAUUSD":"ゴールド","GOLD":"ゴールド"}
def strategy_name(value):
    value = str(value)
    for token, label in [("vwap_reclaim","VWAP回復"),("ma5_rejection","5日移動平均で反落"),("breakdown","安値・支持線割れ"),("breakout","高値・抵抗線突破"),("ich","一目均衡表")]:
        if token in value.lower():
            return label
    return value
def price(value):
    try:
        return f"{float(value):,.2f}".rstrip("0").rstrip(".") if pd.notna(value) else "未記録"
    except (ValueError, TypeError):
        return "未記録"
def stamp(value):
    t = pd.to_datetime(value, errors="coerce", utc=True)
    return t.tz_convert("Asia/Tokyo").strftime("%m/%d %H:%M JST") if pd.notna(t) else "未記録"
for row in df.sort_values("proposed_at",ascending=False).to_dict("records"):
    symbol = str(row.get("symbol",""))
    mode_label = {"daytrade":"デイトレ","swing":"スイング"}.get(row.get("mode"),"期間不明")
    side = {"buy":"買い","sell":"売り"}.get(row.get("direction"),"方向不明")
    status = {"pending":"約定未確認","open":"保有中","closed":"決済済み","unknown":"判定不能","expired":"失効","cancelled":"取消"}.get(row.get("status"),str(row.get("status","未確認")))
    with st.container(border=True):
        st.markdown("**"+names.get(symbol,symbol)+"｜"+mode_label+"・"+side+"**")
        st.write(strategy_name(row.get("method","")))
        st.write("**状態："+status+"**")
        st.write("発動価格：**"+price(row.get("trigger"))+"**")
        a,b=st.columns(2)
        a.write("損切り："+price(row.get("stop")))
        b.write("利確："+price(row.get("target")))
        st.caption("登録："+str(row.get("proposed_at",""))[:16].replace("T"," ")+" JST")
        st.write("売買開始予定："+stamp(row.get("active_from")))
        st.write("新規注文期限："+stamp(row.get("expires_at")))
        st.write("強制決済予定："+stamp(row.get("force_exit")))
        match = results[results["proposal_id"].eq(row["proposal_id"])] if "proposal_id" in results else pd.DataFrame()
        result = match.iloc[-1].to_dict() if not match.empty else {}
        st.markdown("**実行・検証結果**")
        st.write("約定日時："+stamp(result.get("filled_at",result.get("entry_at"))))
        st.write("約定価格："+price(result.get("entry_price",result.get("fill_price"))))
        st.write("決済日時："+stamp(result.get("closed_at")))
        st.write("決済価格："+price(result.get("exit_price")))
        reason = result.get("reason",result.get("exit_reason"))
        st.write("判定理由："+(str(reason) if pd.notna(reason) and reason else "検証記録なし（条件不成立とは区別）"))
        st.write("最終検証："+stamp(result.get("checked_at")))
        if not match.empty and row.get("status") == "closed" and "net_pnl_jpy" in match and pd.notna(pd.to_numeric(match.iloc[-1]["net_pnl_jpy"],errors="coerce")):
            st.write("確定純損益：",f'{float(match.iloc[-1]["net_pnl_jpy"]):+,.0f} 円')
        else:
            st.caption("確定損益：未集計")
        hypothetical = pd.to_numeric(result.get("hypothetical_net_pnl_jpy"),errors="coerce")
        st.write("仮定損益（実績外）："+(f"{hypothetical:+,.0f} 円" if pd.notna(hypothetical) else "未検証"))
        st.caption("仮定損益の基準："+str(result.get("hypothetical_basis") or "未記録"))
        st.write("戦略評価："+str(result.get("evaluation") or "検証待ち"))
        st.caption("検証出典："+str(result.get("verification_source") or "未記録"))
        with st.expander("注文条件・詳細"):
            st.json({k:v for k,v in row.items() if k not in {"source","source_bar"}})
