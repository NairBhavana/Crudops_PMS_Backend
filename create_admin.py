import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.contrib.auth import get_user_model
from accounts.models import EmployeeProfile

User = get_user_model()


def create_admin():
    username = os.getenv("ADMIN_USERNAME", "admin")
    email = os.getenv("ADMIN_EMAIL", "admin@example.com")
    password = os.getenv("ADMIN_PASSWORD", "admin123")

    user = User.objects.filter(username__iexact=username).first()
    if user is None:
        user = User.objects.create_superuser(
            username=username,
            email=email,
            password=password,
            first_name="System",
            last_name="Admin",
        )
        print(f"Admin user '{username}' created.")
    else:
        print(f"Admin user '{username}' already exists.")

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
        print(f"Super Admin profile '{employee_id}' created.")
    else:
        print("Admin EmployeeProfile already exists.")


if __name__ == "__main__":
    create_admin()
