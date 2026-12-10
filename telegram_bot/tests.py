from datetime import time
from io import StringIO
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

from aiogram.exceptions import (
    TelegramAPIError,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from .bot import cmd_start
from .services import SendStatus, TelegramTransientError, format_reminder, send_message

SEND_PATH = "telegram_bot.services._send"


def tg_error(cls, *args):
    """Создаёт исключение aiogram; объект метода для тестов не важен."""
    return cls(MagicMock(), *args)


@override_settings(TELEGRAM_BOT_TOKEN="test-token")
class SendMessageTests(SimpleTestCase):
    def test_sent(self):
        with patch(SEND_PATH, new_callable=AsyncMock) as send:
            status = send_message("100", "привет")
        self.assertEqual(status, SendStatus.SENT)
        send.assert_awaited_once_with("test-token", "100", "привет")

    def test_blocked_bot(self):
        with patch(SEND_PATH, new_callable=AsyncMock) as send:
            send.side_effect = tg_error(TelegramForbiddenError, "bot was blocked")
            self.assertEqual(send_message("100", "x"), SendStatus.BLOCKED)

    def test_network_error_is_transient(self):
        with patch(SEND_PATH, new_callable=AsyncMock) as send:
            send.side_effect = tg_error(TelegramNetworkError, "timeout")
            with self.assertRaises(TelegramTransientError):
                send_message("100", "x")

    def test_rate_limit_is_transient(self):
        with patch(SEND_PATH, new_callable=AsyncMock) as send:
            send.side_effect = TelegramRetryAfter(MagicMock(), "too many", retry_after=5)
            with self.assertRaises(TelegramTransientError):
                send_message("100", "x")

    def test_api_error_is_failed(self):
        with patch(SEND_PATH, new_callable=AsyncMock) as send:
            send.side_effect = tg_error(TelegramAPIError, "bad request")
            with self.assertLogs("telegram_bot.services", level="ERROR"):
                self.assertEqual(send_message("100", "x"), SendStatus.FAILED)

    @override_settings(TELEGRAM_BOT_TOKEN="")
    def test_not_configured_without_token(self):
        with patch(SEND_PATH, new_callable=AsyncMock) as send:
            self.assertEqual(send_message("100", "x"), SendStatus.NOT_CONFIGURED)
        send.assert_not_awaited()


class FormatReminderTests(SimpleTestCase):
    def test_reward_is_shown(self):
        habit = SimpleNamespace(
            action="пить воду",
            place="Кухня",
            time=time(7, 30),
            reward="кофе",
            linked_habit_id=None,
            linked_habit=None,
            duration=60,
        )
        text = format_reminder(habit)
        self.assertIn("07:30", text)
        self.assertIn("Награда: кофе", text)

    def test_linked_pleasant_habit_is_shown(self):
        habit = SimpleNamespace(
            action="пить воду",
            place="Кухня",
            time=time(7, 30),
            reward="",
            linked_habit_id=3,
            linked_habit=SimpleNamespace(action="принять ванну"),
            duration=60,
        )
        text = format_reminder(habit)
        self.assertIn("Затем приятная привычка: принять ванну", text)

    def test_user_text_is_escaped(self):
        habit = SimpleNamespace(
            action="<b>взлом</b>",
            place="Кухня",
            time=time(7, 30),
            reward="",
            linked_habit_id=None,
            linked_habit=None,
            duration=60,
        )
        text = format_reminder(habit)
        self.assertIn("&lt;b&gt;взлом&lt;/b&gt;", text)


class StartCommandTests(IsolatedAsyncioTestCase):
    async def test_replies_with_chat_id(self):
        message = MagicMock()
        message.chat.id = 4242
        message.answer = AsyncMock()
        await cmd_start(message)
        text = message.answer.await_args.args[0]
        self.assertIn("4242", text)


class RunTelegramBotCommandTests(SimpleTestCase):
    @override_settings(TELEGRAM_BOT_TOKEN="")
    def test_requires_token(self):
        with self.assertRaises(CommandError):
            call_command("run_telegram_bot", stdout=StringIO())

    @override_settings(TELEGRAM_BOT_TOKEN="test-token")
    def test_starts_polling_and_stops_on_interrupt(self):
        with patch("telegram_bot.management.commands.run_telegram_bot.run_polling"), patch(
            "telegram_bot.management.commands.run_telegram_bot.asyncio.run",
            side_effect=KeyboardInterrupt,
        ) as run:
            out = StringIO()
            call_command("run_telegram_bot", stdout=out)
        run.assert_called_once()
        self.assertIn("остановлен", out.getvalue())
