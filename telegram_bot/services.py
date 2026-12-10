"""
Сервисный слой Telegram: отправка сообщений через aiogram.

Модуль не зависит от приложения habits: он принимает chat_id и текст,
а форматирование напоминания берёт у объекта привычки по атрибутам.
"""

import asyncio
import logging
from enum import Enum
from html import escape

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from django.conf import settings

logger = logging.getLogger(__name__)


class SendStatus(str, Enum):
    """Итог попытки отправки сообщения."""

    SENT = "sent"
    BLOCKED = "blocked"  # пользователь заблокировал бота или чат недоступен
    NOT_CONFIGURED = "not_configured"  # не задан TELEGRAM_BOT_TOKEN
    FAILED = "failed"  # постоянная ошибка API, повтор не поможет


class TelegramTransientError(Exception):
    """Временная ошибка (сеть, лимит запросов). Задача Celery будет повторена."""


async def _send(token, chat_id, text):
    # Сессия создаётся и закрывается на каждую отправку: воркер Celery синхронный
    async with Bot(
        token=token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    ) as bot:
        await bot.send_message(chat_id=chat_id, text=text)


def send_message(chat_id, text, token=None):
    """
    Синхронная отправка сообщения. Возвращает SendStatus.
    Временные ошибки поднимаются как TelegramTransientError, чтобы Celery повторил задачу.
    """
    token = token or settings.TELEGRAM_BOT_TOKEN
    if not token:
        logger.warning("TELEGRAM_BOT_TOKEN не задан, сообщение не отправлено")
        return SendStatus.NOT_CONFIGURED

    try:
        asyncio.run(_send(token, chat_id, text))
    except TelegramForbiddenError:
        logger.info("Бот заблокирован или чат %s недоступен", chat_id)
        return SendStatus.BLOCKED
    except (TelegramNetworkError, TelegramRetryAfter) as exc:
        raise TelegramTransientError(str(exc)) from exc
    except TelegramAPIError:
        logger.exception("Telegram API отклонил сообщение для chat_id=%s", chat_id)
        return SendStatus.FAILED
    return SendStatus.SENT


def format_reminder(habit):
    """Текст напоминания. Пользовательские поля экранируются, так как режим HTML."""
    lines = [
        "⏰ <b>Пора выполнить привычку!</b>",
        "",
        f"Я буду {escape(habit.action)} в {habit.time:%H:%M} в {escape(habit.place)}.",
    ]
    if habit.reward:
        lines.append(f"🎁 Награда: {escape(habit.reward)}")
    elif habit.linked_habit_id:
        lines.append(f"🎯 Затем приятная привычка: {escape(habit.linked_habit.action)}")
    lines.append(f"⏱ Займёт около {habit.duration} сек.")
    return "\n".join(lines)
