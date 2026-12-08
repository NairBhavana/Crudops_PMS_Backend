from django.db.models.signals import m2m_changed, pre_save, post_save
from django.dispatch import receiver

from .models import Notification
from projects.models import Project
from tasks.models import Task


def create_project_assignment_notification(project, employee):
    """Create a notification for a newly assigned project employee."""

    if not employee or not employee.user_id:
        return

    Notification.objects.create(
        notification_type="PROJECT_ASSIGNED",
        title="New Project Assigned",
        message=(
            f"You have been assigned to project: "
            f"{project.project_name}"
        ),
        recipient=employee.user,
        related_id=project.pk,
    )


def create_task_assignment_notification(task):
    """Create a notification for a newly assigned task employee."""

    employee = task.assigned_to

    if not employee or not employee.user_id:
        return

    message = f"You have been assigned task: {task.title}"

    if task.project_id:
        message += f" (Project: {task.project.project_name})"

    Notification.objects.create(
        notification_type="TASK_ASSIGNED",
        title="New Task Assigned",
        message=message,
        recipient=employee.user,
        created_by=task.created_by,
        related_id=task.pk,
    )


@receiver(m2m_changed, sender=Project.team_members.through)
def project_team_members_changed(
    sender,
    instance,
    action,
    reverse,
    pk_set,
    **kwargs,
):
    """Notify employees when newly added to a project."""

    if action != "post_add" or not pk_set:
        return

    if not reverse:
        project = instance

        employees = (
            project.team_members.model.objects
            .filter(pk__in=pk_set)
            .select_related("user")
        )

        for employee in employees:
            create_project_assignment_notification(
                project,
                employee,
            )

    else:
        employee = instance

        projects = Project.objects.filter(pk__in=pk_set)

        for project in projects:
            create_project_assignment_notification(
                project,
                employee,
            )


@receiver(pre_save, sender=Task)
def remember_previous_task_assignee(sender, instance, **kwargs):
    """Remember the previous assignee before a task update."""

    if not instance.pk:
        instance._previous_assigned_to_id = None
        return

    instance._previous_assigned_to_id = (
        sender.objects
        .filter(pk=instance.pk)
        .values_list("assigned_to_id", flat=True)
        .first()
    )


@receiver(post_save, sender=Task)
def task_assignment_changed(sender, instance, created, **kwargs):
    """Notify an employee when a task is created or reassigned."""

    if not instance.assigned_to_id:
        return

    previous_assignee_id = getattr(
        instance,
        "_previous_assigned_to_id",
        None,
    )

    if created or previous_assignee_id != instance.assigned_to_id:
        create_task_assignment_notification(instance)