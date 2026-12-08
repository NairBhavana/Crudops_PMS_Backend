from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("projects", "0022_alter_project_status"),]

    operations = [
        migrations.AddField(
            model_name="projectmilestone",
            name="invoice_file",
            field=models.FileField(
                blank=True,
                null=True,
                upload_to="project_milestones/invoices/",
            ),
        ),
        migrations.AddField(
            model_name="projectmilestone",
            name="bill_file",
            field=models.FileField(
                blank=True,
                null=True,
                upload_to="project_milestones/bills/",
            ),
        ),
        migrations.AlterField(
            model_name="projectmilestone",
            name="status",
            field=models.CharField(
                choices=[
                    ("PENDING", "Pending"),
                    ("OVERDUE", "Overdue"),
                    ("PARTIALLY_PAID", "Partial"),
                    ("PAID", "Paid"),
                ],
                default="PENDING",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="projectadditionalrequirement",
            name="status",
            field=models.CharField(
                choices=[
                    ("PENDING", "Pending"),
                    ("OVERDUE", "Overdue"),
                    ("PARTIALLY_PAID", "Partial"),
                    ("PAID", "Paid"),
                ],
                default="PENDING",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="projectadditionalrequirement",
            name="bill_file",
            field=models.FileField(
                blank=True,
                null=True,
                upload_to="additional_requirements/bills/",
            ),
        ),
    ]