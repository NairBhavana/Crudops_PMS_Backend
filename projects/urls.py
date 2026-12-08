from django.urls import path

from .accounting_views import (
    ProjectAccountEntryListCreateView,
    ProjectAccountEntryDetailView,
    ProjectAccountPaymentCreateView,
    ProjectAccountInvoiceListCreateView,
    ClientProjectAccountsView,
)

from .views import (
    ProjectListCreateView,
    ProjectDetailView,
    ProjectSummaryView,
    ProjectCredentialListCreateView,
    ProjectCredentialDetailView,
    ProjectAgreementListCreateView,
    ProjectAgreementDetailView,
    ProjectAccountsSummaryView,
    ProjectBudgetHistoryListView,
    ProjectMilestoneListCreateView,
    ProjectMilestoneDetailView,
    ProjectTransactionListCreateView,
    ProjectTransactionDetailView,
    ProjectAccountsUnifiedHistoryView,
    ProjectAdditionalRequirementListCreateView,
    ProjectAdditionalRequirementDetailView,
)

from .employee_project_views import EmployeeProjectListView

from .client_portal_views import (
    ClientProjectListView,
    ClientProjectDetailsView,
    ClientProjectCredentialsView,
    ClientProjectAgreementsView,
)


urlpatterns = [
    # --------------------------------------------------
    # CLIENT PORTAL
    # --------------------------------------------------

    path(
        "client-projects/",
        ClientProjectListView.as_view(),
        name="client-project-list",
    ),

    path(
        "client-projects/<int:project_id>/details/",
        ClientProjectDetailsView.as_view(),
        name="client-project-details",
    ),

    path(
        "client-projects/<int:project_id>/credentials/",
        ClientProjectCredentialsView.as_view(),
        name="client-project-credentials",
    ),

    path(
        "client-projects/<int:project_id>/agreements/",
        ClientProjectAgreementsView.as_view(),
        name="client-project-agreements",
    ),

    path(
        "client-accounts/",
        ClientProjectAccountsView.as_view(),
        name="client-project-accounts",
    ),

    # --------------------------------------------------
    # PROJECT ACCOUNTING ENTRIES
    # --------------------------------------------------

    path(
        "<int:project_id>/accounts/entries/",
        ProjectAccountEntryListCreateView.as_view(),
        name="project-account-entries",
    ),

    path(
        "<int:project_id>/accounts/entries/<int:pk>/",
        ProjectAccountEntryDetailView.as_view(),
        name="project-account-entry-detail",
    ),

    path(
        "<int:project_id>/accounts/entries/<int:entry_id>/payments/",
        ProjectAccountPaymentCreateView.as_view(),
        name="project-account-entry-payments",
    ),

    path(
        "<int:project_id>/accounts/invoices/",
        ProjectAccountInvoiceListCreateView.as_view(),
        name="project-account-invoice-documents",
    ),

    # --------------------------------------------------
    # PROJECTS
    # --------------------------------------------------

    path(
        "",
        ProjectListCreateView.as_view(),
        name="projects-list-create",
    ),

    path(
        "my-projects/",
        EmployeeProjectListView.as_view(),
        name="employee-my-projects",
    ),

    path(
        "<int:pk>/",
        ProjectDetailView.as_view(),
        name="project-detail",
    ),

    path(
        "<int:pk>/summary/",
        ProjectSummaryView.as_view(),
        name="project-summary",
    ),

    # --------------------------------------------------
    # PROJECT CREDENTIALS
    # --------------------------------------------------

    path(
        "<int:project_id>/credentials/",
        ProjectCredentialListCreateView.as_view(),
        name="project-credentials-list-create",
    ),

    path(
        "<int:project_id>/credentials/<int:pk>/",
        ProjectCredentialDetailView.as_view(),
        name="project-credential-detail",
    ),

    # --------------------------------------------------
    # AGREEMENT VAULT
    # --------------------------------------------------

    path(
        "<int:project_id>/agreements/",
        ProjectAgreementListCreateView.as_view(),
        name="project-agreements-list-create",
    ),

    path(
        "<int:project_id>/agreements/<int:pk>/",
        ProjectAgreementDetailView.as_view(),
        name="project-agreement-detail",
    ),

    # --------------------------------------------------
    # PROJECT ACCOUNTS
    # --------------------------------------------------

    path(
        "<int:project_id>/accounts/",
        ProjectAccountsSummaryView.as_view(),
        name="project-accounts-summary",
    ),

    path(
        "<int:project_id>/accounts/history/",
        ProjectBudgetHistoryListView.as_view(),
        name="project-budget-history",
    ),

    path(
        "<int:project_id>/accounts/milestones/",
        ProjectMilestoneListCreateView.as_view(),
        name="project-milestones-list-create",
    ),

    path(
        "<int:project_id>/accounts/milestones/<int:pk>/",
        ProjectMilestoneDetailView.as_view(),
        name="project-milestone-detail",
    ),

    path(
        "<int:project_id>/accounts/transactions/",
        ProjectTransactionListCreateView.as_view(),
        name="project-transactions-list-create",
    ),

    path(
        "<int:project_id>/accounts/transactions/<int:pk>/",
        ProjectTransactionDetailView.as_view(),
        name="project-transaction-detail",
    ),

    # --------------------------------------------------
    # ADDITIONAL REQUIREMENTS
    # --------------------------------------------------

    path(
        "<int:project_id>/accounts/additional-requirements/",
        ProjectAdditionalRequirementListCreateView.as_view(),
        name="project-additional-requirements",
    ),

    path(
        "<int:project_id>/accounts/additional-requirements/<int:pk>/",
        ProjectAdditionalRequirementDetailView.as_view(),
        name="project-additional-requirement-detail",
    ),

    # --------------------------------------------------
    # UNIFIED ACCOUNT HISTORY
    # --------------------------------------------------

    path(
        "<int:project_id>/accounts/unified-history/",
        ProjectAccountsUnifiedHistoryView.as_view(),
        name="project-accounts-unified-history",
    ),
]