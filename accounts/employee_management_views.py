from django.db import transaction
from django.db.models import Sum
from django.db.models.deletion import ProtectedError

from rest_framework import status
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import EmployeeProfile
from .serializers import EmployeeUpdateSerializer

from projects.models import Project
from tasks.models import Task, CoinTransaction


class EmployeeDetailView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_admin_profile(self, request):
        try:
            profile = request.user.employee_profile
        except EmployeeProfile.DoesNotExist:
            return None

        if profile.role not in ["SUPER_ADMIN", "HR"]:
            return None

        return profile

    def get_employee(self, employee_id):
        return (
            EmployeeProfile.objects
            .select_related("user")
            .filter(id=employee_id)
            .first()
        )

    def format_duration(self, seconds):
        seconds = max(int(seconds or 0), 0)
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        remaining_seconds = seconds % 60
        return {
            "seconds": seconds,
            "formatted": f"{hours}h {minutes}m {remaining_seconds}s",
        }

    def get_total_points_awarded(self, employee):
        total = (
            CoinTransaction.objects
            .filter(employee=employee, transaction_type="TASK_REWARD")
            .aggregate(total=Sum("amount"))["total"]
        )
        return total or 0

    def get_employee_details(self, request, employee):
        user = employee.user

        photo_url = None
        if employee.profile_photo:
            photo_url = request.build_absolute_uri(employee.profile_photo.url)

        employee_tasks = list(
            Task.objects
            .filter(assigned_to=employee)
            .select_related("project")
            .order_by("-created_at")
        )

        task_data = []
        for task in employee_tasks:
            assigned_seconds = int(task.time_limit_minutes or 0) * 60
            actual_seconds = int(task.total_work_seconds or 0)
            task_data.append({
                "id": task.id,
                "title": task.title,
                "description": task.description,
                "project_id": task.project_id,
                "project_name": task.project.project_name if task.project else None,
                "priority": task.priority,
                "status": task.status,
                "due_date": task.due_date,
                "time_limit_minutes": int(task.time_limit_minutes or 0),
                "assigned_time_minutes": int(task.time_limit_minutes or 0),
                "assigned_time": self.format_duration(assigned_seconds),
                "total_work_seconds": actual_seconds,
                "actual_time_seconds": actual_seconds,
                "actual_time": self.format_duration(actual_seconds),
                "started_at": task.started_at,
                "completed_at": task.completed_at,
            })

        projects = list(
            Project.objects
            .filter(team_members=employee)
            .distinct()
            .order_by("-created_at")
        )

        project_data = []
        for project in projects:
            project_tasks = [task for task in employee_tasks if task.project_id == project.id]
            assigned_seconds = sum(
                int(task.time_limit_minutes or 0) * 60 for task in project_tasks
            )
            actual_seconds = sum(
                int(task.total_work_seconds or 0) for task in project_tasks
            )
            project_data.append({
                "id": project.id,
                "project_name": project.project_name,
                "description": project.description,
                "status": project.status,
                "start_date": project.start_date,
                "end_date": project.end_date,
                "assigned_task_count": len(project_tasks),
                "assigned_time_seconds": assigned_seconds,
                "actual_time_seconds": actual_seconds,
                "assigned_hours": round(assigned_seconds / 3600, 2),
                "completed_hours": round(actual_seconds / 3600, 2),
            })

        available_projects = Project.objects.all().order_by("project_name")
        available_tasks = (
            Task.objects
            .filter(project__team_members=employee)
            .exclude(assigned_to=employee)
            .select_related("project")
            .distinct()
            .order_by("title")
        )
        available_task_data = [
            {
                "id": task.id,
                "title": task.title,
                "project_name": task.project.project_name if task.project else None,
                "project_id": task.project_id,
            }
            for task in available_tasks
        ]
        available_project_data = [
            {
                "id": project.id,
                "project_name": project.project_name,
                "status": project.status,
                "assigned_hours": 0,
                "completed_hours": 0,
            }
            for project in available_projects
        ]

        employee_data = {
            "id": employee.id,
            "employee_id": employee.employee_id,
            "username": user.username,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "phone_number": getattr(employee, "phone_number", ""),
            "designation": getattr(employee, "designation", ""),
            "current_salary": getattr(employee, "current_salary", None),
            "role": employee.role,
            "work_policy": employee.work_policy,
            "joining_date": employee.joining_date,
            "date_of_birth": employee.date_of_birth,
            "lunch_start_time": employee.lunch_start_time,
            "lunch_end_time": employee.lunch_end_time,
            "is_active_employee": employee.is_active_employee,
            "is_activated": employee.is_activated,
            "approval_status": employee.approval_status,
            "profile_photo": photo_url,
        }

        # Never include the stored key in responses to HR or any other role.
        try:
            requester_profile = request.user.employee_profile
        except EmployeeProfile.DoesNotExist:
            requester_profile = None

        if requester_profile and requester_profile.role == "SUPER_ADMIN":
            employee_data["employee_key"] = employee.employee_key

        return {
            "employee": employee_data,
            "total_points_awarded": self.get_total_points_awarded(employee),
            "projects": project_data,
            "tasks": task_data,
            "available_projects": available_project_data,
            "available_tasks": available_task_data,
        }

    def get(self, request, employee_id):
        if self.get_admin_profile(request) is None:
            return Response(
                {"detail": "You do not have permission to view employee details."},
                status=status.HTTP_403_FORBIDDEN,
            )

        employee = self.get_employee(employee_id)
        if employee is None:
            return Response({"detail": "Employee not found."}, status=status.HTTP_404_NOT_FOUND)

        return Response(self.get_employee_details(request, employee), status=status.HTTP_200_OK)

    def put(self, request, employee_id):
        return self.update_employee(request, employee_id)

    def patch(self, request, employee_id):
        return self.update_employee(request, employee_id)

    @transaction.atomic
    def update_employee(self, request, employee_id):
        admin_profile = self.get_admin_profile(request)
        if admin_profile is None:
            return Response(
                {"detail": "You do not have permission to update employees."},
                status=status.HTTP_403_FORBIDDEN,
            )

        employee = (
            EmployeeProfile.objects
            .select_for_update()
            .select_related("user")
            .filter(id=employee_id)
            .first()
        )
        if employee is None:
            return Response({"detail": "Employee not found."}, status=status.HTTP_404_NOT_FOUND)

        if employee.role == "SUPER_ADMIN" and admin_profile.role != "SUPER_ADMIN":
            return Response(
                {"detail": "Only a Super Admin can edit another Super Admin."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # The existing employee_key is editable only by SUPER_ADMIN.
        new_employee_key = None
        if "employee_key" in request.data:
            if admin_profile.role != "SUPER_ADMIN":
                return Response(
                    {"detail": "Only a Super Admin can view or update the employee passkey."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            new_employee_key = str(request.data.get("employee_key", "")).strip().upper()
            if len(new_employee_key) != 5 or not new_employee_key.isalnum() or not new_employee_key.isascii():
                return Response(
                    {"detail": "Employee passkey must contain exactly 5 letters or numbers."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if EmployeeProfile.objects.filter(employee_key=new_employee_key).exclude(id=employee.id).exists():
                return Response(
                    {"detail": "This employee passkey is already assigned. Enter a different passkey."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        serializer = EmployeeUpdateSerializer(employee, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response({"details": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()

        if new_employee_key is not None:
            employee.employee_key = new_employee_key
            employee.save(update_fields=["employee_key"])

        photo = request.FILES.get("profile_photo")
        if photo:
            allowed_types = ["image/jpeg", "image/png", "image/webp"]
            if photo.content_type not in allowed_types:
                return Response(
                    {"detail": "Only JPG, PNG and WebP images are allowed."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if photo.size > 5 * 1024 * 1024:
                return Response(
                    {"detail": "Profile photo must be 5 MB or smaller."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if employee.profile_photo:
                employee.profile_photo.delete(save=False)
            employee.profile_photo = photo
            employee.save(update_fields=["profile_photo", "updated_at"])

        remove_photo = str(request.data.get("remove_profile_photo", "")).lower() == "true"
        if remove_photo and employee.profile_photo:
            employee.profile_photo.delete(save=False)
            employee.profile_photo = None
            employee.save(update_fields=["profile_photo", "updated_at"])

        if "project_ids" in request.data:
            project_ids = request.data.get("project_ids")
            if not isinstance(project_ids, list):
                return Response({"detail": "project_ids must be a list."}, status=status.HTTP_400_BAD_REQUEST)
            try:
                project_ids = [int(project_id) for project_id in project_ids]
            except (ValueError, TypeError):
                return Response({"detail": "Invalid project ID."}, status=status.HTTP_400_BAD_REQUEST)

            selected_projects = Project.objects.filter(id__in=project_ids)
            if selected_projects.count() != len(set(project_ids)):
                return Response(
                    {"detail": "One or more selected projects do not exist."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            employee.projects.set(selected_projects)

        if "tasks" in request.data:
            task_data = request.data.get("tasks")
            if not isinstance(task_data, list):
                return Response({"detail": "Tasks must be provided as a list."}, status=status.HTTP_400_BAD_REQUEST)

            assigned_project_ids = set(employee.projects.values_list("id", flat=True))
            for item in task_data:
                if not isinstance(item, dict) or "id" not in item:
                    return Response({"detail": "Every task must contain a valid ID."}, status=status.HTTP_400_BAD_REQUEST)
                try:
                    task_id = int(item["id"])
                except (ValueError, TypeError):
                    return Response({"detail": "Invalid task ID."}, status=status.HTTP_400_BAD_REQUEST)

                task = Task.objects.select_for_update().filter(id=task_id).first()
                if task is None:
                    return Response({"detail": f"Task {task_id} was not found."}, status=status.HTTP_404_NOT_FOUND)

                if task.assigned_to_id != employee.id:
                    if task.project_id is None or task.project_id not in assigned_project_ids:
                        return Response(
                            {"detail": f'Task "{task.title}" does not belong to one of this employee\'s assigned projects.'},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    task.assigned_to = employee

                if "time_limit_minutes" in item:
                    try:
                        value = int(item["time_limit_minutes"])
                    except (ValueError, TypeError):
                        return Response({"detail": "Invalid allotted task time."}, status=status.HTTP_400_BAD_REQUEST)
                    if value < 0:
                        return Response({"detail": "Allotted task time cannot be negative."}, status=status.HTTP_400_BAD_REQUEST)
                    task.time_limit_minutes = value

                if "total_work_seconds" in item:
                    try:
                        value = int(item["total_work_seconds"])
                    except (ValueError, TypeError):
                        return Response({"detail": "Invalid completed task time."}, status=status.HTTP_400_BAD_REQUEST)
                    if value < 0:
                        return Response({"detail": "Completed task time cannot be negative."}, status=status.HTTP_400_BAD_REQUEST)
                    task.total_work_seconds = value

                if "priority" in item:
                    valid_priorities = [choice[0] for choice in Task.PRIORITY_CHOICES]
                    if item["priority"] not in valid_priorities:
                        return Response({"detail": "Invalid task priority."}, status=status.HTTP_400_BAD_REQUEST)
                    task.priority = item["priority"]

                if "status" in item:
                    valid_statuses = [choice[0] for choice in Task.STATUS_CHOICES]
                    if item["status"] not in valid_statuses:
                        return Response({"detail": "Invalid task status."}, status=status.HTTP_400_BAD_REQUEST)
                    task.status = item["status"]

                if "due_date" in item:
                    from django.utils.dateparse import parse_date
                    due_date = item["due_date"]
                    if due_date in ("", None):
                        task.due_date = None
                    else:
                        parsed_date = parse_date(str(due_date))
                        if parsed_date is None:
                            return Response({"detail": "Invalid task due date."}, status=status.HTTP_400_BAD_REQUEST)
                        task.due_date = parsed_date
                task.save()

        employee.refresh_from_db()
        return Response(
            {
                "message": "Employee details updated successfully.",
                **self.get_employee_details(request, employee),
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request, employee_id):
        admin_profile = self.get_admin_profile(request)
        if admin_profile is None:
            return Response(
                {"detail": "You do not have permission to delete employees."},
                status=status.HTTP_403_FORBIDDEN,
            )

        employee = self.get_employee(employee_id)
        if employee is None:
            return Response({"detail": "Employee not found."}, status=status.HTTP_404_NOT_FOUND)
        if employee.user_id == request.user.id:
            return Response({"detail": "You cannot delete your own account."}, status=status.HTTP_400_BAD_REQUEST)
        if employee.role == "SUPER_ADMIN" and admin_profile.role != "SUPER_ADMIN":
            return Response(
                {"detail": "Only a Super Admin can delete another Super Admin."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if employee.role == "SUPER_ADMIN":
            remaining_super_admins = EmployeeProfile.objects.filter(
                role="SUPER_ADMIN", is_active_employee=True
            ).exclude(id=employee.id).count()
            if remaining_super_admins == 0:
                return Response(
                    {"detail": "The last active Super Admin cannot be deleted."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        employee_id_value = employee.employee_id
        try:
            if employee.profile_photo:
                employee.profile_photo.delete(save=False)
            employee.user.delete()
        except ProtectedError:
            employee.is_active_employee = False
            employee.user.is_active = False
            employee.save(update_fields=["is_active_employee", "updated_at"])
            employee.user.save(update_fields=["is_active"])
            return Response(
                {
                    "message": "Employee has been deactivated because related records prevent permanent deletion.",
                    "employee_id": employee_id_value,
                    "deactivated": True,
                },
                status=status.HTTP_200_OK,
            )

        return Response(
            {"message": "Employee deleted successfully.", "employee_id": employee_id_value},
            status=status.HTTP_200_OK,
        )
