
from django.urls import path

from .views import (
    LoginView,
    CreateEmployeeView,
    ApproveEmployeeView,
)

from .employee_management_views import EmployeeDetailView

from .employee_profile_views import MyEmployeeProfileView

from .payslip_views import MyPaySlipView

from .employee_calendar_views import (
    EmployeeAttendanceCalendarView,
    EmployeeAnniversaryView,
)

from .employee_birthday_views import EmployeeBirthdayView

from .company_holiday_views import (
    CompanyHolidayView,
    CompanyHolidayDetailView,
)

from .leave_request_views import (
    LeaveRequestListCreateView,
    LeaveRequestDecisionView,
    MyAttendanceCalendarView,
)


urlpatterns = [
    path(
        "login/",
        LoginView.as_view(),
        name="login",
    ),

    path(
        "employees/",
        CreateEmployeeView.as_view(),
        name="create-employee",
    ),

    path(
        "employees/<int:employee_id>/",
        EmployeeDetailView.as_view(),
        name="employee-detail",
    ),

    path(
        "employees/<int:employee_id>/approve/",
        ApproveEmployeeView.as_view(),
        name="approve-employee",
    ),

    path(
        "employees/<int:employee_id>/attendance/",
        EmployeeAttendanceCalendarView.as_view(),
        name="employee-attendance",
    ),

    path(
        "employee-anniversaries/",
        EmployeeAnniversaryView.as_view(),
        name="employee-anniversaries",
    ),

    path(
        "employee-birthdays/",
        EmployeeBirthdayView.as_view(),
        name="employee-birthdays",
    ),

    path(
        "company-holidays/",
        CompanyHolidayView.as_view(),
        name="company-holidays",
    ),

    path(
        "company-holidays/<int:holiday_id>/",
        CompanyHolidayDetailView.as_view(),
        name="company-holiday-detail",
    ),

    path(
        "leave-requests/",
        LeaveRequestListCreateView.as_view(),
        name="leave-requests",
    ),

    path(
        "leave-requests/<int:leave_id>/decision/",
        LeaveRequestDecisionView.as_view(),
        name="leave-request-decision",
    ),

    path(
        "my-attendance/",
        MyAttendanceCalendarView.as_view(),
        name="my-attendance",
    ),

    path(
        "my-profile/",
        MyEmployeeProfileView.as_view(),
        name="my-employee-profile",
    ),

    path(
        "my-pay-slip/",
        MyPaySlipView.as_view(),
        name="my-pay-slip",
    ),
]
