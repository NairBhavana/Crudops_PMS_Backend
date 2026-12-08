import logging
from decimal import Decimal
from pathlib import Path

from django.db import transaction
from django.db.models import Sum, Max, Q
from django.utils import timezone

from rest_framework import generics
from rest_framework.permissions import IsAuthenticated, BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

from .models import (
    Project, ProjectCredential, ProjectMilestone, ProjectMilestoneHistory,
    ProjectTransaction, ProjectBudgetHistory, ProjectAgreement,
    initialize_project_milestones, ProjectAdditionalRequirement,
    ProjectInvoice, ProjectInvoicePayment,
)
from .serializers import (
    ProjectSerializer, ProjectCredentialSerializer, ProjectMilestoneSerializer,
    ProjectTransactionSerializer, ProjectBudgetHistorySerializer,
    ProjectAgreementSerializer, ProjectAdditionalRequirementSerializer,
    ProjectInvoiceSerializer, ProjectInvoicePaymentSerializer,
)
from accounts.permissions import IsAdminOrManager
from .client_account_service import create_client_account_for_project
from .pdf_utils import generate_financial_pdf

logger = logging.getLogger(__name__)

ALLOWED_DOCUMENT_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".txt",
    ".png", ".jpg", ".jpeg", ".ppt", ".pptx",
}
MAX_DOCUMENT_SIZE = 20 * 1024 * 1024


def _file_data(file_field, request):
    """Return a serializable document name and absolute URL for a FileField."""
    if not file_field or not getattr(file_field, "name", None):
        return None
    try:
        url = file_field.url
    except (AttributeError, ValueError, OSError):
        return None
    if not url:
        return None
    return {
        "name": Path(file_field.name).name,
        "url": request.build_absolute_uri(url),
    }


def _user_display(user):
    """Return a safe display name for a user recorded in account history."""
    if not user:
        return "—"
    try:
        full_name = user.get_full_name().strip()
    except (AttributeError, TypeError):
        full_name = ""
    return full_name or getattr(user, "username", None) or str(user)


class IsSuperAdmin(BasePermission):
    message = "Only Admin users can access project Accounts."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        try:
            return request.user.employee_profile.role == "SUPER_ADMIN"
        except Exception:
            return False


class ProjectListCreateView(generics.ListCreateAPIView):
    serializer_class = ProjectSerializer
    permission_classes = [IsAdminOrManager]
    queryset = Project.objects.prefetch_related("team_members__user", "tasks").all().order_by("-created_at")

    def perform_create(self, serializer):
        with transaction.atomic():
            project = serializer.save()
            initialize_project_milestones(project)
            create_client_account_for_project(project)


class ProjectDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ProjectSerializer
    permission_classes = [IsAdminOrManager]
    queryset = Project.objects.prefetch_related("team_members__user", "tasks").all()

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()

        if instance.status == "ACTIVE":
            return Response(
                {"message": "This project is currently running and cannot be deleted."},
                status=400,
            )

        return super().destroy(request, *args, **kwargs)


class ProjectSummaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        try:
            project = Project.objects.prefetch_related("team_members__user", "tasks").get(pk=pk)
        except Project.DoesNotExist:
            return Response({"error": "Project not found."}, status=404)
        return Response(ProjectSerializer(project, context={"request": request}).data)


class ProjectCredentialListCreateView(generics.ListCreateAPIView):
    serializer_class = ProjectCredentialSerializer
    permission_classes = [IsAdminOrManager]
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        return ProjectCredential.objects.filter(project_id=self.kwargs["project_id"])

    def perform_create(self, serializer):
        project_id = self.kwargs["project_id"]
        Project.objects.get(pk=project_id)
        serializer.save(project_id=project_id)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            logger.warning("Credential validation errors: %s", serializer.errors)
            return Response(serializer.errors, status=400)
        self.perform_create(serializer)
        return Response(serializer.data, status=201)


class ProjectCredentialDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ProjectCredentialSerializer
    permission_classes = [IsAdminOrManager]
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        return ProjectCredential.objects.filter(project_id=self.kwargs["project_id"])


class ProjectAgreementListCreateView(generics.ListCreateAPIView):
    serializer_class = ProjectAgreementSerializer
    permission_classes = [IsAdminOrManager]
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        return ProjectAgreement.objects.filter(project_id=self.kwargs["project_id"]).select_related("project").order_by("-uploaded_at", "-id")

    def perform_create(self, serializer):
        project = generics.get_object_or_404(Project, pk=self.kwargs["project_id"])
        serializer.save(project=project)

    def create(self, request, *args, **kwargs):
        title = str(request.data.get("title", "")).strip()
        document = request.FILES.get("document")
        if not title:
            return Response({"title": "Agreement title is required."}, status=400)
        if len(title) > 200:
            return Response({"title": "Agreement title cannot exceed 200 characters."}, status=400)
        if not document:
            return Response({"document": "Please upload an agreement document."}, status=400)
        if Path(document.name).suffix.lower() not in ALLOWED_DOCUMENT_EXTENSIONS:
            return Response({"document": "Unsupported file type."}, status=400)
        if document.size > MAX_DOCUMENT_SIZE:
            return Response({"document": "File size cannot exceed 20 MB."}, status=400)
        data = request.data.copy()
        data["title"] = title
        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=201, headers=headers)


class ProjectAgreementDetailView(generics.RetrieveDestroyAPIView):
    serializer_class = ProjectAgreementSerializer
    permission_classes = [IsAdminOrManager]

    def get_queryset(self):
        return ProjectAgreement.objects.filter(project_id=self.kwargs["project_id"]).select_related("project")


class ProjectAccountsSummaryView(APIView):
    permission_classes = [IsSuperAdmin]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, project_id):
        try:
            project = Project.objects.get(pk=project_id)
        except Project.DoesNotExist:
            return Response({"error": "Project not found."}, status=404)
        transactions = ProjectTransaction.objects.filter(project=project)
        payments = transactions.filter(transaction_type="PAYMENT").aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        expenses = transactions.filter(transaction_type="EXPENSE").aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        refunds = transactions.filter(transaction_type="REFUND").aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        net_received = project.amount_received or Decimal("0.00")
        today = timezone.localdate()
        overdue_days = (today - project.overdue_date).days if project.overdue_date and today > project.overdue_date and project.status != "COMPLETED" else 0
        return Response({
            "project_id": project.id, "project_name": project.project_name,
            "total_budget": project.total_budget, "amount_received": net_received,
            "outstanding_amount": project.outstanding_amount,
            "total_payments": payments, "total_expenses": expenses,
            "total_refunds": refunds, "net_received": net_received,
            "start_date": project.start_date, "end_date": project.end_date,
            "overdue_date": project.overdue_date, "is_overdue": overdue_days > 0,
            "overdue_days": overdue_days,
        })

    def patch(self, request, project_id):
        allowed_fields = {"total_budget", "amount_received", "overdue_date", "reason", "document"}
        invalid_fields = set(request.data.keys()) - allowed_fields
        if invalid_fields:
            return Response({"error": "Unsupported field(s) in project Accounts update.", "invalid_fields": sorted(invalid_fields)}, status=400)
        with transaction.atomic():
            try:
                project = Project.objects.select_for_update().get(pk=project_id)
            except Project.DoesNotExist:
                return Response({"error": "Project not found."}, status=404)
            old_total_budget = project.total_budget
            old_amount_received = project.amount_received
            update_data = {key: request.data.get(key) for key in ("total_budget", "amount_received", "overdue_date") if key in request.data}
            serializer = ProjectSerializer(project, data=update_data, partial=True, context={"request": request})
            if not serializer.is_valid():
                return Response(serializer.errors, status=400)
            validated = serializer.validated_data
            new_total_budget = validated.get("total_budget", old_total_budget)
            new_amount_received = validated.get("amount_received", old_amount_received)
            budget_changed = new_total_budget != old_total_budget or new_amount_received != old_amount_received
            reason = str(request.data.get("reason", "")).strip()
            document = request.FILES.get("document")
            if budget_changed and not reason:
                return Response({"reason": "A reason is required when revising the budget."}, status=400)
            if document and not budget_changed:
                return Response({"document": "A supporting document can only be uploaded with a budget revision."}, status=400)
            if document:
                if Path(document.name).suffix.lower() not in ALLOWED_DOCUMENT_EXTENSIONS:
                    return Response({"document": "Unsupported file type."}, status=400)
                if document.size > MAX_DOCUMENT_SIZE:
                    return Response({"document": "File size cannot exceed 20 MB."}, status=400)
            try:
                project = serializer.save()
            except Exception as error:
                return Response({"error": str(error)}, status=400)
            if budget_changed:
                ProjectBudgetHistory.objects.create(
                    project=project, previous_total_budget=old_total_budget,
                    new_total_budget=project.total_budget,
                    previous_amount_received=old_amount_received,
                    new_amount_received=project.amount_received, reason=reason,
                    document=document, changed_by=request.user,
                )
        project.refresh_from_db()
        return Response({
            "message": "Budget revision saved successfully." if budget_changed else "Project financial details updated successfully.",
            "total_budget": project.total_budget, "amount_received": project.amount_received,
            "outstanding_amount": project.outstanding_amount, "overdue_date": project.overdue_date,
        })


class ProjectBudgetHistoryListView(generics.ListAPIView):
    serializer_class = ProjectBudgetHistorySerializer
    permission_classes = [IsSuperAdmin]

    def get_queryset(self):
        return ProjectBudgetHistory.objects.filter(project_id=self.kwargs["project_id"]).select_related("project", "changed_by").order_by("-changed_at", "-id")

    def list(self, request, *args, **kwargs):
        generics.get_object_or_404(Project, pk=self.kwargs["project_id"])
        return super().list(request, *args, **kwargs)


# ---------------------------------------------------------------------------
# Invoice / bill generation helpers
# ---------------------------------------------------------------------------

def _generate_obligation_invoice(project, title, description, amount, due_date, reference, file_field):
    if not amount or Decimal(str(amount)) <= 0:
        return
    due_text = f"\nDue Date: {due_date}" if due_date else ""
    content = generate_financial_pdf(
        title="INVOICE",
        project_name=project.project_name,
        requirement=title,
        amount=amount,
        reference=reference,
        document_date=timezone.localdate(),
        description=f"{description or ''}{due_text}",
    )
    file_field.save(f"{reference.lower().replace('/', '-')}.pdf", content, save=True)


def _generate_obligation_bill(project, title, description, paid_amount, reference, file_field):
    if not paid_amount or Decimal(str(paid_amount)) <= 0:
        return
    content = generate_financial_pdf(
        title="PAYMENT BILL",
        project_name=project.project_name,
        requirement=title,
        amount=paid_amount,
        reference=reference,
        document_date=timezone.localdate(),
        description=description or "Payment received",
    )
    file_field.save(f"{reference.lower().replace('/', '-')}.pdf", content, save=True)


def _file_is_available(file_field):
    """Return True only when a FileField has a name and the stored file exists."""
    if not file_field or not getattr(file_field, "name", None):
        return False
    try:
        return file_field.storage.exists(file_field.name)
    except (AttributeError, OSError, ValueError):
        return False


def _ensure_milestone_documents(milestone, force_invoice=False, force_bill=False):
    """Ensure the Milestones table has a saved invoice and cumulative bill.

    The milestone bill represents the amount currently received. Individual
    PAYMENT transactions additionally receive their own receipt/bill files.
    """
    milestone.refresh_from_db()
    if force_invoice and milestone.invoice_file:
        milestone.invoice_file.delete(save=False)
    if milestone.amount and Decimal(str(milestone.amount)) > 0 and (
        force_invoice or not _file_is_available(milestone.invoice_file)
    ):
        _generate_obligation_invoice(
            milestone.project, milestone.title, milestone.description,
            milestone.amount, milestone.due_date,
            f"INV-M{milestone.phase_number or 'X'}-{milestone.pk}",
            milestone.invoice_file,
        )
        milestone.refresh_from_db()
        if not _file_is_available(milestone.invoice_file):
            raise OSError(f"Invoice PDF for milestone #{milestone.pk} was not saved.")

    paid_amount = Decimal(str(milestone.amount_paid or "0.00"))
    if force_bill and milestone.bill_file:
        milestone.bill_file.delete(save=False)
    if paid_amount > 0 and (force_bill or not _file_is_available(milestone.bill_file)):
        _generate_obligation_bill(
            milestone.project, milestone.title, milestone.description,
            paid_amount,
            f"BILL-M{milestone.phase_number or 'X'}-{milestone.pk}-{int(paid_amount * 100)}",
            milestone.bill_file,
        )
        milestone.refresh_from_db()
        if not _file_is_available(milestone.bill_file):
            raise OSError(f"Payment bill for milestone #{milestone.pk} was not saved.")


def _ensure_milestone_payment_bill(payment):
    """Generate one separate bill for each milestone PAYMENT transaction."""
    if payment.transaction_type != "PAYMENT" or not payment.milestone_id:
        return
    if not _file_is_available(payment.receipt_file):
        if payment.receipt_file:
            payment.receipt_file.delete(save=False)
        milestone = payment.milestone
        _generate_obligation_bill(
            payment.project, milestone.title,
            payment.description or f"Milestone {milestone.phase_number} payment received",
            payment.amount,
            f"BILL-M{milestone.phase_number or 'X'}-{milestone.pk}-PAY-{payment.pk}",
            payment.receipt_file,
        )
        payment.refresh_from_db()
        if not _file_is_available(payment.receipt_file):
            raise OSError(f"Payment bill for transaction #{payment.pk} was not saved.")


def _ensure_additional_requirement_documents(requirement, force_invoice=False, force_bill=False):
    """Ensure one invoice and one cumulative bill for an Additional Requirement.

    Unlike milestones, Additional Requirements do not generate individual
    receipt PDFs for each payment. The requirement-level bill is regenerated
    with the current net amount received (payments minus refunds).
    """
    requirement.refresh_from_db()

    if force_invoice and requirement.invoice_file:
        requirement.invoice_file.delete(save=False)
    if requirement.amount and Decimal(str(requirement.amount)) > 0 and (
        force_invoice or not _file_is_available(requirement.invoice_file)
    ):
        _generate_obligation_invoice(
            requirement.project, requirement.title, requirement.description,
            requirement.amount, requirement.due_date,
            f"INV-AR-{requirement.pk}",
            requirement.invoice_file,
        )
        requirement.refresh_from_db()
        if not _file_is_available(requirement.invoice_file):
            raise OSError(f"Invoice PDF for additional requirement #{requirement.pk} was not saved.")

    # Only one bill is maintained on the requirement itself. Do not create
    # separate receipt_file PDFs for its individual PAYMENT transactions.
    paid_amount = _ledger_paid(requirement)

    # bill_file_deleted is not present in every version of the model, so use
    # getattr rather than direct field access.
    bill_was_deleted = getattr(requirement, "bill_file_deleted", False)

    if force_bill and requirement.bill_file:
        requirement.bill_file.delete(save=False)

    if paid_amount > 0 and not bill_was_deleted and (
        force_bill or not _file_is_available(requirement.bill_file)
    ):
        _generate_obligation_bill(
            requirement.project, requirement.title, requirement.description,
            paid_amount,
            f"BILL-AR-{requirement.pk}-{int(paid_amount * 100)}",
            requirement.bill_file,
        )
        requirement.refresh_from_db()
        if not _file_is_available(requirement.bill_file):
            raise OSError(f"Payment bill for additional requirement #{requirement.pk} was not saved.")


# ---------------------------------------------------------------------------
# Ledger helpers
# ---------------------------------------------------------------------------

def _pop_value(data, key):
    """QueryDict.pop() returns a list; dict.pop() returns the value."""
    value = data.pop(key, None)
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None
    return value


def _ledger_paid(obligation):
    """Net received (payments - refunds) from the transaction ledger."""
    totals = obligation.transactions.aggregate(
        payments=Sum("amount", filter=Q(transaction_type="PAYMENT")),
        refunds=Sum("amount", filter=Q(transaction_type="REFUND")),
    )
    return max(
        Decimal("0.00"),
        (totals["payments"] or Decimal("0.00")) - (totals["refunds"] or Decimal("0.00")),
    )


def _milestone_paid(milestone):
    """Ledger total when transactions exist, otherwise the legacy amount_paid."""
    if milestone.transactions.exists():
        return _ledger_paid(milestone)
    return Decimal(str(milestone.amount_paid or "0.00"))


def _sync_obligation(obligation, paid):
    """Keep amount_paid (if it's a real column) and status in step with the ledger."""
    fields = []
    if "amount_paid" in {f.name for f in obligation._meta.concrete_fields}:
        obligation.amount_paid = paid
        fields.append("amount_paid")
    status = "PAID" if paid >= obligation.amount else "PARTIALLY_PAID" if paid > 0 else "PENDING"
    if obligation.status != status:
        obligation.status = status
        fields.append("status")
    if fields:
        obligation.save(update_fields=fields)


def _after_transaction_change(tx, deleted=False):
    """Re-sync totals/status and regenerate bills after a payment/refund changes."""
    obligation = tx.milestone or tx.additional_requirement
    if not obligation:
        return
    _sync_obligation(obligation, _ledger_paid(obligation))
    if tx.milestone_id:
        if not deleted:
            _ensure_milestone_payment_bill(tx)
        _ensure_milestone_documents(obligation, force_bill=True)
    else:
        _ensure_additional_requirement_documents(obligation, force_bill=True)


# ---------------------------------------------------------------------------
# Milestones
# ---------------------------------------------------------------------------

class ProjectMilestoneListCreateView(generics.ListCreateAPIView):
    serializer_class = ProjectMilestoneSerializer

    def get_permissions(self):
        # Existing reads remain authenticated; creating a financial obligation
        # is restricted to the same SUPER_ADMIN role as the other account writes.
        if self.request.method == "POST":
            return [IsSuperAdmin()]
        return [IsAuthenticated()]

    def get_serializer_class(self):
        if self.request.method == "POST":
            from .serializers import ProjectMilestoneCreateSerializer
            return ProjectMilestoneCreateSerializer
        return ProjectMilestoneSerializer

    def get_queryset(self):
        project = generics.get_object_or_404(Project, pk=self.kwargs["project_id"])
        initialize_project_milestones(project)
        # Include the three original numbered milestones, numbered extra
        # milestones (4+), and any retained legacy rows without a phase.
        return ProjectMilestone.objects.filter(project=project).order_by("phase_number", "id")

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            project = generics.get_object_or_404(
                Project.objects.select_for_update(),
                pk=self.kwargs["project_id"],
            )
            highest_extra_phase = (
                ProjectMilestone.objects.filter(
                    project=project, phase_number__gt=3
                ).aggregate(max_phase=Max("phase_number"))["max_phase"]
                or 3
            )
            milestone = serializer.save(
                project=project,
                phase_number=highest_extra_phase + 1,
            )
            _ensure_milestone_documents(milestone, force_invoice=True)
        output = ProjectMilestoneSerializer(
            milestone, context={"request": request}
        )
        return Response(output.data, status=201)

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        try:
            is_super_admin = request.user.employee_profile.role == "SUPER_ADMIN"
        except Exception:
            is_super_admin = False
        if is_super_admin:
            # One failed PDF must not hide every milestone from the page.
            for milestone in queryset:
                try:
                    _ensure_milestone_documents(milestone)
                except Exception:
                    logger.exception("Milestone %s documents failed", milestone.pk)
        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(page if page is not None else queryset, many=True)
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)


class ProjectMilestoneDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = ProjectMilestoneSerializer
    permission_classes = [IsSuperAdmin]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        project = generics.get_object_or_404(Project, pk=self.kwargs["project_id"])
        initialize_project_milestones(project)
        return ProjectMilestone.objects.filter(project=project).order_by("phase_number", "id")

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        previous_values = {
            "title": instance.title,
            "description": instance.description,
            "amount": str(instance.amount),
            "amount_paid": str(instance.amount_paid),
            "due_date": instance.due_date.isoformat() if instance.due_date else None,
            "status": instance.status,
        }
        document = request.FILES.get("document")
        if document:
            if Path(document.name).suffix.lower() not in ALLOWED_DOCUMENT_EXTENSIONS:
                return Response({"document": "Unsupported file type."}, status=400)
            if document.size > MAX_DOCUMENT_SIZE:
                return Response({"document": "File size cannot exceed 20 MB."}, status=400)

        data = request.data.copy()
        data.pop("document", None)
        # multipart requests give a QueryDict whose pop() returns a list.
        payment_value = _pop_value(data, "payment_received")
        data.pop("amount_paid", None)  # never trust a client-sent total

        new_payment = Decimal("0.00")
        if payment_value not in (None, ""):
            try:
                new_payment = Decimal(str(payment_value))
            except Exception:
                return Response({"payment_received": "Enter a valid payment amount."}, status=400)
            if new_payment < 0:
                return Response({"payment_received": "Payment cannot be negative."}, status=400)

        existing_paid = _milestone_paid(instance)
        try:
            proposed_amount = Decimal(str(data.get("amount", instance.amount)))
        except Exception:
            return Response({"amount": "Enter a valid amount."}, status=400)
        if existing_paid + new_payment > proposed_amount:
            return Response({
                "payment_received": (
                    f"Payment exceeds the remaining balance of "
                    f"{max(Decimal('0.00'), proposed_amount - existing_paid):.2f}."
                )
            }, status=400)

        serializer = self.get_serializer(instance, data=data, partial=partial)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                updated = serializer.save()

                if new_payment > 0:
                    # Make the ledger authoritative: record any legacy opening
                    # amount first so the ledger total matches the old figure.
                    if existing_paid > 0 and not updated.transactions.exists():
                        opening = ProjectTransaction.objects.create(
                            project=updated.project, milestone=updated,
                            transaction_type="PAYMENT", amount=existing_paid,
                            transaction_date=timezone.localdate(),
                            description="Opening amount received",
                            updated_by=request.user,
                        )
                        _ensure_milestone_payment_bill(opening)
                    payment = ProjectTransaction.objects.create(
                        project=updated.project, milestone=updated,
                        transaction_type="PAYMENT", amount=new_payment,
                        transaction_date=timezone.localdate(),
                        description=f"{updated.title} payment received",
                        updated_by=request.user,
                    )
                    _ensure_milestone_payment_bill(payment)  # separate bill per payment

                new_paid = existing_paid + new_payment
                _sync_obligation(updated, new_paid)  # amount_paid + status
                updated.refresh_from_db()

                new_values = {
                    "title": updated.title,
                    "description": updated.description,
                    "amount": str(updated.amount),
                    "amount_paid": str(updated.amount_paid),
                    "due_date": updated.due_date.isoformat() if updated.due_date else None,
                    "status": updated.status,
                }
                if previous_values != new_values or document:
                    ProjectMilestoneHistory.objects.create(
                        project=updated.project, milestone=updated,
                        previous_values=previous_values, new_values=new_values,
                        document=document, changed_by=request.user,
                    )
                invoice_keys = ("title", "amount", "description", "due_date")
                invoice_changed = any(previous_values[k] != new_values[k] for k in invoice_keys)
                bill_changed = invoice_changed or previous_values["amount_paid"] != new_values["amount_paid"]

                _ensure_milestone_documents(
                    updated,
                    force_invoice=invoice_changed,
                    force_bill=bill_changed,
                )
                updated.refresh_from_db()
                if not _file_is_available(updated.invoice_file):
                    raise OSError("The milestone invoice PDF was not saved.")
                if new_paid > 0 and not _file_is_available(updated.bill_file):
                    raise OSError("The milestone payment bill PDF was not saved.")
        except Exception as error:
            logger.exception("Milestone update failed")
            return Response({"documents": f"Unable to save milestone details or generate its invoice/bill: {error}"}, status=500)
        return Response(self.get_serializer(updated, context={"request": request}).data)


# ---------------------------------------------------------------------------
# Transactions
# ---------------------------------------------------------------------------

class ProjectTransactionListCreateView(generics.ListCreateAPIView):
    serializer_class = ProjectTransactionSerializer
    permission_classes = [IsSuperAdmin]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        return ProjectTransaction.objects.filter(project_id=self.kwargs["project_id"]).select_related(
            "project", "milestone", "additional_requirement", "updated_by"
        )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["project"] = generics.get_object_or_404(Project, pk=self.kwargs["project_id"])
        return context

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        # Backfill individual bill PDFs for older milestone instalments.
        # Additional Requirements intentionally use one cumulative bill only.
        for payment in queryset.filter(
            transaction_type="PAYMENT",
            milestone__isnull=False,
        ).select_related("project", "milestone"):
            try:
                _ensure_milestone_payment_bill(payment)
            except Exception:
                logger.exception("Milestone payment bill %s failed", payment.pk)

        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(
            page if page is not None else queryset,
            many=True,
            context=self.get_serializer_context(),
        )
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    def create(self, request, *args, **kwargs):
        with transaction.atomic():
            project = generics.get_object_or_404(
                Project.objects.select_for_update(), pk=self.kwargs["project_id"]
            )
            context = self.get_serializer_context()
            context["project"] = project
            serializer = self.get_serializer(data=request.data, context=context)
            serializer.is_valid(raise_exception=True)
            payment = serializer.save(project=project, updated_by=request.user)
            _after_transaction_change(payment)
            output = self.get_serializer(payment, context={**context, "request": request})
            headers = self.get_success_headers(output.data)
            return Response(output.data, status=201, headers=headers)


class ProjectTransactionDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ProjectTransactionSerializer
    permission_classes = [IsSuperAdmin]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        return ProjectTransaction.objects.filter(project_id=self.kwargs["project_id"]).select_related(
            "project", "milestone", "additional_requirement", "updated_by"
        )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["project"] = generics.get_object_or_404(Project, pk=self.kwargs["project_id"])
        return context

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        with transaction.atomic():
            project = generics.get_object_or_404(
                Project.objects.select_for_update(), pk=self.kwargs["project_id"]
            )
            instance = self.get_object()
            context = self.get_serializer_context()
            context["project"] = project
            serializer = self.get_serializer(instance, data=request.data, partial=partial, context=context)
            serializer.is_valid(raise_exception=True)
            tx = serializer.save(updated_by=request.user)
            _after_transaction_change(tx)
            return Response(self.get_serializer(tx, context=context).data)

    def destroy(self, request, *args, **kwargs):
        with transaction.atomic():
            generics.get_object_or_404(
                Project.objects.select_for_update(), pk=self.kwargs["project_id"]
            )
            instance = self.get_object()
            self.perform_destroy(instance)
            _after_transaction_change(instance, deleted=True)
            return Response(status=204)

    def perform_destroy(self, instance):
        instance.delete()


# ---------------------------------------------------------------------------
# Additional requirements
# ---------------------------------------------------------------------------

def _requirement_payload(requirement, request, data):
    """Overlay the document links and money totals onto the serialized data.

    The Additional Requirements table reads invoice_url / invoice_name /
    bill_url / bill_name / amount_paid / outstanding_amount. Taking them from
    the saved model here means the table shows the generated PDFs even when
    the serializer does not expose those fields.
    """
    payload = dict(data)
    invoice = _file_data(requirement.invoice_file, request)
    bill = _file_data(requirement.bill_file, request)
    paid = _ledger_paid(requirement)
    payload["invoice_url"] = invoice["url"] if invoice else None
    payload["invoice_name"] = invoice["name"] if invoice else None
    payload["bill_url"] = bill["url"] if bill else None
    payload["bill_name"] = bill["name"] if bill else None
    payload["bill_file_deleted"] = getattr(requirement, "bill_file_deleted", False)
    payload["amount_paid"] = str(paid)
    payload["outstanding_amount"] = str(max(Decimal("0.00"), Decimal(str(requirement.amount)) - paid))
    payload["status"] = requirement.status
    return payload


class ProjectAdditionalRequirementListCreateView(generics.ListCreateAPIView):
    serializer_class = ProjectAdditionalRequirementSerializer
    permission_classes = [IsSuperAdmin]
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        return ProjectAdditionalRequirement.objects.filter(project_id=self.kwargs["project_id"]).prefetch_related("transactions").select_related("task", "task__assigned_to__user", "updated_by")

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        # One failed PDF must not hide every requirement from the page.
        errors = {}
        for requirement in queryset:
            try:
                _ensure_additional_requirement_documents(requirement)
            except Exception as error:
                logger.exception("Additional requirement %s documents failed", requirement.pk)
                errors[requirement.pk] = str(error)
        page = self.paginate_queryset(queryset)
        objects = list(page if page is not None else queryset)
        serializer = self.get_serializer(objects, many=True, context={"request": request})
        by_id = {obj.pk: obj for obj in objects}
        rows = []
        for row in serializer.data:
            obj = by_id.get(row.get("id"))
            payload = _requirement_payload(obj, request, row) if obj else dict(row)
            if obj and obj.pk in errors:
                payload["document_error"] = errors[obj.pk]
            rows.append(payload)
        if page is not None:
            return self.get_paginated_response(rows)
        return Response(rows)

    def create(self, request, *args, **kwargs):
        project = generics.get_object_or_404(Project, pk=self.kwargs["project_id"])
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                requirement = serializer.save(project=project, updated_by=request.user)
                _ensure_additional_requirement_documents(requirement, force_invoice=True)
                requirement.refresh_from_db()
                if not _file_is_available(requirement.invoice_file):
                    raise OSError("Invoice PDF generation did not produce a saved file.")
        except Exception as error:
            logger.exception("Additional requirement create failed")
            return Response(
                {"documents": f"Additional Requirement could not be completed because its invoice/bill document failed: {error}"},
                status=500,
            )
        requirement.refresh_from_db()
        output = self.get_serializer(requirement, context={"request": request})
        return Response(_requirement_payload(requirement, request, output.data), status=201)


class ProjectAdditionalRequirementDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = ProjectAdditionalRequirementSerializer
    permission_classes = [IsSuperAdmin]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        return ProjectAdditionalRequirement.objects.filter(
            project_id=self.kwargs["project_id"]
        ).prefetch_related("transactions").select_related(
            "task", "task__assigned_to__user", "updated_by"
        )

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        document_error = None
        try:
            _ensure_additional_requirement_documents(instance)
        except Exception as error:
            logger.exception("Additional requirement %s documents failed", instance.pk)
            document_error = str(error)
        data = self.get_serializer(instance, context={"request": request}).data
        payload = _requirement_payload(instance, request, data)
        if document_error:
            payload["document_error"] = document_error
        return Response(payload)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        previous_title = instance.title
        previous_description = instance.description
        previous_amount = instance.amount
        previous_due_date = instance.due_date

        # The transaction ledger is authoritative. Never trust a stale cached
        # amount_paid field when calculating the amount already received.
        previous_paid = _ledger_paid(instance)

        data = request.data.copy()
        paid_value = _pop_value(data, "amount_paid")          # legacy: cumulative total
        payment_value = _pop_value(data, "payment_received")  # preferred: only the NEW payment
        serializer = self.get_serializer(
            instance, data=data, partial=partial,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        new_amount = serializer.validated_data.get("amount", instance.amount)

        try:
            if payment_value not in (None, ""):
                new_payment_value = Decimal(str(payment_value))
                if new_payment_value < 0:
                    return Response({"payment_received": "Payment cannot be negative."}, status=400)
                new_paid = previous_paid + new_payment_value
            elif paid_value not in (None, ""):
                new_paid = Decimal(str(paid_value))
            else:
                new_paid = previous_paid
        except Exception:
            return Response({"payment_received": "Enter a valid payment amount."}, status=400)

        if new_paid < previous_paid:
            return Response(
                {"amount_paid": "Received amount cannot be reduced by editing a requirement. Record a refund as a separate transaction."},
                status=400,
            )
        if new_paid < 0 or new_paid > new_amount:
            return Response(
                {"amount_paid": "Total received must be between zero and the requirement amount."},
                status=400,
            )

        new_payment = new_paid - previous_paid
        try:
            with transaction.atomic():
                updated = serializer.save(updated_by=request.user)

                # Regenerate the invoice whenever the quoted requirement details
                # change, and regenerate the single cumulative bill when a new
                # payment or its descriptive details change.
                invoice_changed = (
                    updated.title != previous_title
                    or updated.description != previous_description
                    or updated.amount != previous_amount
                    or updated.due_date != previous_due_date
                )
                bill_changed = (
                    new_payment > 0
                    or updated.title != previous_title
                    or updated.description != previous_description
                )

                if new_payment > 0:
                    ProjectTransaction.objects.create(
                        project=updated.project,
                        additional_requirement=updated,
                        transaction_type="PAYMENT",
                        amount=new_payment,
                        transaction_date=timezone.localdate(),
                        description=f"Payment recorded for additional requirement: {updated.title}",
                        updated_by=request.user,
                    )
                    # No per-payment receipt PDF here. The helper below creates
                    # or updates the one cumulative requirement.bill_file.

                updated.refresh_from_db()
                actual_paid = _ledger_paid(updated)
                _sync_obligation(updated, actual_paid)  # amount_paid + status
                updated.refresh_from_db()

                _ensure_additional_requirement_documents(
                    updated, force_invoice=invoice_changed, force_bill=bill_changed
                )
                updated.refresh_from_db()
                if not _file_is_available(updated.invoice_file):
                    raise OSError("The Additional Requirement invoice PDF is missing after generation.")
                if (
                    actual_paid > 0
                    and not getattr(updated, "bill_file_deleted", False)
                    and not _file_is_available(updated.bill_file)
                ):
                    raise OSError("The Additional Requirement bill PDF is missing after generation.")
        except Exception as error:
            logger.exception("Additional requirement update failed")
            return Response(
                {"documents": f"Unable to save the Additional Requirement payment or generate its invoice/bill: {error}"},
                status=500,
            )

        data = self.get_serializer(updated, context={"request": request}).data
        return Response(_requirement_payload(updated, request, data))


# ---------------------------------------------------------------------------
# Unified history
# ---------------------------------------------------------------------------

class ProjectAccountsUnifiedHistoryView(APIView):
    """
    Read-only unified account history for Super Admins and the client account
    explicitly linked to this project. Other users cannot inspect the ledger.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, project_id):
        project = generics.get_object_or_404(
            Project.objects.select_related("client_profile__user"),
            pk=project_id,
        )

        is_super_admin = False
        try:
            is_super_admin = request.user.employee_profile.role == "SUPER_ADMIN"
        except Exception:
            is_super_admin = False

        is_linked_client = (
            project.client_profile_id is not None
            and project.client_profile.user_id == request.user.id
        )

        if not is_super_admin and not is_linked_client:
            return Response(
                {"detail": "You do not have permission to view this project's account history."},
                status=403,
            )

        rows = []

        for item in ProjectMilestoneHistory.objects.filter(project=project).select_related("milestone", "changed_by"):
            old = item.previous_values or {}
            new = item.new_values or {}
            labels = {"description": "Description", "amount": "Amount", "amount_paid": "Paid", "due_date": "Due Date", "status": "Status"}
            changes = []
            for key, label in labels.items():
                if old.get(key) != new.get(key):
                    changes.append(f"{label}: {old.get(key) or '—'} → {new.get(key) or '—'}")
            description = "; ".join(changes) or "Milestone document updated"
            amount = Decimal(str(new.get("amount") or "0"))
            paid = Decimal(str(new.get("amount_paid") or "0"))
            rows.append({
                "id": f"milestone-{item.id}", "date": item.changed_at.isoformat(),
                "type": "Milestone Change", "description": description,
                "amount": str(amount), "paid": str(paid),
                "balance": str(max(Decimal("0.00"), amount - paid)),
                "related_documents": [doc for doc in (
                    _file_data(item.document, request),
                    _file_data(item.milestone.invoice_file, request),
                    _file_data(item.milestone.bill_file, request),
                ) if doc],
                "due_date": item.milestone.due_date.isoformat() if item.milestone.due_date else None,
                "status": item.milestone.status,
                "invoice_document": _file_data(item.milestone.invoice_file, request),
                "bill_document": _file_data(item.milestone.bill_file, request),
                "related_milestone": item.milestone.title,
                "updated_by": _user_display(item.changed_by), "reference": "—",
            })

        requirements = ProjectAdditionalRequirement.objects.filter(project=project).prefetch_related("transactions").select_related("updated_by")
        for item in requirements:
            paid = _ledger_paid(item)
            docs = [d for d in (
                _file_data(item.quotation, request),
                _file_data(item.supporting_document, request),
                _file_data(item.invoice_file, request),
                _file_data(item.bill_file, request),
            ) if d]
            rows.append({
                "id": f"additional-{item.id}", "date": item.created_at.isoformat(),
                "type": "Additional Change",
                "description": f"{item.title}: {item.description}",
                "amount": str(item.amount), "paid": str(paid),
                "balance": str(max(Decimal("0.00"), item.amount - paid)),
                "related_documents": docs,
                "due_date": item.due_date.isoformat() if item.due_date else None,
                "status": item.status,
                "invoice_document": _file_data(item.invoice_file, request),
                "bill_document": _file_data(item.bill_file, request),
                "related_milestone": item.title,
                "updated_by": _user_display(item.updated_by), "reference": "—",
            })

        transactions = ProjectTransaction.objects.filter(project=project).select_related("milestone", "additional_requirement", "updated_by")
        for item in transactions:
            doc = _file_data(item.receipt_file, request)
            obligation = item.milestone or item.additional_requirement
            related = obligation.title if obligation else "—"
            invoice_file = getattr(obligation, "invoice_file", None) if obligation else None
            bill_file = getattr(obligation, "bill_file", None) if obligation else None
            due_date = getattr(obligation, "due_date", None) if obligation else None
            status = getattr(obligation, "status", None) if obligation else None
            rows.append({
                "id": f"transaction-{item.id}", "date": item.transaction_date.isoformat(),
                "type": item.get_transaction_type_display(),
                "description": item.description or "—", "amount": str(item.amount),
                "paid": str(item.amount) if item.transaction_type == "PAYMENT" else "—",
                "balance": "—", "related_documents": [doc] if doc else [],
                "due_date": due_date.isoformat() if due_date else None,
                "status": status,
                "invoice_document": _file_data(invoice_file, request),
                "bill_document": doc or _file_data(bill_file, request),
                "related_milestone": related, "updated_by": _user_display(item.updated_by),
                "reference": item.reference_number or "—",
            })

        # Independent project-level invoices and their payment records.
        # These rows deliberately do not affect ProjectTransaction or milestones.
        invoices = ProjectInvoice.objects.filter(project=project).prefetch_related("payments").select_related("created_by")
        for invoice in invoices:
            invoice_docs = [
                doc for doc in (
                    _file_data(invoice.invoice_file, request),
                    _file_data(invoice.bill_file, request),
                ) if doc
            ]
            rows.append({
                "id": f"project-invoice-{invoice.id}",
                "date": invoice.invoice_date.isoformat(),
                "type": "Project Invoice",
                "description": f"{invoice.description} (Status: {invoice.status})",
                "amount": str(invoice.amount_to_pay),
                "paid": str(invoice.amount_paid),
                "balance": str(invoice.due_amount),
                "related_documents": invoice_docs,
                "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
                "status": invoice.status,
                "invoice_document": _file_data(invoice.invoice_file, request),
                "bill_document": _file_data(invoice.bill_file, request),
                "related_milestone": "Independent Project Invoice",
                "updated_by": _user_display(invoice.created_by),
                "reference": f"INV-PI-{invoice.id}",
            })
            running_paid = Decimal("0.00")
            for payment in invoice.payments.select_related("recorded_by").all():
                running_paid += payment.amount
                rows.append({
                    "id": f"project-invoice-payment-{payment.id}",
                    "date": payment.payment_date.isoformat(),
                    "type": "Invoice Payment",
                    "description": payment.description or f"Payment received for Invoice #{invoice.id}",
                    "amount": str(payment.amount),
                    "paid": str(payment.amount),
                    "balance": str(max(Decimal("0.00"), invoice.amount_to_pay - running_paid)),
                    "related_documents": [_file_data(payment.bill_file, request)] if payment.bill_file else [],
                    "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
                    "status": invoice.status,
                    "invoice_document": _file_data(invoice.invoice_file, request),
                    "bill_document": _file_data(payment.bill_file, request) or _file_data(invoice.bill_file, request),
                    "related_milestone": f"Project Invoice #{invoice.id}",
                    "updated_by": _user_display(payment.recorded_by),
                    "reference": f"PAY-PI-{payment.id}",
                })

        rows.sort(key=lambda row: row["date"], reverse=True)
        return Response(rows)


# ---------------------------------------------------------------------------
# Independent project invoices
# ---------------------------------------------------------------------------

class ProjectInvoiceListCreateView(generics.ListCreateAPIView):
    serializer_class = ProjectInvoiceSerializer
    permission_classes = [IsSuperAdmin]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        return ProjectInvoice.objects.filter(
            project_id=self.kwargs["project_id"]
        ).prefetch_related("payments").select_related("project", "created_by")

    def perform_create(self, serializer):
        project = generics.get_object_or_404(Project, pk=self.kwargs["project_id"])
        serializer.save(project=project, created_by=self.request.user)


class ProjectInvoicePaymentListCreateView(generics.ListCreateAPIView):
    serializer_class = ProjectInvoicePaymentSerializer
    permission_classes = [IsSuperAdmin]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_invoice(self):
        return generics.get_object_or_404(
            ProjectInvoice.objects.select_for_update().select_related("project"),
            pk=self.kwargs["invoice_id"], project_id=self.kwargs["project_id"]
        )

    def get_queryset(self):
        return ProjectInvoicePayment.objects.filter(
            invoice_id=self.kwargs["invoice_id"],
            invoice__project_id=self.kwargs["project_id"],
        ).select_related("recorded_by")

    def create(self, request, *args, **kwargs):
        with transaction.atomic():
            invoice = self.get_invoice()
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            amount = serializer.validated_data["amount"]
            if amount > invoice.due_amount:
                return Response(
                    {"amount": [f"Payment exceeds the remaining due amount of {invoice.due_amount}."]},
                    status=400,
                )
            payment = serializer.save(invoice=invoice, recorded_by=request.user)
            invoice.refresh_from_db()
            if invoice.due_amount <= 0 and not invoice.bill_file:
                bill_content = generate_financial_pdf(
                    title="PAYMENT BILL",
                    project_name=invoice.project.project_name,
                    requirement=f"Project Invoice #{invoice.pk}",
                    amount=invoice.amount_to_pay,
                    reference=f"BILL-PI-{invoice.pk}",
                    document_date=payment.payment_date,
                    description=invoice.description,
                )
                invoice.bill_file.save(
                    f"bill_project_invoice_{invoice.pk}.pdf",
                    bill_content, save=True,
                )
        output = self.get_serializer(payment)
        return Response(output.data, status=201)
