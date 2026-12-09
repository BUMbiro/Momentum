from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .validators import (
    MAX_DAYS_WITHOUT_COMPLETION,
    MAX_DURATION_SECONDS,
    MAX_PERIODICITY_DAYS,
    MIN_PERIODICITY_DAYS,
    validate_duration,
    validate_habit_rules,
    validate_periodicity,
    validate_telegram_chat_id,
)


class Habit(models.Model):
    """
    Привычка: «я буду [ДЕЙСТВИЕ] в [ВРЕМЯ] в [МЕСТО]».
    Полезная привычка может иметь вознаграждение или связанную приятную привычку.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="habits",
        verbose_name="пользователь",
    )
    place = models.CharField("место", max_length=255)
    time = models.TimeField("время")
    action = models.CharField("действие", max_length=255)
    is_pleasant = models.BooleanField("признак приятной привычки", default=False)
    linked_habit = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rewarded_habits",
        verbose_name="связанная привычка",
    )
    periodicity = models.PositiveSmallIntegerField(
        "периодичность, дней",
        default=1,
        validators=[validate_periodicity],
    )
    reward = models.CharField("вознаграждение", max_length=255, blank=True)
    duration = models.PositiveSmallIntegerField(
        "время на выполнение, секунд",
        validators=[validate_duration],
    )
    is_public = models.BooleanField("публичная", default=False)
    created_at = models.DateTimeField("создана", auto_now_add=True)
    updated_at = models.DateTimeField("обновлена", auto_now=True)
    telegram_chat_id = models.CharField(
        "Telegram chat_id",
        max_length=32,
        blank=True,
        validators=[validate_telegram_chat_id],
    )
    last_completed = models.DateTimeField(
        "последнее выполнение", null=True, blank=True
    )
    # Служебное поле для планировщика: нужно, чтобы честно соблюдать периодичность
    last_notified_at = models.DateTimeField(
        "последнее уведомление", null=True, blank=True, editable=False
    )

    class Meta:
        verbose_name = "Привычка"
        verbose_name_plural = "Привычки"
        ordering = ["time", "id"]
        indexes = [
            models.Index(fields=["is_public", "time"], name="habit_public_time_idx"),
            models.Index(fields=["time"], name="habit_time_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(duration__gte=1, duration__lte=MAX_DURATION_SECONDS),
                name="habit_duration_range",
            ),
            models.CheckConstraint(
                condition=Q(
                    periodicity__gte=MIN_PERIODICITY_DAYS,
                    periodicity__lte=MAX_PERIODICITY_DAYS,
                ),
                name="habit_periodicity_range",
            ),
        ]

    def __str__(self):
        return f"Я буду {self.action} в {self.time:%H:%M} в {self.place}"

    def clean(self):
        super().clean()
        validate_habit_rules(
            is_pleasant=self.is_pleasant,
            linked_habit=self.linked_habit,
            reward=self.reward,
            habit_pk=self.pk,
        )

    @property
    def is_overdue(self):
        """
        Правило «не более 7 дней без выполнения».
        Отсчёт идёт от последней отметки, а если её нет, то от создания привычки.
        """
        reference = self.last_completed or self.created_at
        if reference is None:
            return False
        return timezone.now() - reference > timedelta(days=MAX_DAYS_WITHOUT_COMPLETION)
