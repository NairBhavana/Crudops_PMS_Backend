# Generated for project-level client dues, third-party expenses and payment bills.
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


class Migration(migrations.Migration):
    dependencies = [
        ('projects', '0018_project_client_email_project_client_phone_number'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="projectinvoicepayment",
            name="bill_file",
            field=models.FileField(
                blank=True,
                null=True,
                upload_to="project_invoices/payment_bills/",
            ),
        ),
        migrations.AddField(
            model_name="projectinvoice",
            name="due_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="ProjectAccountEntry",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("entry_type", models.CharField(choices=[("CLIENT_DUE", "Client Payment Due"), ("THIRD_PARTY", "Third-Party Expense")], max_length=20)),
                ("title", models.CharField(max_length=200)),
                ("description", models.TextField(blank=True)),
                ("vendor_name", models.CharField(blank=True, max_length=200)),
                ("entry_date", models.DateField(default=timezone.localdate)),
                ("due_date", models.DateField(blank=True, null=True)),
                ("amount_to_pay", models.DecimalField(decimal_places=2, max_digits=14)),
                ("invoice_file", models.FileField(blank=True, null=True, upload_to="project_account_entries/invoices/")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_project_account_entries", to=settings.AUTH_USER_MODEL)),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="updated_project_account_entries", to=settings.AUTH_USER_MODEL)),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="account_entries", to="projects.project")),
            ],
            options={"ordering": ["-entry_date", "-id"]},
        ),
        migrations.CreateModel(
            name="ProjectAccountPayment",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("payment_date", models.DateField()),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14)),
                ("description", models.CharField(blank=True, max_length=500)),
                ("bill_file", models.FileField(blank=True, null=True, upload_to="project_account_entries/payment_bills/")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("entry", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="payments", to="projects.projectaccountentry")),
                ("recorded_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="recorded_project_account_payments", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["payment_date", "id"]},
        ),
        migrations.CreateModel(
            name="ProjectAccountEntryHistory",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("previous_values", models.JSONField(default=dict)),
                ("new_values", models.JSONField(default=dict)),
                ("changed_at", models.DateTimeField(auto_now_add=True)),
                ("changed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="project_account_entry_changes", to=settings.AUTH_USER_MODEL)),
                ("entry", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="edit_history", to="projects.projectaccountentry")),
            ],
            options={"ordering": ["-changed_at", "-id"]},
        ),
    ]
