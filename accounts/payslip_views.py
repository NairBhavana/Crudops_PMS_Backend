
from datetime import datetime

from django.utils import timezone

from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status


class MyPaySlipView(APIView):
    """
    Returns the logged-in employee's payslip information.

    Employees can only retrieve their own information.
    Salary is always fetched from EmployeeProfile.current_salary.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        month_value = request.query_params.get("month")

        if not month_value:
            return Response(
                {"error": "Please select a month and year."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            selected_month = datetime.strptime(
                month_value,
                "%Y-%m",
            ).date()
        except (ValueError, TypeError):
            return Response(
                {"error": "Invalid month. Use YYYY-MM format."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            employee = request.user.employee_profile
        except AttributeError:
            return Response(
                {"error": "Employee profile not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        full_name = request.user.get_full_name().strip()

        if not full_name:
            full_name = request.user.username

        return Response(
            {
                "employee_name": full_name,
                "employee_id": employee.employee_id,
                "role": employee.get_role_display(),
                "designation": employee.designation or "",
                "joining_date": (
                    employee.joining_date.isoformat()
                    if employee.joining_date
                    else None
                ),
                "salary_month": selected_month.strftime("%B %Y"),
                "salary_month_value": selected_month.strftime("%Y-%m"),
                "monthly_salary": (
                    str(employee.current_salary)
                    if employee.current_salary is not None
                    else None
                ),
                "generated_at": timezone.localtime().isoformat(),
            },
            status=status.HTTP_200_OK,
        )
