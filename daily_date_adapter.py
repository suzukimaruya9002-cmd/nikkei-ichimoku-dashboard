"""Date-bounded daily adapter for the shadow platform.

Caller supplies an authorized history function and authoritative session closes.
No network or storage is performed by this module itself.
"""
import pandas as pd
from data_platform import Batch, validate

def acquire_daily(request, history, *, source, timezone, as_of,
                  publication_delay, clock):
    if request.interval != "1d" or not len(request.expected):
        raise ValueError("daily request required")
    expected = request.expected
    if expected.tz is None or not expected.is_unique or not expected.is_monotonic_increasing:
        raise ValueError("invalid expected sessions")
    now = pd.Timestamp(as_of)
    delay = pd.Timedelta(publication_delay)
    if now.tzinfo is None or pd.isna(now) or pd.isna(delay) or delay < pd.Timedelta(0):
        raise ValueError("invalid clock or delay")
    finalized = expected[-1] + delay
    if finalized > now:
        raise ValueError("session not published")
    days = expected.tz_convert(timezone).date
    if len(set(days)) != len(days):
        raise ValueError("duplicate session date")
    raw = history(request.symbol, start=days[0].isoformat(),
                  end=(pd.Timestamp(days[-1]) + pd.Timedelta(days=1)).date().isoformat(),
                  adjustment=request.adjustment)
    if not isinstance(raw.index, pd.DatetimeIndex) or raw.index.tz is None:
        raise ValueError("provider must supply timezone-aware dates")
    actual = raw.index.tz_convert(timezone).date
    if list(actual) != list(days):
        raise ValueError("missing, extra or duplicate session dates")
    bars = raw.copy()
    bars.index = expected
    fetched = pd.Timestamp(clock())
    batch = Batch(bars, source, fetched, finalized, request.adjustment)
    return Batch(validate(request, batch), source, fetched, finalized, request.adjustment)


def acquire_confirmed_daily(request, history, *, evidence, source, timezone,
                            as_of, publication_delay, clock):
    """Strict shadow path. Evidence must come from an authorized provider.

    The legacy adapter remains available for comparison only. The publication
    delay is an eligibility threshold, not proof of finality.
    """
    from finality_validator import require_finality
    batch = acquire_daily(request, history, source=source, timezone=timezone,
                          as_of=as_of, publication_delay=publication_delay,
                          clock=clock)
    confirmed = require_finality(request, batch, evidence, as_of)
    # Availability requires both the prices and the evidence to be observed.
    available = max(batch.fetched_at, pd.Timestamp(evidence.observed_at))
    result = Batch(batch.bars, batch.source, available, confirmed, batch.adjustment)
    return Batch(validate(request, result), result.source, result.fetched_at,
                 result.finalized_at, result.adjustment)
