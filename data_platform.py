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
    # Preserve optional volume; absence is not equivalent to zero volume.
    if "Volume" in x.columns:
        volume = pd.to_numeric(x["Volume"], errors="raise")
        if not np.isfinite(volume.to_numpy(dtype=float)).all() or (volume < 0).any():
            raise ValueError("invalid volume")
        v["Volume"] = volume
    return v.copy()

def acquire(request, provider):
    if request.interval == "1d":
        batch = provider.daily(request)
    elif request.interval in ("1m","5m","15m"):
        batch = provider.intraday(request)
    else:
        raise ValueError("interval")
    normalized = validate(request, batch)
    return Batch(normalized, batch.source, batch.fetched_at,
                 batch.finalized_at, batch.adjustment)


def expected_from_sessions(sessions, interval, as_of, publication_delay="0s"):
    """Build UTC close-labelled bars from authoritative provider session segments.
    sessions: iterable of (open, close), including breaks as separate segments.
    Daily callers must supply one full-session segment per trading date.
    No guessed holidays or weekend fallback.
    """
    now = pd.Timestamp(as_of)
    delay = pd.Timedelta(publication_delay)
    if now.tzinfo is None or pd.isna(now) or pd.isna(delay) or delay < pd.Timedelta(0):
        raise ValueError("invalid calendar clock")
    if interval not in ("1d", "1m", "5m", "15m"):
        raise ValueError("interval")
    result = []
    previous = None
    for start, end in sessions:
        start, end = pd.Timestamp(start), pd.Timestamp(end)
        if pd.isna(start) or pd.isna(end) or start.tzinfo is None or end.tzinfo is None or start >= end:
            raise ValueError("invalid session")
        start, end = start.tz_convert("UTC"), end.tz_convert("UTC")
        if previous is not None and start < previous:
            raise ValueError("overlapping sessions")
        previous = end
        if interval == "1d":
            closes = [end]
        else:
            step = pd.Timedelta(minutes=int(interval[:-1]))
            closes = list(pd.date_range(start + step, end, freq=step))
            if not closes or closes[-1] != end:
                closes.append(end)
        result.extend(t for t in closes if t + delay <= now)
    return pd.DatetimeIndex(result, tz="UTC")


def expected_from_exchange_calendar(calendar, first_session, last_session, interval,
                                    as_of, publication_delay="0s"):
    """Adapt an exchange_calendars-compatible calendar; never guess missing sessions.
    Gold spot requires its own provider calendar and must not use this equity adapter.
    """
    sessions = []
    for day in calendar.sessions_in_range(first_session, last_session):
        start, end = calendar.session_open(day), calendar.session_close(day)
        if interval == "1d":
            sessions.append((start, end))
            continue
        left, right = calendar.session_break_start(day), calendar.session_break_end(day)
        if pd.isna(left) != pd.isna(right):
            raise ValueError("incomplete calendar break")
        if pd.isna(left):
            sessions.append((start, end))
        else:
            if not start < left < right < end:
                raise ValueError("invalid calendar break")
            sessions.extend(((start, left), (right, end)))
    return expected_from_sessions(sessions, interval, as_of, publication_delay)
