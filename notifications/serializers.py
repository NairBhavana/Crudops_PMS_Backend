from rest_framework import serializers
from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):

    created_by_username = serializers.CharField(
        source="created_by.username",
        read_only=True
    )

    class Meta:
        model = Notification
        fields = [
            "id",
            "notification_type",
            "title",
            "message",
            "recipient",
            "created_by",
            "created_by_username",
            "related_id",
            "is_read",
            "created_at",
        ]

        read_only_fields = [
            "id",
            "created_by",
            "created_by_username",
            "created_at",
        ]