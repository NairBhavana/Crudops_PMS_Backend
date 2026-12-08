
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0013_leaverequest"),
    ]

    operations = [
        migrations.AddField(
            model_name="employeeprofile",
            name="account_details_email_sent_at",
            field=models.DateTimeField(
                blank=True,
                default=None,
                null=True
            ),
        ),
    ]
