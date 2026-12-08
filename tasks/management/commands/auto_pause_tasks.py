
from datetime import datetime

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from tasks.models import Task, TaskWorkSession, PauseEvent
from tasks.timer_utils import (
    INDIA_TIMEZONE,
    OFFICE_END_TIME,
    calculate_work_seconds,
)


class Command(BaseCommand):
    help = "Automatically pause running tasks at office closing time."

    def handle(self, *args, **options):
        now = timezone.now()
        local_now = timezone.localtime(now, INDIA_TIMEZONE)

        paused_count = 0

        running_tasks = Task.objects.filter(
            status="IN_PROGRESS",
            is_paused=False,
            started_at__isnull=False,
        ).select_related("assigned_to")

        for task_id in running_tasks.values_list("id", flat=True):
            with transaction.atomic():
                try:
                    task = (
                        Task.objects.select_for_update()
                        .select_related("assigned_to")
                        .get(pk=task_id)
                    )
                except Task.DoesNotExist:
                    continue

                if (
                    task.status != "IN_PROGRESS"
                    or task.is_paused
                    or not task.started_at
                ):
                    continue

                local_start = timezone.localtime(
                    task.started_at,
                    INDIA_TIMEZONE,
                )

                # A task left running from a previous day should also
                # be closed at the end of its original working day.
                if local_start.date() > local_now.date():
                    continue

                # For today's task, wait until office closing.
                if (
                    local_start.date() == local_now.date()
                    and local_now.time() < OFFICE_END_TIME
                ):
                    continue

                cutoff_time = timezone.make_aware(
                    datetime.combine(
                        local_start.date(),
                        OFFICE_END_TIME,
                    ),
                    INDIA_TIMEZONE,
                )

                elapsed_seconds = calculate_work_seconds(
                    task.started_at,
                    cutoff_time,
                    task.assigned_to,
                )

                task.total_work_seconds += elapsed_seconds
                task.started_at = None
                task.is_paused = True

                task.save(
                    update_fields=[
                        "total_work_seconds",
                        "started_at",
                        "is_paused",
                        "updated_at",
                    ]
                )

                # Close an active work-session record, if one exists.
                active_sessions = TaskWorkSession.objects.filter(
                    task=task,
                    employee=task.assigned_to,
                    ended_at__isnull=True,
                )

                for session in active_sessions:
                    session.ended_at = cutoff_time
                    session.duration_seconds = calculate_work_seconds(
                        session.started_at,
                        cutoff_time,
                        task.assigned_to,
                    )
                    session.stop_reason = "AUTO_END_OF_DAY"
                    session.save(
                        update_fields=[
                            "ended_at",
                            "duration_seconds",
                            "stop_reason",
                        ]
                    )

                PauseEvent.objects.create(
                    task=task,
                    employee=task.assigned_to,
                    reason=(
                        "Automatically paused at office closing time "
                        f"({OFFICE_END_TIME.strftime('%H:%M')} IST)."
                    ),
                )

                paused_count += 1

                self.stdout.write(
                    f"Automatically paused task #{task.id}: {task.title}"
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Automatic pause completed. Tasks paused: {paused_count}"
            )
        )
