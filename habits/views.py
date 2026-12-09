from functools import partial

from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .models import Habit
from .pagination import HabitPagination
from .permissions import IsOwner
from .serializers import HabitSerializer, PublicHabitSerializer
from .services import schedule_habit_reminder


@extend_schema(tags=["Habits"])
class HabitViewSet(viewsets.ModelViewSet):
    """CRUD собственных привычек + отметка выполнения."""

    serializer_class = HabitSerializer
    permission_classes = [IsAuthenticated, IsOwner]
    pagination_class = HabitPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Habit.objects.none()
        return Habit.objects.filter(user=self.request.user).select_related(
            "linked_habit"
        )

    def perform_create(self, serializer):
        habit = serializer.save(user=self.request.user)
        # Задачу ставим только после коммита транзакции, иначе воркер может не увидеть запись
        transaction.on_commit(partial(schedule_habit_reminder, habit))

    def perform_update(self, serializer):
        habit = serializer.save()
        transaction.on_commit(partial(schedule_habit_reminder, habit))

    @extend_schema(
        request=None,
        responses=HabitSerializer,
        summary="Отметить выполнение привычки",
    )
    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        habit = self.get_object()
        habit.last_completed = timezone.now()
        habit.save(update_fields=["last_completed", "updated_at"])
        return Response(self.get_serializer(habit).data)


@extend_schema(
    tags=["Habits"],
    summary="Список публичных привычек (только чтение)",
)
class PublicHabitListView(generics.ListAPIView):
    serializer_class = PublicHabitSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    pagination_class = HabitPagination
    queryset = Habit.objects.filter(is_public=True)
