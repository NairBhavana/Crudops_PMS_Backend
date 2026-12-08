
import calendar
from datetime import date

from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import EmployeeProfile


class EmployeeBirthdayView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = getattr(request.user, "employee_profile", None)

        if not profile:
            return Response(
                {"detail": "Employee profile not found."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if profile.role not in ["SUPER_ADMIN", "HR", "MANAGER"]:
            return Response(
                {
                    "detail": (
                        "You do not have permission to view "
                        "employee birthday notifications."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            days = int(request.query_params.get("days", 366))
        except (TypeError, ValueError):
            return Response(
                {"detail": "Days must be a valid number."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if days < 1 or days > 366:
            return Response(
                {"detail": "Days must be between 1 and 366."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        today = timezone.localdate()
        notifications = []

        employees = (
            EmployeeProfile.objects
            .select_related("user")
            .filter(
                is_active_employee=True,
                date_of_birth__isnull=False,
            )
        )

        for employee in employees:
            dob = employee.date_of_birth

            def get_birthday(year):
                day = dob.day

                if dob.month == 2 and day == 29:
                    if not calendar.isleap(year):
                        day = 28

                return date(year, dob.month, day)

            next_birthday = get_birthday(today.year)

            if next_birthday < today:
                next_birthday = get_birthday(today.year + 1)

            days_remaining = (next_birthday - today).days

            if days_remaining > days:
                continue

            user = employee.user

            employee_name = (
                user.get_full_name().strip()
                or user.username
                or employee.employee_id
            )

            if days_remaining == 0:
                message = f"Today is {employee_name}'s birthday!"
            elif days_remaining == 1:
                message = f"{employee_name}'s birthday is tomorrow."
            else:
                message = (
                    f"{employee_name}'s birthday is in "
                    f"{days_remaining} days."
                )

            notifications.append({
                "employee_id": employee.id,
                "employee_code": employee.employee_id,
                "employee_name": employee_name,
                "designation": employee.designation or "",
                "date_of_birth": dob.isoformat(),
                "birthday_date": next_birthday.isoformat(),
                "days_remaining": days_remaining,
                "message": message,
            })

        notifications.sort(
            key=lambda item: (
                item["days_remaining"],
                item["employee_name"].lower(),
            )
        )

        return Response(
            {
                "today": today.isoformat(),
                "days": days,
                "notifications": notifications,
            },
            status=status.HTTP_200_OK,
        )
