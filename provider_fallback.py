"""Shadow-only fallback; callers must supply explicitly approved providers."""
from dataclasses import dataclass
import pandas as pd
from data_platform import acquire

@dataclass(frozen=True)
class ApprovedProvider:
    source: str
    provider: object
    scopes: frozenset
    permission_reference: str

class AcquisitionFailed(RuntimeError):
    def __init__(self, attempts):
        self.attempts = tuple(attempts)
        super().__init__("No approved provider returned valid data")

def acquire_approved(request, providers, as_of):
    now = pd.Timestamp(as_of)
    if pd.isna(now) or now.tzinfo is None:
        raise ValueError("invalid as_of")
    attempts = []
    scope = (request.market, request.interval)
    for entry in providers:
        if not entry.source or not entry.permission_reference.strip() or scope not in entry.scopes:
            continue
        try:
            batch = acquire(request, entry.provider)
            if batch.source != entry.source:
                raise ValueError("source mismatch")
            if batch.fetched_at > now:
                raise ValueError("future acquisition")
        except Exception as exc:
            # Do not log provider exception messages: they may contain credentials.
            attempts.append((entry.source, type(exc).__name__))
            continue
        return batch, tuple(attempts)
    raise AcquisitionFailed(attempts)
