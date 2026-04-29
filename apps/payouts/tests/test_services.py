import uuid
from unittest.mock import patch
from django.test import TransactionTestCase
from apps.payouts.models import Merchant, LedgerEntry, Payout, IdempotencyRecord
from apps.payouts.services import get_available_balance_paise, create_payout_request
from apps.payouts.exceptions import InsufficientFunds

class ServicesTestCase(TransactionTestCase):
    def setUp(self):
        self.merchant = Merchant.objects.create(name="Test Merchant")

    def test_get_available_balance_empty(self):
        self.assertEqual(get_available_balance_paise(self.merchant.id), 0)

    def test_get_available_balance_mixed(self):
        # Add credits
        LedgerEntry.objects.create(
            merchant=self.merchant, amount_paise=1000, entry_type=LedgerEntry.EntryType.CREDIT, reference_type='topup'
        )
        LedgerEntry.objects.create(
            merchant=self.merchant, amount_paise=500, entry_type=LedgerEntry.EntryType.CREDIT, reference_type='topup'
        )
        # Add debits
        LedgerEntry.objects.create(
            merchant=self.merchant, amount_paise=300, entry_type=LedgerEntry.EntryType.DEBIT, reference_type='payout'
        )
        
        # Balance should be 1000 + 500 - 300 = 1200
        self.assertEqual(get_available_balance_paise(self.merchant.id), 1200)

    def test_get_available_balance_negative_prevented(self):
        LedgerEntry.objects.create(
            merchant=self.merchant, amount_paise=100, entry_type=LedgerEntry.EntryType.CREDIT, reference_type='topup'
        )
        LedgerEntry.objects.create(
            merchant=self.merchant, amount_paise=200, entry_type=LedgerEntry.EntryType.DEBIT, reference_type='payout'
        )
        # Should return 0 not -100
        self.assertEqual(get_available_balance_paise(self.merchant.id), 0)

    @patch('apps.payouts.services.process_payout.delay')
    def test_create_payout_success(self, mock_delay):
        # Fund merchant
        LedgerEntry.objects.create(
            merchant=self.merchant, amount_paise=1000, entry_type=LedgerEntry.EntryType.CREDIT, reference_type='topup'
        )
        
        key = str(uuid.uuid4())
        payout = create_payout_request(self.merchant.id, 600, key)
        
        self.assertEqual(payout.amount_paise, 600)
        self.assertEqual(payout.status, Payout.Status.PENDING)
        
        # Balance should be 1000 - 600 = 400
        self.assertEqual(get_available_balance_paise(self.merchant.id), 400)
        
        # Idempotency record should be created
        idemp = IdempotencyRecord.objects.get(merchant=self.merchant, key=key)
        self.assertEqual(idemp.payout, payout)
        
        # LedgerEntry debit should be created
        debits = LedgerEntry.objects.filter(merchant=self.merchant, entry_type=LedgerEntry.EntryType.DEBIT)
        self.assertEqual(debits.count(), 1)
        self.assertEqual(debits.first().amount_paise, 600)
        self.assertEqual(debits.first().reference_id, str(payout.id))
        
        # Delay should be called
        mock_delay.assert_called_once_with(payout.id)

    def test_create_payout_insufficient_funds(self):
        # Fund merchant
        LedgerEntry.objects.create(
            merchant=self.merchant, amount_paise=100, entry_type=LedgerEntry.EntryType.CREDIT, reference_type='topup'
        )
        
        key = str(uuid.uuid4())
        with self.assertRaises(InsufficientFunds):
            create_payout_request(self.merchant.id, 200, key)
            
        # Balance should still be 100
        self.assertEqual(get_available_balance_paise(self.merchant.id), 100)
        self.assertEqual(Payout.objects.count(), 0)

    @patch('apps.payouts.services.process_payout.delay')
    def test_create_payout_idempotency(self, mock_delay):
        # Fund merchant
        LedgerEntry.objects.create(
            merchant=self.merchant, amount_paise=1000, entry_type=LedgerEntry.EntryType.CREDIT, reference_type='topup'
        )
        
        key = "idem-key-123"
        payout1 = create_payout_request(self.merchant.id, 300, key)
        
        # Second call with same key
        payout2 = create_payout_request(self.merchant.id, 300, key)
        
        # Should return same payout
        self.assertEqual(payout1.id, payout2.id)
        
        # Balance should only be deducted once: 1000 - 300 = 700
        self.assertEqual(get_available_balance_paise(self.merchant.id), 700)
        self.assertEqual(Payout.objects.count(), 1)
        self.assertEqual(LedgerEntry.objects.filter(entry_type=LedgerEntry.EntryType.DEBIT).count(), 1)
        
        # Delay should be called exactly once
        mock_delay.assert_called_once()

