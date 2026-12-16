"""Offline authorization tests; no market data or network."""
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock, patch
from source_policy import SourceGrant, acquire_authorized_daily

class SourcePolicyTests(unittest.TestCase):
    def setUp(self):
        self.history = Mock()
        self.evidence = Mock(return_value=SimpleNamespace(source="official"))
        self.request = SimpleNamespace(market="JP")
        self.grants = [
            SourceGrant("feed", "JP", "history", "synthetic terms", date(2030,1,1), True),
            SourceGrant("official", "JP", "finality", "synthetic terms", date(2030,1,1), True),
        ]
    def acquire(self, grants, clock=None):
        return acquire_authorized_daily(self.request, self.history, self.evidence,
            grants=grants, source="feed", evidence_source="official",
            timezone="Asia/Tokyo", as_of="2026-12-16T17:00:00+09:00",
            publication_delay="30min", clock=clock or Mock(return_value="2026-12-17T00:57:00+09:00"))
    def test_missing_grants_block_both_callbacks(self):
        for grants in ([], self.grants[:1], self.grants[1:]):
            with self.subTest(grants=grants):
                with self.assertRaises(PermissionError):
                    self.acquire(grants)
                self.history.assert_not_called()
                self.evidence.assert_not_called()
    def test_invalid_grants_block_callbacks(self):
        for grant in (
            SourceGrant("feed","US","history","terms",date(2030,1,1),True),
            SourceGrant("feed","JP","history","terms",date(2026,12,15),True),
            SourceGrant("feed","JP","history"," ",date(2030,1,1),True),
            SourceGrant("feed","JP","history","terms",date(2030,1,1),False),
        ):
            with self.subTest(grant=grant):
                with self.assertRaises(PermissionError):
                    self.acquire([grant,self.grants[1]])
                self.history.assert_not_called()
                self.evidence.assert_not_called()
    def test_expired_at_actual_acquisition_blocks_callbacks(self):
        grant = SourceGrant("feed", "JP", "history", "terms", date(2026,12,16), True)
        with self.assertRaises(PermissionError):
            self.acquire([grant, self.grants[1]])
        self.history.assert_not_called()
        self.evidence.assert_not_called()

    def test_wrong_evidence_source_blocks_history(self):
        self.evidence.return_value = SimpleNamespace(source="other")
        with self.assertRaises(ValueError):
            self.acquire(self.grants)
        self.history.assert_not_called()
    def test_authorized_path_delegates(self):
        with patch("source_policy.acquire_confirmed_daily") as adapter:
            self.assertIs(self.acquire(self.grants), adapter.return_value)
            adapter.assert_called_once()
            self.evidence.assert_called_once_with(self.request)

if __name__ == "__main__":
    unittest.main()
