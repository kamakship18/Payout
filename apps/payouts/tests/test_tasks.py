from django.test import TransactionTestCase
from django.utils import timezone
from unittest.mock import patch
from datetime import timedelta

from apps.payouts.models import Merchant, Payout, LedgerEntry
from apps.payouts.tasks import process_payout, sweep_stale_processing_payouts

class TasksTestCase(TransactionTestCase):
    def setUp(self):
        self.merchant = Merchant.objects.create(name="Test Merchant")
        
        # Give merchant some balance
        LedgerEntry.objects.create(
            merchant=self.merchant, amount_paise=1000, entry_type=LedgerEntry.EntryType.CREDIT, reference_type='topup'
        )

    def test_process_payout_success(self):
        payout = Payout.objects.create(merchant=self.merchant, amount_paise=200, status=Payout.Status.PENDING)
        
        with patch.dict('os.environ', {'BANK_SIMULATION_SUCCESS': 'true'}):
            process_payout(payout.id)
            
        payout.refresh_from_db()
        self.assertEqual(payout.status, Payout.Status.COMPLETED)

    def test_process_payout_failure_and_refund(self):
        payout = Payout.objects.create(merchant=self.merchant, amount_paise=300, status=Payout.Status.PENDING)
        
        with patch.dict('os.environ', {'BANK_SIMULATION_SUCCESS': 'false'}):
            process_payout(payout.id)
            
        payout.refresh_from_db()
        self.assertEqual(payout.status, Payout.Status.FAILED)
        
        # Check refund ledger entry
        refunds = LedgerEntry.objects.filter(
            merchant=self.merchant, 
            entry_type=LedgerEntry.EntryType.CREDIT, 
            reference_type='payout_refund',
            reference_id=str(payout.id)
        )
        self.assertEqual(refunds.count(), 1)
        self.assertEqual(refunds.first().amount_paise, 300)

    def test_illegal_transition(self):
        payout = Payout.objects.create(merchant=self.merchant, amount_paise=200, status=Payout.Status.COMPLETED)
        
        # Should exit early and not modify it
        with patch.dict('os.environ', {'BANK_SIMULATION_SUCCESS': 'false'}):
            process_payout(payout.id)
            
        payout.refresh_from_db()
        self.assertEqual(payout.status, Payout.Status.COMPLETED)

    def test_process_payout_resumes_from_processing(self):
        """
        Watchdog re-queues process_payout while status is already processing
        (e.g. prior worker died after taking the row). Task must still complete.
        """
        payout = Payout.objects.create(
            merchant=self.merchant,
            amount_paise=200,
            status=Payout.Status.PROCESSING,
            processing_started_at=timezone.now() - timedelta(seconds=40),
        )
        with patch.dict("os.environ", {"BANK_SIMULATION_SUCCESS": "true"}):
            process_payout(payout.id)
        payout.refresh_from_db()
        self.assertEqual(payout.status, Payout.Status.COMPLETED)

    @patch('apps.payouts.tasks.process_payout.apply_async')
    def test_sweep_stale_processing_retry(self, mock_apply_async):
        past_time = timezone.now() - timedelta(seconds=40)
        payout = Payout.objects.create(
            merchant=self.merchant, 
            amount_paise=150, 
            status=Payout.Status.PROCESSING,
            processing_started_at=past_time,
            retry_count=0
        )
        
        sweep_stale_processing_payouts()
        
        payout.refresh_from_db()
        self.assertEqual(payout.status, Payout.Status.PROCESSING)
        self.assertEqual(payout.retry_count, 1)
        # Should have called apply_async with countdown 2
        mock_apply_async.assert_called_once_with(args=[payout.id], countdown=2)

    def test_sweep_stale_processing_max_retries(self):
        past_time = timezone.now() - timedelta(seconds=40)
        payout = Payout.objects.create(
            merchant=self.merchant, 
            amount_paise=150, 
            status=Payout.Status.PROCESSING,
            processing_started_at=past_time,
            retry_count=3
        )
        
        sweep_stale_processing_payouts()
        
        payout.refresh_from_db()
        self.assertEqual(payout.status, Payout.Status.FAILED)
        
        # Check refund was issued
        refunds = LedgerEntry.objects.filter(reference_type='payout_refund', reference_id=str(payout.id))
        self.assertEqual(refunds.count(), 1)
