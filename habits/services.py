"""
Сервисный слой привычек: расчёт времени напоминания и постановка задач Celery.
Вьюхи остаются тонкими и только вызывают эти функции.
"""

from datetime import datetime, timedelta

from django.utils import timezone


def next_reminder_at(habit, now=None):
    """
    Ближайший момент напоминания с учётом времени привычки и периодичности.

    Если напоминание уже отправлялось, следующее приходит не раньше чем через
    `periodicity` дней: привычка «раз в 2 дня» не получит уведомление каждый день.
    """
    tz = timezone.get_current_timezone()
    local_now = timezone.localtime(now or timezone.now(), tz)

    day = local_now.date()
    if local_now.time() >= habit.time:
        day += timedelta(days=1)

    if habit.last_notified_at is not None:
        last_day = timezone.localtime(habit.last_notified_at, tz).date()
        day = max(day, last_day + timedelta(days=habit.periodicity))

    return datetime.combine(day, habit.time, tzinfo=tz)


def schedule_habit_reminder(habit):
    """
    Ставит отложенную задачу Celery на ближайшее напоминание.
    Без telegram_chat_id напоминание не ставится.
    """
    if not habit.telegram_chat_id:
        return None

    # Импорт внутри функции: модуль задач зависит от моделей, а сервис вызывается из вьюх
    from habits.tasks import send_habit_reminder

    eta = next_reminder_at(habit)
    # Время передаётся строкой: задача сверяет его с текущим временем привычки
    send_habit_reminder.apply_async(args=[habit.pk, eta.isoformat()], eta=eta)
    return eta
