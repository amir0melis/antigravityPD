"""Задача №2: асинхронные функции чтения и записи данных SQLite."""
import asyncio
import math
from pathlib import Path

from database import database as db


def _ensure_db(path: Path | None = None) -> Path:
    return db.init_db(path)


def _validate_user_id(user_id: int) -> int:
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise ValueError('Некорректный идентификатор пользователя')
    return user_id


def _validate_non_negative_number(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f'Поле «{name}» должно быть числом')
    if value < 0:
        raise ValueError(f'Поле «{name}» не может быть отрицательным')
    return float(value)


def _to_db_number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else round(float(value), 2)


def _ensure_user_row(conn, telegram_id: int) -> int:
    """Вернуть внутренний user_id из таблицы users (создать запись, если её ещё нет)."""
    row = conn.execute(
        'SELECT user_id FROM users WHERE telegram_id = ?',
        (telegram_id,),
    ).fetchone()
    if row is not None:
        return int(row['user_id'])
    cur = conn.execute(
        'INSERT INTO users (telegram_id) VALUES (?)',
        (telegram_id,),
    )
    return int(cur.lastrowid)


def _save_group_sync(user_id: int, group: str) -> None:
    tg_id = _validate_user_id(user_id)
    if not isinstance(group, str) or not group.strip():
        raise ValueError('Номер группы не может быть пустым')
    clean_group = group.strip().upper()
    target = _ensure_db()
    with db.get_connection(target) as conn:
        existing = conn.execute(
            'SELECT user_id FROM users WHERE telegram_id = ?',
            (tg_id,),
        ).fetchone()
        if existing is None:
            conn.execute(
                'INSERT INTO users (telegram_id, group_number) VALUES (?, ?)',
                (tg_id, clean_group),
            )
        else:
            conn.execute(
                'UPDATE users SET group_number = ? WHERE telegram_id = ?',
                (clean_group, tg_id),
            )


def _get_group_sync(user_id: int) -> str | None:
    tg_id = _validate_user_id(user_id)
    target = _ensure_db()
    with db.get_connection(target) as conn:
        row = conn.execute(
            'SELECT group_number FROM users WHERE telegram_id = ?',
            (tg_id,),
        ).fetchone()
    if row is None or not row['group_number']:
        return None
    return str(row['group_number'])


def _get_lessons_sync(group: str, day: str) -> list[dict]:
    if not isinstance(group, str) or not group.strip() or not isinstance(day, str) or not day.strip():
        return []
    clean_group = group.strip().casefold()
    clean_day = day.strip().casefold()
    target = _ensure_db()
    with db.get_connection(target) as conn:
        rows = conn.execute(
            """
            SELECT id, group_number, day, time, subject, room, source, is_demo
            FROM schedule
            ORDER BY time, id
            """
        ).fetchall()
    return [
        {
            'id': r['id'],
            'group_number': r['group_number'],
            'day': r['day'],
            'time': r['time'],
            'subject': r['subject'],
            'room': r['room'] or '',
            'source': r['source'] or '',
            'is_demo': bool(r['is_demo']),
        }
        for r in rows
        if str(r['group_number']).strip().casefold() == clean_group
        and str(r['day']).strip().casefold() == clean_day
    ]


def _save_lessons_sync(group: str, lessons: list[dict], day: str | None = None) -> None:
    """Атомарно обновить расписание группы (или одного дня группы), не стирая чужие записи."""
    if not isinstance(group, str) or not group.strip():
        raise ValueError('Номер группы не может быть пустым')
    clean_group = group.strip().upper()
    group_cf = clean_group.casefold()
    day_cf = day.strip().casefold() if (day is not None and day.strip()) else None
    target = _ensure_db()
    with db.get_connection(target) as conn:
        existing_rows = conn.execute('SELECT id, group_number, day FROM schedule').fetchall()
        ids_to_delete = [
            (r['id'],)
            for r in existing_rows
            if str(r['group_number']).strip().casefold() == group_cf
            and (day_cf is None or str(r['day']).strip().casefold() == day_cf)
        ]
        if ids_to_delete:
            conn.executemany('DELETE FROM schedule WHERE id = ?', ids_to_delete)
        conn.executemany(
            """
            INSERT INTO schedule (group_number, day, time, subject, room, source, is_demo)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    clean_group,
                    str(item['day']).strip(),
                    str(item['time']).strip(),
                    str(item['subject']).strip(),
                    str(item.get('room') or '').strip(),
                    str(item.get('source') or '').strip(),
                    1 if item.get('is_demo') else 0,
                )
                for item in lessons
            ],
        )


def _get_knowledge_sync(category: str | None = None) -> list[dict]:
    target = _ensure_db()
    cat_cf = str(category).strip().casefold() if (category is not None and str(category).strip()) else None
    with db.get_connection(target) as conn:
        rows = conn.execute(
            """
            SELECT id, category, question, answer, keywords, source, checked_at, is_demo
            FROM knowledge
            ORDER BY id
            """
        ).fetchall()
    return [
        {
            'id': r['id'],
            'category': r['category'],
            'question': r['question'],
            'answer': r['answer'],
            'keywords': r['keywords'] or '',
            'source': r['source'] or '',
            'checked_at': r['checked_at'],
            'is_demo': bool(r['is_demo']),
        }
        for r in rows
        if cat_cf is None or str(r['category']).strip().casefold() == cat_cf
    ]


def _get_rooms_sync() -> list[dict]:
    target = _ensure_db()
    with db.get_connection(target) as conn:
        rows = conn.execute(
            'SELECT id, room, building, address, floor, source FROM rooms ORDER BY id'
        ).fetchall()
    return [dict(r) for r in rows]


def _get_points_sync(user_id: int) -> list[dict]:
    tg_id = _validate_user_id(user_id)
    target = _ensure_db()
    with db.get_connection(target) as conn:
        rows = conn.execute(
            """
            SELECT a.id, u.telegram_id AS user_id, a.subject,
                   a.current_points, a.required_points, a.max_points
            FROM academic AS a
            JOIN users AS u ON u.user_id = a.user_id
            WHERE u.telegram_id = ?
            ORDER BY a.id
            """,
            (tg_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def _save_points_sync(
    user_id: int,
    subject: str,
    points: float,
    required: float,
    maximum: float,
) -> None:
    tg_id = _validate_user_id(user_id)
    if not isinstance(subject, str) or not subject.strip():
        raise ValueError('Название дисциплины не может быть пустым')
    clean_subject = ' '.join(subject.strip().split())
    subject_cf = clean_subject.casefold()

    pts = _validate_non_negative_number(points, 'баллы')
    req = _validate_non_negative_number(required, 'порог зачёта')
    max_pts = _validate_non_negative_number(maximum, 'максимум')
    if max_pts <= 0:
        raise ValueError('Максимальный балл должен быть больше нуля')
    if pts > max_pts:
        raise ValueError('Набранные баллы не могут превышать максимум по дисциплине')
    if req > max_pts:
        raise ValueError('Порог зачёта не может превышать максимум по дисциплине')

    db_pts = _to_db_number(pts)
    db_req = _to_db_number(req)
    db_max = _to_db_number(max_pts)

    target = _ensure_db()
    with db.get_connection(target) as conn:
        internal_uid = _ensure_user_row(conn, tg_id)
        user_rows = conn.execute(
            'SELECT id, subject FROM academic WHERE user_id = ?',
            (internal_uid,),
        ).fetchall()
        existing = next(
            (r for r in user_rows if str(r['subject']).strip().casefold() == subject_cf),
            None,
        )
        if existing is None:
            conn.execute(
                """
                INSERT INTO academic (user_id, subject, current_points, required_points, max_points)
                VALUES (?, ?, ?, ?, ?)
                """,
                (internal_uid, clean_subject, db_pts, db_req, db_max),
            )
        else:
            conn.execute(
                """
                UPDATE academic
                SET subject = ?, current_points = ?, required_points = ?, max_points = ?
                WHERE id = ?
                """,
                (clean_subject, db_pts, db_req, db_max, existing['id']),
            )


async def save_group(user_id: int, group: str) -> None:
    await asyncio.to_thread(_save_group_sync, user_id, group)


async def get_group(user_id: int) -> str | None:
    return await asyncio.to_thread(_get_group_sync, user_id)


async def get_lessons(group: str, day: str) -> list[dict]:
    return await asyncio.to_thread(_get_lessons_sync, group, day)


async def save_lessons(group: str, lessons: list[dict], day: str | None = None) -> None:
    await asyncio.to_thread(_save_lessons_sync, group, lessons, day)


async def get_knowledge(category: str | None = None) -> list[dict]:
    return await asyncio.to_thread(_get_knowledge_sync, category)


async def get_rooms() -> list[dict]:
    return await asyncio.to_thread(_get_rooms_sync)


async def get_points(user_id: int) -> list[dict]:
    return await asyncio.to_thread(_get_points_sync, user_id)


async def save_points(
    user_id: int,
    subject: str,
    points: float,
    required: float,
    maximum: float,
) -> None:
    await asyncio.to_thread(_save_points_sync, user_id, subject, points, required, maximum)
