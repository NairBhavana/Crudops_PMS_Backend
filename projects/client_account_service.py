
import re
import secrets
import string

from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from rest_framework.exceptions import ValidationError

from accounts.models import EmployeeProfile, ClientProfile


def _client_username(company_name):
    """
    Generate a username from the company name.
    """
    value = re.sub(
        r"[^A-Za-z0-9]+",
        "_",
        (company_name or "").strip()
    )

    value = re.sub(r"_+", "_", value).strip("_")

    if not value:
        raise ValidationError({
            "client_company_name": "A valid company name is required."
        })

    return value[:150]


def _unique_client_username(company_name):
    """
    Generate a unique username if the company name is already taken.
    """
    base_username = _client_username(company_name)

    username = base_username
    counter = 1

    while User.objects.filter(username__iexact=username).exists():
        suffix = f"_{counter}"
        username = f"{base_username[:150 - len(suffix)]}{suffix}"
        counter += 1

    return username


def _unique_client_key():
    """
    Generate a unique five-character client key.
    """
    alphabet = string.ascii_uppercase + string.digits

    for _ in range(100):
        key = "".join(
            secrets.choice(alphabet)
            for _ in range(5)
        )

        employee_key_exists = EmployeeProfile.objects.filter(
            employee_key=key
        ).exists()

        client_key_exists = ClientProfile.objects.filter(
            client_key=key
        ).exists()

        if not employee_key_exists and not client_key_exists:
            return key

    raise ValidationError(
        "Unable to generate a unique client key. Please retry."
    )


@transaction.atomic
def create_client_account_for_project(project):
    """
    Create one client account and reuse it for future projects.

    Account matching:
    1. Match an existing ClientProfile by company name.
    2. If no match exists, create a new client account.
    3. Link the project to the matching ClientProfile.
    4. Send login credentials only when creating a new account.
    """

    company_name = (project.client_company_name or "").strip()
    email = (project.client_email or "").strip()

    if not company_name:
        raise ValidationError({
            "client_company_name": "Client/company name is required."
        })

    if not email:
        raise ValidationError({
            "client_email": "Client email is required."
        })

    # --------------------------------------------------
    # FIND EXISTING CLIENT ACCOUNT BY COMPANY NAME
    # --------------------------------------------------

    existing_profiles = ClientProfile.objects.select_for_update().select_related(
        "user"
    ).filter(
        company_name__iexact=company_name
    )

    profile = existing_profiles.first()

    if profile:

        user = profile.user

        if not user.is_active:
            raise ValidationError({
                "client_company_name":
                    "The existing client account is disabled. "
                    "Please contact the administrator."
            })

        # Do not silently change the existing account's email.
        if (user.email or "").strip().casefold() != email.casefold():
            raise ValidationError({
                "client_email":
                    "An account already exists for this company with a different "
                    "email address. Please update the existing client account "
                    "email before creating another project."
            })

        # Reuse the existing account.
        # Do not generate another username or password.
        profile.company_name = company_name
        profile.save(update_fields=["company_name", "updated_at"])

    else:

        # --------------------------------------------------
        # CREATE A NEW CLIENT ACCOUNT
        # --------------------------------------------------

        username = _unique_client_username(company_name)
        client_key = _unique_client_key()

        user = User.objects.create_user(
            username=username,
            email=email,
            password=client_key,
            is_active=True,
        )

        profile = ClientProfile.objects.create(
            user=user,
            company_name=company_name,
            client_key=client_key,
        )

        # Send credentials only for a newly created account.
        subject = "Office PMS - Client Account Details"

        message = (
            f"Hello {company_name},\n\n"
            "Your client account for Office PMS has been created.\n\n"
            f"Username: {username}\n"
            f"Initial Password: {client_key}\n\n"
            "Please use these details to sign in to the Client Portal.\n\n"
            "Regards,\n"
            "Office PMS Team"
        )

        send_mail(
            subject,
            message,
            None,
            [email],
            fail_silently=False,
        )

        profile.account_details_email_sent_at = timezone.now()

        profile.save(
            update_fields=[
                "account_details_email_sent_at",
                "updated_at",
            ]
        )

    # --------------------------------------------------
    # LINK PROJECT TO THE CLIENT ACCOUNT
    # --------------------------------------------------

    if project.client_profile_id != profile.pk:

        project.client_profile = profile

        project.save(
            update_fields=[
                "client_profile",
                "updated_at",
            ]
        )

    return profile
