import logging
import math

from django.db import transaction
from django.utils import timezone

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .company_holiday_models import CompanyHoliday
from .models import EmployeeAttendance, EmployeeProfile


logger = logging.getLogger(__name__)

VALID_SESSIONS = {
    value for value, _label in EmployeeAttendance.SESSION_CHOICES
}

SESSION_LABELS = dict(EmployeeAttendance.SESSION_CHOICES)


def is_fixed_holiday(day):
    """Sunday, and the 1st and 3rd Saturday of the month.

    Matches isFixedHoliday() in EmployeeAttendanceCalendar.tsx.
    Python: Monday = 0 ... Saturday = 5, Sunday = 6.
    """
    if day.weekday() == 6:
        return True

    if day.weekday() == 5:
        return math.ceil(day.day / 7) in (1, 3)

    return False


def serialize_record(record):
    return {
        "id": record.id,
        "date": record.date.isoformat(),
        "status": record.status,
        "session": record.session,
        "remarks": record.remarks,
    }


class MyAttendanceView(APIView):
    """
    GET  -> the logged-in employee's attendance for a month
            (?year=2026&month=11)
    POST -> mark today's attendance as Full Day / Forenoon / Afternoon
            body: { "date": "YYYY-MM-DD", "status": "PRESENT",
                    "session": "FULL_DAY" | "FORENOON" | "AFTERNOON" }
    """

    permission_classes = [IsAuthenticated]

    def _get_employee(self, request):
        try:
            return request.user.employee_profile
        except EmployeeProfile.DoesNotExist:
            return None

    def get(self, request):
        employee = self._get_employee(request)

        if employee is None:
            return Response(
                {"error": "Employee profile not found."},
                status=status.HTTP_403_FORBIDDEN
            )

        today = timezone.localdate()

        try:
            year = int(request.query_params.get("year", today.year))
            month = int(request.query_params.get("month", today.month))
        except (TypeError, ValueError):
            return Response(
                {"error": "Year and month must be numbers."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not 1 <= month <= 12:
            return Response(
                {"error": "Month must be between 1 and 12."},
                status=status.HTTP_400_BAD_REQUEST
            )

        records = EmployeeAttendance.objects.filter(
            employee=employee,
            date__year=year,
            date__month=month
        ).order_by("date")

        return Response(
            {
                "year": year,
                "month": month,
                "attendance": [
                    serialize_record(record) for record in records
                ],
            },
            status=status.HTTP_200_OK
        )

    def post(self, request):
        employee = self._get_employee(request)

        if employee is None:
            return Response(
                {"error": "Employee profile not found."},
                status=status.HTTP_403_FORBIDDEN
            )

        if not employee.is_active_employee:
            return Response(
                {"error": "Employee account is inactive."},
                status=status.HTTP_403_FORBIDDEN
            )

        session = str(request.data.get("session") or "").strip().upper()

        if session not in VALID_SESSIONS:
            return Response(
                {
                    "error": (
                        "Choose Full Day, Forenoon or Afternoon."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        today = timezone.localdate()

        # Employees can only mark today. A date may be sent by the
        # frontend, but it must match the server's date.
        requested_date = str(request.data.get("date") or "").strip()

        if requested_date and requested_date != today.isoformat():
            return Response(
                {
                    "error": (
                        "You can only mark attendance for today."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if is_fixed_holiday(today):
            return Response(
                {
                    "error": (
                        "Today is a weekly holiday. "
                        "Attendance cannot be marked."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if CompanyHoliday.objects.filter(date=today).exists():
            return Response(
                {
                    "error": (
                        "Today is a company holiday. "
                        "Attendance cannot be marked."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            with transaction.atomic():
                existing = (
                    EmployeeAttendance.objects
                    .select_for_update()
                    .filter(employee=employee, date=today)
                    .first()
                )

                if existing and existing.status != "PRESENT":
                    return Response(
                        {
                            "error": (
                                "Today is already marked as "
                                f"{existing.get_status_display()}. "
                                "Attendance cannot be changed."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                if existing:
                    existing.session = session
                    existing.save(
                        update_fields=["session", "updated_at"]
                    )
                    record = existing
                    created = False
                else:
                    record = EmployeeAttendance.objects.create(
                        employee=employee,
                        date=today,
                        status="PRESENT",
                        session=session
                    )
                    created = True

        except Exception:
            logger.exception(
                "Failed to mark attendance for employee ID %s.",
                employee.employee_id
            )

            return Response(
                {
                    "error": (
                        "Unable to mark attendance. "
                        "Please try again."
                    )
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        return Response(
            {
                "message": (
                    "Attendance marked for today: "
                    f"{SESSION_LABELS[session]}."
                ),
                "attendance": serialize_record(record),
            },
            status=(
                status.HTTP_201_CREATED
                if created
                else status.HTTP_200_OK
            )
        )