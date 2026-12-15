"""Задача №2: функции чтения и записи данных SQLite.

Все функции асинхронные: запрос к SQLite выполняется в отдельном потоке
(asyncio.to_thread), чтобы не останавливать бота. Значения в SQL передаются
только параметрами (?), без подстановки в строку запроса.

user_id во всех функциях — это Telegram ID пользователя (message.from_user.id).
"""
import asyncio
from contextlib import closing

from database import database


def _run(query: str, params: tuple = ()) -> list[dict]:
    with closing(database.connect(database.DB_PATH)) as conn:
        return [dict(row) for row in conn.execute(query, params).fetchall()]


def _demo_flag(rows: list[dict]) -> list[dict]:
    for row in rows:
        if 'is_demo' in row:
            row['is_demo'] = bool(row['is_demo'])
    return rows


def _save_group(user_id: int, group: str) -> None:
    with closing(database.connect(database.DB_PATH)) as conn, conn:
        conn.execute(
            'insert into users (telegram_id, group_number) values (?, ?) '
            'on conflict (telegram_id) do update set group_number = excluded.group_number',
            (user_id, group.strip()),
        )


async def save_group(user_id: int, group: str) -> None:
    await asyncio.to_thread(_save_group, user_id, group)


async def get_group(user_id: int) -> str | None:
    rows = await asyncio.to_thread(
        _run, 'select group_number from users where telegram_id = ?', (user_id,))
    return rows[0]['group_number'] if rows else None


async def get_lessons(group: str, day: str) -> list[dict]:
    rows = await asyncio.to_thread(
        _run,
        'select time, subject, room, source, is_demo from schedule '
        'where group_number = ? and day = ? order by time',
        (group.strip(), day),
    )
    return _demo_flag(rows)


async def get_knowledge(category: str | None = None) -> list[dict]:
    query = ('select id, category, question, answer, keywords, source, checked_at, is_demo '
             'from knowledge')
    params: tuple = ()
    if category is not None:
        query += ' where category = ?'
        params = (category,)
    rows = await asyncio.to_thread(_run, query + ' order by id', params)
    return _demo_flag(rows)


async def get_rooms() -> list[dict]:
    return await asyncio.to_thread(
        _run, 'select id, room, building, address, floor, source from rooms '
              'order by building, room')


async def get_points(user_id: int) -> list[dict]:
    return await asyncio.to_thread(
        _run,
        'select a.subject, a.current_points, a.required_points, a.max_points '
        'from academic a join users u on u.user_id = a.user_id '
        'where u.telegram_id = ? order by a.subject',
        (user_id,),
    )


def _save_points(user_id: int, subject: str, points: int, required: int, maximum: int) -> None:
    subject = subject.strip()
    if not subject:
        raise ValueError('Не указана дисциплина')
    if maximum < 0:
        raise ValueError('Максимум баллов не может быть отрицательным')
    if not 0 <= points <= maximum:
        raise ValueError('Текущие баллы должны быть от 0 до максимума')
    if not 0 <= required <= maximum:
        raise ValueError('Нужные баллы должны быть от 0 до максимума')

    with closing(database.connect(database.DB_PATH)) as conn, conn:
        # Пользователь мог ещё не указать группу — создаём запись без неё.
        conn.execute('insert or ignore into users (telegram_id) values (?)', (user_id,))
        conn.execute(
            'insert into academic (user_id, subject, current_points, required_points, max_points) '
            'values ((select user_id from users where telegram_id = ?), ?, ?, ?, ?) '
            'on conflict (user_id, subject) do update set '
            'current_points = excluded.current_points, '
            'required_points = excluded.required_points, '
            'max_points = excluded.max_points',
            (user_id, subject, points, required, maximum),
        )


async def save_points(user_id: int, subject: str, points: int, required: int, maximum: int) -> None:
    await asyncio.to_thread(_save_points, user_id, subject, points, required, maximum)
