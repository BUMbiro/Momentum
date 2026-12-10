"""Бот для получения chat_id: пользователь пишет /start и копирует число в привычку."""

import logging

from aiogram import Bot, Dispatcher, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import Message

logger = logging.getLogger(__name__)

router = Router(name="habit-reminders")


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(
        "Привет! Я бот проекта <b>Momentum</b> и присылаю напоминания о полезных привычках.\n\n"
        f"Ваш chat_id: <code>{message.chat.id}</code>\n\n"
        "Скопируйте это число в поле <b>telegram_chat_id</b> вашей привычки в приложении."
    )


async def run_polling(token):
    async with Bot(
        token=token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    ) as bot:
        dispatcher = Dispatcher()
        dispatcher.include_router(router)
        logger.info("Telegram-бот запущен в режиме polling")
        await dispatcher.start_polling(bot)
