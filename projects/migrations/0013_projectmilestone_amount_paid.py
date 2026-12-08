# Generated for milestone paid tracking and unified Accounts history.
import django.db.models.deletion
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("projects", "0012_projecttransaction_receipt_file_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="projectmilestone",
            name="amount_paid",
            field=models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=14),
        ),
        migrations.AlterField(
            model_name="projectadditionalrequirement",
            name="quotation",
            field=models.FileField(blank=True, null=True, upload_to="additional_requirements/quotations/"),
        ),
        migrations.AddField(
            model_name="projectadditionalrequirement",
            name="supporting_document",
            field=models.FileField(blank=True, null=True, upload_to="additional_requirements/supporting_documents/"),
        ),
        migrations.AddField(
            model_name="projectadditionalrequirement",
            name="updated_by",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="updated_project_requirements", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name="projecttransaction",
            name="updated_by",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="updated_project_transactions", to=settings.AUTH_USER_MODEL),
        ),
        migrations.CreateModel(
            name="ProjectMilestoneHistory",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("previous_values", models.JSONField(default=dict)),
                ("new_values", models.JSONField(default=dict)),
                ("document", models.FileField(blank=True, null=True, upload_to="project_milestone_history/")),
                ("changed_at", models.DateTimeField(auto_now_add=True)),
                ("changed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="project_milestone_changes", to=settings.AUTH_USER_MODEL)),
                ("milestone", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="edit_history", to="projects.projectmilestone")),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="milestone_history", to="projects.project")),
            ],
            options={"ordering": ["-changed_at", "-id"]},
        ),
    ]
