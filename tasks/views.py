
from django.db import transaction
from django.utils import timezone
import logging

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminOrManager, IsAdminManagerOrHR

from .models import Task, CoinTransaction, PauseEvent
from .serializers import TaskSerializer, PauseEventSerializer
from .timer_utils import calculate_work_seconds


logger = logging.getLogger(__name__)


def get_additional_coins(value):
    """
    Validate the optional additional coin amount.
    The default reward is handled separately as one coin.
    """

    if value is None:
        return 0

    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(
            "Additional coins must be a non-negative whole number."
        )

    return value


def award_parent_task_coins(task, approved_by, additional_coins=0):
    """
    Award the default one coin plus optional additional coins.
    This function should be called inside transaction.atomic().
    """

    if task.parent_task_id is not None:
        raise ValueError("Subtasks cannot receive coins.")

    if task.status != "COMPLETED":
        raise ValueError("Only completed parent tasks can receive coins.")

    incomplete_subtasks = task.subtasks.exclude(status="COMPLETED")

    if incomplete_subtasks.exists():
        raise ValueError(
            "The parent task cannot be accepted until all subtasks are completed."
        )

    existing_transaction = CoinTransaction.objects.filter(
        employee=task.assigned_to,
        task=task,
        transaction_type="TASK_REWARD"
    ).first()

    if existing_transaction:
        task.coin_eligible = False
        task.save(update_fields=["coin_eligible", "updated_at"])
        return existing_transaction, False

    total_coins = 1 + additional_coins

    coin_transaction = CoinTransaction.objects.create(
        employee=task.assigned_to,
        task=task,
        amount=total_coins,
        transaction_type="TASK_REWARD",
        reason="Parent task completion reward.",
        approved_by=approved_by
    )

    task.coin_reward = total_coins
    task.coin_eligible = False

    task.save(
        update_fields=[
            "coin_reward",
            "coin_eligible",
            "updated_at"
        ]
    )

    return coin_transaction, True


class TaskListCreateView(APIView):

    permission_classes = [IsAuthenticated]

    # ==========================================
    # GET - LIST ALL TASKS
    # ==========================================

    def get(self, request):

        tasks = Task.objects.select_related(
            "project",
            "parent_task",
            "created_by"
        ).prefetch_related(
            "assigned_to__user"
        ).all().order_by("-created_at")

        serializer = TaskSerializer(
            tasks,
            many=True
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )

    # ==========================================
    # POST - CREATE TASK
    # ==========================================

    def post(self, request):

        serializer = TaskSerializer(
            data=request.data
        )

        if not serializer.is_valid():

            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST
            )

        task = serializer.save(
            created_by=request.user
        )

        return Response(
            TaskSerializer(task).data,
            status=status.HTTP_201_CREATED
        )


# ==================================================
# TASK DETAIL / UPDATE
# ==================================================

class TaskDetailView(APIView):

    permission_classes = [IsAuthenticated]

    # ==========================================
    # GET - SINGLE TASK
    # ==========================================

    def get(self, request, pk):

        try:
            task = Task.objects.select_related(
                "assigned_to__user",
                "created_by",
                "project"
            ).prefetch_related(
                "subtasks"
            ).get(pk=pk)

        except Task.DoesNotExist:

            return Response(
                {
                    "error": "Task not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = TaskSerializer(task)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )

    # ==========================================
    # PUT - UPDATE TASK
    # ==========================================

    def put(self, request, pk):

        try:
            with transaction.atomic():

                task = Task.objects.select_for_update().get(pk=pk)

                additional_coins = get_additional_coins(
                    request.data.get("additional_coins", 0)
                )

                serializer_data = request.data.copy()
                serializer_data.pop("additional_coins", None)

                serializer = TaskSerializer(
                    task,
                    data=serializer_data,
                    partial=True
                )

                if not serializer.is_valid():

                    return Response(
                        serializer.errors,
                        status=status.HTTP_400_BAD_REQUEST
                    )

                requested_status = serializer.validated_data.get(
                    "status",
                    task.status
                )

                if (
                    task.parent_task_id is None
                    and requested_status == "COMPLETED"
                    and not IsAdminOrManager().has_permission(request, self)
                ):
                    return Response(
                        {
                            "error": "Only an admin or manager can accept a parent task."
                        },
                        status=status.HTTP_403_FORBIDDEN
                    )

                subtasks = task.subtasks.all()

                # ------------------------------------------
                # CHECK PARENT TASK COMPLETION
                # ------------------------------------------

                if (
                    task.parent_task_id is None
                    and requested_status == "COMPLETED"
                ):

                    incomplete_subtasks = subtasks.exclude(
                        status="COMPLETED"
                    )

                    if incomplete_subtasks.exists():

                        return Response(
                            {
                                "error": (
                                    "Parent task cannot be completed "
                                    "until all subtasks are completed."
                                )
                            },
                            status=status.HTTP_400_BAD_REQUEST
                        )

                # ------------------------------------------
                # SAVE TASK
                # ------------------------------------------

                updated_task = serializer.save()

                # ------------------------------------------
                # SUBTASK
                # ------------------------------------------

                if updated_task.parent_task_id is not None:

                    updated_task.milestone_completed = (
                        updated_task.status == "COMPLETED"
                    )

                    updated_task.coin_eligible = False
                    updated_task.coin_reward = 0

                    updated_task.save(
                        update_fields=[
                            "milestone_completed",
                            "coin_eligible",
                            "coin_reward",
                            "updated_at"
                        ]
                    )

                # ------------------------------------------
                # PARENT TASK
                # ------------------------------------------

                else:

                    if updated_task.status == "COMPLETED":

                        incomplete_subtasks = updated_task.subtasks.exclude(
                            status="COMPLETED"
                        )

                        if incomplete_subtasks.exists():

                            return Response(
                                {
                                    "error": (
                                        "Parent task cannot be completed "
                                        "until all subtasks are completed."
                                    )
                                },
                                status=status.HTTP_400_BAD_REQUEST
                            )

                        # A parent task completed through this update
                        # automatically receives its coin reward.
                        award_parent_task_coins(
                            updated_task,
                            request.user,
                            additional_coins
                        )

                    else:

                        updated_task.coin_eligible = False

                        updated_task.save(
                            update_fields=[
                                "coin_eligible",
                                "updated_at"
                            ]
                        )

                return Response(
                    TaskSerializer(updated_task).data,
                    status=status.HTTP_200_OK
                )

        except Task.DoesNotExist:

            return Response(
                {
                    "error": "Task not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        except ValueError as error:

            return Response(
                {
                    "error": str(error)
                },
                status=status.HTTP_400_BAD_REQUEST
            )


# ==================================================
# EMPLOYEE - MY TASKS
# ==================================================

class MyTasksView(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request):

        try:
            employee_profile = request.user.employee_profile

        except Exception:

            return Response(
                {
                    "error": "Employee profile not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        tasks = Task.objects.select_related(
            "project",
            "assigned_to__user",
            "created_by"
        ).prefetch_related(
            "subtasks"
        ).filter(
            assigned_to=employee_profile
        ).order_by("-created_at")

        serializer = TaskSerializer(
            tasks,
            many=True
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )


# ==================================================
# EMPLOYEE - START TASK TIMER
# ==================================================

class StartTaskView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):

        try:
            task = Task.objects.get(pk=pk)

        except Task.DoesNotExist:

            return Response(
                {
                    "error": "Task not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        try:
            employee_profile = request.user.employee_profile

        except Exception:

            return Response(
                {
                    "error": "Employee profile not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        if task.assigned_to != employee_profile:

            return Response(
                {
                    "error": "You are not assigned to this task."
                },
                status=status.HTTP_403_FORBIDDEN
            )

        if task.status != "TODO":

            return Response(
                {
                    "error": "Only a To Do task can be started."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if not task.time_limit_minutes:

            return Response(
                {
                    "error": "No time limit has been assigned to this task."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        task.started_at = timezone.now()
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

        return Response(
            {
                "message": "Task started successfully.",
                "task_id": task.id,
                "started_at": task.started_at,
                "time_limit_minutes": task.time_limit_minutes,
                "status": task.status
            },
            status=status.HTTP_200_OK
        )


# ==================================================
# EMPLOYEE - PAUSE TASK TIMER
# ==================================================

class PauseTaskView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):

        try:
            task = Task.objects.get(pk=pk)

        except Task.DoesNotExist:

            return Response(
                {
                    "error": "Task not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        try:
            employee_profile = request.user.employee_profile

        except Exception:

            return Response(
                {
                    "error": "Employee profile not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        if task.assigned_to != employee_profile:

            return Response(
                {
                    "error": "You are not assigned to this task."
                },
                status=status.HTTP_403_FORBIDDEN
            )

        if task.status != "IN_PROGRESS":

            return Response(
                {
                    "error": "Only an in-progress task can be paused."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if task.is_paused:

            return Response(
                {
                    "error": "Task is already paused."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # ------------------------------------------
        # CALCULATE CURRENT WORKING TIME
        # ------------------------------------------

        if task.started_at:

            current_time = timezone.now()

            elapsed_seconds = calculate_work_seconds(
                task.started_at,
                current_time,
                employee_profile
            )

            task.total_work_seconds += elapsed_seconds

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

        # ------------------------------------------
        # CREATE PAUSE EVENT
        # ------------------------------------------

        logger.info(
            "Creating pause event for task %s by employee %s",
            task.id,
            employee_profile.employee_id
        )

        pause_event = PauseEvent.objects.create(
            task=task,
            employee=employee_profile,
            reason=request.data.get("reason")
        )

        logger.info(
            "Pause event created successfully. Event ID: %s, "
            "Task ID: %s, Employee: %s",
            pause_event.id,
            task.id,
            employee_profile.employee_id
        )

        return Response(
            {
                "message": "Task paused successfully.",
                "task_id": task.id,
                "total_work_seconds": task.total_work_seconds,
                "is_paused": task.is_paused
            },
            status=status.HTTP_200_OK
        )


# ==================================================
# EMPLOYEE - RESUME TASK TIMER
# ==================================================

class ResumeTaskView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):

        try:
            task = Task.objects.get(pk=pk)

        except Task.DoesNotExist:

            return Response(
                {
                    "error": "Task not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        try:
            employee_profile = request.user.employee_profile

        except Exception:

            return Response(
                {
                    "error": "Employee profile not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        if task.assigned_to != employee_profile:

            return Response(
                {
                    "error": "You are not assigned to this task."
                },
                status=status.HTTP_403_FORBIDDEN
            )

        if not task.is_paused:

            return Response(
                {
                    "error": "Task is not paused."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if task.status != "IN_PROGRESS":

            return Response(
                {
                    "error": "Only an in-progress task can be resumed."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        task.started_at = timezone.now()
        task.is_paused = False

        task.save(
            update_fields=[
                "started_at",
                "is_paused",
                "updated_at"
            ]
        )

        return Response(
            {
                "message": "Task resumed successfully.",
                "task_id": task.id,
                "started_at": task.started_at,
                "total_work_seconds": task.total_work_seconds,
                "is_paused": task.is_paused
            },
            status=status.HTTP_200_OK
        )


# ==================================================
# EMPLOYEE - COMPLETE TASK
# ==================================================

class CompleteTaskView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):

        try:
            task = Task.objects.get(pk=pk)

        except Task.DoesNotExist:

            return Response(
                {
                    "error": "Task not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        try:
            employee_profile = request.user.employee_profile

        except Exception:

            return Response(
                {
                    "error": "Employee profile not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        if task.assigned_to != employee_profile:

            return Response(
                {
                    "error": "You are not assigned to this task."
                },
                status=status.HTTP_403_FORBIDDEN
            )

        if task.status != "IN_PROGRESS":

            return Response(
                {
                    "error": "Only an in-progress task can be completed."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # ------------------------------------------
        # CALCULATE FINAL WORKING TIME
        # ------------------------------------------

        if not task.is_paused and task.started_at:

            current_time = timezone.now()

            elapsed_seconds = calculate_work_seconds(
                task.started_at,
                current_time,
                employee_profile
            )

            task.total_work_seconds += elapsed_seconds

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

        # ------------------------------------------
        # CHECK TIME LIMIT
        # ------------------------------------------

        time_limit_seconds = (
            task.time_limit_minutes * 60
            if task.time_limit_minutes
            else None
        )

        is_overdue = False

        if time_limit_seconds is not None:

            is_overdue = (
                task.total_work_seconds > time_limit_seconds
            )

        return Response(
            {
                "message": "Task submitted for review.",
                "task_id": task.id,
                "task_title": task.title,
                "total_work_seconds": task.total_work_seconds,
                "time_limit_minutes": task.time_limit_minutes,
                "is_overdue": is_overdue,
                "completed_at": task.completed_at
            },
            status=status.HTTP_200_OK
        )


# ==================================================
# ADMIN / MANAGER - ACCEPT TASK AND ASSIGN COINS
# ==================================================

class AssignCoinView(APIView):

    permission_classes = [
        IsAuthenticated,
        IsAdminOrManager
    ]

    def post(self, request, pk):

        try:
            additional_coins = get_additional_coins(
                request.data.get("additional_coins", 0)
            )

        except ValueError as error:

            return Response(
                {
                    "error": str(error)
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        try:

            with transaction.atomic():

                task = Task.objects.select_for_update().select_related(
                    "assigned_to",
                    "parent_task"
                ).get(pk=pk)

                # ------------------------------------------
                # ONLY PARENT TASKS CAN RECEIVE COINS
                # ------------------------------------------

                if task.parent_task_id is not None:

                    return Response(
                        {
                            "error": "Subtasks cannot receive coins."
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # ------------------------------------------
                # TASK MUST BE AWAITING REVIEW
                # ------------------------------------------

                if task.status != "REVIEWING":

                    return Response(
                        {
                            "error": (
                                "Only parent tasks awaiting review "
                                "can be accepted."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # ------------------------------------------
                # CHECK SUBTASK COMPLETION
                # ------------------------------------------

                incomplete_subtasks = task.subtasks.exclude(
                    status="COMPLETED"
                )

                if incomplete_subtasks.exists():

                    return Response(
                        {
                            "error": (
                                "The parent task cannot be accepted "
                                "until all subtasks are completed."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # ------------------------------------------
                # ACCEPT TASK
                # ------------------------------------------

                task.status = "COMPLETED"

                task.save(
                    update_fields=[
                        "status",
                        "updated_at"
                    ]
                )

                # ------------------------------------------
                # AWARD BASE COIN + ADDITIONAL COINS
                # ------------------------------------------

                coin_transaction, created = award_parent_task_coins(
                    task,
                    request.user,
                    additional_coins
                )

                if not created:

                    return Response(
                        {
                            "error": (
                                "Coin has already been assigned "
                                "for this task."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                return Response(
                    {
                        "message": (
                            "Task accepted and coins assigned successfully."
                        ),
                        "employee_id": task.assigned_to.employee_id,
                        "task_id": task.id,
                        "task_title": task.title,
                        "base_coins": 1,
                        "additional_coins": additional_coins,
                        "coins_assigned": coin_transaction.amount,
                        "approved_by": request.user.username,
                        "approved_at": coin_transaction.approved_at,
                        "status": task.status
                    },
                    status=status.HTTP_201_CREATED
                )

        except Task.DoesNotExist:

            return Response(
                {
                    "error": "Task not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )


# ==================================================
# ADMIN / MANAGER / HR - PAUSE EVENTS
# ==================================================

class PauseEventListView(APIView):

    permission_classes = [
        IsAuthenticated,
        IsAdminManagerOrHR
    ]

    def get(self, request):

        logger.info(
            "Pause events requested by user: %s",
            request.user.username
        )

        pause_events = PauseEvent.objects.select_related(
            "task",
            "employee",
            "employee__user"
        ).order_by("-paused_at")

        serializer = PauseEventSerializer(
            pause_events,
            many=True
        )

        logger.info(
            "Returning %s pause events to user: %s",
            pause_events.count(),
            request.user.username
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )


# ==================================================
# TASK DETAIL WITH DELETE SUPPORT
# ==================================================

class TaskDetailCRUDView(TaskDetailView):

    def delete(self, request, pk):

        try:
            task = Task.objects.get(pk=pk)

        except Task.DoesNotExist:

            return Response(
                {
                    "error": "Task not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )

        task.delete()

        return Response(
            {
                "message": "Task deleted successfully."
            },
            status=status.HTTP_200_OK
        )
