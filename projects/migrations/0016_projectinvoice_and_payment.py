from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("projects", "0015_repair_missing_transaction_and_supporting_document"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ProjectInvoice",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("description", models.TextField()),
                ("amount_to_pay", models.DecimalField(decimal_places=2, max_digits=14)),
                ("invoice_date", models.DateField()),
                ("invoice_file", models.FileField(upload_to="project_invoices/invoices/")),
                ("bill_file", models.FileField(blank=True, null=True, upload_to="project_invoices/bills/")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_project_invoices", to=settings.AUTH_USER_MODEL)),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="project_invoices", to="projects.project")),
            ],
            options={"ordering": ["-invoice_date", "-id"]},
        ),
        migrations.CreateModel(
            name="ProjectInvoicePayment",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("payment_date", models.DateField()),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14)),
                ("description", models.CharField(blank=True, max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("invoice", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="payments", to="projects.projectinvoice")),
                ("recorded_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="recorded_project_invoice_payments", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["payment_date", "id"]},
        ),
    ]
