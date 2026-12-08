from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Sum
from django.utils import timezone


class ProjectAccountEntry(models.Model):
    """A client payment due or a third-party project expense."""
    ENTRY_TYPES = [
        ("CLIENT_DUE", "Client Payment Due"),
        ("THIRD_PARTY", "Third-Party Expense"),
    ]

    project = models.ForeignKey(
        "projects.Project", on_delete=models.CASCADE,
        related_name="account_entries",
    )
    entry_type = models.CharField(max_length=20, choices=ENTRY_TYPES)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    vendor_name = models.CharField(max_length=200, blank=True)
    entry_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField(null=True, blank=True)
    amount_to_pay = models.DecimalField(max_digits=14, decimal_places=2)
    invoice_file = models.FileField(
        upload_to="project_account_entries/invoices/", null=True, blank=True
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="created_project_account_entries",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="updated_project_account_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-entry_date", "-id"]

    @property
    def amount_paid(self):
        return self.payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    @property
    def balance_due(self):
        return max(Decimal("0.00"), self.amount_to_pay - self.amount_paid)

    @property
    def status(self):
        if self.balance_due <= 0:
            return "PAID"
        if self.due_date and self.due_date < timezone.localdate():
            return "OVERDUE"
        if self.amount_paid > 0:
            return "PARTIALLY_PAID"
        return "PENDING"

    def clean(self):
        if self.amount_to_pay is None or self.amount_to_pay <= 0:
            raise ValidationError({"amount_to_pay": "Amount must be greater than zero."})
        if self.entry_type == "THIRD_PARTY" and not self.vendor_name.strip():
            raise ValidationError({"vendor_name": "Vendor name is required for third-party expenses."})
        if self.due_date and self.due_date < self.entry_date:
            raise ValidationError({"due_date": "Due date cannot be before the entry date."})

    def __str__(self):
        return f"{self.title} - {self.project}"


class ProjectAccountPayment(models.Model):
    entry = models.ForeignKey(
        ProjectAccountEntry, on_delete=models.CASCADE, related_name="payments"
    )
    payment_date = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    description = models.CharField(max_length=500, blank=True)
    bill_file = models.FileField(
        upload_to="project_account_entries/payment_bills/", null=True, blank=True
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="recorded_project_account_payments",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["payment_date", "id"]

    def clean(self):
        if self.amount is None or self.amount <= 0:
            raise ValidationError({"amount": "Payment must be greater than zero."})
        already_paid = self.entry.amount_paid
        if self.pk:
            old = ProjectAccountPayment.objects.filter(pk=self.pk).first()
            if old:
                already_paid -= old.amount
        if already_paid + self.amount > self.entry.amount_to_pay:
            raise ValidationError({"amount": "Payment cannot exceed the remaining balance."})

    def __str__(self):
        return f"{self.amount} paid for {self.entry}"

class ProjectAccountEntryHistory(models.Model):
    entry = models.ForeignKey(
        ProjectAccountEntry, on_delete=models.CASCADE, related_name="edit_history"
    )
    previous_values = models.JSONField(default=dict)
    new_values = models.JSONField(default=dict)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="project_account_entry_changes",
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at", "-id"]


class ProjectAccountInvoice(models.Model):
    """An invoice document attached to an existing obligation; it never adds an amount due."""
    project = models.ForeignKey(
        "projects.Project", on_delete=models.CASCADE, related_name="account_invoices"
    )
    milestone = models.ForeignKey(
        "projects.ProjectMilestone", null=True, blank=True, on_delete=models.CASCADE,
        related_name="account_invoices",
    )
    additional_requirement = models.ForeignKey(
        "projects.ProjectAdditionalRequirement", null=True, blank=True, on_delete=models.CASCADE,
        related_name="account_invoices",
    )
    entry = models.ForeignKey(
        "projects.ProjectAccountEntry", null=True, blank=True, on_delete=models.CASCADE,
        related_name="account_invoices",
    )
    description = models.CharField(max_length=500, blank=True)
    invoice_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField(null=True, blank=True)
    invoice_file = models.FileField(upload_to="project_account_invoices/",)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="uploaded_project_account_invoices",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-invoice_date", "-id"]

    def clean(self):
        targets = [self.milestone_id, self.additional_requirement_id, self.entry_id]
        if sum(value is not None for value in targets) != 1:
            raise ValidationError("An invoice must be linked to exactly one existing obligation.")
        target = self.milestone or self.additional_requirement or self.entry
        if target and target.project_id != self.project_id:
            raise ValidationError("Invoice and obligation must belong to the same project.")
        if self.due_date and self.invoice_date and self.due_date < self.invoice_date:
            raise ValidationError({"due_date": "Due date cannot be before invoice date."})

    def __str__(self):
        return f"Invoice document #{self.pk} for project #{self.project_id}"
