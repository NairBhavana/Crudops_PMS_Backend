import logging

from django.shortcuts import get_object_or_404

from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework.response import Response

from .models import Notification
from .serializers import NotificationSerializer


logger = logging.getLogger(__name__)


class NotificationListView(generics.ListAPIView):
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user

        logger.info(
            "Notifications requested by user: %s",
            user.username,
        )

        if user.is_superuser:
            queryset = Notification.objects.all()
        else:
            try:
                role = user.employee_profile.role

                if role in ["SUPER_ADMIN", "MANAGER", "HR"]:
                    queryset = (
                        Notification.objects.filter(recipient__isnull=True)
                        | Notification.objects.filter(recipient=user)
                    )
                else:
                    queryset = Notification.objects.filter(
                        recipient=user
                    )

            except Exception:
                queryset = Notification.objects.filter(
                    recipient=user
                )

        queryset = (
            queryset
            .select_related("created_by", "recipient")
            .order_by("-created_at")
        )

        logger.info(
            "Notifications found: %s",
            queryset.count(),
        )

        return queryset


class NotificationMarkReadView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        notification = get_object_or_404(
            Notification,
            pk=pk,
            recipient=request.user,
        )

        if not notification.is_read:
            notification.is_read = True
            notification.save(update_fields=["is_read"])

        return Response(
            NotificationSerializer(notification).data
        )