
from django.db import models
from django.contrib.auth.models import User


class Notification(models.Model):

    NOTIFICATION_TYPES = [
        ("PROJECT_ASSIGNED", "Project Assigned"),
        ("TASK_ASSIGNED", "Task Assigned"),
        ("LEAVE_APPROVED", "Leave Approved"),
        ("TASK_PAUSED", "Task Paused"),
        ("TASK_RESUMED", "Task Resumed"),
        ("TASK_COMPLETED", "Task Completed"),
        ("LEAVE_REQUEST", "Leave Request"),
        ("TASK_REQUEST", "Task Request"),
        ("EMPLOYEE_REQUEST", "Employee Request"),
        ("OTHER", "Other"),
    ]

    notification_type = models.CharField(
        max_length=30,
        choices=NOTIFICATION_TYPES
    )

    title = models.CharField(max_length=200)

    message = models.TextField()

    recipient = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications"
    )

    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_notifications"
    )

    related_id = models.PositiveIntegerField(
        null=True,
        blank=True
    )

    is_read = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title
