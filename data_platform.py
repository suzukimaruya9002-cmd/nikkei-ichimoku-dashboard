"""Shadow acquisition contract. No network, publication or trading side effects."""
from dataclasses import dataclass
from typing import Protocol
import pandas as pd
import numpy as np

@dataclass(frozen=True)
class Request:
    market: str
    symbol: str
    interval: str
    expected: pd.DatetimeIndex
    adjustment: str

@dataclass
class Batch:
    bars: pd.DataFrame
    source: str
    fetched_at: pd.Timestamp
    finalized_at: pd.Timestamp
    adjustment: str

class Provider(Protocol):
    def daily(self, request: Request) -> Batch: ...
    def intraday(self, request: Request) -> Batch: ...

def validate(request, batch):
    if request.market not in ("JP", "US", "GOLD"):
        raise ValueError("market")
    if request.interval not in ("1d", "1m", "5m", "15m"):
        raise ValueError("interval")
    if not batch.source or batch.adjustment != request.adjustment:
        raise ValueError("provenance or adjustment")
    for t in (batch.fetched_at, batch.finalized_at):
        if pd.isna(t) or t.tzinfo is None:
            raise ValueError("timestamp")
    if batch.finalized_at > batch.fetched_at:
        raise ValueError("not finalized")
    x = batch.bars
    idx = x.index
    expected = request.expected
    for dates in (idx, expected):
        if not isinstance(dates, pd.DatetimeIndex) or dates.tz is None or dates.hasnans or not dates.is_unique or not dates.is_monotonic_increasing:
            raise ValueError("index")
    if len(expected)==0 or not idx.equals(expected):
        raise ValueError("missing, extra or stale bars")
    if idx[-1] > batch.finalized_at:
        raise ValueError("future bar")
    v = x[["Open","High","Low","Close"]].apply(pd.to_numeric, errors="raise")
    if not np.isfinite(v.to_numpy()).all() or (v<=0).any().any():
        raise ValueError("invalid OHLC")
    if (v.High < v[["Open","Low","Close"]].max(axis=1)).any() or (v.Low > v[["Open","High","Close"]].min(axis=1)).any():
        raise ValueError("OHLC order")
    return v.copy()

def acquire(request, provider):
    if request.interval == "1d":
        batch = provider.daily(request)
    elif request.interval in ("1m","5m","15m"):
        batch = provider.intraday(request)
    else:
        raise ValueError("interval")
    validate(request, batch)
    return batch
