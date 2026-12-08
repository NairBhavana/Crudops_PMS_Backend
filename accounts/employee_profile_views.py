from django.shortcuts import get_object_or_404

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import EmployeeProfile
from projects.models import Project
from tasks.models import Task


class MyEmployeeProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        employee = get_object_or_404(
            EmployeeProfile.objects.select_related("user"),
            user=request.user,
        )

        projects = (
            Project.objects
            .filter(team_members=employee)
            .distinct()
            .order_by("-created_at")
        )

        project_ids = projects.values_list("id", flat=True)

        tasks = (
            Task.objects
            .filter(
                assigned_to=employee,
                project_id__in=project_ids,
            )
            .select_related("project", "parent_task")
            .order_by("project_id", "due_date", "id")
        )

        project_data = []

        for project in projects:
            project_tasks = tasks.filter(project_id=project.id)

            task_data = [
                {
                    "id": task.id,
                    "title": task.title,
                    "description": task.description or "",
                    "priority": task.priority,
                    "priority_display": task.get_priority_display(),
                    "status": task.status,
                    "status_display": task.get_status_display(),
                    "due_date": (
                        task.due_date.isoformat()
                        if task.due_date
                        else None
                    ),
                    "time_limit_minutes": task.time_limit_minutes,
                    "total_work_seconds": task.total_work_seconds,
                    "coin_reward": task.coin_reward,
                    "parent_task": task.parent_task_id,
                }
                for task in project_tasks
            ]

            project_data.append(
                {
                    "id": project.id,
                    "project_name": project.project_name,
                    "description": project.description,
                    "status": project.status,
                    "status_display": project.get_status_display(),
                    "start_date": (
                        project.start_date.isoformat()
                        if project.start_date
                        else None
                    ),
                    "end_date": (
                        project.end_date.isoformat()
                        if project.end_date
                        else None
                    ),
                    "tasks": task_data,
                }
            )

        return Response(
            {
                "employee": {
                    "id": employee.id,
                    "employee_id": employee.employee_id,
                    "username": employee.user.username,
                    "first_name": employee.user.first_name,
                    "last_name": employee.user.last_name,
                    "email": employee.user.email,
                    "role": employee.role,
                    "designation": employee.designation,
                    "work_policy": employee.work_policy,
                    "joining_date": (
                        employee.joining_date.isoformat()
                        if employee.joining_date
                        else None
                    ),
                    "profile_photo": (
                        request.build_absolute_uri(employee.profile_photo.url)
                        if employee.profile_photo
                        else None
                    ),
                },
                "projects": project_data,
                "total_projects": len(project_data),
                "total_tasks": sum(
                    len(project["tasks"])
                    for project in project_data
                ),
            },
            status=status.HTTP_200_OK,
        )