from django.shortcuts import get_object_or_404

from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import ClientProfile
from tasks.models import Task

from .models import (
    Project,
    ProjectCredential,
    ProjectAgreement,
    ProjectMilestone,
)

from .serializers import (
    ProjectSerializer,
    ProjectCredentialSerializer,
    ProjectAgreementSerializer,
    ProjectMilestoneSerializer,
)


class ClientTaskSerializer(serializers.ModelSerializer):
    """
    Client-safe task data. Internal fields (coins, creator, work sessions,
    description, etc.) are deliberately not exposed to clients.
    """

    assigned_to_name = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = [
            "id",
            "project",
            "title",
            "parent_task",
            "priority",
            "due_date",
            "status",
            "is_additional_requirement",
            "time_limit_minutes",
            "total_work_seconds",
            "completed_at",
            "assigned_to_name",
        ]
        read_only_fields = fields

    def get_assigned_to_name(self, obj):
        employee = obj.assigned_to
        user = getattr(employee, "user", None)

        if user:
            return user.get_full_name().strip() or user.get_username()

        return getattr(employee, "employee_id", None) or ""


def get_client_profile(user):
    if not user or not user.is_authenticated or not user.is_active:
        return None

    return ClientProfile.objects.filter(
        user=user,
        user__is_active=True,
    ).first()


def get_client_project(user, project_id):
    client_profile = get_client_profile(user)

    if client_profile is None:
        return None

    return get_object_or_404(
        Project.objects.filter(
            client_profile=client_profile
        ),
        pk=project_id,
    )


def get_team_members(project):
    """Only id and display name of assigned employees (no other details)."""
    members = []

    for employee in project.team_members.select_related("user").all():
        user = getattr(employee, "user", None)

        if user:
            name = user.get_full_name().strip() or user.get_username()
        else:
            name = getattr(employee, "employee_id", None) or "Team member"

        members.append({"id": employee.id, "name": name})

    return members


class ClientProjectListView(APIView):
    """
    GET /api/projects/client-projects/

    List projects belonging to the logged-in client.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        client_profile = get_client_profile(request.user)

        if client_profile is None:
            return Response(
                {
                    "detail": (
                        "This account is not linked to an active "
                        "client profile."
                    )
                },
                status=403,
            )

        projects = Project.objects.filter(
            client_profile=client_profile
        ).order_by("id")

        serializer = ProjectSerializer(
            projects,
            many=True,
            context={"request": request},
        )

        return Response(serializer.data)


class ClientProjectDetailsView(APIView):
    """
    GET /api/projects/client-projects/<project_id>/details/

    Return project details, milestones and tasks (read-only).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        if get_client_profile(request.user) is None:
            return Response(
                {
                    "detail": (
                        "This account is not linked to an active "
                        "client profile."
                    )
                },
                status=403,
            )

        project = get_client_project(
            request.user,
            project_id,
        )

        project_data = dict(
            ProjectSerializer(
                project,
                context={"request": request},
            ).data
        )
        project_data["team_members_detail"] = get_team_members(project)

        milestones = ProjectMilestone.objects.filter(
            project=project
        ).order_by("phase_number", "id")

        milestone_serializer = ProjectMilestoneSerializer(
            milestones,
            many=True,
            context={"request": request},
        )

        tasks = (
            Task.objects.filter(project=project)
            .select_related(
                "project",
                "parent_task",
                "assigned_to",
                "assigned_to__user",
            )
            .order_by("id")
        )

        task_serializer = ClientTaskSerializer(
            tasks,
            many=True,
            context={"request": request},
        )

        return Response({
            "project": project_data,
            "milestones": milestone_serializer.data,
            "tasks": task_serializer.data,
        })


class ClientProjectCredentialsView(APIView):
    """
    GET /api/projects/client-projects/<project_id>/credentials/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        if get_client_profile(request.user) is None:
            return Response(
                {"detail": "Client access only."},
                status=403,
            )

        project = get_client_project(
            request.user,
            project_id,
        )

        credentials = ProjectCredential.objects.filter(
            project=project
        ).order_by("id")

        serializer = ProjectCredentialSerializer(
            credentials,
            many=True,
            context={"request": request},
        )

        return Response(serializer.data)


class ClientProjectAgreementsView(APIView):
    """
    GET /api/projects/client-projects/<project_id>/agreements/
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        if get_client_profile(request.user) is None:
            return Response(
                {"detail": "Client access only."},
                status=403,
            )

        project = get_client_project(
            request.user,
            project_id,
        )

        agreements = ProjectAgreement.objects.filter(
            project=project
        ).order_by("-id")

        serializer = ProjectAgreementSerializer(
            agreements,
            many=True,
            context={"request": request},
        )

        return Response(serializer.data)