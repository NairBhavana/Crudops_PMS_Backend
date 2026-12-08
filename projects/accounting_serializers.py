from pathlib import Path
from rest_framework import serializers
from .accounting_models import (
    ProjectAccountEntry, ProjectAccountPayment, ProjectAccountInvoice,
)

ALLOWED_DOCS = {".pdf", ".png", ".jpg", ".jpeg", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".txt"}


def absolute_file_url(file_field, context):
    if not file_field:
        return None
    url = file_field.url
    request = context.get("request")
    return request.build_absolute_uri(url) if request else url


class ProjectAccountPaymentSerializer(serializers.ModelSerializer):
    bill_url = serializers.SerializerMethodField()
    bill_name = serializers.SerializerMethodField()
    recorded_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ProjectAccountPayment
        fields = ["id", "payment_date", "amount", "description", "bill_file", "bill_url", "bill_name", "recorded_by_name", "created_at"]
        read_only_fields = ["id", "recorded_by_name", "created_at"]

    def get_bill_url(self, obj):
        return absolute_file_url(obj.bill_file, self.context)

    def get_bill_name(self, obj):
        return Path(obj.bill_file.name).name if obj.bill_file else None

    def get_recorded_by_name(self, obj):
        user = obj.recorded_by
        return (user.get_full_name().strip() or user.get_username()) if user else "—"

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("Payment must be greater than zero.")
        return value

    def validate_bill_file(self, value):
        if value and value.size > 20 * 1024 * 1024:
            raise serializers.ValidationError("Payment bill cannot exceed 20 MB.")
        if value and Path(value.name).suffix.lower() not in {".pdf", ".png", ".jpg", ".jpeg"}:
            raise serializers.ValidationError("Payment bill must be a PDF or image.")
        return value


class ProjectAccountInvoiceSerializer(serializers.ModelSerializer):
    invoice_url = serializers.SerializerMethodField()
    invoice_name = serializers.SerializerMethodField()

    class Meta:
        model = ProjectAccountInvoice
        fields = ["id", "project", "milestone", "additional_requirement", "entry", "description", "invoice_date", "due_date", "invoice_file", "invoice_url", "invoice_name", "uploaded_by", "created_at"]
        read_only_fields = ["id", "project", "uploaded_by", "created_at"]

    def get_invoice_url(self, obj):
        return absolute_file_url(obj.invoice_file, self.context)

    def get_invoice_name(self, obj):
        return Path(obj.invoice_file.name).name if obj.invoice_file else None

    def validate_invoice_file(self, value):
        if not value:
            raise serializers.ValidationError("Upload an invoice document.")
        if value.size > 20 * 1024 * 1024:
            raise serializers.ValidationError("Invoice cannot exceed 20 MB.")
        if Path(value.name).suffix.lower() not in ALLOWED_DOCS:
            raise serializers.ValidationError("Unsupported invoice file type.")
        return value

    def validate(self, attrs):
        instance = self.instance
        target_fields = ("milestone", "additional_requirement", "entry")
        targets = [attrs.get(key, getattr(instance, key, None) if instance else None) for key in target_fields]
        if sum(value is not None for value in targets) != 1:
            raise serializers.ValidationError("Select exactly one milestone, additional requirement, or account entry.")
        project = attrs.get("project", getattr(instance, "project", None) if instance else None)
        for target in targets:
            if target and project and target.project_id != project.id:
                raise serializers.ValidationError("Invoice and obligation must belong to the same project.")
        invoice_date = attrs.get("invoice_date", getattr(instance, "invoice_date", None) if instance else None)
        due_date = attrs.get("due_date", getattr(instance, "due_date", None) if instance else None)
        if due_date and invoice_date and due_date < invoice_date:
            raise serializers.ValidationError({"due_date": "Due date cannot be before invoice date."})
        return attrs


class ProjectAccountEntrySerializer(serializers.ModelSerializer):
    amount_paid = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    balance_due = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    status = serializers.CharField(read_only=True)
    invoice_url = serializers.SerializerMethodField()
    invoice_name = serializers.SerializerMethodField()
    invoices = ProjectAccountInvoiceSerializer(many=True, read_only=True, source="account_invoices")
    payments = ProjectAccountPaymentSerializer(many=True, read_only=True)

    class Meta:
        model = ProjectAccountEntry
        fields = ["id", "project", "entry_type", "title", "description", "vendor_name", "entry_date", "due_date", "amount_to_pay", "amount_paid", "balance_due", "status", "invoice_file", "invoice_url", "invoice_name", "invoices", "payments", "created_by", "updated_by", "created_at", "updated_at"]
        read_only_fields = ["id", "project", "amount_paid", "balance_due", "status", "invoices", "payments", "created_by", "updated_by", "created_at", "updated_at"]

    def get_invoice_url(self, obj):
        return absolute_file_url(obj.invoice_file, self.context)

    def get_invoice_name(self, obj):
        return Path(obj.invoice_file.name).name if obj.invoice_file else None

    def validate_amount_to_pay(self, value):
        if value <= 0:
            raise serializers.ValidationError("Amount must be greater than zero.")
        if self.instance and value < self.instance.amount_paid:
            raise serializers.ValidationError("Amount cannot be less than payments already recorded.")
        return value

    def validate(self, attrs):
        entry_type = attrs.get("entry_type", getattr(self.instance, "entry_type", None))
        vendor = attrs.get("vendor_name", getattr(self.instance, "vendor_name", ""))
        entry_date = attrs.get("entry_date", getattr(self.instance, "entry_date", None))
        due_date = attrs.get("due_date", getattr(self.instance, "due_date", None))
        if entry_type == "THIRD_PARTY" and not str(vendor or "").strip():
            raise serializers.ValidationError({"vendor_name": "Vendor name is required."})
        if due_date and entry_date and due_date < entry_date:
            raise serializers.ValidationError({"due_date": "Due date cannot be before the entry date."})
        uploaded = attrs.get("invoice_file")
        if uploaded:
            if uploaded.size > 20 * 1024 * 1024:
                raise serializers.ValidationError({"invoice_file": "Invoice file cannot exceed 20 MB."})
            if Path(uploaded.name).suffix.lower() not in ALLOWED_DOCS:
                raise serializers.ValidationError({"invoice_file": "Unsupported invoice file type."})
        return attrs
