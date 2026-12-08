from rest_framework import generics, serializers
from rest_framework.permissions import IsAuthenticated

from .models import Project


class EmployeeProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = [
            "id",
            "project_name",
            "status",
            "start_date",
            "end_date",
            "overdue_date",
        ]


class EmployeeProjectListView(generics.ListAPIView):
    """
    Return only the projects assigned to the currently logged-in employee.
    This endpoint is read-only and does not grant project-management access.
    """

    serializer_class = EmployeeProjectSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            Project.objects
            .filter(team_members__user=self.request.user)
            .distinct()
            .order_by("-created_at")
        )