
import re

from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework import serializers

from .models import EmployeeProfile


# ============================================================
# COMMON VALIDATION FUNCTIONS
# ============================================================

def validate_employee_id_format(value):
    value = value.strip().upper()

    if not re.fullmatch(r"CRD-DEV-\d{3}", value):
        raise serializers.ValidationError(
            "Invalid Employee ID. Use the format CRD-DEV-000 "
            "with exactly 3 digits. Example: CRD-DEV-001."
        )

    return value


def validate_username_format(value):
    value = value.strip()

    if not re.fullmatch(r"[A-Za-z0-9]{1,10}", value):
        raise serializers.ValidationError(
            "Invalid username. Use only letters and numbers. "
            "Maximum length is 10 characters."
        )

    return value


def validate_name_format(value):
    value = value.strip().upper()

    if not value:
        raise serializers.ValidationError("Full Name is required.")

    if not re.fullmatch(r"[A-ZÀ-ÖØ-Þ\s.'’-]+", value):
        raise serializers.ValidationError(
            "Invalid Full Name. Numbers and unsupported special "
            "characters are not allowed."
        )

    if not re.search(r"[A-ZÀ-ÖØ-Þ]", value):
        raise serializers.ValidationError(
            "Please enter a valid Full Name containing letters."
        )

    return value


def validate_date_of_birth(value):
    if value and value > timezone.localdate():
        raise serializers.ValidationError(
            "Date of birth cannot be in the future."
        )

    return value


def validate_phone_number(value):
    value = value.strip()

    if value and not re.fullmatch(r"\+?[0-9\s().-]{7,20}", value):
        raise serializers.ValidationError(
            "Enter a valid phone number containing 7 to 20 characters."
        )

    return value


# ============================================================
# LOGIN SERIALIZER
# ============================================================

class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)


# ============================================================
# CREATE EMPLOYEE SERIALIZER
# ============================================================

class CreateEmployeeSerializer(serializers.Serializer):

    # These are previews only. CreateEmployeeView generates the
    # authoritative values from the database inside its transaction.

    username = serializers.CharField(
        max_length=150,
        required=False,
        allow_blank=True
    )

    email = serializers.EmailField()

    employee_id = serializers.CharField(
        max_length=11,
        required=False,
        allow_blank=True
    )

    first_name = serializers.CharField(max_length=150)

    last_name = serializers.CharField(
        max_length=150,
        required=False,
        allow_blank=True
    )

    phone_number = serializers.CharField(
        max_length=20,
        required=False,
        allow_blank=True
    )

    role = serializers.ChoiceField(
        choices=EmployeeProfile.ROLE_CHOICES,
        default="EMPLOYEE"
    )

    designation = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True
    )

    current_salary = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        min_value=0
    )

    joining_date = serializers.DateField(
        required=False,
        allow_null=True
    )

    date_of_birth = serializers.DateField(
        required=False,
        allow_null=True
    )

    work_policy = serializers.ChoiceField(
        choices=EmployeeProfile.WORK_POLICY_CHOICES,
        default="OFFICE"
    )

    def validate_employee_id(self, value):
        # The server generates the authoritative ID from the database.
        return value.strip().upper()

    def validate_username(self, value):
        # The server generates the authoritative username from the
        # complete Django User table.
        return value.strip()

    def validate_email(self, value):
        value = value.strip()

        # An email may be shared by a Client account and an Employee
        # account. Duplicate non-client accounts remain prohibited.
        existing_account = (
            User.objects
            .filter(email__iexact=value)
            .exclude(client_profile__isnull=False)
            .exists()
        )

        if existing_account:
            raise serializers.ValidationError(
                f'Email ID "{value}" is already registered.'
            )

        return value

    def validate_first_name(self, value):
        return validate_name_format(value)

    def validate_last_name(self, value):
        if not value.strip():
            return ""

        return validate_name_format(value)

    def validate_phone_number(self, value):
        return validate_phone_number(value)

    def validate_designation(self, value):
        return value.strip()

    def validate_date_of_birth(self, value):
        return validate_date_of_birth(value)


# ============================================================
# UPDATE EMPLOYEE SERIALIZER
# ============================================================

class EmployeeUpdateSerializer(serializers.Serializer):

    employee_id = serializers.CharField(
        max_length=50,
        required=False
    )

    username = serializers.CharField(
        max_length=10,
        required=False
    )

    email = serializers.EmailField(required=False)

    first_name = serializers.CharField(
        max_length=150,
        required=False
    )

    last_name = serializers.CharField(
        max_length=150,
        required=False,
        allow_blank=True
    )

    phone_number = serializers.CharField(
        max_length=20,
        required=False,
        allow_blank=True
    )

    role = serializers.ChoiceField(
        choices=EmployeeProfile.ROLE_CHOICES,
        required=False
    )

    designation = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True
    )

    current_salary = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        min_value=0
    )

    joining_date = serializers.DateField(
        required=False,
        allow_null=True
    )

    date_of_birth = serializers.DateField(
        required=False,
        allow_null=True
    )

    work_policy = serializers.ChoiceField(
        choices=EmployeeProfile.WORK_POLICY_CHOICES,
        required=False
    )

    lunch_start_time = serializers.TimeField(
        required=False,
        allow_null=True
    )

    lunch_end_time = serializers.TimeField(
        required=False,
        allow_null=True
    )

    is_active_employee = serializers.BooleanField(
        required=False
    )

    # --------------------------------------------------------
    # FIELD VALIDATION
    # --------------------------------------------------------

    def validate_username(self, value):
        value = validate_username_format(value)

        employee = self.instance

        if User.objects.filter(
            username__iexact=value
        ).exclude(
            id=employee.user_id
        ).exists():
            raise serializers.ValidationError(
                f'Username "{value}" is already in use.'
            )

        return value

    def validate_email(self, value):
        value = value.strip()

        employee = self.instance

        # Allow the same email on a Client account, but prevent
        # duplicate email addresses among non-client accounts.
        existing_account = (
            User.objects
            .filter(email__iexact=value)
            .exclude(id=employee.user_id)
            .exclude(client_profile__isnull=False)
            .exists()
        )

        if existing_account:
            raise serializers.ValidationError(
                f'Email ID "{value}" is already registered.'
            )

        return value

    def validate_first_name(self, value):
        return validate_name_format(value)

    def validate_last_name(self, value):
        if not value.strip():
            return ""

        return validate_name_format(value)

    def validate_phone_number(self, value):
        return validate_phone_number(value)

    def validate_designation(self, value):
        return value.strip()

    def validate_date_of_birth(self, value):
        return validate_date_of_birth(value)

    # --------------------------------------------------------
    # EMPLOYEE UPDATE
    # --------------------------------------------------------

    def update(self, instance, validated_data):
        user_fields = [
            "username",
            "email",
            "first_name",
            "last_name",
        ]

        profile_fields = [
            "employee_id",
            "role",
            "designation",
            "phone_number",
            "current_salary",
            "joining_date",
            "date_of_birth",
            "work_policy",
            "lunch_start_time",
            "lunch_end_time",
            "is_active_employee",
        ]

        # Update linked Django User fields.
        user = instance.user
        user_changed = False

        for field in user_fields:
            if field in validated_data:
                setattr(user, field, validated_data[field])
                user_changed = True

        if user_changed:
            user.save()

        # Update EmployeeProfile fields.
        for field in profile_fields:
            if field in validated_data:
                setattr(
                    instance,
                    field,
                    validated_data[field]
                )

        instance.save()

        return instance
