
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from accounts.models import EmployeeProfile, ClientProfile


class Project(models.Model):
    STATUS_CHOICES = [
        ("ACTIVE", "Active"),
        ("COMPLETED", "Completed"),
        ("ON_HOLD", "On Hold"),
        ("INACTIVE", "Inactive"),
    ]

    project_name = models.CharField(max_length=200)
    description = models.TextField()
    client_company_name = models.CharField(max_length=255, blank=True, default="")
    client_address = models.TextField(blank=True, default="")
    client_email = models.EmailField(max_length=254, blank=True, default="")
    client_profile = models.ForeignKey(
        ClientProfile,
        on_delete=models.SET_NULL,
        related_name="projects",
        null=True,
        blank=True,
    )
    client_phone_number = models.CharField(max_length=30, blank=True, default="")
    contact_person_name = models.CharField(max_length=255, blank=True, default="")
    contact_phone_number = models.CharField(max_length=30, blank=True, default="")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    overdue_date = models.DateField(null=True, blank=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="ACTIVE",
    )

    team_members = models.ManyToManyField(
        EmployeeProfile,
        related_name="projects",
        blank=True,
    )

    total_budget = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    amount_received = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    outstanding_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    total_assigned_hours = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if self.total_budget is not None and self.total_budget < 0:
            raise ValidationError("Total budget cannot be negative.")

        if self.amount_received is not None and self.amount_received < 0:
            raise ValidationError("Amount received cannot be negative.")

        if (
            self.total_budget is not None
            and self.amount_received is not None
            and self.amount_received > self.total_budget
        ):
            raise ValidationError(
                "Amount received cannot exceed total budget."
            )

        if (
            self.total_assigned_hours is not None
            and self.total_assigned_hours < 0
        ):
            raise ValidationError(
                "Assigned hours cannot be negative."
            )

        if self.end_date and self.end_date < self.start_date:
            raise ValidationError(
                "End date cannot be earlier than start date."
            )

        if self.overdue_date and self.overdue_date < self.start_date:
            raise ValidationError(
                "Overdue date cannot be earlier than start date."
            )

        if self.total_budget is not None:
            received = self.amount_received or Decimal("0.00")
            self.outstanding_amount = max(
                Decimal("0.00"),
                self.total_budget - received,
            )

        super().save(*args, **kwargs)

    def __str__(self):
        return self.project_name


class ProjectBudgetHistory(models.Model):
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="budget_history",
    )

    previous_total_budget = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    new_total_budget = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    previous_amount_received = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    new_amount_received = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )

    reason = models.TextField()

    document = models.FileField(
        upload_to="project_budget_documents/",
        null=True,
        blank=True,
    )

    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="project_budget_changes",
    )

    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at", "-id"]

    def __str__(self):
        return f"Budget history - {self.project.project_name}"


class ProjectCredential(models.Model):
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="credentials",
    )

    fields = models.JSONField(default=list, blank=True)

    document = models.FileField(
        upload_to="project_credentials/",
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Credentials - {self.project.project_name}"

    def delete(self, *args, **kwargs):
        from django.core.files.storage import default_storage

        field_documents = {
            field.get("document")
            for field in (
                self.fields if isinstance(self.fields, list) else []
            )
            if isinstance(field, dict) and field.get("document")
        }

        legacy_document = self.document

        legacy_storage = (
            legacy_document.storage if legacy_document else None
        )
        legacy_name = (
            legacy_document.name if legacy_document else None
        )

        super().delete(*args, **kwargs)

        for path in field_documents:
            if path and not str(path).startswith(
                ("http://", "https://")
            ):
                default_storage.delete(path)

        if legacy_storage and legacy_name:
            legacy_storage.delete(legacy_name)


class ProjectMilestone(models.Model):
    PHASE_CHOICES = [
        (1, "Milestone 1"),
        (2, "Milestone 2"),
        (3, "Milestone 3"),
    ]

    STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("OVERDUE", "Overdue"),
        ("PARTIALLY_PAID", "Partial"),
        ("PAID", "Paid"),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="milestones",
    )

    phase_number = models.PositiveSmallIntegerField(
        choices=PHASE_CHOICES,
        null=True,
        blank=True,
    )

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    # Manually maintained paid value. Transactions do not modify this field.
    amount_paid = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    due_date = models.DateField()

    invoice_file = models.FileField(
        upload_to="project_milestones/invoices/",
        null=True,
        blank=True,
    )
    bill_file = models.FileField(
        upload_to="project_milestones/bills/",
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="PENDING",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["phase_number", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "phase_number"],
                name="unique_project_milestone_phase",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.phase_number is not None:
            title_by_phase = dict(self.PHASE_CHOICES)

            if self.phase_number in title_by_phase:
                if self.pk:
                    previous = (
                        ProjectMilestone.objects
                        .filter(pk=self.pk)
                        .only("phase_number")
                        .first()
                    )

                    if (
                        previous
                        and previous.phase_number is not None
                        and previous.phase_number != self.phase_number
                    ):
                        raise ValidationError(
                            "An original milestone phase cannot be changed."
                        )

                self.title = title_by_phase[self.phase_number]
            elif self.phase_number < 4:
                raise ValidationError(
                    "Milestone numbers 1, 2, and 3 are reserved for the original milestones."
                )

        if self.amount is not None and self.amount < 0:
            raise ValidationError(
                "Milestone amount cannot be negative."
            )

        if self.amount_paid is not None and self.amount_paid < 0:
            raise ValidationError("Paid amount cannot be negative.")

        if self.amount_paid is not None and self.amount_paid > self.amount:
            raise ValidationError("Paid amount cannot exceed the milestone amount.")

        if self.amount_paid >= self.amount and self.amount > 0:
            self.status = "PAID"
        elif self.amount_paid > 0:
            self.status = "PARTIALLY_PAID"
        elif self.status not in ("PENDING", "OVERDUE"):
            self.status = "PENDING"

        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        # The original three numbered milestones remain protected. Milestones
        # numbered 4 and above are additional entries and may be removed.
        if self.phase_number in (1, 2, 3):
            raise ValidationError(
                "The three original project milestones are fixed and cannot be deleted."
            )
        return super().delete(*args, **kwargs)

    def refresh_status(self):
        """Refresh status from the manually saved amount_paid field only."""
        if self.amount_paid >= self.amount and self.amount > 0:
            self.status = "PAID"
        elif self.amount_paid > 0:
            self.status = "PARTIALLY_PAID"
        elif self.status not in ("PENDING", "OVERDUE"):
            self.status = "PENDING"

        self.save(update_fields=["status", "updated_at"])

    def __str__(self):
        return f"{self.project} - {self.title}"


class ProjectMilestoneHistory(models.Model):
    """Immutable snapshot of a milestone edit, including its optional document."""

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="milestone_history"
    )
    milestone = models.ForeignKey(
        ProjectMilestone, on_delete=models.CASCADE, related_name="edit_history"
    )
    previous_values = models.JSONField(default=dict)
    new_values = models.JSONField(default=dict)
    document = models.FileField(
        upload_to="project_milestone_history/", null=True, blank=True
    )
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="project_milestone_changes"
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at", "-id"]

    def __str__(self):
        return f"{self.milestone} changed at {self.changed_at}"



class ProjectAdditionalRequirement(models.Model):
    """
    An additional project requirement is separate from the three
    predefined project milestones.

    A task-linked requirement is created automatically when a task
    is marked as an additional requirement.
    """

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="additional_requirements",
    )

    # One additional requirement can be linked to one task.
    # A manually created requirement can have no linked task.
    task = models.OneToOneField(
        "tasks.Task",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="additional_requirement",
    )

    title = models.CharField(max_length=200)
    description = models.TextField()

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    due_date = models.DateField(null=True, blank=True)

    STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("OVERDUE", "Overdue"),
        ("PARTIALLY_PAID", "Partial"),
        ("PAID", "Paid"),
    ]
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="PENDING",
    )

    quotation = models.FileField(
        upload_to="additional_requirements/quotations/",
        null=True,
        blank=True,
    )

    supporting_document = models.FileField(
        upload_to="additional_requirements/supporting_documents/",
        null=True,
        blank=True,
    )

    invoice_file = models.FileField(
        upload_to="additional_requirements/invoices/",
        null=True,
        blank=True,
    )
    bill_file = models.FileField(
        upload_to="additional_requirements/bills/",
        null=True,
        blank=True,
    )

    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="updated_project_requirements",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def save(self, *args, **kwargs):
        if self.amount is not None and self.amount < 0:
            raise ValidationError(
                "Additional requirement amount cannot be negative."
            )

        # Manually created requirements must have a positive amount.
        # Task-linked requirements may initially have an amount of zero.
        if self.task_id is None and (
            self.amount is None or self.amount <= 0
        ):
            raise ValidationError(
                "Additional requirement amount must be greater than zero."
            )

        super().save(*args, **kwargs)

    @property
    def amount_paid(self):
        payments = self.transactions.filter(
            transaction_type="PAYMENT"
        ).aggregate(total=models.Sum("amount"))["total"] or Decimal("0.00")
        refunds = self.transactions.filter(
            transaction_type="REFUND"
        ).aggregate(total=models.Sum("amount"))["total"] or Decimal("0.00")
        return max(Decimal("0.00"), payments - refunds)

    @property
    def outstanding_amount(self):
        return max(Decimal("0.00"), self.amount - self.amount_paid)

    def refresh_status(self):
        paid = self.amount_paid
        if self.amount > 0 and paid >= self.amount:
            self.status = "PAID"
        elif paid > 0:
            self.status = "PARTIALLY_PAID"
        elif self.status not in ("PENDING", "OVERDUE"):
            self.status = "PENDING"
        self.save(update_fields=["status", "updated_at"])

    def __str__(self):
        return f"{self.title} - {self.project.project_name}"


class ProjectTransaction(models.Model):
    TRANSACTION_TYPE_CHOICES = [
        ("PAYMENT", "Payment"),
        ("EXPENSE", "Expense"),
        ("REFUND", "Refund"),
    ]

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="transactions",
    )

    milestone = models.ForeignKey(
        ProjectMilestone,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transactions",
    )

    additional_requirement = models.ForeignKey(
        ProjectAdditionalRequirement,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transactions",
    )

    transaction_type = models.CharField(
        max_length=20,
        choices=TRANSACTION_TYPE_CHOICES,
    )

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    receipt_file = models.FileField(
        upload_to="additional_requirements/receipts/",
        null=True,
        blank=True,
    )

    transaction_date = models.DateField()
    description = models.TextField(blank=True)

    reference_number = models.CharField(
        max_length=200,
        blank=True,
    )

    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="updated_project_transactions"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-transaction_date", "-id"]

    def clean(self):
        super().clean()

        if self.amount is not None and self.amount <= 0:
            raise ValidationError(
                {"amount": "Transaction amount must be greater than zero."}
            )

        if self.milestone_id and self.additional_requirement_id:
            raise ValidationError(
                "A transaction cannot be linked to both a milestone "
                "and an additional requirement."
            )

        if (
            self.milestone_id
            and self.project_id
            and self.milestone.project_id != self.project_id
        ):
            raise ValidationError(
                {
                    "milestone": (
                        "The selected milestone does not belong "
                        "to this project."
                    )
                }
            )

        if (
            self.additional_requirement_id
            and self.project_id
            and self.additional_requirement.project_id != self.project_id
        ):
            raise ValidationError(
                {
                    "additional_requirement": (
                        "The selected additional requirement does not "
                        "belong to this project."
                    )
                }
            )

    def _received_effect(self):
        if self.transaction_type == "PAYMENT":
            return self.amount

        if self.transaction_type == "REFUND":
            return -self.amount

        return Decimal("0.00")

    def save(self, *args, **kwargs):
        with transaction.atomic():
            # Validate links before saving.
            self.clean()

            old_record = None

            if self.pk:
                old_record = (
                    ProjectTransaction.objects
                    .select_for_update()
                    .filter(pk=self.pk)
                    .first()
                )

            old_project_id = (
                old_record.project_id if old_record else None
            )

            old_milestone_id = (
                old_record.milestone_id if old_record else None
            )
            old_requirement_id = (
                old_record.additional_requirement_id if old_record else None
            )

            old_effect = (
                old_record._received_effect()
                if old_record
                else Decimal("0.00")
            )

            super().save(*args, **kwargs)

            affected_project_ids = {self.project_id}

            if old_project_id:
                affected_project_ids.add(old_project_id)

            for project_id in affected_project_ids:
                project = (
                    Project.objects
                    .select_for_update()
                    .get(pk=project_id)
                )

                adjustment = Decimal("0.00")

                if old_record and old_project_id == project_id:
                    adjustment -= old_effect

                if self.project_id == project_id:
                    adjustment += self._received_effect()

                project.amount_received = max(
                    Decimal("0.00"),
                    (project.amount_received or Decimal("0.00"))
                    + adjustment,
                )

                if project.total_budget is not None:
                    project.outstanding_amount = max(
                        Decimal("0.00"),
                        project.total_budget - project.amount_received,
                    )

                project.save(
                    update_fields=[
                        "amount_received",
                        "outstanding_amount",
                        "updated_at",
                    ]
                )

            affected_milestone_ids = {
                milestone_id
                for milestone_id in (
                    old_milestone_id,
                    self.milestone_id,
                )
                if milestone_id is not None
            }

            for milestone_id in affected_milestone_ids:
                milestone = ProjectMilestone.objects.filter(
                    pk=milestone_id
                ).first()

                if milestone:
                    milestone.refresh_status()

            affected_requirement_ids = {
                requirement_id
                for requirement_id in (
                    old_requirement_id,
                    self.additional_requirement_id,
                )
                if requirement_id is not None
            }
            for requirement_id in affected_requirement_ids:
                requirement = ProjectAdditionalRequirement.objects.filter(
                    pk=requirement_id
                ).first()
                if requirement:
                    requirement.refresh_status()

    def delete(self, *args, **kwargs):
        with transaction.atomic():
            project = (
                Project.objects
                .select_for_update()
                .get(pk=self.project_id)
            )

            milestone_id = self.milestone_id
            requirement_id = self.additional_requirement_id

            effect = self._received_effect()

            receipt = self.receipt_file
            receipt_storage = receipt.storage if receipt else None
            receipt_name = receipt.name if receipt else None

            project.amount_received = max(
                Decimal("0.00"),
                (project.amount_received or Decimal("0.00")) - effect,
            )

            if project.total_budget is not None:
                project.outstanding_amount = max(
                    Decimal("0.00"),
                    project.total_budget - project.amount_received,
                )

            project.save(
                update_fields=[
                    "amount_received",
                    "outstanding_amount",
                    "updated_at",
                ]
            )

            super().delete(*args, **kwargs)

            if receipt_storage and receipt_name:
                receipt_storage.delete(receipt_name)

            if milestone_id:
                milestone = ProjectMilestone.objects.filter(
                    pk=milestone_id
                ).first()

                if milestone:
                    milestone.refresh_status()

            if requirement_id:
                requirement = ProjectAdditionalRequirement.objects.filter(
                    pk=requirement_id
                ).first()
                if requirement:
                    requirement.refresh_status()

    def __str__(self):
        return (
            f"{self.transaction_type} - "
            f"{self.project.project_name} - {self.amount}"
        )


class ProjectAgreement(models.Model):
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="agreements",
    )

    title = models.CharField(max_length=200)

    document = models.FileField(
        upload_to="project_agreements/",
    )

    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at", "-id"]

    def delete(self, *args, **kwargs):
        document = self.document

        storage = document.storage if document else None
        document_name = document.name if document else None

        super().delete(*args, **kwargs)

        if storage and document_name:
            storage.delete(document_name)

    def __str__(self):
        return f"{self.title} - {self.project.project_name}"


def initialize_project_milestones(project):
    """
    Ensure that every project has exactly three API-visible fixed phases.

    Existing legacy milestone records are assigned to the first available
    phase in creation order. Additional legacy records are retained but
    remain without a phase number, preserving their linked transactions.
    """

    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=project.pk)

        existing = list(
            ProjectMilestone.objects
            .select_for_update()
            .filter(project=project)
            .order_by("created_at", "id")
        )

        for phase_number in (1, 2, 3):
            if any(
                item.phase_number == phase_number
                for item in existing
            ):
                continue

            legacy = next(
                (
                    item
                    for item in existing
                    if item.phase_number is None
                ),
                None,
            )

            if legacy:
                legacy.phase_number = phase_number

                legacy.save(
                    update_fields=[
                        "phase_number",
                        "title",
                        "updated_at",
                    ]
                )
                continue

            ProjectMilestone.objects.create(
                project=project,
                phase_number=phase_number,
                title=f"Milestone {phase_number}",
                description="",
                amount=Decimal("0.00"),
                due_date=project.end_date or project.start_date,
                status="PENDING",
            )


class ProjectInvoice(models.Model):
    """A manually uploaded, project-level invoice independent of milestones."""
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="project_invoices"
    )
    description = models.TextField()
    amount_to_pay = models.DecimalField(max_digits=14, decimal_places=2)
    invoice_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    invoice_file = models.FileField(upload_to="project_invoices/invoices/")
    bill_file = models.FileField(
        upload_to="project_invoices/bills/", null=True, blank=True
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="created_project_invoices"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-invoice_date", "-id"]

    @property
    def amount_paid(self):
        return self.payments.aggregate(total=models.Sum("amount"))["total"] or Decimal("0.00")

    @property
    def due_amount(self):
        return max(Decimal("0.00"), self.amount_to_pay - self.amount_paid)

    @property
    def status(self):
        if self.due_amount <= 0:
            return "PAID"
        if self.due_date and self.due_date < timezone.localdate():
            return "OVERDUE"
        if self.amount_paid > 0:
            return "PARTIALLY_PAID"
        return "PENDING"

    def save(self, *args, **kwargs):
        if self.amount_to_pay is None or self.amount_to_pay <= 0:
            raise ValidationError("Invoice amount must be greater than zero.")
        if self.due_date and self.due_date < self.invoice_date:
            raise ValidationError("Invoice due date cannot be before its invoice date.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Invoice #{self.pk} - {self.project.project_name}"


class ProjectInvoicePayment(models.Model):
    invoice = models.ForeignKey(
        ProjectInvoice, on_delete=models.CASCADE, related_name="payments"
    )
    payment_date = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    description = models.CharField(max_length=500, blank=True)
    bill_file = models.FileField(
        upload_to="project_invoices/payment_bills/", null=True, blank=True
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="recorded_project_invoice_payments"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["payment_date", "id"]

    def save(self, *args, **kwargs):
        if self.amount is None or self.amount <= 0:
            raise ValidationError("Payment amount must be greater than zero.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Payment {self.amount} for invoice #{self.invoice_id}"


# Register project accounting extension models.
from .accounting_models import (  # noqa: E402,F401
    ProjectAccountEntry, ProjectAccountPayment, ProjectAccountEntryHistory,
    ProjectAccountInvoice,
)


class ExpenseCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class CompanyExpense(models.Model):
    title = models.CharField(max_length=200)
    category = models.ForeignKey(
        ExpenseCategory,
        on_delete=models.PROTECT,
        related_name="expenses",
    )
    expense_date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="company_expenses",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-expense_date", "-id"]

    def __str__(self):
        return f"{self.title} - {self.amount}"
