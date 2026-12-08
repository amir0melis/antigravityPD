import asyncio
from aiogram import Bot, Dispatcher
from config import BOT_TOKEN
from database.database import init_db
from bot import menu, schedule, academic, documents, navigation, chat


async def main():
    if not BOT_TOKEN:
        raise SystemExit('Укажи BOT_TOKEN в .env')
    init_db()
    dp = Dispatcher()
    dp.include_routers(
        menu.router,
        schedule.router,
        academic.router,
        documents.router,
        navigation.router,
        chat.router,
    )
    async with Bot(BOT_TOKEN) as bot:
        await dp.start_polling(bot, close_bot_session=False)


if __name__ == '__main__':
    asyncio.run(main())
