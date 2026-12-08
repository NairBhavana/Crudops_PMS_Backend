
import json
import mimetypes
import uuid
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from django.core.files.storage import default_storage
from django.db.models import Sum
from django.utils import timezone

from rest_framework import serializers

from .models import (
    Project,
    ProjectCredential,
    ProjectMilestone,
    ProjectMilestoneHistory,
    ProjectTransaction,
    ProjectBudgetHistory,
    ProjectAgreement,
    ProjectAdditionalRequirement,
    ProjectInvoice,
    ProjectInvoicePayment,
)

from accounts.models import EmployeeProfile, ClientProfile
from tasks.timer_utils import calculate_work_seconds


CREDENTIAL_ALLOWED_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv",
    ".txt", ".png", ".jpg", ".jpeg", ".ppt", ".pptx",
}
CREDENTIAL_MAX_FILE_SIZE = 20 * 1024 * 1024


class ProjectSerializer(serializers.ModelSerializer):

    progress = serializers.SerializerMethodField()
    completed_tasks = serializers.SerializerMethodField()
    total_tasks = serializers.SerializerMethodField()

    team_members = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=EmployeeProfile.objects.all()
    )

    completed_hours = serializers.SerializerMethodField()
    remaining_hours = serializers.SerializerMethodField()
    client_username = serializers.SerializerMethodField()
    client_key = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = [
            "id",
            "project_name",
            "description",
            "client_company_name",
            "client_address",
            "client_email",
            "client_phone_number",
            "contact_person_name",
            "contact_phone_number",
            "start_date",
            "end_date",
            "overdue_date",
            "status",
            "team_members",
            "total_budget",
            "amount_received",
            "outstanding_amount",
            "total_assigned_hours",
            "completed_hours",
            "remaining_hours",
            "progress",
            "completed_tasks",
            "total_tasks",
            "client_username",
            "client_key",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "outstanding_amount",
            "completed_hours",
            "remaining_hours",
            "progress",
            "completed_tasks",
            "total_tasks",
            "created_at",
            "updated_at",
        ]

    def _get_client_profile(self, obj):
        request = self.context.get("request")

        if (
            not request
            or not request.user
            or not request.user.is_authenticated
        ):
            return None

        try:
            if request.user.employee_profile.role != "SUPER_ADMIN":
                return None
        except (AttributeError, EmployeeProfile.DoesNotExist):
            return None

        return ClientProfile.objects.select_related("user").filter(
            user__email__iexact=obj.client_email
        ).first()

    def get_client_username(self, obj):
        profile = self._get_client_profile(obj)
        return profile.user.username if profile else None

    def get_client_key(self, obj):
        profile = self._get_client_profile(obj)
        return profile.client_key if profile else None

    def validate(self, attrs):
        instance = self.instance

        start_date = attrs.get(
            "start_date",
            instance.start_date if instance else None
        )
        end_date = attrs.get(
            "end_date",
            instance.end_date if instance else None
        )
        overdue_date = attrs.get(
            "overdue_date",
            instance.overdue_date if instance else None
        )
        total_budget = attrs.get(
            "total_budget",
            instance.total_budget if instance else None
        )
        amount_received = attrs.get(
            "amount_received",
            instance.amount_received if instance else None
        )
        total_assigned_hours = attrs.get(
            "total_assigned_hours",
            instance.total_assigned_hours if instance else None
        )

        if end_date and start_date and end_date < start_date:
            raise serializers.ValidationError({
                "end_date": "End date cannot be earlier than start date."
            })

        if overdue_date and start_date and overdue_date < start_date:
            raise serializers.ValidationError({
                "overdue_date": (
                    "Overdue date cannot be earlier than start date."
                )
            })

        if total_budget is not None and total_budget < 0:
            raise serializers.ValidationError({
                "total_budget": "Total budget cannot be negative."
            })

        if amount_received is not None and amount_received < 0:
            raise serializers.ValidationError({
                "amount_received": "Amount received cannot be negative."
            })

        if (
            total_budget is not None
            and amount_received is not None
            and amount_received > total_budget
        ):
            raise serializers.ValidationError({
                "amount_received": (
                    "Amount received cannot exceed total budget."
                )
            })

        if (
            total_assigned_hours is not None
            and total_assigned_hours < 0
        ):
            raise serializers.ValidationError({
                "total_assigned_hours": (
                    "Assigned hours cannot be negative."
                )
            })

        return attrs

    # ---------------- PROJECT TASK PROGRESS ----------------

    def get_total_tasks(self, obj):
        return obj.tasks.filter(
            parent_task__isnull=True
        ).count()

    def get_completed_tasks(self, obj):
        return obj.tasks.filter(
            parent_task__isnull=True,
            status="COMPLETED"
        ).count()

    def get_progress(self, obj):
        total = self.get_total_tasks(obj)
        completed = self.get_completed_tasks(obj)

        if total == 0:
            return 0

        return round((completed / total) * 100)

    # ---------------- PROJECT WORKING HOURS ----------------

    def get_completed_hours(self, project):
        total_seconds = sum(
            project.tasks.values_list("total_work_seconds", flat=True)
        )

        now = timezone.now()

        active_tasks = project.tasks.filter(
            status="IN_PROGRESS",
            is_paused=False,
            started_at__isnull=False
        ).select_related("assigned_to")

        for task in active_tasks:
            total_seconds += calculate_work_seconds(
                task.started_at,
                now,
                task.assigned_to
            )

        hours = Decimal(total_seconds) / Decimal(3600)

        return float(
            hours.quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )
        )

    def get_remaining_hours(self, project):
        if project.total_assigned_hours is None:
            return None

        completed = Decimal(
            str(self.get_completed_hours(project))
        )

        remaining = max(
            Decimal("0"),
            project.total_assigned_hours - completed
        )

        return float(
            remaining.quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )
        )


class ProjectCredentialSerializer(serializers.ModelSerializer):
    fields = serializers.JSONField(required=False)

    class Meta:
        model = ProjectCredential
        fields = [
            "id",
            "project",
            "fields",
            "document",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
        ]

    def to_internal_value(self, data):
        mutable_data = data.copy()
        raw_fields = mutable_data.get("fields")

        if isinstance(raw_fields, str):
            try:
                mutable_data["fields"] = json.loads(raw_fields)
            except (TypeError, ValueError):
                raise serializers.ValidationError({
                    "fields": "Fields must contain valid JSON."
                })

        return super().to_internal_value(mutable_data)

    def validate_fields(self, value):
        if not isinstance(value, (list, dict)):
            raise serializers.ValidationError(
                "Fields must be a list or an object."
            )

        if isinstance(value, dict):
            return value

        names = set()

        for index, field in enumerate(value):
            if not isinstance(field, dict):
                raise serializers.ValidationError(
                    f"Field at position {index + 1} is invalid."
                )

            name = str(field.get("name", "")).strip()

            if not name:
                raise serializers.ValidationError(
                    f"Field name is required at position {index + 1}."
                )

            normalized_name = name.casefold()

            if normalized_name in names:
                raise serializers.ValidationError(
                    f'Duplicate field name "{name}".'
                )

            names.add(normalized_name)

            field_type = field.get("type", "text")

            if field_type not in ("text", "file"):
                raise serializers.ValidationError(
                    f'Invalid field type for "{name}".'
                )

            field["name"] = name
            field["value"] = str(field.get("value") or "")

        return value

    def _get_uploaded_file(self, file_key):
        request = self.context.get("request")

        if not request or not file_key:
            return None

        return request.FILES.get(file_key)

    def _validate_upload(self, uploaded_file, field_name):
        extension = Path(uploaded_file.name).suffix.lower()

        if extension not in CREDENTIAL_ALLOWED_EXTENSIONS:
            raise serializers.ValidationError({
                "fields": (
                    f'Unsupported file type for "{field_name}".'
                )
            })

        if uploaded_file.size > CREDENTIAL_MAX_FILE_SIZE:
            raise serializers.ValidationError({
                "fields": (
                    f'File for "{field_name}" cannot exceed 20 MB.'
                )
            })

    def _save_field_upload(self, uploaded_file):
        original_name = Path(uploaded_file.name).name
        safe_name = f"{uuid.uuid4().hex}_{original_name}"
        storage_path = f"project_credentials/fields/{safe_name}"

        return default_storage.save(storage_path, uploaded_file)

    def _existing_documents(self, instance):
        if not instance or not isinstance(instance.fields, list):
            return {}

        documents = {}

        for index, field in enumerate(instance.fields):
            if not isinstance(field, dict):
                continue

            document = field.get("document")

            if not document:
                continue

            field_id = field.get("id")
            field_name = str(field.get("name", "")).casefold()

            if field_id is not None:
                documents[f"id:{field_id}"] = document

            if field_name:
                documents[f"name:{field_name}"] = document

            documents[f"index:{index}"] = document

        return documents

    def _process_field_uploads(self, fields, instance=None):
        if not isinstance(fields, list):
            return fields, []

        old_documents = self._existing_documents(instance)
        saved_paths = []
        processed_fields = []

        for index, original_field in enumerate(fields):
            field = dict(original_field)

            file_key = field.pop("file_key", None)
            uploaded_file = self._get_uploaded_file(file_key)

            field_id = field.get("id")
            field_name = str(field.get("name", "")).casefold()

            existing_document = None

            if field_id is not None:
                existing_document = old_documents.get(
                    f"id:{field_id}"
                )

            if not existing_document and field_name:
                existing_document = old_documents.get(
                    f"name:{field_name}"
                )

            if not existing_document:
                existing_document = old_documents.get(
                    f"index:{index}"
                )

            if uploaded_file:
                self._validate_upload(
                    uploaded_file,
                    str(field.get("name", "field"))
                )

                stored_path = self._save_field_upload(uploaded_file)
                saved_paths.append(stored_path)
                field["document"] = stored_path
            else:
                field["document"] = existing_document

            field["name"] = str(field.get("name", "")).strip()
            field["value"] = str(field.get("value") or "")
            field["type"] = (
                "file" if field.get("type") == "file" else "text"
            )

            processed_fields.append(field)

        return processed_fields, saved_paths

    def _delete_removed_documents(self, old_fields, new_fields):
        if not isinstance(old_fields, list):
            return

        retained_paths = {
            field.get("document")
            for field in new_fields
            if isinstance(field, dict) and field.get("document")
        }

        old_paths = {
            field.get("document")
            for field in old_fields
            if isinstance(field, dict) and field.get("document")
        }

        for path in old_paths - retained_paths:
            if path and not str(path).startswith(
                ("http://", "https://")
            ):
                default_storage.delete(path)

    def create(self, validated_data):
        fields = validated_data.pop("fields", [])

        processed_fields, saved_paths = self._process_field_uploads(
            fields
        )

        try:
            return ProjectCredential.objects.create(
                fields=processed_fields,
                **validated_data
            )
        except Exception:
            for path in saved_paths:
                default_storage.delete(path)
            raise

    def update(self, instance, validated_data):
        fields_were_sent = "fields" in validated_data
        old_fields = instance.fields
        saved_paths = []

        if fields_were_sent:
            fields = validated_data.pop("fields")

            processed_fields, saved_paths = self._process_field_uploads(
                fields,
                instance=instance
            )

            validated_data["fields"] = processed_fields

        try:
            instance = super().update(instance, validated_data)
        except Exception:
            for path in saved_paths:
                default_storage.delete(path)
            raise

        if fields_were_sent:
            self._delete_removed_documents(
                old_fields,
                instance.fields
            )

        return instance


class ProjectMilestoneSerializer(serializers.ModelSerializer):
    invoices = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()
    latest_document = serializers.SerializerMethodField()
    invoice_url = serializers.SerializerMethodField()
    invoice_name = serializers.SerializerMethodField()
    bill_url = serializers.SerializerMethodField()
    bill_name = serializers.SerializerMethodField()

    class Meta:
        model = ProjectMilestone
        fields = [
            "id",
            "project",
            "phase_number",
            "title",
            "description",
            "amount",
            "amount_paid",
            "due_date",
            "status",
            "is_overdue",
            "latest_document",
            "invoice_url",
            "invoice_name",
            "bill_url",
            "bill_name",
            "invoices",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "project",
            "phase_number",
            "is_overdue",
            "created_at",
            "updated_at",
        ]

    def get_invoices(self, obj):
        from .accounting_serializers import ProjectAccountInvoiceSerializer

        return ProjectAccountInvoiceSerializer(
            obj.account_invoices.all(),
            many=True,
            context=self.context
        ).data

    def _file_url(self, file_field):
        if not file_field:
            return None

        try:
            url = file_field.url
        except (ValueError, AttributeError, OSError):
            return None

        request = self.context.get("request")

        return request.build_absolute_uri(url) if request else url

    def get_invoice_url(self, obj):
        return self._file_url(obj.invoice_file)

    def get_invoice_name(self, obj):
        return Path(obj.invoice_file.name).name if obj.invoice_file else None

    def get_bill_url(self, obj):
        return self._file_url(obj.bill_file)

    def get_bill_name(self, obj):
        return Path(obj.bill_file.name).name if obj.bill_file else None

    def get_is_overdue(self, obj):
        return (
            obj.due_date is not None
            and obj.due_date < timezone.localdate()
            and obj.amount_paid < obj.amount
        )

    def get_latest_document(self, obj):
        history = (
            obj.edit_history
            .filter(document__isnull=False)
            .exclude(document="")
            .order_by("-changed_at", "-id")
            .first()
        )

        if not history or not history.document:
            return None

        try:
            document_url = history.document.url
        except (ValueError, AttributeError, OSError):
            return None

        request = self.context.get("request")

        if request:
            document_url = request.build_absolute_uri(document_url)

        return {
            "name": Path(history.document.name).name,
            "url": document_url,
        }

    def validate(self, attrs):
        amount = attrs.get(
            "amount",
            getattr(self.instance, "amount", Decimal("0.00"))
        )

        amount_paid = attrs.get(
            "amount_paid",
            getattr(self.instance, "amount_paid", Decimal("0.00"))
        )

        if amount < 0:
            raise serializers.ValidationError({
                "amount": "Amount cannot be negative."
            })

        if amount_paid < 0:
            raise serializers.ValidationError({
                "amount_paid": "Paid amount cannot be negative."
            })

        if amount_paid > amount:
            raise serializers.ValidationError({
                "amount_paid": (
                    "Paid amount cannot exceed the milestone amount."
                )
            })

        return attrs

    def update(self, instance, validated_data):
        if instance.phase_number is None or instance.phase_number > 3:
            instance.title = validated_data.get(
                "title",
                instance.title
            )

        instance.description = validated_data.get(
            "description",
            instance.description
        )

        instance.amount = validated_data.get(
            "amount",
            instance.amount
        )

        instance.amount_paid = validated_data.get(
            "amount_paid",
            instance.amount_paid
        )

        instance.due_date = validated_data.get(
            "due_date",
            instance.due_date
        )

        instance.status = validated_data.get(
            "status",
            instance.status
        )

        if instance.amount_paid >= instance.amount and instance.amount > 0:
            instance.status = "PAID"
        elif instance.amount_paid > 0:
            instance.status = "PARTIALLY_PAID"
        elif instance.status not in ("PENDING", "OVERDUE"):
            instance.status = "PENDING"

        instance.save()

        return instance


class ProjectMilestoneCreateSerializer(serializers.ModelSerializer):
    """Create an additional milestone without changing the fixed phases."""

    class Meta:
        model = ProjectMilestone
        fields = ["title", "description", "amount", "due_date"]

    def validate_title(self, value):
        value = (value or "").strip()

        if not value:
            raise serializers.ValidationError(
                "Enter a milestone title."
            )

        return value

    def validate_amount(self, value):
        if value is None or value <= 0:
            raise serializers.ValidationError(
                "Milestone amount must be greater than zero."
            )

        return value

    def create(self, validated_data):
        phase_number = validated_data.pop("phase_number", None)

        return ProjectMilestone.objects.create(
            **validated_data,
            phase_number=phase_number,
            amount_paid=Decimal("0.00"),
            status="PENDING",
        )


class ProjectTransactionSerializer(serializers.ModelSerializer):
    receipt_url = serializers.SerializerMethodField()
    receipt_name = serializers.SerializerMethodField()

    class Meta:
        model = ProjectTransaction
        fields = [
            "id",
            "project",
            "milestone",
            "additional_requirement",
            "transaction_type",
            "amount",
            "receipt_file",
            "receipt_url",
            "receipt_name",
            "transaction_date",
            "description",
            "reference_number",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "project",
            "created_at",
            "updated_at",
        ]

    def get_receipt_url(self, obj):
        if not obj.receipt_file:
            return None

        try:
            url = obj.receipt_file.url
        except (ValueError, AttributeError, OSError):
            return None

        request = self.context.get("request")

        return request.build_absolute_uri(url) if request else url

    def get_receipt_name(self, obj):
        return (
            Path(obj.receipt_file.name).name
            if obj.receipt_file else None
        )

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError(
                "Transaction amount must be greater than zero."
            )

        return value

    def validate(self, attrs):
        instance = self.instance

        transaction_type = attrs.get(
            "transaction_type",
            instance.transaction_type if instance else None
        )

        amount = attrs.get(
            "amount",
            instance.amount if instance else None
        )

        milestone = attrs.get(
            "milestone",
            instance.milestone if instance else None
        )

        additional_requirement = attrs.get(
            "additional_requirement",
            instance.additional_requirement if instance else None
        )

        project = (
            instance.project
            if instance
            else self.context.get("project")
        )

        if milestone and project and milestone.project_id != project.id:
            raise serializers.ValidationError({
                "milestone": (
                    "The milestone must belong to this project."
                )
            })

        if milestone and additional_requirement:
            raise serializers.ValidationError(
                "A transaction cannot be linked to both a milestone "
                "and an additional change."
            )

        if (
            additional_requirement
            and project
            and additional_requirement.project_id != project.id
        ):
            raise serializers.ValidationError({
                "additional_requirement": (
                    "The additional change must belong to this project."
                )
            })

        # Validate milestone payments against payments minus refunds.
        if (
            transaction_type == "PAYMENT"
            and milestone
            and amount is not None
        ):
            existing_payments = milestone.transactions.filter(
                transaction_type="PAYMENT"
            ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

            existing_refunds = milestone.transactions.filter(
                transaction_type="REFUND"
            ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

            existing_paid = max(
                Decimal("0.00"),
                existing_payments - existing_refunds
            )

            if not milestone.transactions.exists():
                existing_paid = milestone.amount_paid or Decimal("0.00")

            if instance and instance.milestone_id == milestone.id:
                if instance.transaction_type == "PAYMENT":
                    existing_paid -= instance.amount
                elif instance.transaction_type == "REFUND":
                    existing_paid += instance.amount

            if existing_paid + amount > milestone.amount:
                raise serializers.ValidationError({
                    "amount": (
                        "Payment cannot exceed the remaining "
                        "milestone balance."
                    )
                })

        # A refund cannot exceed the amount currently received.
        if (
            transaction_type == "REFUND"
            and amount is not None
            and project
        ):
            current_received = (
                project.amount_received or Decimal("0.00")
            )

            previous_refund = Decimal("0.00")

            if instance and instance.transaction_type == "REFUND":
                previous_refund = instance.amount

            available_to_refund = (
                current_received + previous_refund
            )

            if amount > available_to_refund:
                raise serializers.ValidationError({
                    "amount": (
                        "Refund cannot exceed the amount received."
                    )
                })

        # Validate payments linked to additional requirements.
        if (
            transaction_type == "PAYMENT"
            and additional_requirement
            and amount is not None
        ):
            existing_payments = (
                additional_requirement.transactions.filter(
                    transaction_type="PAYMENT"
                ).exclude(
                    pk=instance.pk if instance else None
                ).aggregate(total=Sum("amount"))["total"]
                or Decimal("0.00")
            )

            existing_refunds = (
                additional_requirement.transactions.filter(
                    transaction_type="REFUND"
                ).exclude(
                    pk=instance.pk if instance else None
                ).aggregate(total=Sum("amount"))["total"]
                or Decimal("0.00")
            )

            already_paid = max(
                Decimal("0.00"),
                existing_payments - existing_refunds
            )

            if already_paid + amount > additional_requirement.amount:
                raise serializers.ValidationError({
                    "amount": (
                        "Payment exceeds the remaining additional "
                        "change amount."
                    )
                })

        return attrs


class ProjectMilestoneHistorySerializer(serializers.ModelSerializer):
    document_url = serializers.SerializerMethodField()
    document_name = serializers.SerializerMethodField()
    changed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ProjectMilestoneHistory
        fields = [
            "id",
            "project",
            "milestone",
            "previous_values",
            "new_values",
            "document",
            "document_url",
            "document_name",
            "changed_by_name",
            "changed_at",
        ]
        read_only_fields = fields

    def get_document_url(self, obj):
        if not obj.document:
            return None

        try:
            url = obj.document.url
        except (ValueError, AttributeError, OSError):
            return None

        request = self.context.get("request")

        return request.build_absolute_uri(url) if request else url

    def get_document_name(self, obj):
        return Path(obj.document.name).name if obj.document else None

    def get_changed_by_name(self, obj):
        user = obj.changed_by

        if not user:
            return "—"

        full_name = user.get_full_name().strip()

        return full_name or user.get_username()


class ProjectBudgetHistorySerializer(serializers.ModelSerializer):
    document_name = serializers.SerializerMethodField()
    changed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ProjectBudgetHistory
        fields = [
            "id",
            "previous_total_budget",
            "new_total_budget",
            "previous_amount_received",
            "new_amount_received",
            "reason",
            "document",
            "document_name",
            "changed_by",
            "changed_by_name",
            "changed_at",
        ]
        read_only_fields = fields

    def get_document_name(self, obj):
        if obj.document:
            return Path(obj.document.name).name

        return None

    def get_changed_by_name(self, obj):
        user = obj.changed_by

        if not user:
            return None

        full_name = user.get_full_name()

        return full_name or getattr(
            user,
            "username",
            str(user)
        )


class ProjectAgreementSerializer(serializers.ModelSerializer):
    document_name = serializers.SerializerMethodField()
    document_url = serializers.SerializerMethodField()
    file_size = serializers.SerializerMethodField()
    file_type = serializers.SerializerMethodField()

    class Meta:
        model = ProjectAgreement
        fields = [
            "id",
            "project",
            "title",
            "document",
            "document_name",
            "document_url",
            "file_size",
            "file_type",
            "uploaded_at",
        ]
        read_only_fields = [
            "id",
            "project",
            "document_name",
            "document_url",
            "file_size",
            "file_type",
            "uploaded_at",
        ]

    def validate_title(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Agreement title is required."
            )

        if len(value) > 200:
            raise serializers.ValidationError(
                "Agreement title cannot exceed 200 characters."
            )

        return value

    def get_document_name(self, obj):
        if obj.document:
            return Path(obj.document.name).name

        return None

    def get_document_url(self, obj):
        if not obj.document:
            return None

        try:
            url = obj.document.url
        except (ValueError, AttributeError, OSError):
            return None

        request = self.context.get("request")

        return request.build_absolute_uri(url) if request else url

    def get_file_size(self, obj):
        try:
            return obj.document.size
        except (ValueError, OSError, AttributeError):
            return 0

    def get_file_type(self, obj):
        if not obj.document:
            return ""

        return (
            mimetypes.guess_type(obj.document.name)[0]
            or ""
        )


class ProjectAdditionalRequirementSerializer(serializers.ModelSerializer):
    invoices = serializers.SerializerMethodField()
    quotation_name = serializers.SerializerMethodField()
    quotation_url = serializers.SerializerMethodField()
    supporting_document_url = serializers.SerializerMethodField()
    supporting_document_name = serializers.SerializerMethodField()
    invoice_url = serializers.SerializerMethodField()
    invoice_name = serializers.SerializerMethodField()
    bill_url = serializers.SerializerMethodField()
    bill_name = serializers.SerializerMethodField()
    task_title = serializers.SerializerMethodField()
    task_status = serializers.SerializerMethodField()
    is_additional_requirement = serializers.SerializerMethodField()
    assigned_employee = serializers.SerializerMethodField()
    amount_paid = serializers.SerializerMethodField()
    outstanding_amount = serializers.SerializerMethodField()

    class Meta:
        model = ProjectAdditionalRequirement
        extra_kwargs = {
            "quotation": {"required": False}
        }
        fields = [
            "id",
            "project",
            "title",
            "description",
            "amount",
            "due_date",
            "status",
            "task",
            "task_title",
            "task_status",
            "is_additional_requirement",
            "assigned_employee",
            "quotation",
            "quotation_name",
            "quotation_url",
            "supporting_document",
            "supporting_document_name",
            "supporting_document_url",
            "invoice_file",
            "invoice_url",
            "invoice_name",
            "bill_file",
            "bill_url",
            "bill_name",
            "invoices",
            "amount_paid",
            "outstanding_amount",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "project",
            "task",
            "task_title",
            "task_status",
            "is_additional_requirement",
            "assigned_employee",
            "invoice_file",
            "bill_file",
            "created_at",
            "updated_at",
        ]

    def get_invoices(self, obj):
        from .accounting_serializers import ProjectAccountInvoiceSerializer

        return ProjectAccountInvoiceSerializer(
            obj.account_invoices.all(),
            many=True,
            context=self.context
        ).data

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError(
                "Additional requirement amount must be greater than zero."
            )

        if (
            self.instance
            and value < self.get_amount_paid(self.instance)
        ):
            raise serializers.ValidationError(
                "Amount cannot be less than payments already recorded."
            )

        return value

    def validate_quotation(self, value):
        if not value:
            return value

        if value.size > 20 * 1024 * 1024:
            raise serializers.ValidationError(
                "Quotation cannot exceed 20 MB."
            )

        if Path(value.name).suffix.lower() != ".pdf":
            raise serializers.ValidationError(
                "Quotation must be a PDF file."
            )

        return value

    def validate_supporting_document(self, value):
        if not value:
            return value

        if value.size > 20 * 1024 * 1024:
            raise serializers.ValidationError(
                "Supporting document cannot exceed 20 MB."
            )

        allowed = {
            ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv",
            ".txt", ".png", ".jpg", ".jpeg", ".ppt", ".pptx",
        }

        if Path(value.name).suffix.lower() not in allowed:
            raise serializers.ValidationError(
                "Unsupported supporting document type."
            )

        return value

    def get_quotation_name(self, obj):
        return (
            Path(obj.quotation.name).name
            if obj.quotation else None
        )

    def get_quotation_url(self, obj):
        return self._file_url(obj.quotation)

    def get_supporting_document_url(self, obj):
        return self._file_url(obj.supporting_document)

    def get_supporting_document_name(self, obj):
        return (
            Path(obj.supporting_document.name).name
            if obj.supporting_document else None
        )

    def get_invoice_url(self, obj):
        return self._file_url(obj.invoice_file)

    def get_invoice_name(self, obj):
        return (
            Path(obj.invoice_file.name).name
            if obj.invoice_file else None
        )

    def get_bill_url(self, obj):
        return self._file_url(obj.bill_file)

    def get_bill_name(self, obj):
        return (
            Path(obj.bill_file.name).name
            if obj.bill_file else None
        )

    def get_task_title(self, obj):
        return obj.task.title if obj.task_id and obj.task else None

    def get_task_status(self, obj):
        return obj.task.status if obj.task_id and obj.task else None

    def get_is_additional_requirement(self, obj):
        return bool(
            obj.task_id
            and obj.task
            and obj.task.is_additional_requirement
        )

    def get_assigned_employee(self, obj):
        if (
            not obj.task_id
            or not obj.task
            or not obj.task.assigned_to
        ):
            return None

        employee = obj.task.assigned_to
        user = getattr(employee, "user", None)

        if user:
            return (
                user.get_full_name().strip()
                or user.get_username()
            )

        return (
            getattr(employee, "employee_id", None)
            or str(employee)
        )

    def _file_url(self, file_field):
        if not file_field:
            return None

        try:
            url = file_field.url
        except (ValueError, AttributeError, OSError):
            return None

        request = self.context.get("request")

        return request.build_absolute_uri(url) if request else url

    def get_amount_paid(self, obj):
        payments = obj.transactions.filter(
            transaction_type="PAYMENT"
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

        refunds = obj.transactions.filter(
            transaction_type="REFUND"
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

        return max(
            Decimal("0.00"),
            payments - refunds
        )

    def get_outstanding_amount(self, obj):
        return max(
            Decimal("0.00"),
            obj.amount - self.get_amount_paid(obj),
        )

    def to_representation(self, instance):
        data = super().to_representation(instance)
        paid = self.get_amount_paid(instance)

        if instance.amount > 0 and paid >= instance.amount:
            data["status"] = "PAID"
        elif paid > 0:
            data["status"] = "PARTIALLY_PAID"

        return data


class ProjectInvoicePaymentSerializer(serializers.ModelSerializer):
    recorded_by_name = serializers.SerializerMethodField()
    bill_url = serializers.SerializerMethodField()
    bill_name = serializers.SerializerMethodField()

    class Meta:
        model = ProjectInvoicePayment
        fields = [
            "id",
            "payment_date",
            "amount",
            "description",
            "bill_file",
            "bill_url",
            "bill_name",
            "recorded_by_name",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "recorded_by_name",
            "created_at",
        ]

    def get_recorded_by_name(self, obj):
        user = obj.recorded_by

        if not user:
            return "—"

        return (
            user.get_full_name().strip()
            or user.get_username()
        )

    def get_bill_url(self, obj):
        if not obj.bill_file:
            return None

        try:
            url = obj.bill_file.url
        except (ValueError, AttributeError, OSError):
            return None

        request = self.context.get("request")

        return request.build_absolute_uri(url) if request else url

    def get_bill_name(self, obj):
        return (
            Path(obj.bill_file.name).name
            if obj.bill_file else None
        )

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError(
                "Payment amount must be greater than zero."
            )

        return value


class ProjectInvoiceSerializer(serializers.ModelSerializer):
    invoice_url = serializers.SerializerMethodField()
    invoice_name = serializers.SerializerMethodField()
    bill_url = serializers.SerializerMethodField()
    bill_name = serializers.SerializerMethodField()

    amount_paid = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        read_only=True
    )
    due_amount = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        read_only=True
    )
    status = serializers.CharField(read_only=True)

    payments = ProjectInvoicePaymentSerializer(
        many=True,
        read_only=True
    )

    class Meta:
        model = ProjectInvoice
        fields = [
            "id",
            "project",
            "description",
            "amount_to_pay",
            "invoice_date",
            "due_date",
            "invoice_file",
            "invoice_url",
            "invoice_name",
            "amount_paid",
            "due_amount",
            "status",
            "bill_file",
            "bill_url",
            "bill_name",
            "payments",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "project",
            "amount_paid",
            "due_amount",
            "status",
            "bill_file",
            "bill_url",
            "bill_name",
            "payments",
            "created_at",
            "updated_at",
        ]

    def get_invoice_url(self, obj):
        return self._file_url(obj.invoice_file)

    def get_invoice_name(self, obj):
        return (
            Path(obj.invoice_file.name).name
            if obj.invoice_file else None
        )

    def get_bill_url(self, obj):
        return self._file_url(obj.bill_file)

    def get_bill_name(self, obj):
        return (
            Path(obj.bill_file.name).name
            if obj.bill_file else None
        )

    def _file_url(self, file_field):
        if not file_field:
            return None

        try:
            url = file_field.url
        except (ValueError, AttributeError, OSError):
            return None

        request = self.context.get("request")

        return request.build_absolute_uri(url) if request else url

    def validate_amount_to_pay(self, value):
        if value <= 0:
            raise serializers.ValidationError(
                "Invoice amount must be greater than zero."
            )

        if self.instance and value < self.instance.amount_paid:
            raise serializers.ValidationError(
                "Invoice amount cannot be less than payments already recorded."
            )

        return value

    def validate_invoice_file(self, value):
        if not value:
            if self.instance and self.instance.invoice_file:
                return self.instance.invoice_file

            raise serializers.ValidationError(
                "Upload the invoice file."
            )

        if value.size > 20 * 1024 * 1024:
            raise serializers.ValidationError(
                "Invoice file cannot exceed 20 MB."
            )

        if Path(value.name).suffix.lower() != ".pdf":
            raise serializers.ValidationError(
                "Invoice must be a PDF file."
            )

        return value

    def validate(self, attrs):
        invoice_date = attrs.get(
            "invoice_date",
            self.instance.invoice_date if self.instance else None
        )

        due_date = attrs.get(
            "due_date",
            self.instance.due_date if self.instance else None
        )

        if due_date and invoice_date and due_date < invoice_date:
            raise serializers.ValidationError({
                "due_date": (
                    "Due date cannot be before invoice date."
                )
            })

        return attrs
