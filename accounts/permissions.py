from rest_framework.permissions import BasePermission


class IsAdminOrManager(BasePermission):

    message = "Only Admin or Manager users can access this functionality."

    def has_permission(self, request, view):

        if not request.user or not request.user.is_authenticated:
            return False

        try:
            employee_profile = request.user.employee_profile

            return employee_profile.role in [
                "SUPER_ADMIN",
                "MANAGER",
            ]

        except Exception:
            return False

class IsAdminManagerOrHR(BasePermission):

    message = "Only Admin, Manager, or HR users can access this functionality."

    def has_permission(self, request, view):

        if not request.user or not request.user.is_authenticated:
            return False

        try:
            employee_profile = request.user.employee_profile

            return employee_profile.role in [
                "SUPER_ADMIN",
                "MANAGER",
                "HR",
            ]

        except Exception:
            return False