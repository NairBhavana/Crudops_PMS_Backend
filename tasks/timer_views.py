
from django.db import transaction
from django.utils import timezone

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Task, TaskWorkSession, PauseEvent
from .timer_utils import (
    calculate_work_seconds,
    get_effective_session_end,
    is_office_work_time,
)


def get_employee(request):
    try:
        return request.user.employee_profile
    except Exception:
        return None


def check_employee_task(task, employee):
    if task.assigned_to_id != employee.id:
        return Response(
            {"error": "You are not assigned to this task."},
            status=status.HTTP_403_FORBIDDEN
        )

    return None


def check_timer_schedule():
    if not is_office_work_time():
        return Response(
            {
                "error": (
                    "The timer can only be started or resumed "
                    "on working days between 9:30 AM and 5:30 PM IST."
                )
            },
            status=status.HTTP_400_BAD_REQUEST
        )

    return None


def has_another_active_task(employee, task_id):
    return Task.objects.filter(
        assigned_to=employee,
        status="IN_PROGRESS",
        is_paused=False,
        started_at__isnull=False
    ).exclude(
        pk=task_id
    ).exists()


def close_work_session(task, employee, reason, current_time=None):
    current_time = current_time or timezone.now()

    if not task.started_at:
        return 0

    session = TaskWorkSession.objects.filter(
        task=task,
        employee=employee,
        ended_at__isnull=True
    ).order_by("-started_at").first()

    elapsed_seconds = calculate_work_seconds(
        task.started_at,
        current_time,
        employee
    )

    effective_end = get_effective_session_end(
        task.started_at,
        current_time
    )

    if session:
        session.ended_at = effective_end
        session.duration_seconds = elapsed_seconds
        session.stop_reason = reason

        session.save(
            update_fields=[
                "ended_at",
                "duration_seconds",
                "stop_reason"
            ]
        )

    task.total_work_seconds += elapsed_seconds
    task.started_at = None

    return elapsed_seconds


class StartTaskView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        employee = get_employee(request)

        if not employee:
            return Response(
                {"error": "Employee profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        schedule_error = check_timer_schedule()
        if schedule_error:
            return schedule_error

        with transaction.atomic():
            try:
                task = Task.objects.select_for_update().get(pk=pk)
            except Task.DoesNotExist:
                return Response(
                    {"error": "Task not found."},
                    status=status.HTTP_404_NOT_FOUND
                )

            assignment_error = check_employee_task(task, employee)
            if assignment_error:
                return assignment_error

            if task.status != "TODO":
                return Response(
                    {"error": "Only a To Do task can be started."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # A time limit is optional. Employees can start
            # assigned tasks even when no limit is configured.
            if has_another_active_task(employee, task.id):
                return Response(
                    {
                        "error": (
                            "Pause your currently running task "
                            "before starting another task."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            now = timezone.now()

            task.started_at = now
            task.is_paused = False
            task.status = "IN_PROGRESS"
            task.total_work_seconds = 0

            task.save(
                update_fields=[
                    "started_at",
                    "is_paused",
                    "status",
                    "total_work_seconds",
                    "updated_at"
                ]
            )

            TaskWorkSession.objects.create(
                task=task,
                employee=employee,
                started_at=now
            )

        return Response(
            {
                "message": "Task started successfully.",
                "task_id": task.id,
                "started_at": task.started_at,
                "total_work_seconds": task.total_work_seconds,
                "is_paused": False,
                "status": task.status
            },
            status=status.HTTP_200_OK
        )


class PauseTaskView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        employee = get_employee(request)

        if not employee:
            return Response(
                {"error": "Employee profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        with transaction.atomic():
            try:
                task = Task.objects.select_for_update().get(pk=pk)
            except Task.DoesNotExist:
                return Response(
                    {"error": "Task not found."},
                    status=status.HTTP_404_NOT_FOUND
                )

            assignment_error = check_employee_task(task, employee)
            if assignment_error:
                return assignment_error

            if task.status != "IN_PROGRESS":
                return Response(
                    {
                        "error": (
                            "Only an in-progress task "
                            "can be paused."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            if task.is_paused or not task.started_at:
                return Response(
                    {"error": "Task is already paused."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            elapsed = close_work_session(
                task,
                employee,
                "MANUAL"
            )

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
                reason=request.data.get(
                    "reason",
                    "Employee manually paused the task."
                )
            )

        return Response(
            {
                "message": "Task paused successfully.",
                "task_id": task.id,
                "session_seconds": elapsed,
                "total_work_seconds": task.total_work_seconds,
                "is_paused": True
            },
            status=status.HTTP_200_OK
        )


class ResumeTaskView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        employee = get_employee(request)

        if not employee:
            return Response(
                {"error": "Employee profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        schedule_error = check_timer_schedule()
        if schedule_error:
            return schedule_error

        with transaction.atomic():
            try:
                task = Task.objects.select_for_update().get(pk=pk)
            except Task.DoesNotExist:
                return Response(
                    {"error": "Task not found."},
                    status=status.HTTP_404_NOT_FOUND
                )

            assignment_error = check_employee_task(task, employee)
            if assignment_error:
                return assignment_error

            if task.status != "IN_PROGRESS" or not task.is_paused:
                return Response(
                    {
                        "error": (
                            "Only a paused, in-progress task "
                            "can be resumed."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            if has_another_active_task(employee, task.id):
                return Response(
                    {
                        "error": (
                            "Pause your currently running task "
                            "before resuming another task."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            now = timezone.now()

            task.started_at = now
            task.is_paused = False

            task.save(
                update_fields=[
                    "started_at",
                    "is_paused",
                    "updated_at"
                ]
            )

            TaskWorkSession.objects.create(
                task=task,
                employee=employee,
                started_at=now
            )

        return Response(
            {
                "message": "Task resumed successfully.",
                "task_id": task.id,
                "started_at": task.started_at,
                "total_work_seconds": task.total_work_seconds,
                "is_paused": False
            },
            status=status.HTTP_200_OK
        )


class CompleteTaskView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        employee = get_employee(request)

        if not employee:
            return Response(
                {"error": "Employee profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        with transaction.atomic():
            try:
                task = Task.objects.select_for_update().get(pk=pk)
            except Task.DoesNotExist:
                return Response(
                    {"error": "Task not found."},
                    status=status.HTTP_404_NOT_FOUND
                )

            assignment_error = check_employee_task(task, employee)
            if assignment_error:
                return assignment_error

            if task.status != "IN_PROGRESS":
                return Response(
                    {
                        "error": (
                            "Only an in-progress task "
                            "can be completed."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            # If the task is running, close its active session.
            # If already paused, its previous session is already closed.
            if not task.is_paused and task.started_at:
                close_work_session(
                    task,
                    employee,
                    "TASK_SUBMITTED"
                )

            task.completed_at = timezone.now()
            task.started_at = None
            task.is_paused = False
            task.status = "REVIEWING"

            task.save(
                update_fields=[
                    "completed_at",
                    "started_at",
                    "is_paused",
                    "status",
                    "total_work_seconds",
                    "updated_at"
                ]
            )

        time_limit_seconds = (
            task.time_limit_minutes * 60
            if task.time_limit_minutes
            else None
        )

        is_overdue = (
            time_limit_seconds is not None
            and task.total_work_seconds > time_limit_seconds
        )

        return Response(
            {
                "message": "Task submitted for review.",
                "task_id": task.id,
                "task_title": task.title,
                "total_work_seconds": task.total_work_seconds,
                "time_limit_minutes": task.time_limit_minutes,
                "is_overdue": is_overdue,
                "completed_at": task.completed_at,
                "is_paused": False,
                "status": task.status
            },
            status=status.HTTP_200_OK
        )
