"""Explicit provider authorization gate for shadow daily acquisition.
No provider is authorized by default; no network or persistence here.
Policy records must be supplied from trusted private configuration.
"""
from dataclasses import dataclass
from datetime import date
from daily_date_adapter import acquire_confirmed_daily


@dataclass(frozen=True)
class SourceGrant:
    source: str
    market: str
    purpose: str
    terms_reference: str
    valid_until: date
    private_processing: bool = False


def require_grant(grants, source, market, purpose, on_date):
    if not any(
        g.source == source and g.market == market and g.purpose == purpose
        and g.private_processing is True and bool(g.terms_reference.strip())
        and g.valid_until >= on_date
        for g in grants
    ):
        raise PermissionError("provider not authorized for requested use")


def acquire_authorized_daily(request, history, evidence_loader, *, grants,
                             source, evidence_source, timezone, as_of,
                             publication_delay, clock):
    import pandas as pd
    cutoff = pd.Timestamp(as_of)
    if pd.isna(cutoff) or cutoff.tzinfo is None:
        raise ValueError("timezone-aware cutoff required")
    today = cutoff.tz_convert(timezone).date()
    grants = tuple(grants)
    require_grant(grants, source, request.market, "history", today)
    require_grant(grants, evidence_source, request.market, "finality", today)
    evidence = evidence_loader(request)
    if evidence.source != evidence_source:
        raise ValueError("unexpected evidence provider")
    return acquire_confirmed_daily(
        request, history, evidence=evidence, source=source, timezone=timezone,
        as_of=as_of, publication_delay=publication_delay, clock=clock)
