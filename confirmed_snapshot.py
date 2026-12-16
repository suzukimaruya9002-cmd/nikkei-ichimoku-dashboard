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
