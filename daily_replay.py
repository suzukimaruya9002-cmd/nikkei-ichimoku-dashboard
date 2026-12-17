"""Research only. Input: contiguous completed sessions, ISO date,open,high,low,close without header.
One index point unit, 10 points round trip. No overlapping trades per variant.
"""
import csv
import json
import sys
from datetime import date
from decimal import Decimal


def replay(rows, direction, cost=Decimal(10)):
    trades = []
    i = 1
    while i + 2 < len(rows):
        if direction * (rows[i][4] - rows[i-1][4]) <= 0:
            i += 1
            continue
        start, end = rows[i+1], rows[i+2]
        trades.append((str(start[0]), str(end[0]), str(end[4]-start[1]-cost)))
        i += 2
    return dict(trades=trades, count=len(trades),
                net_points=str(sum(Decimal(t[2]) for t in trades)))


def read(file):
    rows = []
    for day, *prices in csv.reader(file):
        d = date.fromisoformat(day)
        o, h, l, c = map(Decimal, prices)
        if (not all(v.is_finite() for v in (o,h,l,c))
                or not 0 < l <= min(o,c) <= max(o,c) <= h
                or d.weekday() >= 5 or (rows and rows[-1][0] >= d)):
            raise ValueError(day)
        rows.append((d,o,h,l,c))
    if len(rows) < 4:
        raise ValueError("Need four completed sessions")
    return rows


if __name__ == "__main__":
    rows = read(sys.stdin)
    print(json.dumps(dict(up=replay(rows,1), down=replay(rows,-1))))
