"""Shadow-only confirmed daily persistence; caller supplies authorized providers."""
from daily_date_adapter import acquire_confirmed_daily

def acquire_and_store(request, history, *, store, evidence, source, timezone,
                      as_of, publication_delay, clock, require_confirmed_store=True):
    """Reject invalid evidence before touching storage; return persisted readback."""
    if require_confirmed_store and not all(callable(getattr(store, name, None)) for name in ('save_confirmed', 'read_confirmed')):
        raise TypeError('confirmed storage required')
    batch = acquire_confirmed_daily(
        request, history, evidence=evidence, source=source, timezone=timezone,
        as_of=as_of, publication_delay=publication_delay, clock=clock)
    return _persist(request, batch, evidence, store, as_of)


def _persist(request, batch, evidence, store, as_of):
    if hasattr(store, 'save_confirmed'):
        inserted = store.save_confirmed(request, batch, evidence, as_of)
        record = store.read_confirmed(request, as_of)
        recovered = None if record is None else record[0]
    else:
        inserted = store.save(request, batch)
        recovered = store.read(request, as_of)
    if recovered is None or recovered.fetched_at != batch.fetched_at or recovered.source != batch.source or recovered.finalized_at != batch.finalized_at or not recovered.bars.equals(batch.bars):
        raise RuntimeError("confirmed snapshot readback mismatch")
    return recovered, inserted


def acquire_authorized_and_store(request, history, evidence_loader, *, store,
                                 grants, source, evidence_source, timezone,
                                 as_of, publication_delay, clock):
    """Shadow entry point: authorize both providers before acquisition."""
    from source_policy import acquire_authorized_daily
    if not all(callable(getattr(store, name, None)) for name in
               ('save_confirmed', 'read_confirmed')):
        raise TypeError('confirmed storage required')
    loaded = []
    def capture(req):
        evidence = evidence_loader(req)
        loaded.append(evidence)
        return evidence
    batch = acquire_authorized_daily(
        request, history, capture, grants=grants, source=source,
        evidence_source=evidence_source, timezone=timezone, as_of=as_of,
        publication_delay=publication_delay, clock=clock)
    return _persist(request, batch, loaded[0], store, as_of)


def fill_confirmed_daily(request, history, evidence_loader, *, store, grants,
                         source, evidence_source, timezone, as_of,
                         publication_delay, clock, providers=None):
    """Shadow backfill: retain individual evidence and provenance, never splice batches.

    Returns (records, failures) keyed by session close. Missing sessions remain
    explicit; callers must not treat partial coverage as a complete series.
    """
    from dataclasses import replace
    import pandas as pd
    expected = request.expected
    if (request.interval != "1d" or not isinstance(expected, pd.DatetimeIndex)
            or expected.tz is None or expected.hasnans or not len(expected)
            or not expected.is_unique or not expected.is_monotonic_increasing):
        raise ValueError("invalid daily request")
    now = pd.Timestamp(as_of)
    delay = pd.Timedelta(publication_delay)
    if (pd.isna(now) or now.tzinfo is None or pd.isna(delay)
            or delay < pd.Timedelta(0) or expected[-1] + delay > now):
        raise ValueError("invalid or unpublished session")
    records, failures = {}, {}
    if providers is not None:
        providers = tuple(providers)
    grants = tuple(grants)
    for i, session in enumerate(expected):
        single = replace(request, expected=expected[i:i+1])
        existing = store.read_confirmed(single, now)
        if existing is not None:
            records[session] = existing
            continue
        try:
            if providers is not None:
                record, attempts = acquire_with_fallback(single, providers,
                    store=store, grants=grants, timezone=timezone, as_of=now,
                    publication_delay=delay, clock=clock)
                if record is None:
                    failures[session] = tuple(attempts)
                else:
                    records[session] = record
                continue
            acquire_authorized_and_store(single, history, evidence_loader,
                store=store, grants=grants, source=source,
                evidence_source=evidence_source, timezone=timezone,
                as_of=now, publication_delay=delay, clock=clock)
            record = store.read_confirmed(single, now)
            if record is None:
                raise RuntimeError("missing confirmed readback")
            records[session] = record
        except (ValueError, PermissionError, RuntimeError, OSError) as exc:
            failures[session] = type(exc).__name__
    return records, failures


def acquire_with_fallback(request, providers, *, store, grants, timezone,
                          as_of, publication_delay, clock):
    """Try authorized provider pairs in order; storage failures are not retried.

    providers: iterable of (source, history, evidence_source, evidence_loader).
    Returns (record, attempts); record is None when every acquisition fails.
    """
    from source_policy import acquire_authorized_daily
    if not all(callable(getattr(store, name, None)) for name in
               ('save_confirmed', 'read_confirmed')):
        raise TypeError('confirmed storage required')
    existing = store.read_confirmed(request, as_of)
    if existing is not None:
        return existing, []
    grants = tuple(grants)
    attempts = []
    for source, history, evidence_source, evidence_loader in providers:
        loaded = []
        def capture(req):
            evidence = evidence_loader(req)
            loaded.append(evidence)
            return evidence
        try:
            batch = acquire_authorized_daily(
                request, history, capture, grants=grants, source=source,
                evidence_source=evidence_source, timezone=timezone,
                as_of=as_of, publication_delay=publication_delay, clock=clock)
        except (ValueError, PermissionError, RuntimeError, OSError) as exc:
            attempts.append((source, evidence_source, type(exc).__name__))
            continue
        # Persistence errors must surface, not trigger another network request.
        _persist(request, batch, loaded[0], store, as_of)
        record = store.read_confirmed(request, as_of)
        if record is None:
            raise RuntimeError('missing confirmed readback')
        attempts.append((source, evidence_source, 'success'))
        return record, attempts
    return None, attempts
