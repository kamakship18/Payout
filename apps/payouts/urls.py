from django.urls import path
from .views import BalanceView, MerchantListView, PayoutListCreateView

urlpatterns = [
    path('merchants/', MerchantListView.as_view(), name='merchant-list'),
    path('balance/', BalanceView.as_view(), name='balance'),
    path('payouts/', PayoutListCreateView.as_view(), name='payout-list-create'),
]
