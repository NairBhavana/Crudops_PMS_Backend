
import logging
import re
import secrets
import string

from django.core.mail import send_mail
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.db import transaction, IntegrityError
from django.utils import timezone

from rest_framework.authtoken.models import Token
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import EmployeeProfile, ClientProfile
from .serializers import (
    LoginSerializer,
    CreateEmployeeSerializer,
)


logger = logging.getLogger(__name__)


def generate_unique_employee_key():
    characters = string.ascii_uppercase + string.digits

    while True:
        key = "".join(
            secrets.choice(characters)
            for _ in range(5)
        )

        if not EmployeeProfile.objects.filter(
            employee_key=key
        ).exists():
            return key


def generate_next_employee_id():
    """Generate the next sequential Employee ID from database records."""
    highest_number = 0

    existing_ids = EmployeeProfile.objects.values_list(
        "employee_id",
        flat=True
    )

    for employee_id in existing_ids:
        match = re.fullmatch(
            r"CRD-DEV-(\d{3})",
            str(employee_id or "").strip().upper()
        )

        if match:
            highest_number = max(
                highest_number,
                int(match.group(1))
            )

    next_number = highest_number + 1

    while next_number <= 999:
        candidate = f"CRD-DEV-{next_number:03d}"

        if not EmployeeProfile.objects.filter(
            employee_id__iexact=candidate
        ).exists():
            return candidate

        next_number += 1

    raise ValueError(
        "All Employee IDs from CRD-DEV-001 to CRD-DEV-999 are already in use."
    )


# =========================================================
# LOGIN
# =========================================================

class LoginView(APIView):

    permission_classes = []

    def post(self, request):
        serializer = LoginSerializer(data=request.data)

        if not serializer.is_valid():
            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST
            )

        username = str(
            serializer.validated_data["username"]
        ).strip()

        password = serializer.validated_data["password"]

        if not username or not password:
            return Response(
                {"error": "Username and password are required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        employee = (
            EmployeeProfile.objects
            .select_related("user")
            .filter(user__username__iexact=username)
            .first()
        )

        if employee is not None:
            user = employee.user

            employee_key = str(
                employee.employee_key or ""
            ).strip()

            password_is_valid = user.check_password(password)

            if (
                not password_is_valid
                and employee_key
                and str(password).strip().upper() == employee_key.upper()
            ):
                user.set_password(employee_key)
                user.save(update_fields=["password"])

                password_is_valid = user.check_password(employee_key)

            if not password_is_valid:
                return Response(
                    {
                        "error": (
                            "Invalid username or employee key. "
                            "Check the username and the 5-character "
                            "key sent to your email."
                        )
                    },
                    status=status.HTTP_401_UNAUTHORIZED
                )

            if not user.is_active:
                return Response(
                    {
                        "error": (
                            "This user account is disabled. "
                            "Contact the administrator."
                        )
                    },
                    status=status.HTTP_403_FORBIDDEN
                )

            if not employee.is_active_employee:
                return Response(
                    {"error": "Employee account is inactive."},
                    status=status.HTTP_403_FORBIDDEN
                )

            if employee.approval_status != "APPROVED":

                if employee.approval_status == "PENDING":
                    error_message = "Employee approval is pending."

                elif employee.approval_status == "REJECTED":
                    error_message = "Employee approval was rejected."

                else:
                    error_message = (
                        "Employee account has not been approved."
                    )

                return Response(
                    {"error": error_message},
                    status=status.HTTP_403_FORBIDDEN
                )

        else:
            user_record = User.objects.filter(
                username__iexact=username
            ).first()

            if user_record is None:
                return Response(
                    {
                        "error": (
                            "No account was found for this username. "
                            "Check the username used when the account "
                            "was created."
                        )
                    },
                    status=status.HTTP_401_UNAUTHORIZED
                )

            user = authenticate(
                request=request,
                username=user_record.username,
                password=password
            )

            if user is None:
                return Response(
                    {"error": "Invalid username or password."},
                    status=status.HTTP_401_UNAUTHORIZED
                )

        # Generate a fresh token after every successful login.
        # This replaces any old or invalid token for this user.
        Token.objects.filter(user=user).delete()

        token = Token.objects.create(user=user)

        response_data = {
            "message": "Login successful.",
            "token": token.key,
            "username": user.username,
        }

        if employee is not None:

            response_data.update({
                "employee_id": employee.employee_id,
                "role": employee.role,
            })

        else:
            client_profile = (
                ClientProfile.objects
                .select_related("user")
                .filter(user=user)
                .first()
            )

            if client_profile is not None:
                response_data["role"] = "CLIENT"

            else:
                response_data["role"] = getattr(
                    user,
                    "role",
                    None
                )

        return Response(
            response_data,
            status=status.HTTP_200_OK
        )


# =========================================================
# EMPLOYEE MANAGEMENT
# GET  -> Display employees
# POST -> Create employee
# =========================================================

class CreateEmployeeView(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request):

        # The Add Employee form requests identifiers separately
        # so the existing employee-list response remains compatible.
        if request.query_params.get("next_employee_id") == "1":

            try:
                return Response(
                    {
                        "employee_id": generate_next_employee_id(),
                    },
                    status=status.HTTP_200_OK
                )

            except ValueError as exc:
                return Response(
                    {"error": str(exc)},
                    status=status.HTTP_400_BAD_REQUEST
                )

        employees = (
            EmployeeProfile.objects
            .select_related("user")
            .all()
            .order_by("-created_at")
        )

        employee_data = []

        for employee in employees:

            employee_data.append({
                "id": employee.id,
                "employee_id": employee.employee_id,
                "username": employee.user.username,
                "email": employee.user.email,
                "first_name": employee.user.first_name,
                "last_name": employee.user.last_name,
                "role": employee.role,
                "designation": employee.designation,
                "phone_number": getattr(
                    employee,
                    "phone_number",
                    ""
                ),
                "work_policy": employee.work_policy,
                "joining_date": employee.joining_date,
                "date_of_birth": employee.date_of_birth,
                "current_salary": employee.current_salary,
                "is_activated": employee.is_activated,
                "is_active_employee": employee.is_active_employee,
                "approval_status": employee.approval_status,
            })

        return Response(
            employee_data,
            status=status.HTTP_200_OK
        )

    def post(self, request):

        serializer = CreateEmployeeSerializer(
            data=request.data
        )

        if not serializer.is_valid():
            return Response(
                {
                    "error": "Please correct the employee details.",
                    "details": serializer.errors
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        data = serializer.validated_data

        try:
            with transaction.atomic():

                # Only Employee / Developer accounts receive
                # an automatically generated Employee ID.
                if data["role"] == "EMPLOYEE":

                    # Serialize ID generation requests.
                    User.objects.select_for_update().order_by("pk").first()

                    data["employee_id"] = generate_next_employee_id()

                # Recheck employee ID uniqueness inside transaction.
                if EmployeeProfile.objects.filter(
                    employee_id__iexact=data["employee_id"]
                ).exists():

                    return Response(
                        {
                            "error": "Employee ID is already in use. Please retry.",
                            "details": {
                                "employee_id": [
                                    f'Employee ID "{data["employee_id"]}" is already in use.'
                                ]
                            }
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Recheck username uniqueness.
                if User.objects.filter(
                    username__iexact=data["username"]
                ).exists():

                    return Response(
                        {
                            "error": "Username is already in use.",
                            "details": {
                                "username": [
                                    f'Username "{data["username"]}" is already in use. Please choose a different username.'
                                ]
                            }
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Allow an email already associated with a Client account.
                # Still prevent duplicate employee or other non-client emails.
                existing_email_account = (
                    User.objects
                    .filter(email__iexact=data["email"])
                    .exclude(client_profile__isnull=False)
                    .exists()
                )

                if existing_email_account:
                    return Response(
                        {
                            "error": "Email ID is already registered.",
                            "details": {
                                "email": [
                                    f'Email ID "{data["email"]}" is already registered.'
                                ]
                            }
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                employee_key = generate_unique_employee_key()

                user = User.objects.create_user(
                    username=data["username"],
                    email=data["email"],
                    password=employee_key,
                    first_name=data["first_name"],
                    last_name=data.get("last_name", "")
                )

                employee = EmployeeProfile.objects.create(
                    user=user,
                    employee_id=data["employee_id"],
                    employee_key=employee_key,
                    role=data["role"],
                    designation=data.get(
                        "designation",
                        request.data.get("designation", "")
                    ),
                    joining_date=data.get("joining_date"),
                    date_of_birth=data.get("date_of_birth"),
                    current_salary=data.get("current_salary"),
                    work_policy=data["work_policy"],
                    is_active_employee=bool(
                        request.data.get(
                            "is_active_employee",
                            True
                        )
                    ),
                    is_activated=True
                )

                if any(
                    field.name == "phone_number"
                    for field in EmployeeProfile._meta.get_fields()
                ):

                    employee.phone_number = str(
                        request.data.get("phone_number") or ""
                    ).strip()

                    employee.save(
                        update_fields=[
                            "phone_number",
                            "updated_at"
                        ]
                    )

                # No email is sent during employee creation.
                # Account details email is sent after approval.

        except ValueError as exc:
            return Response(
                {
                    "error": str(exc),
                    "details": {
                        "employee_id": [str(exc)]
                    }
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        except IntegrityError:

            # Database constraints are the final safeguard
            # against simultaneous duplicate requests.
            username = str(
                locals().get("data", {}).get("username")
                or request.data.get("username")
                or ""
            ).strip()

            email = str(
                request.data.get("email") or ""
            ).strip()

            employee_id = str(
                locals().get("data", {}).get("employee_id")
                or request.data.get("employee_id")
                or ""
            ).strip()

            if username and User.objects.filter(
                username__iexact=username
            ).exists():

                field = "username"

                message = (
                    f'Username "{username}" is already in use. '
                    "Please choose a different username."
                )

            elif email and User.objects.filter(
                email__iexact=email
            ).exclude(
                client_profile__isnull=False
            ).exists():

                field = "email"

                message = (
                    f'Email ID "{email}" is already registered.'
                )

            elif employee_id and EmployeeProfile.objects.filter(
                employee_id__iexact=employee_id
            ).exists():

                field = "employee_id"

                message = (
                    f'Employee ID "{employee_id}" is already in use.'
                )

            else:
                field = "details"

                message = (
                    "The employee could not be created because one of the "
                    "submitted values conflicts with an existing record. "
                    "Please refresh the employee list and try again."
                )

            return Response(
                {
                    "error": message,
                    "details": {
                        field: [message]
                    }
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        except Exception:
            logger.exception(
                "Failed to create employee account."
            )

            return Response(
                {
                    "error": (
                        "Unable to create the employee account. "
                        "Please check the server logs."
                    )
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        return Response(
            {
                "message": (
                    "Employee created successfully. "
                    "Account details will be emailed after approval."
                ),
                "employee_id": employee.employee_id,
                "username": employee.user.username,
                "email": employee.user.email,
                "role": employee.role,
                "designation": employee.designation,
                "phone_number": getattr(
                    employee,
                    "phone_number",
                    ""
                ),
                "current_salary": employee.current_salary,
                "approval_status": employee.approval_status,
            },
            status=status.HTTP_201_CREATED
        )


# =========================================================
# APPROVE EMPLOYEE
# =========================================================

class ApproveEmployeeView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, employee_id):

        try:
            profile = request.user.employee_profile

        except EmployeeProfile.DoesNotExist:
            return Response(
                {"error": "Employee profile not found."},
                status=status.HTTP_403_FORBIDDEN
            )

        if profile.role not in ["SUPER_ADMIN", "HR"]:
            return Response(
                {
                    "error": (
                        "You do not have permission to approve employees."
                    )
                },
                status=status.HTTP_403_FORBIDDEN
            )

        email_error = None
        email_sent = False

        try:
            with transaction.atomic():

                employee = (
                    EmployeeProfile.objects
                    .select_for_update()
                    .select_related("user")
                    .get(id=employee_id)
                )

                employee.approval_status = "APPROVED"

                employee.save(
                    update_fields=[
                        "approval_status",
                        "updated_at"
                    ]
                )

                # Send account details email only if not
                # already sent successfully.
                if not employee.account_details_email_sent_at:

                    recipient_email = (
                        employee.user.email or ""
                    ).strip()

                    employee_key = str(
                        employee.employee_key or ""
                    ).strip()

                    if not recipient_email:
                        email_error = (
                            "The employee does not have an email address."
                        )

                    elif not employee_key:
                        email_error = (
                            "The employee account key is missing."
                        )

                    else:
                        try:
                            sent_count = send_mail(
                                subject=(
                                    "Office PMS - Employee Account Details"
                                ),
                                message=f"""
Hello {employee.user.get_full_name() or employee.user.username},

Your Office PMS employee account has been approved successfully.

Login details:

Username: {employee.user.username}

Employee ID: {employee.employee_id}

Employee Key / Password: {employee_key}

You can now log in to the Office PMS system.

Please keep your employee key confidential.

Regards,
Office PMS Team
""",
                                from_email=None,
                                recipient_list=[recipient_email],
                                fail_silently=False
                            )

                            if sent_count != 1:
                                email_error = (
                                    "The email service did not confirm "
                                    "successful delivery."
                                )

                            else:
                                employee.account_details_email_sent_at = (
                                    timezone.now()
                                )

                                employee.save(
                                    update_fields=[
                                        "account_details_email_sent_at",
                                        "updated_at"
                                    ]
                                )

                                email_sent = True

                        except Exception:
                            logger.exception(
                                "Failed to send employee account "
                                "details email for employee ID %s.",
                                employee.employee_id
                            )

                            email_error = (
                                "Unable to send the account details email."
                            )

                else:
                    email_sent = True

        except EmployeeProfile.DoesNotExist:
            return Response(
                {"error": "Employee not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        except Exception:
            logger.exception(
                "Failed to approve employee with database ID %s.",
                employee_id
            )

            return Response(
                {
                    "error": (
                        "Unable to approve the employee. "
                        "Please try again."
                    )
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        if email_error:
            return Response(
                {
                    "message": (
                        "Employee approved successfully, but the "
                        "account details email could not be sent."
                    ),
                    "employee_id": employee.employee_id,
                    "approval_status": employee.approval_status,
                    "email_sent": False,
                    "email_error": (
                        "Please check the email configuration and "
                        "server logs, then retry the approval action."
                    ),
                },
                status=status.HTTP_200_OK
            )

        return Response(
            {
                "message": (
                    "Employee approved successfully. "
                    "Account details email sent successfully."
                ),
                "employee_id": employee.employee_id,
                "approval_status": employee.approval_status,
                "email_sent": email_sent,
            },
            status=status.HTTP_200_OK
        )
