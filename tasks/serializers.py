from rest_framework import serializers

from .models import Task, PauseEvent
from accounts.models import EmployeeProfile


class TaskSerializer(serializers.ModelSerializer):
    assigned_to_name = serializers.CharField(
        source="assigned_to.user.get_full_name",
        read_only=True
    )
    assigned_to_username = serializers.CharField(
        source="assigned_to.user.username",
        read_only=True
    )
    created_by_username = serializers.CharField(
        source="created_by.username",
        read_only=True
    )

    class Meta:
        model = Task
        fields = [
            "id",
            "project",
            "title",
            "description",
            "parent_task",
            "assigned_to",
            "assigned_to_name",
            "assigned_to_username",
            "created_by",
            "created_by_username",
            "priority",
            "due_date",
            "status",
            "milestone_completed",
            "coin_eligible",
            "coin_reward",
            "is_additional_requirement",
            "created_at",
            "updated_at",
            "time_limit_minutes",
            "started_at",
            "completed_at",
            "total_work_seconds",
            "is_paused",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "created_at",
            "updated_at",
            "started_at",
            "completed_at",
            "total_work_seconds",
            "is_paused",
            "milestone_completed",
            "coin_eligible",
        ]

    def validate(self, attrs):
        project = attrs.get(
            "project",
            getattr(self.instance, "project", None)
        )
        assigned_to = attrs.get(
            "assigned_to",
            getattr(self.instance, "assigned_to", None)
        )
        parent_task = attrs.get(
            "parent_task",
            getattr(self.instance, "parent_task", None)
        )
        is_additional_requirement = attrs.get(
            "is_additional_requirement",
            getattr(self.instance, "is_additional_requirement", False)
        )

        if is_additional_requirement and not project:
            raise serializers.ValidationError({
                "is_additional_requirement": (
                    "An additional-requirement task must be linked to a project."
                )
            })

        if (
            self.instance
            and project
            and self.instance.project_id != project.id
            and self.instance.is_additional_requirement
        ):
            linked_requirement = getattr(
                self.instance,
                "additional_requirement",
                None
            )
            if (
                linked_requirement
                and linked_requirement.transactions.exists()
            ):
                raise serializers.ValidationError({
                    "project": (
                        "This additional-requirement task cannot be moved "
                        "to another project after account transactions "
                        "have been recorded."
                    )
                })

        if project and assigned_to:
            if not project.team_members.filter(id=assigned_to.id).exists():
                raise serializers.ValidationError({
                    "assigned_to": (
                        "The assigned employee must be a member of this project."
                    )
                })

        if parent_task:
            if project and parent_task.project_id != project.id:
                raise serializers.ValidationError({
                    "parent_task": (
                        "The parent task must belong to the same project."
                    )
                })

            if self.instance and parent_task.id == self.instance.id:
                raise serializers.ValidationError({
                    "parent_task": "A task cannot be its own parent."
                })

        return attrs


class PauseEventSerializer(serializers.ModelSerializer):
    employee_id = serializers.CharField(
        source="employee.employee_id",
        read_only=True
    )
    employee_name = serializers.CharField(
        source="employee.user.get_full_name",
        read_only=True
    )
    employee_username = serializers.CharField(
        source="employee.user.username",
        read_only=True
    )
    task_title = serializers.CharField(
        source="task.title",
        read_only=True
    )

    class Meta:
        model = PauseEvent
        fields = [
            "id",
            "task",
            "task_title",
            "employee",
            "employee_id",
            "employee_name",
            "employee_username",
            "reason",
            "paused_at",
        ]
        read_only_fields = [
            "id",
            "task_title",
            "employee_id",
            "employee_name",
            "employee_username",
            "paused_at",
        ]
