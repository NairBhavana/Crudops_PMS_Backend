
from datetime import date
import calendar

from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from .models import EmployeeProfile, EmployeeAttendance


class EmployeeAttendanceCalendarView(APIView):

    permission_classes = [IsAuthenticated]

    def check_access(self, request):
        profile = getattr(request.user, "employee_profile", None)

        if not profile:
            return False

        return profile.role in ["SUPER_ADMIN", "HR", "MANAGER"]

    def get(self, request, employee_id):

        if not self.check_access(request):
            return Response(
                {"error": "You do not have permission to view attendance."},
                status=status.HTTP_403_FORBIDDEN
            )

        employee = get_object_or_404(
            EmployeeProfile,
            id=employee_id
        )

        today = timezone.localdate()

        try:
            year = int(request.query_params.get("year", today.year))
            month = int(request.query_params.get("month", today.month))

            if month < 1 or month > 12:
                raise ValueError

            if year < 1900 or year > 2100:
                raise ValueError

        except (TypeError, ValueError):
            return Response(
                {"error": "Invalid year or month."},
                status=status.HTTP_400_BAD_REQUEST
            )

        records = EmployeeAttendance.objects.filter(
            employee=employee,
            date__year=year,
            date__month=month
        ).order_by("date")

        attendance = [
            {
                "id": record.id,
                "date": record.date.isoformat(),
                "status": record.status,
                "remarks": record.remarks,
            }
            for record in records
        ]

        return Response({
            "employee_id": employee.id,
            "year": year,
            "month": month,
            "days_in_month": calendar.monthrange(year, month)[1],
            "attendance": attendance,
        })

    def post(self, request, employee_id):

        if not self.check_access(request):
            return Response(
                {"error": "You do not have permission to update attendance."},
                status=status.HTTP_403_FORBIDDEN
            )

        employee = get_object_or_404(
            EmployeeProfile,
            id=employee_id
        )

        date_value = request.data.get("date")
        attendance_status = request.data.get("status")
        remarks = request.data.get("remarks", "")

        allowed_statuses = {
            choice[0]
            for choice in EmployeeAttendance.STATUS_CHOICES
        }

        try:
            attendance_date = date.fromisoformat(date_value)
        except (TypeError, ValueError):
            return Response(
                {"error": "Provide a valid date in YYYY-MM-DD format."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if attendance_status not in allowed_statuses:
            return Response(
                {"error": "Invalid attendance status."},
                status=status.HTTP_400_BAD_REQUEST
            )

        record, created = EmployeeAttendance.objects.update_or_create(
            employee=employee,
            date=attendance_date,
            defaults={
                "status": attendance_status,
                "remarks": remarks,
            }
        )

        return Response(
            {
                "message": "Attendance saved successfully.",
                "attendance": {
                    "id": record.id,
                    "date": record.date.isoformat(),
                    "status": record.status,
                    "remarks": record.remarks,
                }
            },
            status=(
                status.HTTP_201_CREATED
                if created
                else status.HTTP_200_OK
            )
        )


class EmployeeAnniversaryView(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request):

        profile = getattr(request.user, "employee_profile", None)

        if not profile or profile.role not in [
            "SUPER_ADMIN", "HR", "MANAGER"
        ]:
            return Response(
                {"error": "You do not have permission."},
                status=status.HTTP_403_FORBIDDEN
            )

        today = timezone.localdate()

        try:
            # Default to 366 days so the employee details page
            # can display the next anniversary even when it is
            # several months away.
            upcoming_days = int(
                request.query_params.get("days", 366)
            )

            if upcoming_days < 1 or upcoming_days > 366:
                raise ValueError

        except (TypeError, ValueError):
            return Response(
                {
                    "error": "Days must be between 1 and 366."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        employees = EmployeeProfile.objects.select_related(
            "user"
        ).filter(
            is_active_employee=True,
            joining_date__isnull=False,
            joining_date__lte=today
        )

        notifications = []

        for employee in employees:

            joining_date = employee.joining_date

            # Calculate this year's anniversary.
            try:
                anniversary = date(
                    today.year,
                    joining_date.month,
                    joining_date.day
                )
            except ValueError:
                # February 29 falls on February 28 in non-leap years.
                anniversary = date(today.year, 2, 28)

            # If this year's anniversary has passed, calculate
            # the next year's anniversary.
            if anniversary < today:
                try:
                    anniversary = date(
                        today.year + 1,
                        joining_date.month,
                        joining_date.day
                    )
                except ValueError:
                    anniversary = date(today.year + 1, 2, 28)

            days_remaining = (anniversary - today).days

            if days_remaining > upcoming_days:
                continue

            years_completed = anniversary.year - joining_date.year

            user = employee.user

            employee_name = (
                user.get_full_name().strip()
                or user.username
                or employee.employee_id
            )

            notifications.append({
                "employee_id": employee.id,
                "employee_code": employee.employee_id,
                "employee_name": employee_name,
                "designation": employee.designation,
                "joining_date": joining_date.isoformat(),
                "anniversary_date": anniversary.isoformat(),
                "years_completed": years_completed,
                "days_remaining": days_remaining,
                "message": (
                    f"{employee_name} will complete "
                    f"{years_completed} year(s) on "
                    f"{anniversary.strftime('%d %B %Y')}."
                )
            })

        notifications.sort(
            key=lambda item: item["days_remaining"]
        )

        return Response({
            "today": today.isoformat(),
            "notifications": notifications
        })
