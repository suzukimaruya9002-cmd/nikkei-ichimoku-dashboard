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
st.caption("pending は保存時の状態。期限経過だけで約定・失効を確定しません。")
labels = {"symbol":"銘柄","mode":"期間","method":"戦略","direction":"方向","status":"状態","trigger":"発動価格","stop":"損切り","target":"利確","quantity":"数量","capital_jpy":"登録時資金","proposed_at":"登録日時","expires_at":"失効期限"}
cols = [c for c in labels if c in df.columns]
st.dataframe(df.sort_values("proposed_at",ascending=False) [cols].rename(columns=labels) if "proposed_at" in df else df[cols].rename(columns=labels),use_container_width=True,hide_index=True)
for row in df.to_dict("records"):
    with st.expander(str(row.get("symbol",""))+" / "+str(row.get("proposal_id",""))):
        st.json({k: v for k,v in row.items() if k not in {"source","source_bar"}})
