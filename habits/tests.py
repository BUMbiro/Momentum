"""Тесты приложения habits: API, валидаторы, модель, сервисы и задачи Celery."""

from datetime import datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from telegram_bot.services import SendStatus, TelegramTransientError
from users.models import User

from .models import Habit
from .services import next_reminder_at, schedule_habit_reminder
from .tasks import check_habit_reminders, send_habit_reminder
from .validators import (
    validate_duration,
    validate_habit_rules,
    validate_periodicity,
    validate_telegram_chat_id,
)

PASSWORD = "StrongPass123"
HABITS_URL = "/api/habits/"
PUBLIC_URL = "/api/habits/public/"
APPLY_ASYNC = "habits.tasks.send_habit_reminder.apply_async"
DELAY = "habits.tasks.send_habit_reminder.delay"
SEND = "habits.tasks.send_message"


def make_user(email="user@example.com"):
    return User.objects.create_user(email=email, password=PASSWORD)


def make_habit(user, **overrides):
    data = {"place": "Кухня", "time": time(7, 30), "action": "выпить воду", "duration": 60}
    data.update(overrides)
    return Habit.objects.create(user=user, **data)


def habit_payload(**overrides):
    data = {"place": "Кухня", "time": "07:30:00", "action": "выпить воду", "duration": 60}
    data.update(overrides)
    return data


def local_iso(hour, minute=0):
    """ISO-строка сегодняшнего момента в текущем часовом поясе."""
    tz = timezone.get_current_timezone()
    today = timezone.localtime(timezone.now(), tz).date()
    return datetime.combine(today, time(hour, minute), tzinfo=tz).isoformat()


# ---------------------------------------------------------------------------
# Валидаторы (без базы данных)
# ---------------------------------------------------------------------------
class ValidatorTests(SimpleTestCase):
    def test_duration_bounds(self):
        validate_duration(1)
        validate_duration(120)
        for bad in (0, 121, None):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                validate_duration(bad)

    def test_periodicity_bounds(self):
        validate_periodicity(1)
        validate_periodicity(7)
        for bad in (0, 8, None):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                validate_periodicity(bad)

    def test_chat_id_format(self):
        validate_telegram_chat_id("12345")
        validate_telegram_chat_id("-1001234567890")
        with self.assertRaises(ValidationError):
            validate_telegram_chat_id("abc")

    def test_valid_useful_habit_with_reward(self):
        validate_habit_rules(is_pleasant=False, linked_habit=None, reward="кофе")

    def test_valid_useful_habit_with_pleasant_link(self):
        linked = SimpleNamespace(pk=2, is_pleasant=True)
        validate_habit_rules(is_pleasant=False, linked_habit=linked, reward="")

    def test_reward_and_linked_conflict(self):
        linked = SimpleNamespace(pk=2, is_pleasant=True)
        with self.assertRaises(ValidationError) as ctx:
            validate_habit_rules(is_pleasant=False, linked_habit=linked, reward="кофе")
        self.assertIn("linked_habit", ctx.exception.message_dict)
        self.assertIn("reward", ctx.exception.message_dict)

    def test_linked_must_be_pleasant(self):
        linked = SimpleNamespace(pk=2, is_pleasant=False)
        with self.assertRaises(ValidationError) as ctx:
            validate_habit_rules(is_pleasant=False, linked_habit=linked, reward="")
        self.assertIn("linked_habit", ctx.exception.message_dict)

    def test_pleasant_cannot_have_reward(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_habit_rules(is_pleasant=True, linked_habit=None, reward="конфеты")
        self.assertIn("reward", ctx.exception.message_dict)

    def test_pleasant_cannot_have_linked(self):
        linked = SimpleNamespace(pk=2, is_pleasant=True)
        with self.assertRaises(ValidationError) as ctx:
            validate_habit_rules(is_pleasant=True, linked_habit=linked, reward="")
        self.assertIn("linked_habit", ctx.exception.message_dict)

    def test_habit_cannot_link_to_itself(self):
        linked = SimpleNamespace(pk=5, is_pleasant=True)
        with self.assertRaises(ValidationError) as ctx:
            validate_habit_rules(is_pleasant=False, linked_habit=linked, reward="", habit_pk=5)
        self.assertIn("linked_habit", ctx.exception.message_dict)


# ---------------------------------------------------------------------------
# Модель и расчёт времени напоминания (без базы данных)
# ---------------------------------------------------------------------------
class ReminderTimeTests(SimpleTestCase):
    def setUp(self):
        self.tz = timezone.get_current_timezone()

    def at(self, day, hour, minute=0):
        return datetime(2026, 12, day, hour, minute, tzinfo=self.tz)

    def test_today_if_time_not_passed(self):
        habit = Habit(time=time(10, 0), periodicity=1)
        self.assertEqual(next_reminder_at(habit, now=self.at(7, 9)), self.at(7, 10))

    def test_tomorrow_if_time_passed(self):
        habit = Habit(time=time(10, 0), periodicity=1)
        self.assertEqual(next_reminder_at(habit, now=self.at(7, 11)), self.at(8, 10))

    def test_respects_periodicity(self):
        habit = Habit(time=time(10, 0), periodicity=3, last_notified_at=self.at(7, 10))
        self.assertEqual(next_reminder_at(habit, now=self.at(7, 11)), self.at(10, 10))


class HabitModelTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def test_str(self):
        habit = make_habit(self.user, action="пить воду", place="Кухня")
        self.assertIn("пить воду", str(habit))
        self.assertIn("Кухня", str(habit))

    def test_clean_rejects_reward_with_linked(self):
        pleasant = make_habit(self.user, is_pleasant=True, action="ванна", duration=90)
        habit = Habit(
            user=self.user,
            place="Дом",
            time=time(8, 0),
            action="бегать",
            duration=60,
            reward="конфета",
            linked_habit=pleasant,
        )
        with self.assertRaises(ValidationError):
            habit.clean()

    def test_is_overdue_false_for_fresh_habit(self):
        habit = make_habit(self.user)
        self.assertFalse(habit.is_overdue)

    def test_is_overdue_uses_created_at_then_last_completed(self):
        habit = make_habit(self.user)
        Habit.objects.filter(pk=habit.pk).update(
            created_at=timezone.now() - timedelta(days=8)
        )
        habit.refresh_from_db()
        self.assertTrue(habit.is_overdue)

        habit.last_completed = timezone.now()
        self.assertFalse(habit.is_overdue)


# ---------------------------------------------------------------------------
# Сервис планирования
# ---------------------------------------------------------------------------
class ScheduleHabitReminderTests(TestCase):
    def setUp(self):
        self.user = make_user()

    @patch(APPLY_ASYNC)
    def test_no_chat_means_no_task(self, apply_async):
        habit = make_habit(self.user)
        self.assertIsNone(schedule_habit_reminder(habit))
        apply_async.assert_not_called()

    @patch(APPLY_ASYNC)
    def test_with_chat_schedules_eta(self, apply_async):
        habit = make_habit(self.user, telegram_chat_id="12345")
        eta = schedule_habit_reminder(habit)
        apply_async.assert_called_once()
        self.assertEqual(apply_async.call_args.kwargs["eta"], eta)
        self.assertEqual(apply_async.call_args.kwargs["args"][0], habit.pk)


# ---------------------------------------------------------------------------
# Задачи Celery (Telegram замокан)
# ---------------------------------------------------------------------------
class SendHabitReminderTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def habit(self, **overrides):
        data = {"time": time(10, 0), "telegram_chat_id": "12345"}
        data.update(overrides)
        return make_habit(self.user, **data)

    @patch(SEND, return_value=SendStatus.SENT)
    def test_sends_and_marks_notified(self, send):
        habit = self.habit()
        self.assertEqual(send_habit_reminder(habit.pk, local_iso(10)), "sent")
        self.assertEqual(send.call_args.args[0], "12345")
        self.assertIn("Пора выполнить", send.call_args.args[1])
        habit.refresh_from_db()
        self.assertIsNotNone(habit.last_notified_at)

    def test_missing_habit(self):
        self.assertEqual(send_habit_reminder(999999, local_iso(10)), "missing")

    @patch(SEND, return_value=SendStatus.SENT)
    def test_habit_without_chat_is_skipped(self, send):
        habit = self.habit(telegram_chat_id="")
        self.assertEqual(send_habit_reminder(habit.pk, local_iso(10)), "no_chat")
        send.assert_not_called()

    @patch(SEND, return_value=SendStatus.SENT)
    def test_stale_task_after_time_changed(self, send):
        habit = self.habit()
        self.assertEqual(send_habit_reminder(habit.pk, local_iso(11)), "stale")
        send.assert_not_called()

    @patch(SEND, return_value=SendStatus.SENT)
    def test_not_due_within_periodicity(self, send):
        habit = self.habit(periodicity=2, last_notified_at=timezone.now())
        self.assertEqual(send_habit_reminder(habit.pk, local_iso(10)), "not_due")
        send.assert_not_called()

    @patch(SEND, return_value=SendStatus.SENT)
    def test_due_after_periodicity_passed(self, send):
        habit = self.habit(
            periodicity=2, last_notified_at=timezone.now() - timedelta(days=2)
        )
        self.assertEqual(send_habit_reminder(habit.pk, local_iso(10)), "sent")

    @patch(SEND, return_value=SendStatus.BLOCKED)
    def test_blocked_bot_clears_chat_id(self, _send):
        habit = self.habit()
        self.assertEqual(send_habit_reminder(habit.pk, local_iso(10)), "blocked")
        habit.refresh_from_db()
        self.assertEqual(habit.telegram_chat_id, "")

    @patch(SEND, return_value=SendStatus.FAILED)
    def test_failed_does_not_mark_notified(self, _send):
        habit = self.habit()
        self.assertEqual(send_habit_reminder(habit.pk, local_iso(10)), "failed")
        habit.refresh_from_db()
        self.assertIsNone(habit.last_notified_at)

    @patch(SEND, side_effect=TelegramTransientError("network"))
    def test_transient_error_propagates_for_retry(self, _send):
        habit = self.habit()
        with self.assertRaises(TelegramTransientError):
            send_habit_reminder(habit.pk, local_iso(10))


class CheckHabitRemindersTests(TestCase):
    def test_enqueues_only_habits_due_now_with_chat(self):
        user = make_user()
        tz = timezone.get_current_timezone()
        fake_now = datetime(2026, 12, 7, 10, 30, 15, tzinfo=tz)
        due = make_habit(user, time=time(10, 30), telegram_chat_id="1")
        make_habit(user, time=time(10, 30))
        make_habit(user, time=time(11, 0), telegram_chat_id="1")

        with patch("habits.tasks.timezone.now", return_value=fake_now), patch(DELAY) as delay:
            count = check_habit_reminders()

        self.assertEqual(count, 1)
        expected = fake_now.replace(second=0, microsecond=0).isoformat()
        delay.assert_called_once_with(due.pk, expected)


# ---------------------------------------------------------------------------
# API: привычки, права, пагинация, публичный список, схема
# ---------------------------------------------------------------------------
class HabitApiTests(APITestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_authenticate(self.user)
        patcher = patch(APPLY_ASYNC)
        self.apply_async = patcher.start()
        self.addCleanup(patcher.stop)

    def assert_rejected(self, payload, field):
        response = self.client.post(HABITS_URL, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        self.assertIn(field, response.data)

    # Аутентификация
    def test_requires_authentication(self):
        self.client.force_authenticate(None)
        response = self.client.get(HABITS_URL)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    # Создание и валидация
    def test_create_habit_success(self):
        response = self.client.post(HABITS_URL, habit_payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertFalse(response.data["is_overdue"])
        self.assertIsNone(response.data["last_completed"])
        self.assertNotIn("user", response.data)
        self.assertEqual(Habit.objects.get().user, self.user)

    def test_create_pleasant_habit_without_reward(self):
        response = self.client.post(
            HABITS_URL, habit_payload(is_pleasant=True, action="ванна"), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_reject_reward_and_linked_together(self):
        pleasant = make_habit(self.user, is_pleasant=True, action="ванна")
        self.assert_rejected(
            habit_payload(reward="кофе", linked_habit=pleasant.pk), "linked_habit"
        )

    def test_reject_duration_over_limit(self):
        self.assert_rejected(habit_payload(duration=121), "duration")

    def test_reject_periodicity_over_limit(self):
        self.assert_rejected(habit_payload(periodicity=8), "periodicity")

    def test_reject_pleasant_with_reward(self):
        self.assert_rejected(habit_payload(is_pleasant=True, reward="конфеты"), "reward")

    def test_reject_linked_to_useful_habit(self):
        useful = make_habit(self.user)
        self.assert_rejected(habit_payload(linked_habit=useful.pk), "linked_habit")

    def test_reject_pleasant_with_linked(self):
        pleasant = make_habit(self.user, is_pleasant=True, action="ванна")
        self.assert_rejected(
            habit_payload(is_pleasant=True, linked_habit=pleasant.pk), "linked_habit"
        )

    def test_reject_linked_habit_of_another_user(self):
        other = make_user("other@example.com")
        foreign = make_habit(other, is_pleasant=True, action="чужая ванна")
        self.assert_rejected(habit_payload(linked_habit=foreign.pk), "linked_habit")

    # Список и пагинация
    def test_list_contains_only_own_habits(self):
        make_habit(self.user)
        make_habit(self.user, action="читать")
        make_habit(make_user("other@example.com"))
        response = self.client.get(HABITS_URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 2)

    def test_list_pagination_default_five(self):
        for i in range(7):
            make_habit(self.user, action=f"действие {i}")
        response = self.client.get(HABITS_URL)
        expected_keys = {"count", "limit", "offset", "next", "previous", "results"}
        self.assertEqual(set(response.data), expected_keys)
        self.assertEqual(response.data["count"], 7)
        self.assertEqual(response.data["limit"], 5)
        self.assertEqual(len(response.data["results"]), 5)
        self.assertIsNotNone(response.data["next"])
        self.assertIsNone(response.data["previous"])

    def test_list_limit_and_offset(self):
        for i in range(7):
            make_habit(self.user, action=f"действие {i}")
        response = self.client.get(HABITS_URL, {"limit": 2, "offset": 6})
        self.assertEqual(len(response.data["results"]), 1)
        self.assertIsNone(response.data["next"])
        self.assertIsNotNone(response.data["previous"])

    # Чтение, редактирование, удаление
    def test_retrieve_own_habit(self):
        habit = make_habit(self.user)
        response = self.client.get(f"{HABITS_URL}{habit.pk}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_retrieve_foreign_habit_is_404(self):
        foreign = make_habit(make_user("other@example.com"))
        response = self.client.get(f"{HABITS_URL}{foreign.pk}/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_partial_update_own_habit(self):
        habit = make_habit(self.user)
        response = self.client.patch(
            f"{HABITS_URL}{habit.pk}/", {"action": "новое действие"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        habit.refresh_from_db()
        self.assertEqual(habit.action, "новое действие")

    def test_update_rejects_invalid_rules(self):
        habit = make_habit(self.user)
        response = self.client.patch(
            f"{HABITS_URL}{habit.pk}/", {"periodicity": 10}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_update_foreign_habit_is_404(self):
        foreign = make_habit(make_user("other@example.com"))
        response = self.client.patch(f"{HABITS_URL}{foreign.pk}/", {"action": "x"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_delete_own_habit(self):
        habit = make_habit(self.user)
        response = self.client.delete(f"{HABITS_URL}{habit.pk}/")
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Habit.objects.filter(pk=habit.pk).exists())

    def test_delete_foreign_habit_is_404_and_kept(self):
        foreign = make_habit(make_user("other@example.com"))
        response = self.client.delete(f"{HABITS_URL}{foreign.pk}/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(Habit.objects.filter(pk=foreign.pk).exists())

    # Отметка выполнения
    def test_complete_sets_last_completed(self):
        habit = make_habit(self.user)
        response = self.client.post(f"{HABITS_URL}{habit.pk}/complete/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        habit.refresh_from_db()
        self.assertIsNotNone(habit.last_completed)

    def test_complete_foreign_habit_is_404(self):
        foreign = make_habit(make_user("other@example.com"))
        response = self.client.post(f"{HABITS_URL}{foreign.pk}/complete/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    # Планирование напоминаний
    def test_create_with_chat_id_schedules_reminder(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                HABITS_URL, habit_payload(telegram_chat_id="12345"), format="json"
            )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.apply_async.assert_called_once()

    def test_create_without_chat_id_does_not_schedule(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(HABITS_URL, habit_payload(), format="json")
        self.apply_async.assert_not_called()

    def test_update_time_reschedules_reminder(self):
        habit = make_habit(self.user, telegram_chat_id="12345")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.patch(
                f"{HABITS_URL}{habit.pk}/", {"time": "09:00:00"}, format="json"
            )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.apply_async.assert_called_once()

    # Публичный список
    def test_public_list_anonymous_and_without_private_fields(self):
        self.client.force_authenticate(None)
        other = make_user("other@example.com")
        make_habit(other, is_public=True, telegram_chat_id="999", action="публичная")
        make_habit(other, is_public=False, action="приватная")

        response = self.client.get(PUBLIC_URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        item = response.data["results"][0]
        self.assertEqual(item["action"], "публичная")
        self.assertNotIn("user", item)
        self.assertNotIn("telegram_chat_id", item)

    def test_public_list_is_read_only(self):
        self.client.force_authenticate(None)
        response = self.client.post(PUBLIC_URL, habit_payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    # Документация
    def test_api_schema_is_generated(self):
        response = self.client.get("/api/schema/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
