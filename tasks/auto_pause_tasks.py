
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from tasks.models import Task, TaskWorkSession, PauseEvent
from tasks.timer_utils import (
    INDIA_TIMEZONE,
    OFFICE_END_TIME,
    calculate_work_seconds,
    get_effective_session_end,
    is_working_day,
)


class Command(BaseCommand):

    help = "Automatically pause employee tasks outside working hours."

    def handle(self, *args, **options):

        now = timezone.now()
        local_now = timezone.localtime(now, INDIA_TIMEZONE)

        paused_count = 0

        active_tasks = Task.objects.filter(
            status="IN_PROGRESS",
            is_paused=False,
            started_at__isnull=False
        ).select_related(
            "assigned_to"
        )

        for item in active_tasks:

            with transaction.atomic():

                try:
                    task = Task.objects.select_for_update().select_related(
                        "assigned_to"
                    ).get(pk=item.pk)
                except Task.DoesNotExist:
                    continue

                if task.is_paused or not task.started_at:
                    continue

                local_start = timezone.localtime(
                    task.started_at,
                    INDIA_TIMEZONE
                )

                # Close sessions left active from an earlier day.
                old_session = (
                    local_start.date() < local_now.date()
                )

                # Close sessions at or after 5:30 PM.
                end_of_day = (
                    is_working_day(local_now.date())
                    and local_now.time() >= OFFICE_END_TIME
                )

                # Do not allow weekend sessions to remain active.
                weekend = not is_working_day(local_now.date())

                if not (old_session or end_of_day or weekend):
                    continue

                employee = task.assigned_to

                elapsed = calculate_work_seconds(
                    task.started_at,
                    now,
                    employee
                )

                effective_end = get_effective_session_end(
                    task.started_at,
                    now
                )

                session = TaskWorkSession.objects.filter(
                    task=task,
                    employee=employee,
                    ended_at__isnull=True
                ).order_by("-started_at").first()

                if session:
                    session.ended_at = effective_end
                    session.duration_seconds = elapsed
                    session.stop_reason = "AUTO_END_OF_DAY"

                    session.save(
                        update_fields=[
                            "ended_at",
                            "duration_seconds",
                            "stop_reason"
                        ]
                    )

                task.total_work_seconds += elapsed
                task.started_at = None
                task.is_paused = True

                task.save(
                    update_fields=[
                        "started_at",
                        "is_paused",
                        "total_work_seconds",
                        "updated_at"
                    ]
                )

                PauseEvent.objects.create(
                    task=task,
                    employee=employee,
                    reason=(
                        "Automatic pause: end of working day "
                        "(5:30 PM IST / non-working day)."
                    )
                )

                paused_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Automatically paused {paused_count} task(s)."
            )
        )
