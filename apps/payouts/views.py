from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from django.shortcuts import get_object_or_404

from .models import Payout, Merchant, IdempotencyRecord
from .serializers import MerchantSerializer, PayoutSerializer, PayoutCreateSerializer
from .services import create_payout_request, get_available_balance_paise, get_held_balance_paise
from .exceptions import InsufficientFunds


class MerchantListView(ListAPIView):
    """GET /api/merchants/ — list all merchants (for dev/demo convenience)."""
    serializer_class = MerchantSerializer
    authentication_classes = []
    permission_classes = [AllowAny]
    queryset = Merchant.objects.all().order_by('id')


class BalanceView(APIView):
    """GET /api/balance/?merchant_id=<id> — returns available and held paise."""
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        merchant_id = request.query_params.get('merchant_id')
        if not merchant_id:
            return Response({"error": "merchant_id is required"}, status=status.HTTP_400_BAD_REQUEST)

        merchant = get_object_or_404(Merchant, id=merchant_id)
        return Response({
            "available_paise": get_available_balance_paise(merchant.id),
            "held_paise": get_held_balance_paise(merchant.id),
        })


class PayoutListCreateView(ListAPIView):
    """
    GET  /api/payouts/?merchant_id=<id> — paginated payout history (newest first).
    POST /api/payouts/ — create a payout; requires Idempotency-Key header.
    """
    serializer_class = PayoutSerializer
    authentication_classes = []
    permission_classes = [AllowAny]

    def get_queryset(self):
        merchant_id = self.request.query_params.get('merchant_id')
        if merchant_id:
            return Payout.objects.filter(merchant_id=merchant_id).order_by('-created_at')
        return Payout.objects.none()

    def post(self, request):
        idempotency_key = request.headers.get('Idempotency-Key')
        if not idempotency_key:
            return Response(
                {"error": "Idempotency-Key header is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = PayoutCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        merchant_id = serializer.validated_data['merchant_id']
        amount_paise = serializer.validated_data['amount_paise']

        # --- Idempotency replay ---
        try:
            record = IdempotencyRecord.objects.select_related("payout").get(
                merchant_id=merchant_id, key=idempotency_key
            )
        except IdempotencyRecord.DoesNotExist:
            record = None

        if record and record.payout_id is not None:
            data = (
                record.response_body
                if record.response_body
                else PayoutSerializer(record.payout).data
            )
            replay_status = record.response_status if record.response_status != 202 else status.HTTP_201_CREATED
            return Response(data, status=replay_status)

        # --- Create new payout ---
        try:
            payout = create_payout_request(
                merchant_id=merchant_id,
                amount_paise=amount_paise,
                idempotency_key=idempotency_key,
            )
            response_data = PayoutSerializer(payout).data
            response_status_code = status.HTTP_201_CREATED

            IdempotencyRecord.objects.filter(
                merchant_id=merchant_id,
                key=idempotency_key,
            ).update(
                response_status=response_status_code,
                response_body=response_data,
            )

            return Response(response_data, status=response_status_code)

        except InsufficientFunds as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Merchant.DoesNotExist:
            return Response({"error": "Merchant not found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
