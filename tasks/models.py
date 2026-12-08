from django.db import models, transaction
from django.db.models import Q
from django.contrib.auth.models import User
from django.apps import apps
from django.core.exceptions import ValidationError

from accounts.models import EmployeeProfile
from projects.models import Project


class Task(models.Model):

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="tasks",
        null=True,
        blank=True
    )

    PRIORITY_CHOICES = [
        ("LOW", "Low"),
        ("MEDIUM", "Medium"),
        ("HIGH", "High"),
        ("URGENT", "Urgent"),
    ]

    STATUS_CHOICES = [
        ("TODO", "To Do"),
        ("IN_PROGRESS", "In Progress"),
        ("REVIEWING", "Reviewing"),
        ("COMPLETED", "Completed"),
        ("REOPENED", "Reopened"),
    ]

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, null=True)

    parent_task = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subtasks"
    )

    assigned_to = models.ForeignKey(
        EmployeeProfile,
        on_delete=models.CASCADE,
        related_name="assigned_tasks"
    )

    created_by = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="created_tasks"
    )

    priority = models.CharField(
        max_length=20,
        choices=PRIORITY_CHOICES,
        default="MEDIUM"
    )

    due_date = models.DateField(null=True, blank=True)

    time_limit_minutes = models.PositiveIntegerField(
        null=True,
        blank=True
    )

    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    total_work_seconds = models.PositiveIntegerField(default=0)
    is_paused = models.BooleanField(default=False)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="TODO"
    )

    milestone_completed = models.BooleanField(default=False)
    coin_eligible = models.BooleanField(default=False)
    coin_reward = models.PositiveIntegerField(default=0)

    # Marks a normal task as an additional requirement for its project.
    is_additional_requirement = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        with transaction.atomic():
            super().save(*args, **kwargs)

            # Keep the Accounts-side task link synchronized. Financial fields,
            # documents, and transactions on an existing requirement are not
            # overwritten when the task is edited.
            saved_task = (
                Task.objects
                .only(
                    "project_id",
                    "title",
                    "description",
                    "due_date",
                    "is_additional_requirement",
                )
                .get(pk=self.pk)
            )

            AdditionalRequirement = apps.get_model(
                "projects", "ProjectAdditionalRequirement"
            )

            linked_requirement = (
                AdditionalRequirement.objects
                .filter(task_id=self.pk)
                .first()
            )

            if saved_task.is_additional_requirement and saved_task.project_id:
                if linked_requirement:
                    if (
                        linked_requirement.project_id != saved_task.project_id
                        and linked_requirement.transactions.exists()
                    ):
                        raise ValidationError(
                            "This additional-requirement task cannot be moved "
                            "to another project after account transactions "
                            "have been recorded."
                        )

                    linked_requirement.project_id = saved_task.project_id
                    linked_requirement.title = saved_task.title
                    linked_requirement.description = (
                        saved_task.description or saved_task.title
                    )
                    linked_requirement.due_date = saved_task.due_date
                    linked_requirement.save(
                        update_fields=[
                            "project",
                            "title",
                            "description",
                            "due_date",
                            "updated_at",
                        ]
                    )
                else:
                    AdditionalRequirement.objects.create(
                        task_id=self.pk,
                        project_id=saved_task.project_id,
                        title=saved_task.title,
                        description=saved_task.description or saved_task.title,
                        due_date=saved_task.due_date,
                        amount=0,
                    )

            # When the flag is switched off, retain the linked Accounts record
            # and its financial history. The Accounts UI distinguishes it from
            # billable requirements by checking the task link and flag.

    def __str__(self):
        return self.title


class TaskWorkSession(models.Model):

    STOP_REASON_CHOICES = [
        ("MANUAL", "Manually Paused"),
        ("AUTO_END_OF_DAY", "Automatic End of Day"),
        ("TASK_SUBMITTED", "Task Submitted"),
    ]

    task = models.ForeignKey(
        Task,
        on_delete=models.CASCADE,
        related_name="work_sessions"
    )

    employee = models.ForeignKey(
        EmployeeProfile,
        on_delete=models.CASCADE,
        related_name="work_sessions"
    )

    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)

    duration_seconds = models.PositiveIntegerField(default=0)

    stop_reason = models.CharField(
        max_length=30,
        choices=STOP_REASON_CHOICES,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["started_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee"],
                condition=Q(ended_at__isnull=True),
                name="one_active_work_session_per_employee"
            )
        ]

    def __str__(self):
        return f"{self.employee.employee_id} - {self.task.title}"


class CoinTransaction(models.Model):

    TRANSACTION_TYPE_CHOICES = [
        ("TASK_REWARD", "Task Reward"),
        ("BONUS", "Bonus"),
        ("REVERSAL", "Reversal"),
        ("CORRECTION", "Correction"),
    ]

    employee = models.ForeignKey(
        EmployeeProfile,
        on_delete=models.CASCADE,
        related_name="coin_transactions"
    )

    task = models.ForeignKey(
        Task,
        on_delete=models.PROTECT,
        related_name="coin_transactions"
    )

    amount = models.PositiveIntegerField()

    transaction_type = models.CharField(
        max_length=20,
        choices=TRANSACTION_TYPE_CHOICES,
        default="TASK_REWARD"
    )

    reason = models.TextField(blank=True, null=True)

    approved_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="approved_coin_transactions"
    )

    approved_at = models.DateTimeField(auto_now_add=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return (
            f"{self.employee.employee_id} - "
            f"{self.amount} coin(s) - "
            f"{self.task.title}"
        )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "task", "transaction_type"],
                name="unique_coin_transaction_per_task_type"
            )
        ]


class PauseEvent(models.Model):

    task = models.ForeignKey(
        Task,
        on_delete=models.CASCADE,
        related_name="pause_events"
    )

    employee = models.ForeignKey(
        EmployeeProfile,
        on_delete=models.CASCADE,
        related_name="pause_events"
    )

    reason = models.TextField(blank=True, null=True)
    paused_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return (
            f"{self.employee.employee_id} paused "
            f"{self.task.title}"
        )
