"""Задача №9: получение и обновление расписания занятий."""
import asyncio
from contextlib import closing
from datetime import date, datetime, timedelta
import html
import re

import httpx

from database import database
from database.repository import get_lessons

RASP_API_URL = 'https://rasp.dmami.ru/site/group'
RASP_SOURCE = 'https://rasp.dmami.ru/'

DAY_NAMES = (
    'Понедельник',
    'Вторник',
    'Среда',
    'Четверг',
    'Пятница',
    'Суббота',
    'Воскресенье',
)

_DAY_ALIASES = {
    'понедельник': 0, 'пн': 0, 'monday': 0, '1': 0,
    'вторник': 1, 'вт': 1, 'tuesday': 1, '2': 1,
    'среда': 2, 'ср': 2, 'wednesday': 2, '3': 2,
    'четверг': 3, 'чт': 3, 'thursday': 3, '4': 3,
    'пятница': 4, 'пт': 4, 'friday': 4, '5': 4,
    'суббота': 5, 'сб': 5, 'saturday': 5, '6': 5,
    'воскресенье': 6, 'вс': 6, 'sunday': 6, '7': 6,
}

PAIR_TIMES = {
    '1': '09:00-10:30',
    '2': '10:40-12:10',
    '3': '12:20-13:50',
    '4': '14:30-16:00',
    '5': '16:10-17:40',
    '6': '17:50-19:20',
    '7': '19:30-21:00',
}

_TAG_RE = re.compile(r'<[^>]+>')


def _clean_html(raw: object) -> str:
    if not raw:
        return ''
    text = html.unescape(_TAG_RE.sub('', str(raw)))
    return ' '.join(text.split())


def resolve_day_info(day: str) -> tuple[str | None, str | None, int | None]:
    """Разобрать аргумент ``day`` -> ``(iso_date, weekday_name, weekday_idx)``."""
    if not isinstance(day, str) or not day.strip():
        return None, None, None
    raw = day.strip()
    lower = raw.lower()
    if lower in _DAY_ALIASES:
        idx = _DAY_ALIASES[lower]
        return None, DAY_NAMES[idx], idx
    for fmt in ('%Y-%m-%d', '%d.%m.%Y', '%d/%m/%Y'):
        try:
            parsed = datetime.strptime(raw, fmt).date()
            idx = parsed.weekday()
            return parsed.isoformat(), DAY_NAMES[idx], idx
        except ValueError:
            continue
    return None, raw, None


def _parse_iso_date(value: object) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _week_parity_matches(week_flag: object, target_date: date, start_date: date | None) -> bool:
    flag = str(week_flag or '').strip().lower()
    if not flag:
        return True
    if start_date is not None:
        base_monday = start_date - timedelta(days=start_date.weekday())
        week_num = ((target_date - base_monday).days // 7) + 1
    else:
        week_num = target_date.isocalendar().week
    is_odd = (week_num % 2) == 1
    if flag in ('odd', '1', 'нечет', 'нечёт', 'нечетная', 'нечётная'):
        return is_odd
    if flag in ('even', '2', 'чет', 'чёт', 'четная', 'чётная'):
        return not is_odd
    return True


def _extract_rooms(item: dict) -> str:
    short_rooms = item.get('shortRooms') or []
    cleaned = [_clean_html(r) for r in short_rooms if _clean_html(r)]
    if cleaned:
        return ', '.join(cleaned)
    auds = item.get('auditories') or []
    aud_titles = [
        _clean_html(a.get('title'))
        for a in auds
        if isinstance(a, dict) and _clean_html(a.get('title'))
    ]
    if aud_titles:
        return ', '.join(aud_titles)
    return _clean_html(item.get('location'))


def _format_subject(item: dict) -> str:
    subject = _clean_html(item.get('sbj'))
    lesson_type = _clean_html(item.get('type'))
    teacher = _clean_html(item.get('teacher'))
    parts = [subject] if subject else []
    if lesson_type:
        parts.append(f'({lesson_type})')
    header = ' '.join(parts)
    if teacher:
        teachers = [t.strip() for t in teacher.split(',') if t.strip()]
        short_teacher = ', '.join(teachers[:2]) + (' и др.' if len(teachers) > 2 else '')
        return f'{header} — {short_teacher}' if header else short_teacher
    return header


def parse_rasp_payload(
    payload: dict,
    group: str,
    anchor_date: date | None = None,
    days_horizon: int = 14,
) -> list[dict]:
    """Преобразовать JSON ответа ``rasp.dmami.ru`` в строки таблицы ``schedule``."""
    if not isinstance(payload, dict) or payload.get('status') != 'ok':
        return []
    grid = payload.get('grid')
    if not isinstance(grid, dict) or not grid:
        return []

    base_date = anchor_date or date.today()
    group_info = payload.get('group') if isinstance(payload.get('group'), dict) else {}
    sem_start = _parse_iso_date(group_info.get('dateFrom'))

    def collect_for_date(target: date) -> list[dict]:
        weekday_idx = target.weekday()
        day_slots = grid.get(str(weekday_idx + 1))
        if not isinstance(day_slots, dict):
            return []
        collected: list[dict] = []
        for slot_key in sorted(day_slots.keys(), key=lambda k: int(k) if str(k).isdigit() else 99):
            raw_items = day_slots.get(slot_key) or []
            if not isinstance(raw_items, list):
                continue
            time_str = PAIR_TIMES.get(str(slot_key), f'Пара {slot_key}')
            for entry in raw_items:
                if not isinstance(entry, dict):
                    continue
                df = _parse_iso_date(entry.get('df'))
                dt = _parse_iso_date(entry.get('dt'))
                if df and target < df:
                    continue
                if dt and target > dt:
                    continue
                if not _week_parity_matches(entry.get('week'), target, sem_start):
                    continue
                subj = _format_subject(entry)
                if not subj:
                    continue
                collected.append({
                    'time': time_str,
                    'subject': subj,
                    'room': _extract_rooms(entry) or 'Онлайн / без ауд.',
                    'source': RASP_SOURCE,
                    'is_demo': False,
                })
        return collected

    records: list[dict] = []
    start_monday = base_date - timedelta(days=base_date.weekday())
    for offset in range(max(days_horizon, 14)):
        cur_date = start_monday + timedelta(days=offset)
        for lesson in collect_for_date(cur_date):
            records.append({'group_number': group, 'day': cur_date.isoformat(), **lesson})

    for weekday_idx in range(6):
        day_name = DAY_NAMES[weekday_idx]
        day_lessons = collect_for_date(start_monday + timedelta(days=weekday_idx))
        if not day_lessons:
            day_lessons = collect_for_date(start_monday + timedelta(days=7 + weekday_idx))
        for lesson in day_lessons:
            records.append({'group_number': group, 'day': day_name, **lesson})

    return records


def _save_group_schedule_sync(group: str, lessons: list[dict]) -> None:
    """Атомарно заменить расписание группы в SQLite, не трогая другие группы."""
    clean_group = group.strip().upper()
    with closing(database.connect(database.DB_PATH)) as conn, conn:
        conn.execute('delete from schedule where group_number = ?', (clean_group,))
        conn.executemany(
            'insert into schedule (group_number, day, time, subject, room, source, is_demo) '
            'values (?, ?, ?, ?, ?, ?, ?)',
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


async def _fetch_remote_payload(group: str) -> dict | None:
    headers = {
        'X-Requested-With': 'XMLHttpRequest',
        'Referer': RASP_SOURCE,
        'User-Agent': 'Mozilla/5.0 (compatible; MosPolytechAssistant/1.0)',
    }
    try:
        async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
            resp = await client.get(
                RASP_API_URL,
                params={'group': group, 'session': '0'},
                headers=headers,
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
    except (httpx.HTTPError, ValueError):
        return None

    if not isinstance(data, dict) or data.get('status') != 'ok' or not isinstance(data.get('grid'), dict):
        return None
    return data


async def refresh_schedule(group: str, anchor_date: date | None = None) -> bool:
    """Обновить расписание группы с официального сайта (не стирая старые данные при ошибке)."""
    if not isinstance(group, str) or not group.strip():
        return False
    clean_group = group.strip().upper()
    if clean_group == 'DEMO':
        return False

    payload = await _fetch_remote_payload(clean_group)
    if payload is None:
        return False

    lessons = parse_rasp_payload(payload, clean_group, anchor_date=anchor_date)
    if not lessons:
        return False

    await asyncio.to_thread(_save_group_schedule_sync, clean_group, lessons)
    return True


async def _read_from_db(group: str, iso_date: str | None, weekday_name: str | None) -> list[dict]:
    if iso_date:
        lessons = await get_lessons(group, iso_date)
        if lessons:
            return lessons
    if weekday_name:
        lessons = await get_lessons(group, weekday_name)
        if lessons:
            return lessons
    return []


async def get_schedule(group: str, day: str) -> list[dict]:
    """Получить расписание группы на дату ``YYYY-MM-DD`` или день недели через ``get_lessons()``."""
    if not isinstance(group, str) or not group.strip() or not isinstance(day, str) or not day.strip():
        return []
    clean_group = group.strip().upper()
    iso_date, weekday_name, weekday_idx = resolve_day_info(day)
    if iso_date is None and weekday_idx is None and weekday_name is None:
        return []
    if weekday_idx == 6:
        return await _read_from_db(clean_group, iso_date, weekday_name)

    lessons = await _read_from_db(clean_group, iso_date, weekday_name)
    if lessons:
        return lessons

    anchor = _parse_iso_date(iso_date) if iso_date else None
    if await refresh_schedule(clean_group, anchor_date=anchor):
        return await _read_from_db(clean_group, iso_date, weekday_name)

    return []
