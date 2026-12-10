from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Habit
from .validators import validate_habit_rules


class HabitSerializer(serializers.ModelSerializer):
    """Сериализатор для владельца: создание, чтение, редактирование."""

    linked_habit = serializers.PrimaryKeyRelatedField(
        queryset=Habit.objects.none(),
        required=False,
        allow_null=True,
    )
    is_overdue = serializers.BooleanField(read_only=True)

    class Meta:
        model = Habit
        fields = (
            "id",
            "place",
            "time",
            "action",
            "is_pleasant",
            "linked_habit",
            "periodicity",
            "reward",
            "duration",
            "is_public",
            "telegram_chat_id",
            "last_completed",
            "is_overdue",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "last_completed", "created_at", "updated_at")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        # В связанные можно выбрать только свою привычку
        if request is not None and request.user.is_authenticated:
            self.fields["linked_habit"].queryset = Habit.objects.filter(
                user=request.user
            )

    def validate(self, attrs):
        instance = self.instance

        def current(name, default=None):
            # При частичном обновлении берём недостающие значения из объекта
            if name in attrs:
                return attrs[name]
            return getattr(instance, name, default)

        try:
            validate_habit_rules(
                is_pleasant=current("is_pleasant", False),
                linked_habit=current("linked_habit"),
                reward=current("reward", ""),
                habit_pk=instance.pk if instance else None,
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict) from exc
        return attrs


class PublicHabitSerializer(serializers.ModelSerializer):
    """Публичный вид: без владельца, chat_id и связей с приватными привычками."""

    class Meta:
        model = Habit
        fields = (
            "id",
            "place",
            "time",
            "action",
            "is_pleasant",
            "periodicity",
            "reward",
            "duration",
            "created_at",
        )
        read_only_fields = fields
