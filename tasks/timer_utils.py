
from datetime import datetime, time

from zoneinfo import ZoneInfo

from django.utils import timezone


INDIA_TIMEZONE = ZoneInfo("Asia/Kolkata")

OFFICE_START_TIME = time(9, 30)
OFFICE_END_TIME = time(14, 52)


def is_working_day(work_date):
    return work_date.weekday() < 5


def is_office_work_time(current_datetime=None):

    current_datetime = current_datetime or timezone.now()

    local_time = timezone.localtime(
        current_datetime,
        INDIA_TIMEZONE
    )

    if not is_working_day(local_time.date()):
        return False

    return (
        OFFICE_START_TIME <= local_time.time() <
        OFFICE_END_TIME
    )


def get_effective_session_end(start_time, end_time):

    if not start_time or not end_time:
        return None

    local_start = timezone.localtime(
        start_time,
        INDIA_TIMEZONE
    )

    local_end = timezone.localtime(
        end_time,
        INDIA_TIMEZONE
    )

    if not is_working_day(local_start.date()):
        return local_start

    office_end = timezone.make_aware(
        datetime.combine(
            local_start.date(),
            OFFICE_END_TIME
        ),
        INDIA_TIMEZONE
    )

    office_start = timezone.make_aware(
        datetime.combine(
            local_start.date(),
            OFFICE_START_TIME
        ),
        INDIA_TIMEZONE
    )

    effective_end = min(local_end, office_end)

    if effective_end < office_start:
        return office_start

    return max(local_start, effective_end)


def calculate_work_seconds(start_time, end_time, employee):

    if not start_time or not end_time:
        return 0

    if end_time <= start_time:
        return 0

    local_start = timezone.localtime(
        start_time,
        INDIA_TIMEZONE
    )

    local_end = timezone.localtime(
        end_time,
        INDIA_TIMEZONE
    )

    # A timer session cannot carry working time
    # into another day. The employee must resume.
    if local_start.date() != local_end.date():
        effective_end = get_effective_session_end(
            start_time,
            end_time
        )

        if not effective_end:
            return 0

        local_end = effective_end

    if not is_working_day(local_start.date()):
        return 0

    office_start = timezone.make_aware(
        datetime.combine(
            local_start.date(),
            OFFICE_START_TIME
        ),
        INDIA_TIMEZONE
    )

    office_end = timezone.make_aware(
        datetime.combine(
            local_start.date(),
            OFFICE_END_TIME
        ),
        INDIA_TIMEZONE
    )

    actual_start = max(local_start, office_start)
    actual_end = min(local_end, office_end)

    if actual_end <= actual_start:
        return 0

    total_seconds = (
        actual_end - actual_start
    ).total_seconds()

    lunch_start = employee.lunch_start_time
    lunch_end = employee.lunch_end_time

    if lunch_start and lunch_end:

        lunch_start_datetime = timezone.make_aware(
            datetime.combine(
                local_start.date(),
                lunch_start
            ),
            INDIA_TIMEZONE
        )

        lunch_end_datetime = timezone.make_aware(
            datetime.combine(
                local_start.date(),
                lunch_end
            ),
            INDIA_TIMEZONE
        )

        overlap_start = max(
            actual_start,
            lunch_start_datetime
        )

        overlap_end = min(
            actual_end,
            lunch_end_datetime
        )

        if overlap_end > overlap_start:
            total_seconds -= (
                overlap_end - overlap_start
            ).total_seconds()

    return max(0, int(total_seconds))
