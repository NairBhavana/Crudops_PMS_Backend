import secrets
import hashlib

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone
from .company_holiday_models import CompanyHoliday


def generate_employee_key():
    characters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    return "".join(
        secrets.choice(characters)
        for _ in range(5)
    )


class EmployeeProfile(models.Model):

    ROLE_CHOICES = [
        ("SUPER_ADMIN", "Super Admin"),
        ("MANAGER", "Manager / Team Lead"),
        ("EMPLOYEE", "Employee / Developer"),
        ("HR", "HR"),
    ]

    WORK_POLICY_CHOICES = [
        ("OFFICE", "Office"),
        ("WFH", "Work From Home"),
        ("HYBRID", "Hybrid"),
    ]

    APPROVAL_STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("APPROVED", "Approved"),
        ("REJECTED", "Rejected"),
    ]

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="employee_profile"
    )

    employee_id = models.CharField(
        max_length=50,
        unique=True
    )

    employee_key = models.CharField(
        max_length=5,
        unique=True,
        null=True,
        blank=True,
        editable=False
    )

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default="EMPLOYEE"
    )

    designation = models.CharField(
        max_length=100,
        blank=True,
        default=""
    )

    current_salary = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True
    )

    joining_date = models.DateField(
        null=True,
        blank=True
    )

    date_of_birth = models.DateField(
        null=True,
        blank=True,
    )

    work_policy = models.CharField(
        max_length=20,
        choices=WORK_POLICY_CHOICES,
        default="OFFICE"
    )

    lunch_start_time = models.TimeField(
        null=True,
        blank=True
    )

    lunch_end_time = models.TimeField(
        null=True,
        blank=True
    )

    is_active_employee = models.BooleanField(
        default=True
    )

    is_activated = models.BooleanField(
        default=True
    )

    approval_status = models.CharField(
        max_length=20,
        choices=APPROVAL_STATUS_CHOICES,
        default="PENDING"
    )

    # Stores the time when the account details email
    # was successfully accepted by the email backend.
    account_details_email_sent_at = models.DateTimeField(
        null=True,
        blank=True,
        default=None
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    profile_photo = models.ImageField(
        upload_to="employee_photos/",
        null=True,
        blank=True
    )

    def __str__(self):
        return (
            f"{self.employee_id} - "
            f"{self.user.get_full_name()}"
        )


class EmployeeAttendance(models.Model):

    STATUS_CHOICES = [
        ("PRESENT", "Present"),
        ("LEAVE", "Leave"),
        ("HOLIDAY", "Holiday"),
        ("WEEK_OFF", "Week Off"),
    ]

    # Which part of the day the employee was present.
    # Only meaningful when status is PRESENT; existing rows default
    # to FULL_DAY so current records keep their meaning.
    SESSION_CHOICES = [
        ("FULL_DAY", "Full Day"),
        ("FORENOON", "Forenoon"),
        ("AFTERNOON", "Afternoon"),
    ]

    employee = models.ForeignKey(
        EmployeeProfile,
        on_delete=models.CASCADE,
        related_name="attendance_records"
    )

    date = models.DateField()

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES
    )

    session = models.CharField(
        max_length=20,
        choices=SESSION_CHOICES,
        default="FULL_DAY"
    )

    remarks = models.CharField(
        max_length=255,
        blank=True,
        default=""
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["date"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "date"],
                name="unique_employee_attendance_per_day"
            )
        ]

    def __str__(self):
        return (
            f"{self.employee} - "
            f"{self.date} - "
            f"{self.status}"
        )


class CompanyTransaction(models.Model):

    TRANSACTION_TYPE_CHOICES = [
        ("INCOME", "Income"),
        ("EXPENSE", "Expense"),
    ]

    PAYMENT_METHOD_CHOICES = [
        ("CASH", "Cash"),
        ("BANK_TRANSFER", "Bank Transfer"),
        ("UPI", "UPI"),
        ("CARD", "Card"),
        ("CHEQUE", "Cheque"),
        ("OTHER", "Other"),
    ]

    transaction_id = models.CharField(
        max_length=30,
        unique=True,
        editable=False
    )

    transaction_type = models.CharField(
        max_length=10,
        choices=TRANSACTION_TYPE_CHOICES
    )

    category = models.CharField(
        max_length=100
    )

    description = models.TextField(
        blank=True,
        default=""
    )

    party_name = models.CharField(
        max_length=150,
        blank=True,
        default=""
    )

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.01"))
        ]
    )

    transaction_date = models.DateField()

    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHOD_CHOICES,
        default="OTHER"
    )

    reference_number = models.CharField(
        max_length=100,
        blank=True,
        default=""
    )

    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_transactions"
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = [
            "-transaction_date",
            "-created_at"
        ]
        indexes = [
            models.Index(
                fields=["transaction_date"],
                name="company_txn_date_idx"
            ),
            models.Index(
                fields=["transaction_type"],
                name="company_txn_type_idx"
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.transaction_id:
            self.transaction_id = (
                f"TXN-{timezone.now().strftime('%Y%m%d')}-"
                f"{secrets.token_hex(4).upper()}"
            )

        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.transaction_id} - "
            f"{self.get_transaction_type_display()} - "
            f"{self.amount}"
        )


# Retained for compatibility with existing database records.
# New employee creation no longer uses activation tokens.
class ActivationToken(models.Model):

    employee = models.ForeignKey(
        EmployeeProfile,
        on_delete=models.CASCADE,
        related_name="activation_tokens"
    )

    token_hash = models.CharField(
        max_length=64
    )

    expires_at = models.DateTimeField()

    used_at = models.DateTimeField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    revoked_at = models.DateTimeField(
        null=True,
        blank=True
    )

    def is_valid(self):
        return (
            self.used_at is None
            and self.revoked_at is None
            and timezone.now() < self.expires_at
        )

    @staticmethod
    def generate_token():
        raw_token = secrets.token_urlsafe(32)

        token_hash = hashlib.sha256(
            raw_token.encode()
        ).hexdigest()

        return raw_token, token_hash

    @classmethod
    def create_for_employee(cls, employee):
        raw_token, token_hash = cls.generate_token()

        activation_token = cls.objects.create(
            employee=employee,
            token_hash=token_hash,
            expires_at=timezone.now() + timedelta(hours=24)
        )

        return activation_token, raw_token

    def __str__(self):
        return f"Activation - {self.employee.employee_id}"

class ClientProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="client_profile",
    )

    company_name = models.CharField(
        max_length=255,
    )

    client_key = models.CharField(
        max_length=5,
        unique=True,
    )

    account_details_email_sent_at = models.DateTimeField(
        null=True,
        blank=True,
        default=None,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.company_name} - {self.user.username}"