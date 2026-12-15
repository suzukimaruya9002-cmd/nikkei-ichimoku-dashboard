"""Independent finality gate; no network or market data persistence."""
from dataclasses import dataclass
import pandas as pd
import numpy as np

@dataclass(frozen=True)
class FinalityEvidence:
    source: str
    market: str
    symbol: str
    adjustment: str
    confirmed_at: object
    observed_at: object
    official_final: bool
    bars: pd.DataFrame

def require_finality(request, batch, evidence, as_of):
    """Require explicit trusted-provider evidence, not elapsed time.
    Caller must authenticate and authorize the evidence provider.
    """
    def timestamp(value):
        t = pd.Timestamp(value)
        if pd.isna(t) or t.tzinfo is None:
            raise ValueError("invalid evidence timestamp")
        return t
    if request.interval != "1d" or not len(request.expected):
        raise ValueError("daily request required")
    if not evidence.source.strip() or evidence.official_final is not True:
        raise ValueError("no explicit finality evidence")
    if (evidence.market, evidence.symbol, evidence.adjustment) != (request.market, request.symbol, request.adjustment):
        raise ValueError("evidence identity mismatch")
    confirmed = timestamp(evidence.confirmed_at)
    observed = timestamp(evidence.observed_at)
    fetched = timestamp(batch.fetched_at)
    cutoff = timestamp(as_of)
    if not request.expected[-1] <= confirmed <= observed <= cutoff or not fetched <= cutoff:
        raise ValueError("future or premature evidence")
    cols = ["Open", "High", "Low", "Close"]
    if not evidence.bars.index.equals(request.expected) or not batch.bars.index.equals(request.expected):
        raise ValueError("session mismatch")
    left = batch.bars[cols].astype(float)
    right = evidence.bars[cols].astype(float)
    if not np.isfinite(left.to_numpy()).all() or not np.isfinite(right.to_numpy()).all() or not left.equals(right):
        raise ValueError("OHLC evidence mismatch")
    return confirmed
