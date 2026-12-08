
from decimal import Decimal

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from rest_framework import generics
from rest_framework.permissions import IsAuthenticated, BasePermission
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.views import APIView

from accounts.models import ClientProfile

from .models import (
    Project,
    ProjectMilestone,
    ProjectTransaction,
    ProjectAdditionalRequirement,
    initialize_project_milestones,
)

from .serializers import (
    ProjectMilestoneSerializer,
    ProjectTransactionSerializer,
    ProjectAdditionalRequirementSerializer,
)

from .accounting_models import (
    ProjectAccountEntry,
    ProjectAccountPayment,
    ProjectAccountEntryHistory,
    ProjectAccountInvoice,
)

from .accounting_serializers import (
    ProjectAccountEntrySerializer,
    ProjectAccountPaymentSerializer,
    ProjectAccountInvoiceSerializer,
)

from .pdf_utils import generate_financial_pdf


ADMIN_ROLES = {"SUPER_ADMIN", "HR"}


def user_role(user):
    role = getattr(user, "role", None)

    if role:
        return role

    for relation in ("employee_profile", "employeeprofile"):
        try:
            profile = getattr(user, relation, None)

            if profile is not None:
                return getattr(profile, "role", None)

        except Exception:
            pass

    return None


class IsProjectAccountsAdmin(BasePermission):
    message = "Only Admin or HR users can manage project accounts."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and user_role(request.user) in ADMIN_ROLES
        )


# ---------------------------------------------------------
# AUTOMATIC PROJECT ACCOUNT DOCUMENT GENERATION
# ---------------------------------------------------------

def _generate_account_entry_invoice(entry):
    """
    Automatically generates an invoice for a Project Account Entry
    using the existing invoice letterhead.
    """

    content = generate_financial_pdf(
        title="INVOICE",
        project_name=entry.project.project_name,
        requirement=entry.title,
        amount=entry.amount_to_pay,
        reference=f"ACCOUNT-{entry.pk}",
        document_date=entry.entry_date,
        description=(
            entry.description
            or entry.vendor_name
            or entry.title
        ),
    )

    entry.invoice_file.save(
        f"account_invoice_{entry.pk}.pdf",
        content,
        save=False,
    )

    entry.save(update_fields=["invoice_file"])


def _ensure_account_entry_invoice(entry, force=False):
    """
    Generates an invoice if it does not exist.

    force=True regenerates the invoice after entry details change.
    """

    if entry.invoice_file and not force:
        return

    _generate_account_entry_invoice(entry)


def _generate_account_payment_bill(payment):
    """
    Automatically generates an individual payment bill
    using the existing bill letterhead.
    """

    entry = payment.entry

    description_parts = [
        f"Account: {entry.title}",
        f"Payment date: {payment.payment_date}",
    ]

    if entry.vendor_name:
        description_parts.append(
            f"Vendor: {entry.vendor_name}"
        )

    if payment.description:
        description_parts.append(payment.description)

    content = generate_financial_pdf(
        title="PAYMENT BILL",
        project_name=entry.project.project_name,
        requirement=entry.title,
        amount=payment.amount,
        reference=f"PAYMENT-{payment.pk}",
        document_date=payment.payment_date,
        description=" | ".join(description_parts),
    )

    payment.bill_file.save(
        f"account_payment_bill_{payment.pk}.pdf",
        content,
        save=False,
    )

    payment.save(update_fields=["bill_file"])


def _ensure_account_payment_bill(payment):
    """
    Generates a payment bill when one has not already been uploaded
    or generated.
    """

    if payment.bill_file:
        return

    _generate_account_payment_bill(payment)


# ---------------------------------------------------------
# PROJECT ACCOUNT ENTRIES
# ---------------------------------------------------------

class ProjectAccountEntryListCreateView(generics.ListCreateAPIView):
    serializer_class = ProjectAccountEntrySerializer
    permission_classes = [IsProjectAccountsAdmin]
    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser,
    ]

    def get_queryset(self):
        return (
            ProjectAccountEntry.objects.filter(
                project_id=self.kwargs["project_id"]
            )
            .prefetch_related(
                "payments",
                "account_invoices",
            )
            .select_related("project")
        )

    def perform_create(self, serializer):
        project = generics.get_object_or_404(
            Project,
            pk=self.kwargs["project_id"],
        )

        entry = serializer.save(
            project=project,
            created_by=self.request.user,
            updated_by=self.request.user,
        )

        # Automatically generate the invoice.
        _ensure_account_entry_invoice(entry)


class ProjectAccountEntryDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = ProjectAccountEntrySerializer
    permission_classes = [IsProjectAccountsAdmin]
    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser,
    ]

    def get_queryset(self):
        return (
            ProjectAccountEntry.objects.filter(
                project_id=self.kwargs["project_id"]
            )
            .prefetch_related(
                "payments",
                "account_invoices",
            )
            .select_related("project")
        )

    def perform_update(self, serializer):
        entry = self.get_object()

        old = {
            "entry_type": entry.entry_type,
            "title": entry.title,
            "description": entry.description,
            "vendor_name": entry.vendor_name,
            "entry_date": entry.entry_date.isoformat(),
            "due_date": (
                entry.due_date.isoformat()
                if entry.due_date else None
            ),
            "amount_to_pay": str(entry.amount_to_pay),
        }

        updated = serializer.save(
            updated_by=self.request.user
        )

        new = {
            "entry_type": updated.entry_type,
            "title": updated.title,
            "description": updated.description,
            "vendor_name": updated.vendor_name,
            "entry_date": updated.entry_date.isoformat(),
            "due_date": (
                updated.due_date.isoformat()
                if updated.due_date else None
            ),
            "amount_to_pay": str(updated.amount_to_pay),
        }

        ProjectAccountEntryHistory.objects.create(
            entry=updated,
            previous_values=old,
            new_values=new,
            changed_by=self.request.user,
        )

        # Regenerate invoice if financial details have changed.
        _ensure_account_entry_invoice(
            updated,
            force=(old != new),
        )


# ---------------------------------------------------------
# PROJECT ACCOUNT PAYMENTS
# ---------------------------------------------------------

class ProjectAccountPaymentCreateView(APIView):
    permission_classes = [IsProjectAccountsAdmin]
    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser,
    ]

    def post(self, request, project_id, entry_id):

        with transaction.atomic():

            entry = generics.get_object_or_404(
                ProjectAccountEntry.objects.select_for_update(),
                pk=entry_id,
                project_id=project_id,
            )

            serializer = ProjectAccountPaymentSerializer(
                data=request.data,
                context={"request": request},
            )

            serializer.is_valid(raise_exception=True)

            payment = ProjectAccountPayment(
                entry=entry,
                payment_date=serializer.validated_data[
                    "payment_date"
                ],
                amount=serializer.validated_data["amount"],
                description=serializer.validated_data.get(
                    "description",
                    "",
                ),
                bill_file=serializer.validated_data.get(
                    "bill_file"
                ),
                recorded_by=request.user,
            )

            try:
                payment.full_clean()
                payment.save()

                # Automatically generate an individual payment bill.
                _ensure_account_payment_bill(payment)

            except Exception as exc:
                return Response(
                    {"detail": str(exc)},
                    status=400,
                )

            return Response(
                ProjectAccountPaymentSerializer(
                    payment,
                    context={"request": request},
                ).data,
                status=201,
            )


# ---------------------------------------------------------
# SEPARATE PROJECT ACCOUNT INVOICE DOCUMENTS
# ---------------------------------------------------------

class ProjectAccountInvoiceListCreateView(
    generics.ListCreateAPIView
):
    """
    Upload additional invoice documents against existing obligations.
    These documents do not add another amount due.
    """

    serializer_class = ProjectAccountInvoiceSerializer
    permission_classes = [IsProjectAccountsAdmin]
    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser,
    ]

    def get_queryset(self):
        return (
            ProjectAccountInvoice.objects.filter(
                project_id=self.kwargs["project_id"]
            )
            .select_related(
                "milestone",
                "additional_requirement",
                "entry",
            )
        )

    def perform_create(self, serializer):
        project = generics.get_object_or_404(
            Project,
            pk=self.kwargs["project_id"],
        )

        target = (
            serializer.validated_data.get("milestone")
            or serializer.validated_data.get(
                "additional_requirement"
            )
            or serializer.validated_data.get("entry")
        )

        if target is None or target.project_id != project.id:
            raise DRFValidationError(
                "Invoice must be linked to an obligation in this project."
            )

        serializer.save(
            project=project,
            uploaded_by=self.request.user,
        )


# ---------------------------------------------------------
# ADDITIONAL REQUIREMENTS
# ---------------------------------------------------------

class ProjectAdditionalRequirementListCreateView(
    generics.ListCreateAPIView
):
    serializer_class = ProjectAdditionalRequirementSerializer
    permission_classes = [IsProjectAccountsAdmin]
    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser,
    ]

    def get_queryset(self):
        return (
            ProjectAdditionalRequirement.objects.filter(
                project_id=self.kwargs["project_id"]
            )
            .prefetch_related(
                "transactions",
                "account_invoices",
            )
        )

    def perform_create(self, serializer):
        project = generics.get_object_or_404(
            Project,
            pk=self.kwargs["project_id"],
        )

        serializer.save(
            project=project,
            updated_by=self.request.user,
        )


class ProjectAdditionalRequirementDetailView(
    generics.RetrieveUpdateAPIView
):
    """Allow administrators to edit all additional requirement fields."""

    serializer_class = ProjectAdditionalRequirementSerializer
    permission_classes = [IsProjectAccountsAdmin]
    parser_classes = [
        MultiPartParser,
        FormParser,
        JSONParser,
    ]

    def get_queryset(self):
        return (
            ProjectAdditionalRequirement.objects.filter(
                project_id=self.kwargs["project_id"]
            )
            .prefetch_related(
                "transactions",
                "account_invoices",
            )
        )

    def perform_update(self, serializer):
        serializer.save(
            updated_by=self.request.user
        )


# ---------------------------------------------------------
# CLIENT PROJECT ACCOUNTS
# ---------------------------------------------------------

class ClientProjectAccountsView(APIView):
    """
    Read-only client endpoint.

    Access is granted only through the ClientProfile explicitly linked
    to the authenticated User. The user's email address is not an
    ownership key.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):

        if not request.user.is_authenticated:
            return Response(
                {"detail": "Authentication required."},
                status=401,
            )

        # An employee/admin account must never gain client access
        # just because it shares an email address with a client.
        if user_role(request.user) not in (None, "CLIENT"):
            return Response(
                {"detail": "Client access only."},
                status=403,
            )

        client_profile = ClientProfile.objects.filter(
            user=request.user,
            user__is_active=True,
        ).first()

        if client_profile is None:
            return Response(
                {
                    "detail": (
                        "This login is not linked to an active "
                        "client account."
                    )
                },
                status=403,
            )

        projects = (
            Project.objects.filter(
                client_profile=client_profile
            )
            .order_by("project_name")
        )

        result = []

        for project in projects:

            initialize_project_milestones(project)

            milestones = (
                ProjectMilestone.objects.filter(
                    project=project,
                    phase_number__in=[1, 2, 3],
                )
                .prefetch_related("account_invoices")
                .order_by("phase_number")
            )

            entries = (
                ProjectAccountEntry.objects.filter(
                    project=project
                )
                .prefetch_related(
                    "payments",
                    "account_invoices",
                )
            )

            transactions = (
                ProjectTransaction.objects.filter(
                    project=project
                )
                .select_related(
                    "milestone",
                    "additional_requirement",
                )
            )

            additional_requirements = (
                ProjectAdditionalRequirement.objects.filter(
                    project=project
                )
                .prefetch_related(
                    "transactions",
                    "account_invoices",
                )
            )

            # Preserve the serializer's cumulative received calculation:
            # opening amount + all payments - refunds.
            milestone_data = ProjectMilestoneSerializer(
                milestones,
                many=True,
                context={"request": request},
            ).data

            transaction_data = ProjectTransactionSerializer(
                transactions,
                many=True,
                context={"request": request},
            ).data

            result.append({
                "project": {
                    "id": project.id,
                    "project_name": project.project_name,
                    "client_company_name": (
                        project.client_company_name
                    ),
                    "total_budget": project.total_budget,
                    "description": project.description,
                    "start_date": project.start_date,
                    "end_date": project.end_date,
                    "status": project.status,
                },

                "milestones": milestone_data,

                "transactions": transaction_data,

                "entries": ProjectAccountEntrySerializer(
                    entries,
                    many=True,
                    context={"request": request},
                ).data,

                "additional_requirements": (
                    ProjectAdditionalRequirementSerializer(
                        additional_requirements,
                        many=True,
                        context={"request": request},
                    ).data
                ),

                "invoices": [],
            })

        return Response(result)
