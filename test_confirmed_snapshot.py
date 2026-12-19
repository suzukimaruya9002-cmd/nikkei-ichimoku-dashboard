import tempfile
import unittest
import pandas as pd
from data_platform import Request
from finality_validator import FinalityEvidence
from confirmed_snapshot import acquire_and_store
from snapshot_store import SnapshotStore, ConfirmedStore

class ConfirmedSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = SnapshotStore(self.tmp.name)
        self.expected = pd.DatetimeIndex(["2026-12-14 06:30"], tz="UTC")
        self.request = Request("JP", "^N225", "1d", self.expected, "raw")
        self.now = pd.Timestamp("2026-12-14 07:00", tz="UTC")
        self.raw = pd.DataFrame({"Open":[100.], "High":[110.], "Low":[90.], "Close":[105.]}, index=pd.DatetimeIndex(["2026-12-14"], tz="Asia/Tokyo"))

    def acquire(self, official=True, close=105., observed=None, strict=None):
        bars = self.raw.copy()
        bars.index = self.expected
        bars["Close"] = close
        evidence = FinalityEvidence("synthetic-authority", "JP", "^N225", "raw",
            self.expected[0] + pd.Timedelta("20min"),
            self.now if observed is None else observed, official, bars)
        return acquire_and_store(self.request, lambda *a, **k: self.raw,
            store=self.store, evidence=evidence, source="synthetic",
            timezone="Asia/Tokyo", as_of=self.now, publication_delay="15min",
            clock=lambda: self.now, require_confirmed_store=(isinstance(self.store, ConfirmedStore) if strict is None else strict))

    def test_strict_rejects_legacy_store(self):
        self.store = SnapshotStore(self.tmp.name)
        with self.assertRaisesRegex(TypeError, 'confirmed storage required'):
            self.acquire(strict=True)
        self.assertIsNone(self.store.read(self.request, self.now))

    def test_roundtrip_reopen_and_idempotence(self):
        batch, inserted = self.acquire()
        self.assertTrue(inserted)
        reopened = SnapshotStore(self.tmp.name).read(self.request, self.now)
        pd.testing.assert_frame_equal(batch.bars, reopened.bars)
        self.assertEqual(batch.source, reopened.source)
        self.assertEqual(batch.finalized_at, reopened.finalized_at)
        self.assertEqual(batch.fetched_at, reopened.fetched_at)
        self.assertFalse(self.acquire()[1])

    def test_unconfirmed_not_saved(self):
        with self.assertRaises(ValueError):
            self.acquire(official=False)
        self.assertIsNone(self.store.read(self.request, self.now))

    def test_disagreement_preserves_previous(self):
        batch, _ = self.acquire()
        self.now += pd.Timedelta("1min")
        with self.assertRaises(ValueError):
            self.acquire(close=106.)
        pd.testing.assert_frame_equal(batch.bars, self.store.read(self.request, self.now).bars)

    def test_future_read_and_evidence_rejected(self):
        with self.assertRaises(ValueError):
            self.acquire(observed=self.now + pd.Timedelta("1min"))
        self.assertIsNone(self.store.read(self.request, self.now))
        self.acquire()
        self.assertIsNone(self.store.read(self.request, self.now - pd.Timedelta("1ns")))

class StrictConfirmedSnapshotTests(ConfirmedSnapshotTests):
    def setUp(self):
        super().setUp()
        self.store = ConfirmedStore(self.tmp.name)

    def test_roundtrip_reopen_and_idempotence(self):
        batch, inserted = self.acquire()
        self.assertTrue(inserted)
        reopened, evidence = ConfirmedStore(self.tmp.name).read_confirmed(self.request, self.now)
        pd.testing.assert_frame_equal(batch.bars, reopened.bars)
        self.assertEqual(evidence.source, "synthetic-authority")
        self.assertEqual(pd.Timestamp(evidence.observed_at), self.now)
        self.assertIsNone(self.store.read(self.request, self.now))
        self.assertFalse(self.acquire()[1])

    def test_disagreement_preserves_previous(self):
        batch, _ = self.acquire()
        self.now += pd.Timedelta("1min")
        with self.assertRaises(ValueError):
            self.acquire(close=106.)
        pd.testing.assert_frame_equal(batch.bars, self.store.read_confirmed(self.request, self.now)[0].bars)

    def test_unconfirmed_not_saved(self):
        with self.assertRaises(ValueError):
            self.acquire(official=False)
        self.assertIsNone(self.store.read_confirmed(self.request, self.now))

    def test_future_read_and_evidence_rejected(self):
        with self.assertRaises(ValueError):
            self.acquire(observed=self.now + pd.Timedelta("1min"))
        self.assertIsNone(self.store.read_confirmed(self.request, self.now))
        self.acquire()
        self.assertIsNone(self.store.read_confirmed(self.request, self.now - pd.Timedelta("1ns")))

    def test_two_matching_provisional_sources_do_not_override_authority(self):
        # Synthetic prices: agreement between mirrors is not finality.
        self.store = ConfirmedStore(self.tmp.name)
        official = self.raw.copy()
        official.index = self.expected
        official["High"] = 115.
        official["Close"] = 112.
        evidence = FinalityEvidence("synthetic-authority", "JP", "^N225", "raw",
            self.expected[0] + pd.Timedelta("20min"), self.now, True, official)
        for source in ("mirror-a", "mirror-b"):
            with self.assertRaisesRegex(ValueError, "OHLC evidence mismatch"):
                acquire_and_store(self.request, lambda *a, **k: self.raw,
                    store=self.store, evidence=evidence, source=source,
                    timezone="Asia/Tokyo", as_of=self.now, publication_delay="15min",
                    clock=lambda: self.now)
        self.assertIsNone(self.store.read_confirmed(self.request, self.now))
        corrected = official.copy()
        corrected.index = self.raw.index
        batch, inserted = acquire_and_store(self.request, lambda *a, **k: corrected,
            store=self.store, evidence=evidence, source="authorized-corrected",
            timezone="Asia/Tokyo", as_of=self.now, publication_delay="15min",
            clock=lambda: self.now)
        self.assertTrue(inserted)
        self.assertEqual(batch.bars["Close"].iloc[0], 112.)

    def test_ordinary_history_is_not_confirmed(self):
        batch, _ = self.acquire()
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        store = ConfirmedStore(other.name)
        store.save(self.request, batch)
        self.assertIsNone(store.read_confirmed(self.request, self.now))

class AuthorizedSnapshotTests(StrictConfirmedSnapshotTests):
    def test_authorized_roundtrip_and_denial(self):
        from confirmed_snapshot import acquire_authorized_and_store
        from source_policy import SourceGrant
        from unittest.mock import Mock
        bars = self.raw.copy()
        bars.index = self.expected
        evidence = FinalityEvidence("synthetic-authority", "JP", "^N225", "raw",
            self.expected[0] + pd.Timedelta("20min"), self.now, True, bars)
        loader = Mock(return_value=evidence)
        history = Mock(return_value=self.raw)
        def run(grants):
            return acquire_authorized_and_store(self.request, history, loader,
                store=self.store, grants=grants, source="synthetic",
                evidence_source="synthetic-authority", timezone="Asia/Tokyo",
                as_of=self.now, publication_delay="15min", clock=lambda: self.now)
        with self.assertRaises(PermissionError):
            run([])
        loader.assert_not_called()
        history.assert_not_called()
        self.assertIsNone(self.store.read_confirmed(self.request, self.now))
        grants = [SourceGrant(src, "JP", purpose, "synthetic terms",
                   self.now.date(), True) for src, purpose in
                  [("synthetic", "history"), ("synthetic-authority", "finality")]]
        batch, inserted = run(grants)
        self.assertTrue(inserted)
        pd.testing.assert_frame_equal(batch.bars,
            ConfirmedStore(self.tmp.name).read_confirmed(self.request, self.now)[0].bars)


    def test_backfill_preserves_existing_and_reports_missing(self):
        from confirmed_snapshot import fill_confirmed_daily
        from source_policy import SourceGrant
        from unittest.mock import Mock
        from dataclasses import replace
        self.acquire()
        self.now += pd.Timedelta(days=1)
        request = replace(self.request, expected=self.expected.append(
            self.expected + pd.Timedelta(days=1)))
        history = Mock(side_effect=ValueError("missing close"))
        def evidence(req):
            bars = self.raw.copy()
            bars.index = req.expected
            return FinalityEvidence("synthetic-authority", "JP", "^N225", "raw",
                req.expected[0] + pd.Timedelta("20min"), self.now, True, bars)
        grants = [SourceGrant(src, "JP", purpose, "synthetic terms",
                   self.now.date(), True) for src, purpose in
                  [("synthetic", "history"), ("synthetic-authority", "finality")]]
        records, failures = fill_confirmed_daily(request, history, evidence,
            store=self.store, grants=grants, source="synthetic",
            evidence_source="synthetic-authority", timezone="Asia/Tokyo",
            as_of=self.now, publication_delay="15min", clock=lambda: self.now)
        self.assertEqual(list(records), [request.expected[0]])
        self.assertEqual(failures, {request.expected[1]: "ValueError"})
        history.assert_called_once()
        self.assertEqual(history.call_args.kwargs["start"], "2026-12-15")
        self.assertIsNotNone(self.store.read_confirmed(self.request, self.now))


    def test_backfill_success_then_reuses_both_days(self):
        from confirmed_snapshot import fill_confirmed_daily
        from source_policy import SourceGrant
        from unittest.mock import Mock
        from dataclasses import replace
        self.acquire()
        self.now += pd.Timedelta(days=1)
        request = replace(self.request, expected=self.expected.append(
            self.expected + pd.Timedelta(days=1)))
        raw = self.raw.copy()
        raw.index = raw.index + pd.Timedelta(days=1)
        history = Mock(return_value=raw)
        def evidence(req):
            bars = raw.copy()
            bars.index = req.expected
            return FinalityEvidence("synthetic-authority", "JP", "^N225", "raw",
                req.expected[0] + pd.Timedelta("20min"), self.now, True, bars)
        grants = [SourceGrant(src, "JP", purpose, "synthetic terms",
                   self.now.date(), True) for src, purpose in
                  [("synthetic", "history"), ("synthetic-authority", "finality")]]
        def run(store):
            return fill_confirmed_daily(request, history, evidence,
                store=store, grants=grants, source="synthetic",
                evidence_source="synthetic-authority", timezone="Asia/Tokyo",
                as_of=self.now, publication_delay="15min", clock=lambda: self.now)
        records, failures = run(self.store)
        self.assertEqual(failures, {})
        self.assertEqual(list(records), list(request.expected))
        history.assert_called_once()
        self.assertEqual(history.call_args.kwargs["start"], "2026-12-15")
        history.reset_mock()
        recovered, failures = run(ConfirmedStore(self.tmp.name))
        self.assertEqual(failures, {})
        history.assert_not_called()
        for day in request.expected:
            pd.testing.assert_frame_equal(records[day][0].bars, recovered[day][0].bars)
            self.assertEqual(records[day][0].source, recovered[day][0].source)


    def test_covering_confirmed_snapshot_preserves_evidence_and_cutoff(self):
        from dataclasses import replace
        from data_platform import Batch
        dates = self.expected.append(self.expected + pd.Timedelta(days=1))
        request = replace(self.request, expected=dates)
        now = self.now + pd.Timedelta(days=1)
        bars = pd.concat([self.raw, self.raw], ignore_index=True)
        bars.index = dates
        confirmed = dates[-1] + pd.Timedelta("20min")
        batch = Batch(bars, "synthetic", now, confirmed, "raw")
        evidence = FinalityEvidence("synthetic-authority", "JP", "^N225",
            "raw", confirmed, now, True, bars.copy())
        self.store.save_confirmed(request, batch, evidence, now)
        store = ConfirmedStore(self.tmp.name)
        self.assertIsNone(store.read_confirmed(self.request, now - pd.Timedelta("1ns")))
        recovered, proof = store.read_confirmed(self.request, now)
        pd.testing.assert_frame_equal(recovered.bars, bars.iloc[:1])
        pd.testing.assert_frame_equal(proof.bars, bars.iloc[:1])
        self.assertEqual(recovered.finalized_at, confirmed)
        self.assertEqual(recovered.fetched_at, now)
        self.assertEqual(pd.Timestamp(proof.observed_at), now)
        self.assertEqual(proof.source, evidence.source)
        self.assertIsNone(store.read_confirmed(replace(self.request, symbol="other"), now))
        self.assertIsNone(store.read_confirmed(replace(self.request, adjustment="adjusted"), now))



    def test_authorized_fallback_and_reuse(self):
        from confirmed_snapshot import acquire_with_fallback
        from source_policy import SourceGrant
        from unittest.mock import Mock
        bars = self.raw.copy()
        bars.index = self.expected
        evidence = FinalityEvidence("synthetic-authority", "JP", "^N225", "raw",
            self.expected[0] + pd.Timedelta("20min"), self.now, True, bars)
        denied = Mock()
        bad = Mock(side_effect=OSError("synthetic outage"))
        good = Mock(return_value=self.raw)
        loader = Mock(return_value=evidence)
        grants = [SourceGrant(src, "JP", purpose, "synthetic terms",
                   self.now.date(), True) for src, purpose in
                  [("bad", "history"), ("good", "history"),
                   ("synthetic-authority", "finality")]]
        providers = [(src, fn, "synthetic-authority", loader)
                     for src, fn in [("denied", denied), ("bad", bad), ("good", good)]]
        def run(store):
            return acquire_with_fallback(self.request, providers, store=store,
                grants=grants, timezone="Asia/Tokyo", as_of=self.now,
                publication_delay="15min", clock=lambda: self.now)
        record, attempts = run(self.store)
        self.assertEqual([a[2] for a in attempts],
                         ["PermissionError", "OSError", "success"])
        self.assertEqual(record[0].source, "good")
        denied.assert_not_called()
        bad.assert_called_once()
        good.assert_called_once()
        record, attempts = run(ConfirmedStore(self.tmp.name))
        self.assertEqual(attempts, [])
        self.assertEqual(record[0].source, "good")
        good.assert_called_once()


    def test_backfill_fallback_preserves_existing_and_reuses(self):
        from confirmed_snapshot import fill_confirmed_daily
        from source_policy import SourceGrant
        from unittest.mock import Mock
        from dataclasses import replace
        self.acquire()
        self.now += pd.Timedelta(days=1)
        request = replace(self.request, expected=self.expected.append(
            self.expected + pd.Timedelta(days=1)))
        raw = self.raw.copy()
        raw.index = raw.index + pd.Timedelta(days=1)
        bad = Mock(side_effect=OSError("synthetic outage"))
        good = Mock(return_value=raw)
        def evidence(req):
            bars = raw.copy()
            bars.index = req.expected
            return FinalityEvidence("synthetic-authority", "JP", "^N225", "raw",
                req.expected[0] + pd.Timedelta("20min"), self.now, True, bars)
        grants = [SourceGrant(src, "JP", purpose, "synthetic terms",
                   self.now.date(), True) for src, purpose in
                  [("bad", "history"), ("good", "history"),
                   ("synthetic-authority", "finality")]]
        def run(store, providers):
            return fill_confirmed_daily(request, bad, evidence, store=store,
                grants=iter(grants), source="bad", evidence_source="synthetic-authority",
                timezone="Asia/Tokyo", as_of=self.now, publication_delay="15min",
                clock=lambda: self.now, providers=iter(providers))
        first = ("bad", bad, "synthetic-authority", evidence)
        second = ("good", good, "synthetic-authority", evidence)
        records, failures = run(self.store, [first])
        self.assertEqual(list(records), [request.expected[0]])
        self.assertEqual(failures[request.expected[1]], (("bad", "synthetic-authority", "OSError"),))
        records, failures = run(self.store, [first, second])
        self.assertEqual(failures, {})
        self.assertEqual(list(records), list(request.expected))
        self.assertEqual(records[request.expected[1]][0].source, "good")
        self.assertEqual(bad.call_count, 2)
        good.assert_called_once()
        recovered, failures = run(ConfirmedStore(self.tmp.name), [first, second])
        self.assertEqual(failures, {})
        self.assertEqual(list(recovered), list(request.expected))
        self.assertEqual(bad.call_count, 2)
        good.assert_called_once()



    def test_cross_process_confirmed_reuse(self):
        import subprocess
        import sys
        from pathlib import Path
        script = """
import sys
from unittest.mock import Mock
import pandas as pd
from test_confirmed_snapshot import AuthorizedSnapshotTests
from snapshot_store import ConfirmedStore
from confirmed_snapshot import acquire_with_fallback
from source_policy import SourceGrant
case = AuthorizedSnapshotTests()
case.setUp()
try:
    case.store = ConfirmedStore(sys.argv[1])
    if sys.argv[2] == "write":
        case.acquire()
    else:
        history = Mock(side_effect=AssertionError("unexpected history call"))
        evidence = Mock(side_effect=AssertionError("unexpected evidence call"))
        grants = [SourceGrant(src, "JP", purpose, "synthetic terms",
                  case.now.date(), True) for src, purpose in
                  [("synthetic", "history"), ("synthetic-authority", "finality")]]
        record, attempts = acquire_with_fallback(case.request,
            [("synthetic", history, "synthetic-authority", evidence)],
            store=case.store, grants=grants, timezone="Asia/Tokyo",
            as_of=case.now, publication_delay="15min", clock=lambda: case.now)
        case.assertEqual(attempts, [])
        history.assert_not_called()
        evidence.assert_not_called()
        batch, proof = record
        expected = case.raw.copy()
        expected.index = case.expected
        pd.testing.assert_frame_equal(batch.bars, expected, check_freq=False)
        case.assertEqual(batch.source, "synthetic")
        case.assertEqual(batch.fetched_at, case.now)
        case.assertEqual(batch.finalized_at, case.expected[0] + pd.Timedelta("20min"))
        case.assertEqual(proof.source, "synthetic-authority")
        case.assertEqual(pd.Timestamp(proof.observed_at), case.now)
        pd.testing.assert_frame_equal(proof.bars, expected, check_freq=False)
finally:
    case.doCleanups()
"""
        for mode in ("write", "read"):
            result = subprocess.run(
                [sys.executable, "-c", script, self.tmp.name, mode],
                cwd=Path(__file__).resolve().parent, capture_output=True,
                text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


    def test_cross_process_authorized_reuse(self):
        import subprocess
        import sys
        from pathlib import Path
        script = """
import sys
from unittest.mock import Mock
import pandas as pd
from test_confirmed_snapshot import AuthorizedSnapshotTests
from snapshot_store import ConfirmedStore
from confirmed_snapshot import acquire_with_fallback, acquire_authorized_and_store
from source_policy import SourceGrant
case = AuthorizedSnapshotTests()
case.setUp()
try:
    case.store = ConfirmedStore(sys.argv[1])
    if sys.argv[2] == "write":
        from finality_validator import FinalityEvidence
        bars = case.raw.copy()
        bars.index = case.expected
        proof = FinalityEvidence("synthetic-authority", "JP", "^N225", "raw",
            case.expected[0] + pd.Timedelta("20min"), case.now, True, bars)
        history = Mock(return_value=case.raw)
        evidence = Mock(return_value=proof)
        def run(grants):
            return acquire_authorized_and_store(case.request, history, evidence,
                store=case.store, grants=grants, source="synthetic",
                evidence_source="synthetic-authority", timezone="Asia/Tokyo",
                as_of=case.now, publication_delay="15min", clock=lambda: case.now)
        with case.assertRaises(PermissionError):
            run([])
        history.assert_not_called()
        evidence.assert_not_called()
        case.assertIsNone(case.store.read_confirmed(case.request, case.now))
        grants = [SourceGrant(src, "JP", purpose, "synthetic terms",
                  case.now.date(), True) for src, purpose in
                  [("synthetic", "history"), ("synthetic-authority", "finality")]]
        batch, inserted = run(grants)
        case.assertTrue(inserted)
        history.assert_called_once()
        evidence.assert_called_once()
    else:
        history = Mock(side_effect=AssertionError("unexpected history call"))
        evidence = Mock(side_effect=AssertionError("unexpected evidence call"))
        grants = [SourceGrant(src, "JP", purpose, "synthetic terms",
                  case.now.date(), True) for src, purpose in
                  [("synthetic", "history"), ("synthetic-authority", "finality")]]
        record, attempts = acquire_with_fallback(case.request,
            [("synthetic", history, "synthetic-authority", evidence)],
            store=case.store, grants=grants, timezone="Asia/Tokyo",
            as_of=case.now, publication_delay="15min", clock=lambda: case.now)
        case.assertEqual(attempts, [])
        history.assert_not_called()
        evidence.assert_not_called()
        batch, proof = record
        expected = case.raw.copy()
        expected.index = case.expected
        pd.testing.assert_frame_equal(batch.bars, expected, check_freq=False)
        case.assertEqual(batch.source, "synthetic")
        case.assertEqual(batch.fetched_at, case.now)
        case.assertEqual(batch.finalized_at, case.expected[0] + pd.Timedelta("20min"))
        case.assertEqual(proof.source, "synthetic-authority")
        case.assertEqual(pd.Timestamp(proof.observed_at), case.now)
        pd.testing.assert_frame_equal(proof.bars, expected, check_freq=False)
finally:
    case.doCleanups()
"""
        for mode in ("write", "read"):
            result = subprocess.run(
                [sys.executable, "-c", script, self.tmp.name, mode],
                cwd=Path(__file__).resolve().parent, capture_output=True,
                text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
