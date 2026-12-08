
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0001_initial"),
        ("projects", "0005_alter_project_id_alter_projectcredential_id"),
        ("tasks", "0009_alter_cointransaction_id_alter_pauseevent_id_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="TaskWorkSession",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID"
                    ),
                ),
                (
                    "started_at",
                    models.DateTimeField()
                ),
                (
                    "ended_at",
                    models.DateTimeField(
                        blank=True,
                        null=True
                    ),
                ),
                (
                    "duration_seconds",
                    models.PositiveIntegerField(default=0)
                ),
                (
                    "stop_reason",
                    models.CharField(
                        choices=[
                            ("MANUAL", "Manually Paused"),
                            ("AUTO_END_OF_DAY", "Automatic End of Day"),
                            ("TASK_SUBMITTED", "Task Submitted"),
                        ],
                        max_length=30,
                        null=True,
                        blank=True
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True)
                ),
                (
                    "employee",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="work_sessions",
                        to="accounts.employeeprofile"
                    ),
                ),
                (
                    "task",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="work_sessions",
                        to="tasks.task"
                    ),
                ),
            ],
            options={
                "ordering": ["started_at"],
            },
        ),
        migrations.AddConstraint(
            model_name="taskworksession",
            constraint=models.UniqueConstraint(
                condition=models.Q(ended_at__isnull=True),
                fields=("employee",),
                name="one_active_work_session_per_employee"
            ),
        ),
    ]
