"""Минимальная проверка взаимодействия без Telegram и LLM."""
import asyncio
from services.schedule_service import get_schedule


if __name__ == '__main__':
    print(asyncio.run(get_schedule('DEMO', '2026-12-04')))
