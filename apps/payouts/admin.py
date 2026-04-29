from django.contrib import admin

from apps.payouts.models import Merchant, LedgerEntry, Payout, IdempotencyRecord


@admin.register(Merchant)
class MerchantAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "created_at")
    search_fields = ("name",)


@admin.register(LedgerEntry)
class LedgerEntryAdmin(admin.ModelAdmin):
    list_display = ("id", "merchant", "amount_paise", "entry_type", "reference_type", "created_at")
    list_filter = ("entry_type",)
    raw_id_fields = ("merchant",)


@admin.register(Payout)
class PayoutAdmin(admin.ModelAdmin):
    list_display = ("id", "merchant", "amount_paise", "status", "retry_count", "created_at")
    list_filter = ("status",)
    raw_id_fields = ("merchant",)


@admin.register(IdempotencyRecord)
class IdempotencyRecordAdmin(admin.ModelAdmin):
    list_display = ("id", "merchant", "key", "payout", "response_status", "created_at")
    raw_id_fields = ("merchant", "payout")
