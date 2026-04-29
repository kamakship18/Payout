import threading
from django.test import TransactionTestCase
from apps.payouts.models import Merchant, LedgerEntry, Payout
from apps.payouts.services import create_payout_request, get_available_balance_paise
from apps.payouts.exceptions import InsufficientFunds


class ConcurrencyTestCase(TransactionTestCase):
    """
    Two simultaneous POST payout requests for the same merchant where the
    sum of amounts exceeds the balance.  Only one must win (or both fail),
    and the DB ledger balance must NEVER go negative.
    """

    def setUp(self):
        self.merchant = Merchant.objects.create(name="Concurrent Merchant")
        # Seed exactly 1000 paise
        LedgerEntry.objects.create(
            merchant=self.merchant,
            amount_paise=1000,
            entry_type=LedgerEntry.EntryType.CREDIT,
            reference_type="topup",
        )

    def _payout_worker(self, amount_paise, key, results, idx):
        """Thread target — stores True on success, False on InsufficientFunds."""
        from unittest.mock import patch
        from django.db import connection

        try:
            with patch("apps.payouts.services.process_payout.delay"):
                create_payout_request(self.merchant.id, amount_paise, key)
            results[idx] = True
        except InsufficientFunds:
            results[idx] = False
        finally:
            connection.close()

    def test_concurrent_payouts_no_negative_balance(self):
        """
        Both threads try to spend 700 paise (total 1400) against a 1000-paise balance.
        Exactly one must succeed and one must fail.
        """
        results = [None, None]
        t1 = threading.Thread(target=self._payout_worker, args=(700, "key-t1", results, 0))
        t2 = threading.Thread(target=self._payout_worker, args=(700, "key-t2", results, 1))

        t1.start()
        t2.start()
        t1.join()
        t2.join()

        # Exactly one should succeed
        successes = results.count(True)
        self.assertEqual(successes, 1, f"Expected exactly 1 success, got results={results}")

        # Balance must never be negative
        balance = get_available_balance_paise(self.merchant.id)
        self.assertGreaterEqual(balance, 0, "Balance went negative — concurrency bug!")

        # Balance = 1000 - 700 = 300 (one debit only)
        self.assertEqual(balance, 300)

        # Exactly one Payout row
        self.assertEqual(Payout.objects.count(), 1)

        # Exactly one debit LedgerEntry
        debits = LedgerEntry.objects.filter(entry_type=LedgerEntry.EntryType.DEBIT)
        self.assertEqual(debits.count(), 1)

    def test_concurrent_equal_amounts_both_could_fit_but_only_sum_fits(self):
        """
        Two threads each try 600 paise (total 1200) against 1000-paise balance.
        Again exactly one must succeed.
        """
        results = [None, None]
        t1 = threading.Thread(target=self._payout_worker, args=(600, "key-c1", results, 0))
        t2 = threading.Thread(target=self._payout_worker, args=(600, "key-c2", results, 1))

        t1.start()
        t2.start()
        t1.join()
        t2.join()

        successes = results.count(True)
        self.assertEqual(successes, 1, f"Expected exactly 1 success, got results={results}")

        balance = get_available_balance_paise(self.merchant.id)
        self.assertGreaterEqual(balance, 0)
        self.assertEqual(balance, 400)  # 1000 - 600
        self.assertEqual(Payout.objects.count(), 1)
