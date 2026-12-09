from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import HabitViewSet, PublicHabitListView

router = SimpleRouter()
router.register("habits", HabitViewSet, basename="habit")

urlpatterns = [
    # Явный путь объявлен раньше роутера, чтобы «public» не попал в detail-маршрут {pk}
    path("habits/public/", PublicHabitListView.as_view(), name="habit-public"),
    *router.urls,
]
