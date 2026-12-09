from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.db import migrations


def create_default_admin(apps, schema_editor):
    app_label, model_name = settings.AUTH_USER_MODEL.split(".")
    User = apps.get_model(app_label, model_name)
    EmployeeProfile = apps.get_model("accounts", "EmployeeProfile")

    user = User.objects.filter(username__iexact="admin").first()
    if user is None:
        user = User.objects.create(
            username="admin",
            email="admin@example.com",
            first_name="System",
            last_name="Admin",
            password=make_password("admin123"),
            is_superuser=True,
            is_staff=True,
            is_active=True,
        )
    else:
        updated_fields = []
        if not user.is_superuser:
            user.is_superuser = True
            updated_fields.append("is_superuser")
        if not user.is_staff:
            user.is_staff = True
            updated_fields.append("is_staff")
        if not user.is_active:
            user.is_active = True
            updated_fields.append("is_active")
        if updated_fields:
            user.save(update_fields=updated_fields)

    if not EmployeeProfile.objects.filter(user=user).exists():
        employee_id = "ADMIN-001"
        counter = 1
        while EmployeeProfile.objects.filter(employee_id__iexact=employee_id).exists():
            counter += 1
            employee_id = f"ADMIN-{counter:03d}"

        EmployeeProfile.objects.create(
            user=user,
            employee_id=employee_id,
            role="SUPER_ADMIN",
            designation="Super Admin",
            work_policy="OFFICE",
            is_active_employee=True,
            is_activated=True,
            approval_status="APPROVED",
        )


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0018_alter_activationtoken_id_alter_clientprofile_id_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(create_default_admin, migrations.RunPython.noop),
    ]
