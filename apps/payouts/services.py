from django.db import transaction
from django.db.models import Sum, Case, When, F, BigIntegerField

from apps.payouts.models import Merchant, LedgerEntry, Payout, IdempotencyRecord
from apps.payouts.exceptions import InsufficientFunds
from apps.payouts.tasks import process_payout

def get_available_balance_paise(merchant_id: int) -> int:
    """
    Available balance = SUM(credits) - SUM(debits).
    The ledger debit is posted at payout creation time, so debits already
    include pending/processing amounts. Returns an integer >= 0.
    """
    aggregate = LedgerEntry.objects.filter(merchant_id=merchant_id).aggregate(
        total_credit=Sum(
            Case(
                When(entry_type=LedgerEntry.EntryType.CREDIT, then=F('amount_paise')),
                default=0,
                output_field=BigIntegerField(),
            )
        ),
        total_debit=Sum(
            Case(
                When(entry_type=LedgerEntry.EntryType.DEBIT, then=F('amount_paise')),
                default=0,
                output_field=BigIntegerField(),
            )
        ),
    )

    total_credit = aggregate['total_credit'] or 0
    total_debit = aggregate['total_debit'] or 0
    return max(0, total_credit - total_debit)


def get_held_balance_paise(merchant_id: int) -> int:
    """
    Held balance = sum of amounts for payouts in pending or processing state.
    These are debits that may still be refunded (if payout fails).
    """
    result = Payout.objects.filter(
        merchant_id=merchant_id,
        status__in=[Payout.Status.PENDING, Payout.Status.PROCESSING],
    ).aggregate(held=Sum("amount_paise"))
    return result["held"] or 0

def create_payout_request(merchant_id: int, amount_paise: int, idempotency_key: str) -> Payout:
    """
    Creates a payout request safely using merchant-level locking and idempotency checks.
    """
    if amount_paise <= 0:
        raise ValueError("amount_paise must be strictly positive")

    with transaction.atomic():
        # 1. Lock Merchant row first.
        # This prevents concurrent transactions from reading the same balance
        # or creating payouts simultaneously for this merchant.
        merchant = Merchant.objects.select_for_update().get(pk=merchant_id)

        # 2. Handle Idempotency
        # Check if an idempotency record exists for this key and merchant
        idempotency_record, created = IdempotencyRecord.objects.get_or_create(
            merchant=merchant,
            key=idempotency_key,
            defaults={
                'response_status': 202, # placeholder, updated by caller usually
                'response_body': {},    # placeholder
            }
        )

        if not created and idempotency_record.payout:
            # Replay: Payout already created for this idempotency key
            return idempotency_record.payout

        # 3. Recompute balance via get_available_balance_paise inside same transaction AFTER lock.
        # Since we hold the lock on the merchant, no other transaction can commit new ledger entries
        # that would affect this balance until we complete our checks and insert our debit.
        available_balance = get_available_balance_paise(merchant_id)

        # 4. Check funds
        if amount_paise > available_balance:
            # If we fail, we could delete the empty idempotency record, 
            # but raising an exception rolls back the transaction anyway.
            raise InsufficientFunds(f"Requested {amount_paise}, but only {available_balance} available.")

        # 5. Create Payout
        payout = Payout.objects.create(
            merchant=merchant,
            amount_paise=amount_paise,
            status=Payout.Status.PENDING
        )

        # 6. Create LedgerEntry debit
        LedgerEntry.objects.create(
            merchant=merchant,
            amount_paise=amount_paise,
            entry_type=LedgerEntry.EntryType.DEBIT,
            reference_type='payout',
            reference_id=str(payout.id)
        )

        # 7. Update IdempotencyRecord
        idempotency_record.payout = payout
        idempotency_record.save(update_fields=['payout'])

        # 8. Enqueue Celery task on commit
        transaction.on_commit(lambda: process_payout.delay(payout.id))

        return payout
