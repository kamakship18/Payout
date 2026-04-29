import os
import random
from django.utils import timezone
from django.db import transaction
from celery import shared_task
from celery.utils.log import get_task_logger

from .models import Payout, LedgerEntry

logger = get_task_logger(__name__)

# ---------------------------------------------------------------------------
# Bank simulation outcome weights
# ---------------------------------------------------------------------------
# BANK_SIMULATION_SUCCESS env: 'true' = always complete, 'false' = always fail,
# unset = weighted random: 70% success, 20% failure, 10% stuck.
_OUTCOMES = ['success', 'success', 'success', 'success', 'success',
             'success', 'success',   # 7 × success = 70 %
             'failure', 'failure',   # 2 × failure = 20 %
             'stuck']                # 1 × stuck   = 10 %


def _simulate_bank_outcome() -> str:
    """Return 'success', 'failure', or 'stuck'."""
    env = os.environ.get('BANK_SIMULATION_SUCCESS')
    if env is not None:
        return 'success' if env.lower() == 'true' else 'failure'
    return random.choice(_OUTCOMES)


# ---------------------------------------------------------------------------
# Process single payout
# ---------------------------------------------------------------------------

@shared_task(bind=True, max_retries=0)
def process_payout(self, payout_id: int):  # noqa: ARG001
    """
    Phase 1: claim pending → processing (or continue if already processing for a retry).
    Phase 2: simulate bank outside lock.
    Phase 3: finalize result inside lock.
    'stuck' outcome: task ends without finalizing; watchdog will re-queue after 30 s.
    """
    # --- Phase 1: claim ---
    with transaction.atomic():
        try:
            payout = Payout.objects.select_for_update().get(id=payout_id)
        except Payout.DoesNotExist:
            return

        if payout.status in (Payout.Status.COMPLETED, Payout.Status.FAILED):
            return  # terminal; nothing to do

        if payout.status == Payout.Status.PENDING:
            payout.status = Payout.Status.PROCESSING
            payout.processing_started_at = timezone.now()
            payout.save(update_fields=["status", "processing_started_at", "updated_at"])
        elif payout.status == Payout.Status.PROCESSING:
            # Watchdog re-queued this task; continue to bank simulation.
            pass
        else:
            return

    # --- Phase 2: bank simulation (outside lock) ---
    outcome = _simulate_bank_outcome()
    logger.info("Payout %s → bank outcome: %s", payout_id, outcome)

    if outcome == 'stuck':
        # Leave status as PROCESSING. The sweep_stale_processing_payouts beat
        # task will detect it after 30 s and retry with exponential backoff.
        logger.warning("Payout %s is stuck — watchdog will retry.", payout_id)
        return

    # --- Phase 3: finalize ---
    with transaction.atomic():
        try:
            payout = Payout.objects.select_for_update().get(id=payout_id)
        except Payout.DoesNotExist:
            return

        if payout.status != Payout.Status.PROCESSING:
            return  # another worker or watchdog already finalized it

        if outcome == 'success':
            payout.status = Payout.Status.COMPLETED
            payout.save(update_fields=["status", "updated_at"])
            logger.info("Payout %s completed.", payout_id)
        else:
            payout.status = Payout.Status.FAILED
            payout.save(update_fields=["status", "updated_at"])
            LedgerEntry.objects.create(
                merchant=payout.merchant,
                amount_paise=payout.amount_paise,
                entry_type=LedgerEntry.EntryType.CREDIT,
                reference_type='payout_refund',
                reference_id=str(payout.id),
            )
            logger.info("Payout %s failed — refund issued.", payout_id)


# ---------------------------------------------------------------------------
# Watchdog: sweep stale processing payouts
# ---------------------------------------------------------------------------

@shared_task
def sweep_stale_processing_payouts():
    """
    Runs every 15 s (configured in settings CELERY_BEAT_SCHEDULE).
    Finds payouts stuck in PROCESSING for > 30 s.
    - retry_count < 3: increment, reset timer, re-queue with exponential backoff.
    - retry_count >= 3: mark FAILED and issue refund credit.
    """
    threshold = timezone.now() - timezone.timedelta(seconds=30)

    stale_ids = list(
        Payout.objects.filter(
            status=Payout.Status.PROCESSING,
            processing_started_at__lt=threshold,
        ).values_list('id', flat=True)
    )

    for payout_id in stale_ids:
        with transaction.atomic():
            try:
                p = Payout.objects.select_for_update().get(id=payout_id)
            except Payout.DoesNotExist:
                continue

            # Recheck under lock
            if (
                p.status != Payout.Status.PROCESSING
                or p.processing_started_at is None
                or p.processing_started_at >= threshold
            ):
                continue

            if p.retry_count < 3:
                p.retry_count += 1
                p.processing_started_at = timezone.now()
                p.save(update_fields=["retry_count", "processing_started_at", "updated_at"])

                delay_seconds = 2 ** p.retry_count   # 2, 4, 8 s
                logger.info("Retrying payout %s (attempt %s, delay %ss)", p.id, p.retry_count, delay_seconds)
                process_payout.apply_async(args=[p.id], countdown=delay_seconds)
            else:
                p.status = Payout.Status.FAILED
                p.save(update_fields=["status", "updated_at"])
                LedgerEntry.objects.create(
                    merchant=p.merchant,
                    amount_paise=p.amount_paise,
                    entry_type=LedgerEntry.EntryType.CREDIT,
                    reference_type='payout_refund',
                    reference_id=str(p.id),
                )
                logger.info("Payout %s exceeded max retries — marked failed, refund issued.", p.id)
