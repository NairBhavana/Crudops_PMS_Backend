
import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.contrib.auth import get_user_model

User = get_user_model()

def create_admin():
    username = "admin"
    email = "admin@example.com"
    password = "admin123"

    if User.objects.filter(username=username).exists():
        print("Admin account already exists!")
        return

    User.objects.create_superuser(
        username=username,
        email=email,
        password=password
    )

    print("Admin account created successfully!")

if __name__ == "__main__":
    create_admin()
