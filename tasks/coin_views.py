
from django.db import transaction

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminOrManager

from .models import Task, CoinTransaction


class UpdateTaskCoinRewardView(APIView):
    """
    Admin/Manager can update the coin reward of a completed parent task.

    Both Task.coin_reward and the corresponding CoinTransaction.amount
    are updated together to keep the employee's coin balance consistent.
    """

    permission_classes = [
        IsAuthenticated,
        IsAdminOrManager,
    ]

    def patch(self, request, pk):
        raw_coin_reward = request.data.get("coin_reward")

        if isinstance(raw_coin_reward, bool):
            return Response(
                {
                    "error": "Coin reward must be a positive whole number."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            coin_reward = int(raw_coin_reward)
        except (TypeError, ValueError):
            return Response(
                {
                    "error": "Coin reward must be a positive whole number."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if str(raw_coin_reward).strip() != str(coin_reward) or coin_reward < 1:
            return Response(
                {
                    "error": "Coin reward must be a positive whole number."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            with transaction.atomic():
                task = Task.objects.select_for_update().select_related(
                    "assigned_to"
                ).get(pk=pk)

                if task.parent_task_id is not None:
                    return Response(
                        {
                            "error": "Subtasks cannot receive coin rewards."
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                if task.status != "COMPLETED":
                    return Response(
                        {
                            "error": (
                                "Only completed tasks can have their "
                                "coin rewards edited."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                coin_transaction = (
                    CoinTransaction.objects.select_for_update()
                    .filter(
                        employee=task.assigned_to,
                        task=task,
                        transaction_type="TASK_REWARD"
                    )
                    .first()
                )

                if coin_transaction:
                    coin_transaction.amount = coin_reward
                    coin_transaction.save(update_fields=["amount"])
                else:
                    # Handles completed tasks whose reward transaction
                    # was not recorded previously.
                    CoinTransaction.objects.create(
                        employee=task.assigned_to,
                        task=task,
                        amount=coin_reward,
                        transaction_type="TASK_REWARD",
                        reason="Task completion reward.",
                        approved_by=request.user
                    )

                task.coin_reward = coin_reward
                task.coin_eligible = False
                task.save(
                    update_fields=[
                        "coin_reward",
                        "coin_eligible",
                        "updated_at"
                    ]
                )

                return Response(
                    {
                        "message": "Task coin reward updated successfully.",
                        "task_id": task.id,
                        "task_title": task.title,
                        "coin_reward": task.coin_reward,
                        "employee_id": task.assigned_to_id,
                    },
                    status=status.HTTP_200_OK
                )

        except Task.DoesNotExist:
            return Response(
                {
                    "error": "Task not found."
                },
                status=status.HTTP_404_NOT_FOUND
            )
