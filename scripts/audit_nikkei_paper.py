"""Conservative first-stage audit of registered Nikkei breakdown orders."""
import csv
import json
from pathlib import Path
from datetime import datetime, timedelta

ROOT = Path(__file__).resolve().parents[1]

def audit(order, bars):
    start = datetime.fromisoformat(order["active_from"])
    end = datetime.fromisoformat(order.get("expires_at") or order["expires"])
    expected = []
    t = start
    while t < end:
        if not (11*60+30 <= t.hour*60+t.minute < 12*60+30):
            expected.append(t)
        t += timedelta(minutes=1)
    if not expected or any(t not in bars for t in expected):
        return "data_missing", "注文期間の分足不足"
    if min(bars[t] for t in expected) > float(order["trigger"]):
        return "not_triggered", "全有効時間の安値が売り発動価格を上回った"
    return "indeterminate", "発動候補あり。次足約定・決済処理は未実装"

def main():
    for path in sorted((ROOT / "data/paper_orders").glob("*.json")):
        order = json.loads(path.read_text())
        if order.get("symbol") != "N225" or order.get("method") != "independent_price_breakdown":
            continue
        day = order["active_from"][:10]
        source = ROOT / "data/1m" / (day + ".csv")
        bars = {}
        if source.exists():
            with source.open() as f:
                for row in csv.DictReader(f):
                    bars[datetime.fromisoformat(row["JST"])] = float(row["Low"])
        stage, reason = audit(order, bars)
        print(json.dumps({"proposal_id":order.get("proposal_id") or order.get("id"),"verification_stage":stage,"reason":reason,"source":str(source.relative_to(ROOT))},ensure_ascii=False))

if __name__ == "__main__":
    main()
