from django.test import TransactionTestCase, Client
from django.urls import reverse
from unittest.mock import patch
import json

from apps.payouts.models import Merchant, LedgerEntry, Payout, IdempotencyRecord

class APITestCase(TransactionTestCase):
    def setUp(self):
        self.client = Client()
        self.merchant = Merchant.objects.create(name="API Merchant")
        LedgerEntry.objects.create(
            merchant=self.merchant, amount_paise=5000, entry_type=LedgerEntry.EntryType.CREDIT, reference_type='topup'
        )

    def test_get_balance(self):
        url = reverse('balance') + f"?merchant_id={self.merchant.id}"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["available_paise"], 5000)
        self.assertIn("held_paise", data)

    @patch('apps.payouts.services.process_payout.delay')
    def test_create_payout_idempotency_api(self, mock_delay):
        url = reverse('payout-list-create')
        data = {
            "merchant_id": self.merchant.id,
            "amount_paise": 1000
        }
        headers = {
            "HTTP_IDEMPOTENCY_KEY": "test-key-api-123",
            "content_type": "application/json"
        }
        
        # First request
        response1 = self.client.post(url, data=json.dumps(data), **headers)
        self.assertEqual(response1.status_code, 201)
        resp1_json = response1.json()
        
        # Second request with same idempotency key
        response2 = self.client.post(url, data=json.dumps(data), **headers)
        self.assertEqual(response2.status_code, 201)
        resp2_json = response2.json()
        
        # Response should be exactly identical
        self.assertEqual(resp1_json, resp2_json)
        
        # Only one payout created
        self.assertEqual(Payout.objects.count(), 1)
        self.assertEqual(IdempotencyRecord.objects.count(), 1)
        
        # Balance should be deducted once
        balance_url = reverse('balance') + f"?merchant_id={self.merchant.id}"
        balance_resp = self.client.get(balance_url)
        self.assertEqual(balance_resp.json()["available_paise"], 4000)
