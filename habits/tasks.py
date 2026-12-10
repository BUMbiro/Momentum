"""
Задачи Celery: отправка напоминаний и периодический опрос планировщика.

Защита от дублей и устаревших задач:
- строка привычки блокируется через select_for_update;
- напоминание уходит, только если прошло не меньше `periodicity` дней
  с последней отправки (last_notified_at);
- задача, пришедшая со старым временем (привычку перенесли), ничего не делает.
"""

import logging
from datetime import datetime
from functools import partial

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from telegram_bot.services import (
    SendStatus,
    TelegramTransientError,
    format_reminder,
    send_message,
)

from .models import Habit
from .services import schedule_habit_reminder

logger = logging.getLogger(__name__)


def _is_due(habit, day):
    """Пора ли напоминать в этот день с учётом периодичности."""
    if habit.last_notified_at is None:
        return True
    last_day = timezone.localtime(habit.last_notified_at).date()
    return (day - last_day).days >= habit.periodicity


@shared_task(
    bind=True,
    autoretry_for=(TelegramTransientError,),
    retry_backoff=30,
    retry_jitter=True,
    max_retries=3,
    ignore_result=True,
)
def send_habit_reminder(self, habit_id, scheduled_for):
    """
    Отправляет напоминание о привычке.

    scheduled_for — ISO-строка момента, на который задача поставлена.
    Возвращает строку-причину для логов и тестов: sent, missing, no_chat,
    stale, not_due, blocked, failed, not_configured.
    """
    scheduled = timezone.localtime(datetime.fromisoformat(scheduled_for))

    with transaction.atomic():
        habit = Habit.objects.select_for_update().filter(pk=habit_id).first()
        if habit is None:
            return "missing"
        if not habit.telegram_chat_id:
            return "no_chat"
        # Привычку могли перенести: тогда эта задача устарела, следующая уже поставлена
        if (habit.time.hour, habit.time.minute) != (scheduled.hour, scheduled.minute):
            return "stale"
        if not _is_due(habit, scheduled.date()):
            return "not_due"

        status = send_message(habit.telegram_chat_id, format_reminder(habit))

        if status is SendStatus.BLOCKED:
            # Пользователь заблокировал бота: перестаём слать на этот chat_id
            Habit.objects.filter(
                user_id=habit.user_id,
                telegram_chat_id=habit.telegram_chat_id,
            ).update(telegram_chat_id="")
            return "blocked"
        if status is not SendStatus.SENT:
            return status.value

        habit.last_notified_at = timezone.now()
        habit.save(update_fields=["last_notified_at"])
        # Следующее напоминание ставим только после коммита
        transaction.on_commit(partial(schedule_habit_reminder, habit))

    logger.info("Напоминание отправлено: привычка %s", habit_id)
    return "sent"


@shared_task(ignore_result=True)
def check_habit_reminders():
    """
    Запускается Celery Beat каждую минуту.
    Находит привычки, время которых наступило, и ставит для них отправку.
    Дубли с отложенными задачами отсекает send_habit_reminder.
    """
    now = timezone.localtime(timezone.now()).replace(second=0, microsecond=0)
    habit_ids = list(
        Habit.objects.filter(time=now.time())
        .exclude(telegram_chat_id="")
        .values_list("id", flat=True)
    )
    scheduled_for = now.isoformat()
    for habit_id in habit_ids:
        send_habit_reminder.delay(habit_id, scheduled_for)

    logger.info("Проверка напоминаний: найдено %s привычек", len(habit_ids))
    return len(habit_ids)
