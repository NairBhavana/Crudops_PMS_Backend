import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


class Migration(migrations.Migration):
    dependencies = [
        ("projects", "0019_project_account_entries"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="projectadditionalrequirement",
            name="due_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="ProjectAccountInvoice",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("description", models.CharField(blank=True, max_length=500)),
                ("invoice_date", models.DateField(default=timezone.localdate)),
                ("due_date", models.DateField(blank=True, null=True)),
                ("invoice_file", models.FileField(upload_to="project_account_invoices/")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("additional_requirement", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="account_invoices", to="projects.projectadditionalrequirement")),
                ("entry", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="account_invoices", to="projects.projectaccountentry")),
                ("milestone", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="account_invoices", to="projects.projectmilestone")),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="account_invoices", to="projects.project")),
                ("uploaded_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="uploaded_project_account_invoices", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-invoice_date", "-id"]},
        ),
    ]
