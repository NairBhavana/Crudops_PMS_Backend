from django.conf import settings
from django.db import models


class CompanyHoliday(models.Model):
    """A holiday declared once and shared by every employee."""

    date = models.DateField(unique=True)
    name = models.CharField(max_length=150)
    remarks = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_holidays_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["date"]
        verbose_name = "Company Holiday"
        verbose_name_plural = "Company Holidays"

    def __str__(self):
        return f"{self.name} - {self.date}"
