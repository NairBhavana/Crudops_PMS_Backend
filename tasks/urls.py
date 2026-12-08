
from django.urls import path

from .views import (
    TaskListCreateView,
    TaskDetailView,
    MyTasksView,
    AssignCoinView,
    PauseEventListView,
)

from .coin_views import UpdateTaskCoinRewardView

from .timer_views import (
    StartTaskView,
    PauseTaskView,
    ResumeTaskView,
    CompleteTaskView,
)


urlpatterns = [
    path("", TaskListCreateView.as_view(), name="task-list-create"),

    path("my-tasks/", MyTasksView.as_view(), name="my-tasks"),

    path("<int:pk>/", TaskDetailView.as_view(), name="task-detail"),

    path(
        "<int:pk>/assign-coin/",
        AssignCoinView.as_view(),
        name="assign-coin"
    ),

    path(
        "<int:pk>/update-coin-reward/",
        UpdateTaskCoinRewardView.as_view(),
        name="update-task-coin-reward"
    ),

    path(
        "<int:pk>/start/",
        StartTaskView.as_view(),
        name="task-start"
    ),

    path(
        "<int:pk>/pause/",
        PauseTaskView.as_view(),
        name="task-pause"
    ),

    path(
        "<int:pk>/resume/",
        ResumeTaskView.as_view(),
        name="task-resume"
    ),

    path(
        "<int:pk>/complete/",
        CompleteTaskView.as_view(),
        name="task-complete"
    ),

    path(
        "pause-events/",
        PauseEventListView.as_view(),
        name="pause-events"
    ),
]
