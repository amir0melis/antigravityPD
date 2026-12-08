"""Сквозная проверка всех модулей прототипа без запуска Telegram-бота."""
import asyncio

from ai.knowledge import search_knowledge
from ai.llm import generate_answer
from database.database import init_db
from services.academic_service import calculate_points
from services.navigation_service import find_building, find_room
from services.schedule_service import get_schedule


async def _run_demo() -> None:
    db_path = init_db()
    print(f'[1] БД готова: {db_path}')

    lessons = await get_schedule('DEMO', 'Понедельник')
    print(f'[2] Расписание DEMO (Понедельник): {len(lessons)} пар -> {lessons[0]["subject"] if lessons else "пусто"}')

    rooms_1307 = await find_room('1307')
    bldg_av = await find_building('Автозаводская')
    print(f'[3] Навигация: ауд. 1307 найдена в корпусах {[r["building"] for r in rooms_1307]}, корпус АВ -> {bldg_av[0]["address"] if bldg_av else "нет"}')

    calc = calculate_points(42, 60)
    print(f'[4] Успеваемость (42 из 60): не хватает {calc["missing"]} балл., гарантия зачёта={calc["guaranteed_pass"]}')

    docs = await search_knowledge('Как заказать справку об обучении?', category='documents')
    print(f'[5] База знаний (documents): найдено {len(docs)} зап. -> {docs[0]["question"] if docs else "пусто"}')

    ans = await generate_answer('Где находится медпункт?')
    first_line = ans.splitlines()[0] if ans else ''
    print(f'[6] Ответ ассистента: {first_line}')


if __name__ == '__main__':
    asyncio.run(_run_demo())
