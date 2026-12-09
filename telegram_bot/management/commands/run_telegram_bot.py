import asyncio

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from telegram_bot.bot import run_polling


class Command(BaseCommand):
    help = "Запускает Telegram-бота (polling), который отвечает на /start chat_id-ом."

    def handle(self, *args, **options):
        token = settings.TELEGRAM_BOT_TOKEN
        if not token:
            raise CommandError("Не задан TELEGRAM_BOT_TOKEN в .env")

        self.stdout.write("Бот запущен. Остановка: Ctrl+C")
        try:
            asyncio.run(run_polling(token))
        except KeyboardInterrupt:
            self.stdout.write("Бот остановлен.")
