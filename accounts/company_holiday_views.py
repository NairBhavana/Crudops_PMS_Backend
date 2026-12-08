
from datetime import date

from django.db import IntegrityError, transaction

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from .models import CompanyHoliday


class CompanyHolidayAccessMixin:
    permission_classes = [IsAuthenticated]

    allowed_roles = {"SUPER_ADMIN", "HR"}
    view_allowed_roles = {"SUPER_ADMIN", "HR", "EMPLOYEE", "MANAGER"}

    def get_user_role(self, request):
        user = request.user

        role = getattr(user, "role", None)

        if not role:
            for relation_name in ("employeeprofile", "employee_profile"):
                profile = getattr(user, relation_name, None)

                if profile is not None:
                    role = getattr(profile, "role", None)

                    if role:
                        break

        return role

    def has_access(self, request):
        return self.get_user_role(request) in self.allowed_roles

    def has_view_access(self, request):
        return self.get_user_role(request) in self.view_allowed_roles

    def denied(self):
        return Response(
            {"error": "You do not have permission to manage company holidays."},
            status=status.HTTP_403_FORBIDDEN,
        )


class CompanyHolidayView(CompanyHolidayAccessMixin, APIView):

    def get(self, request):
        if not self.has_view_access(request):
            return self.denied()

        try:
            year = int(request.query_params.get("year", date.today().year))
            month = int(request.query_params.get("month", date.today().month))

            if month < 1 or month > 12 or year < 1900 or year > 9999:
                raise ValueError

        except (TypeError, ValueError):
            return Response(
                {"error": "Provide a valid year and month."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        holidays = CompanyHoliday.objects.filter(
            date__year=year,
            date__month=month,
        ).order_by("date")

        return Response({
            "year": year,
            "month": month,
            "holidays": [
                {
                    "id": holiday.id,
                    "date": holiday.date.isoformat(),
                    "name": holiday.name,
                    "remarks": holiday.remarks,
                }
                for holiday in holidays
            ],
        })

    def post(self, request):
        if not self.has_access(request):
            return self.denied()

        date_value = request.data.get("date")
        name = str(request.data.get("name", "")).strip()
        remarks = str(request.data.get("remarks", "")).strip()

        if not date_value or not name:
            return Response(
                {"error": "Holiday date and name are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if len(name) > 150 or len(remarks) > 255:
            return Response(
                {
                    "error": (
                        "Holiday name must be at most 150 characters "
                        "and remarks at most 255 characters."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            holiday_date = date.fromisoformat(str(date_value))
        except (TypeError, ValueError):
            return Response(
                {"error": "Invalid date. Use YYYY-MM-DD format."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                holiday, created = CompanyHoliday.objects.update_or_create(
                    date=holiday_date,
                    defaults={
                        "name": name,
                        "remarks": remarks,
                        "created_by": request.user,
                    },
                )

        except IntegrityError:
            return Response(
                {"error": "Unable to save this company holiday."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "message": (
                    "Company holiday added successfully."
                    if created
                    else "Company holiday updated successfully."
                ),
                "holiday": {
                    "id": holiday.id,
                    "date": holiday.date.isoformat(),
                    "name": holiday.name,
                    "remarks": holiday.remarks,
                },
            },
            status=(
                status.HTTP_201_CREATED
                if created
                else status.HTTP_200_OK
            ),
        )


class CompanyHolidayDetailView(CompanyHolidayAccessMixin, APIView):

    def delete(self, request, holiday_id):
        if not self.has_access(request):
            return self.denied()

        try:
            holiday = CompanyHoliday.objects.get(pk=holiday_id)

        except CompanyHoliday.DoesNotExist:
            return Response(
                {"error": "Company holiday not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        holiday.delete()

        return Response(
            {"message": "Company holiday deleted successfully."},
            status=status.HTTP_200_OK,
        )
