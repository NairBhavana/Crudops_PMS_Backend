
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        (
            'projects',
            '0006_project_amount_received_project_total_budget_and_more',
        ),
    ]

    operations = [
        migrations.AddField(
            model_name='project',
            name='outstanding_amount',
            field=models.DecimalField(
                max_digits=14,
                decimal_places=2,
                null=True,
                blank=True,
            ),
        ),
        migrations.AddField(
            model_name='project',
            name='total_assigned_hours',
            field=models.DecimalField(
                max_digits=10,
                decimal_places=2,
                null=True,
                blank=True,
            ),
        ),
    ]
