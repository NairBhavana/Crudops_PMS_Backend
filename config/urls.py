from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

from projects.company_expense_views import (
    CompanyExpenseListCreateView,
    CompanyExpenseDetailView,
    CompanyExpenseCategoryListCreateView,
)

urlpatterns = [
    path("admin/", admin.site.urls),

    path("api/accounts/", include("accounts.urls")),
    path("api/tasks/", include("tasks.urls")),
    path("api/projects/", include("projects.urls")),
    path("api/notifications/", include("notifications.urls")),

    # Company expenses
    path(
        "api/company-expenses/",
        CompanyExpenseListCreateView.as_view(),
        name="company-expense-list-create",
    ),
    path(
        "api/company-expenses/<int:pk>/",
        CompanyExpenseDetailView.as_view(),
        name="company-expense-detail",
    ),

    # Company expense categories
    path(
        "api/company-expense-categories/",
        CompanyExpenseCategoryListCreateView.as_view(),
        name="company-expense-category-list-create",
    ),
]

if settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT,
    )