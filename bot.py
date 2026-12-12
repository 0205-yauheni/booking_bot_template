import os
import asyncio
from aiogram import Bot, Dispatcher

# Подключаем наши модули с обработчиками клиента и администратора
from handlers_client import router as client_router
from handlers_admin import router as admin_router

# Берём токен из настроек сервера (или из локального config.py)
try:
    from config import TOKEN
except ImportError:
    TOKEN = os.getenv("TOKEN") or os.getenv("BOT_TOKEN")

async def main():
    bot = Bot(token=TOKEN)
    dp = Dispatcher()

    # Подключаем оба модуля к главному диспетчеру
    dp.include_router(client_router)
    dp.include_router(admin_router)

    await bot.delete_webhook(drop_pending_updates=True)  # Пропускаем старые сообщения
    print("Демо-бот онлайн-записи успешно запущен!")
    await dp.start_polling(bot)  # Запускаем бесконечный опрос Telegram

if __name__ == "__main__":
    asyncio.run(main())