"""
Бизнес-правила привычек.

Используются моделью (clean), сериализатором API и админкой,
поэтому правила работают одинаково во всех точках входа.
"""

import re

from django.core.exceptions import ValidationError

MAX_DURATION_SECONDS = 120
MIN_PERIODICITY_DAYS = 1
MAX_PERIODICITY_DAYS = 7
# Нельзя не выполнять привычку дольше этого срока
MAX_DAYS_WITHOUT_COMPLETION = 7

TELEGRAM_CHAT_ID_RE = re.compile(r"^-?\d{1,20}$")


def validate_duration(value):
    """Время на выполнение: от 1 до 120 секунд включительно."""
    if value is None or not 1 <= value <= MAX_DURATION_SECONDS:
        raise ValidationError(
            "Время выполнения должно быть от 1 до %(max)s секунд.",
            code="invalid_duration",
            params={"max": MAX_DURATION_SECONDS},
        )


def validate_periodicity(value):
    """
    Периодичность: не реже одного раза в 7 дней, то есть значение от 1 до 7.

    Это же правило защищает от «невыполнения дольше 7 дней»: напоминание
    всегда приходит не реже, чем раз в неделю.
    """
    if value is None or not MIN_PERIODICITY_DAYS <= value <= MAX_PERIODICITY_DAYS:
        raise ValidationError(
            "Периодичность должна быть от %(min)s до %(max)s дней.",
            code="invalid_periodicity",
            params={"min": MIN_PERIODICITY_DAYS, "max": MAX_PERIODICITY_DAYS},
        )


def validate_telegram_chat_id(value):
    """Telegram chat_id — целое число, у групп оно отрицательное."""
    if not TELEGRAM_CHAT_ID_RE.match(str(value)):
        raise ValidationError("Некорректный Telegram chat_id.", code="invalid_chat_id")


def validate_habit_rules(*, is_pleasant, linked_habit, reward, habit_pk=None):
    """
    Межполевые правила привычки. При ошибках бросает ValidationError со словарём
    {поле: [сообщения]}.

    Правила:
      1. Нельзя одновременно связанную привычку и вознаграждение.
      2. В связанные привычки попадают только приятные привычки.
      3. У приятной привычки нет вознаграждения и связанной привычки.
      4. Привычка не может ссылаться на саму себя.
    """
    errors = {}

    def add(field, message):
        errors.setdefault(field, []).append(message)

    has_reward = bool(reward and reward.strip())

    # 1. Связанная привычка и вознаграждение не могут быть заполнены вместе
    if linked_habit is not None and has_reward:
        message = "Нельзя одновременно указывать связанную привычку и вознаграждение."
        add("linked_habit", message)
        add("reward", message)

    # 2. Связанная привычка — только приятная, и не сама себя
    if linked_habit is not None:
        if habit_pk is not None and linked_habit.pk == habit_pk:
            add("linked_habit", "Привычка не может быть связана сама с собой.")
        elif not linked_habit.is_pleasant:
            add(
                "linked_habit",
                "В связанные привычки можно добавлять только приятные привычки.",
            )

    # 3. У приятной привычки нет вознаграждения и связанной привычки
    if is_pleasant:
        if has_reward:
            add("reward", "У приятной привычки не может быть вознаграждения.")
        if linked_habit is not None:
            add("linked_habit", "У приятной привычки не может быть связанной привычки.")

    if errors:
        raise ValidationError(errors)
