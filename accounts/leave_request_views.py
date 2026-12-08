from datetime import date, timedelta
import logging

from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import EmployeeAttendance, EmployeeProfile
from .company_holiday_models import CompanyHoliday
from .leave_request_models import LeaveRequest


logger = logging.getLogger(__name__)

ADMIN_ROLES = {"SUPER_ADMIN", "HR"}

ATTENDANCE_SESSIONS = dict(EmployeeAttendance.SESSION_CHOICES)


def get_employee_profile(user):
    """Resolve the signed-in user's EmployeeProfile without trusting client IDs."""
    for relation_name in ("employee_profile", "employeeprofile"):
        try:
            profile = getattr(user, relation_name, None)
            if profile is not None:
                return profile
        except (AttributeError, EmployeeProfile.DoesNotExist):
            pass
    try:
        return EmployeeProfile.objects.filter(user=user).first()
    except Exception:
        return None


def get_role(user):
    role = getattr(user, "role", None)
    if not role:
        profile = get_employee_profile(user)
        role = getattr(profile, "role", None) if profile else None
    return role


def is_leave_admin(user):
    return get_role(user) in ADMIN_ROLES


def is_weekly_off(day):
    """Sunday, and the 1st and 3rd Saturday of the month."""
    return day.weekday() == 6 or (
        day.weekday() == 5 and ((day.day - 1) // 7 + 1) in (1, 3)
    )


def serialize_leave(item):
    employee = item.employee
    user = getattr(employee, "user", None)
    first_name = getattr(user, "first_name", "") if user else ""
    last_name = getattr(user, "last_name", "") if user else ""
    name = f"{first_name} {last_name}".strip()
    if not name:
        name = getattr(employee, "employee_id", None) or str(employee)
    return {
        "id": item.id,
        "employee_id": employee.id,
        "employee_name": name,
        "employee_code": getattr(employee, "employee_id", ""),
        "leave_type": item.leave_type,
        "leave_type_display": item.get_leave_type_display(),
        "start_date": item.start_date.isoformat(),
        "end_date": item.end_date.isoformat(),
        "reason": item.reason,
        "status": item.status,
        "decision_remarks": item.decision_remarks,
        "reviewed_at": item.reviewed_at.isoformat() if item.reviewed_at else None,
        "created_at": item.created_at.isoformat(),
    }


class LeaveRequestListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = LeaveRequest.objects.select_related("employee")
        if not is_leave_admin(request.user):
            profile = get_employee_profile(request.user)
            if profile is None:
                return Response({"error": "Employee profile not found."}, status=404)
            queryset = queryset.filter(employee=profile)
        status_filter = request.query_params.get("status")
        if status_filter and status_filter != "ALL":
            if status_filter not in dict(LeaveRequest.STATUS_CHOICES):
                return Response({"error": "Invalid leave status."}, status=400)
            queryset = queryset.filter(status=status_filter)
        employee_id = request.query_params.get("employee_id")
        if employee_id and is_leave_admin(request.user):
            queryset = queryset.filter(employee_id=employee_id)
        return Response({"leave_requests": [serialize_leave(item) for item in queryset]})

    def post(self, request):
        profile = get_employee_profile(request.user)
        if profile is None:
            return Response({"error": "Employee profile not found for the signed-in user."}, status=404)
        try:
            start_date = date.fromisoformat(str(request.data.get("start_date", "")))
            end_date = date.fromisoformat(str(request.data.get("end_date", "")))
        except (TypeError, ValueError):
            return Response({"error": "Enter valid start and end dates in YYYY-MM-DD format."}, status=400)
        leave_type = str(request.data.get("leave_type", "")).upper()
        reason = str(request.data.get("reason", "")).strip()
        if leave_type not in dict(LeaveRequest.LEAVE_TYPE_CHOICES):
            return Response({"error": "Select a valid leave type."}, status=400)
        if end_date < start_date:
            return Response({"error": "End date cannot be earlier than start date."}, status=400)
        if start_date < timezone.localdate():
            return Response({"error": "Leave cannot be requested for a past date."}, status=400)
        if (end_date - start_date).days > 90:
            return Response({"error": "A leave request cannot exceed 91 calendar days."}, status=400)
        if not reason or len(reason) > 1000:
            return Response({"error": "Enter a reason (maximum 1000 characters)."}, status=400)
        overlap = LeaveRequest.objects.filter(
            employee=profile, status__in=["PENDING", "APPROVED"],
            start_date__lte=end_date, end_date__gte=start_date,
        ).exists()
        if overlap:
            return Response({"error": "A pending or approved leave request already overlaps these dates."}, status=409)
        leave = LeaveRequest.objects.create(
            employee=profile, leave_type=leave_type, start_date=start_date,
            end_date=end_date, reason=reason,
        )

        # Notify every active HR account with a registered email address.
        hr_recipients = list(
            EmployeeProfile.objects.filter(
                role="HR",
                is_active_employee=True,
            )
            .exclude(user__email__isnull=True)
            .exclude(user__email__exact="")
            .values_list("user__email", flat=True)
            .distinct()
        )

        email_sent = False
        if hr_recipients:
            employee_user = getattr(profile, "user", None)
            employee_name = " ".join(
                part for part in [
                    getattr(employee_user, "first_name", ""),
                    getattr(employee_user, "last_name", ""),
                ] if part
            ).strip() or getattr(profile, "employee_id", "An employee")
            subject = f"New leave request from {employee_name}"
            message = (
                "A new leave request has been submitted and is waiting for HR review.\n\n"
                f"Employee: {employee_name}\n"
                f"Employee ID: {getattr(profile, 'employee_id', '')}\n"
                f"Leave type: {leave.get_leave_type_display()}\n"
                f"From: {leave.start_date.isoformat()}\n"
                f"To: {leave.end_date.isoformat()}\n"
                f"Reason: {leave.reason}\n\n"
                "Please sign in to the PMS portal to review this request."
            )
            try:
                email_sent = bool(send_mail(
                    subject,
                    message,
                    None,
                    hr_recipients,
                    fail_silently=False,
                ))
            except Exception:
                logger.exception("Unable to send leave request notification to HR.")

        response_message = "Leave request submitted successfully."
        if email_sent:
            response_message += " HR has been notified by email."
        elif not hr_recipients:
            response_message += " No active HR email address is configured, so an email could not be sent."
        else:
            response_message += " The request was saved, but the HR notification email could not be sent. Check the Django email settings."

        return Response({
            "message": response_message,
            "email_notification_sent": email_sent,
            "leave_request": serialize_leave(leave),
        }, status=201)


class LeaveRequestDecisionView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, leave_id):
        try:
            leave = LeaveRequest.objects.select_related("employee").get(pk=leave_id)
        except LeaveRequest.DoesNotExist:
            return Response({"error": "Leave request not found."}, status=404)

        action = str(request.data.get("action", "")).upper()
        remarks = str(request.data.get("remarks", "")).strip()

        if action == "CANCEL":
            profile = get_employee_profile(request.user)
            if profile is None or leave.employee_id != profile.id or leave.status != "PENDING":
                return Response({"error": "Only the applicant can cancel a pending request."}, status=403)
            leave.status = "CANCELLED"
            leave.save(update_fields=["status", "updated_at"])
            return Response({"message": "Leave request cancelled.", "leave_request": serialize_leave(leave)})

        if not is_leave_admin(request.user):
            return Response({"error": "You do not have permission to review leave requests."}, status=403)
        if leave.status != "PENDING":
            return Response({"error": "Only pending leave requests can be reviewed."}, status=409)
        if action not in {"APPROVE", "REJECT"}:
            return Response({"error": "Action must be APPROVE or REJECT."}, status=400)
        if action == "REJECT" and not remarks:
            return Response({"error": "Provide a reason when rejecting a leave request."}, status=400)
        if len(remarks) > 500:
            return Response({"error": "Decision remarks cannot exceed 500 characters."}, status=400)

        with transaction.atomic():
            leave.status = "APPROVED" if action == "APPROVE" else "REJECTED"
            leave.decision_remarks = remarks
            leave.reviewed_by = request.user
            leave.reviewed_at = timezone.now()
            leave.save(update_fields=["status", "decision_remarks", "reviewed_by", "reviewed_at", "updated_at"])

            if action == "APPROVE":
                current = leave.start_date
                company_holidays = set(CompanyHoliday.objects.filter(
                    date__range=(leave.start_date, leave.end_date)
                ).values_list("date", flat=True))
                while current <= leave.end_date:
                    is_weekly_off = current.weekday() == 6 or (
                        current.weekday() == 5 and ((current.day - 1) // 7 + 1) in (1, 3)
                    )
                    if not is_weekly_off and current not in company_holidays:
                        EmployeeAttendance.objects.update_or_create(
                            employee=leave.employee,
                            date=current,
                            defaults={"status": "LEAVE", "remarks": f"Approved {leave.get_leave_type_display()}"},
                        )
                    current += timedelta(days=1)

        return Response({
            "message": "Leave request approved." if action == "APPROVE" else "Leave request rejected.",
            "leave_request": serialize_leave(leave),
        })


class MyAttendanceCalendarView(APIView):
    """
    GET  -> the authenticated employee's attendance and shared holidays.
    POST -> mark today's attendance as Full Day, Forenoon or Afternoon.
            body: {"date": "YYYY-MM-DD", "status": "PRESENT",
                   "session": "FULL_DAY" | "FORENOON" | "AFTERNOON"}
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = get_employee_profile(request.user)
        if profile is None:
            return Response({"error": "Employee profile not found for the signed-in user."}, status=404)

        try:
            year = int(request.query_params.get("year", timezone.localdate().year))
            month = int(request.query_params.get("month", timezone.localdate().month))
            if month < 1 or month > 12 or year < 2000 or year > 2100:
                raise ValueError
        except (TypeError, ValueError):
            return Response({"error": "Enter a valid year and month."}, status=400)

        attendance = EmployeeAttendance.objects.filter(
            employee=profile,
            date__year=year,
            date__month=month,
        ).order_by("date")
        holidays = CompanyHoliday.objects.filter(
            date__year=year,
            date__month=month,
        ).order_by("date")

        return Response({
            "year": year,
            "month": month,
            "attendance": [
                {
                    "id": item.id,
                    "date": item.date.isoformat(),
                    "status": item.status,
                    "session": item.session,
                    "remarks": item.remarks,
                }
                for item in attendance
            ],
            "holidays": [
                {
                    "id": item.id,
                    "date": item.date.isoformat(),
                    "name": item.name,
                    "remarks": item.remarks,
                }
                for item in holidays
            ],
        })

    def post(self, request):
        profile = get_employee_profile(request.user)
        if profile is None:
            return Response({"error": "Employee profile not found for the signed-in user."}, status=404)

        if not profile.is_active_employee:
            return Response({"error": "Employee account is inactive."}, status=403)

        session = str(request.data.get("session", "")).strip().upper()
        if session not in ATTENDANCE_SESSIONS:
            return Response({"error": "Choose Full Day, Forenoon or Afternoon."}, status=400)

        today = timezone.localdate()

        # Employees can only mark today. The client may send the date, but it
        # must match the server's date.
        requested_date = str(request.data.get("date", "")).strip()
        if requested_date and requested_date != today.isoformat():
            return Response({"error": "You can only mark attendance for today."}, status=400)

        if is_weekly_off(today):
            return Response({"error": "Today is a weekly holiday. Attendance cannot be marked."}, status=400)

        if CompanyHoliday.objects.filter(date=today).exists():
            return Response({"error": "Today is a company holiday. Attendance cannot be marked."}, status=400)

        with transaction.atomic():
            record = (
                EmployeeAttendance.objects
                .select_for_update()
                .filter(employee=profile, date=today)
                .first()
            )

            if record is not None and record.status != "PRESENT":
                return Response(
                    {
                        "error": (
                            f"Today is already marked as {record.get_status_display()}. "
                            "Attendance cannot be changed."
                        )
                    },
                    status=400,
                )

            if record is None:
                record = EmployeeAttendance.objects.create(
                    employee=profile,
                    date=today,
                    status="PRESENT",
                    session=session,
                )
                created = True
            else:
                record.session = session
                record.save(update_fields=["session", "updated_at"])
                created = False

        return Response(
            {
                "message": f"Attendance marked for today: {ATTENDANCE_SESSIONS[session]}.",
                "attendance": {
                    "id": record.id,
                    "date": record.date.isoformat(),
                    "status": record.status,
                    "session": record.session,
                    "remarks": record.remarks,
                },
            },
            status=201 if created else 200,
        )