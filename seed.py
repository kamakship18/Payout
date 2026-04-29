import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from apps.payouts.models import Merchant, LedgerEntry
merchant, _ = Merchant.objects.get_or_create(id=1, defaults={"name": "Test Merchant"})
LedgerEntry.objects.create(merchant=merchant, amount_paise=1000000, entry_type=LedgerEntry.EntryType.CREDIT, reference_type='topup')
print(f"Merchant ID: {merchant.id} seeded with 1,000,000 paise (₹10,000)")
