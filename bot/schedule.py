"""Задача №4 (часть 1): интерфейс расписания (Сегодня, Завтра, На неделю, по Москве)."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from bot.menu import render_screen
from database.repository import get_group
from services.schedule_service import DAY_NAMES, get_schedule, refresh_schedule

router = Router()

MOSCOW_TZ = ZoneInfo('Europe/Moscow')

_MONTHS_GEN = (
    '', 'января', 'февраля', 'марта', 'апреля', 'мая', 'июня',
    'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря',
)


def moscow_today() -> date:
    return datetime.now(MOSCOW_TZ).date()


def schedule_keyboard(active: str = 'today') -> InlineKeyboardMarkup:
    today_lbl = '• Сегодня •' if active == 'today' else 'Сегодня'
    tomorrow_lbl = '• Завтра •' if active == 'tomorrow' else 'Завтра'
    week_lbl = '• На неделю •' if active == 'week' else 'На неделю'
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=today_lbl, callback_data='sched:today'),
            InlineKeyboardButton(text=tomorrow_lbl, callback_data='sched:tomorrow'),
        ],
        [InlineKeyboardButton(text=week_lbl, callback_data='sched:week')],
        [
            InlineKeyboardButton(text='🔄 Обновить', callback_data=f'sched:refresh:{active}'),
            InlineKeyboardButton(text='👥 Сменить группу', callback_data='change_group'),
        ],
        [InlineKeyboardButton(text='🏠 Главное меню', callback_data='home')],
    ])


def _no_group_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='👥 Указать учебную группу', callback_data='change_group')],
        [InlineKeyboardButton(text='🏠 Главное меню', callback_data='home')],
    ])


def _format_human_date(target: date) -> str:
    weekday = DAY_NAMES[target.weekday()]
    return f'{weekday}, {target.day} {_MONTHS_GEN[target.month]}'


def _format_lessons_block(lessons: list[dict]) -> str:
    lines: list[str] = []
    for item in lessons:
        time_str = item.get('time') or '—'
        subj = item.get('subject') or 'Занятие'
        room = item.get('room') or ''
        room_part = f'\n   📍 ауд. {room}' if room else ''
        lines.append(f'🕒 {time_str} · {subj}{room_part}')
    return '\n\n'.join(lines)


def _demo_banner(lessons: list[dict]) -> str:
    if any(item.get('is_demo') for item in lessons):
        return '\n\n⚠️ Показаны демонстрационные данные (группа DEMO).'
    sources = {str(item.get('source') or '').strip() for item in lessons if item.get('source')}
    if sources:
        return f'\n\n🔗 Источник: {", ".join(sorted(sources))}'
    return ''


async def _render_day_schedule(
    callback: CallbackQuery,
    group: str,
    target_date: date,
    mode: str,
) -> None:
    title = 'Сегодня' if mode == 'today' else 'Завтра'
    header = f'📅 Расписание — {title.lower()} ({group})\n{_format_human_date(target_date)}\n\n'

    try:
        lessons = await get_schedule(group, target_date.isoformat())
    except Exception:
        await render_screen(
            callback,
            '⚠️ Не удалось загрузить расписание из-за технической ошибки. Попробуй повторить позже.',
            reply_markup=schedule_keyboard(mode),
        )
        return

    if not lessons:
        if target_date.weekday() == 6:
            body = '🎉 Воскресенье — выходной, занятий по расписанию нет.'
        else:
            body = (
                'На выбранный день занятий не найдено.\n'
                'Если ты только что указал группу — нажми «🔄 Обновить» или проверь номер группы.'
            )
        await render_screen(callback, header + body, reply_markup=schedule_keyboard(mode))
        return

    body = _format_lessons_block(lessons) + _demo_banner(lessons)
    await render_screen(callback, header + body, reply_markup=schedule_keyboard(mode))


async def _render_week_schedule(callback: CallbackQuery, group: str, today: date) -> None:
    # Если сегодня воскресенье — показываем наступающую учебную неделю с понедельника.
    if today.weekday() == 6:
        monday = today + timedelta(days=1)
    else:
        monday = today - timedelta(days=today.weekday())
    saturday = monday + timedelta(days=5)

    header = (
        f'📅 Расписание на неделю ({group})\n'
        f'{monday.day} {_MONTHS_GEN[monday.month]} — {saturday.day} {_MONTHS_GEN[saturday.month]}\n\n'
    )

    day_blocks: list[str] = []
    all_lessons: list[dict] = []
    try:
        for offset in range(6):
            cur = monday + timedelta(days=offset)
            lessons = await get_schedule(group, cur.isoformat())
            if lessons:
                all_lessons.extend(lessons)
                short_items = '\n'.join(
                    f'  • {it.get("time", "—")} — {it.get("subject", "")}'
                    + (f' (ауд. {it["room"]})' if it.get('room') else '')
                    for it in lessons
                )
                day_blocks.append(f'📌 {_format_human_date(cur)}:\n{short_items}')
    except Exception:
        await render_screen(
            callback,
            '⚠️ Не удалось загрузить расписание на неделю. Попробуй ещё раз.',
            reply_markup=schedule_keyboard('week'),
        )
        return

    if not day_blocks:
        body = (
            'На эту неделю занятий в базе не найдено.\n'
            'Проверь номер группы или нажми «🔄 Обновить» для загрузки с сайта.'
        )
    else:
        body = '\n\n'.join(day_blocks) + _demo_banner(all_lessons)

    # Ограничение длины сообщения Telegram (4096 символов).
    full_text = header + body
    if len(full_text) > 4000:
        full_text = full_text[:3990] + '\n…'
    await render_screen(callback, full_text, reply_markup=schedule_keyboard('week'))


async def _handle_schedule_view(callback: CallbackQuery, mode: str) -> None:
    user = callback.from_user
    try:
        group = await get_group(user.id) if user else None
    except Exception:
        group = None

    if not group:
        await render_screen(
            callback,
            '📅 Расписание занятий\n\n'
            'Чтобы смотреть расписание, сначала укажи номер своей учебной группы '
            '(например, 261-324 или DEMO):',
            reply_markup=_no_group_keyboard(),
        )
        return

    today = moscow_today()
    if mode == 'tomorrow':
        await _render_day_schedule(callback, group, today + timedelta(days=1), 'tomorrow')
    elif mode == 'week':
        await _render_week_schedule(callback, group, today)
    else:
        await _render_day_schedule(callback, group, today, 'today')


@router.callback_query(F.data == 'schedule')
async def show_schedule(callback: CallbackQuery) -> None:
    await callback.answer()
    await _handle_schedule_view(callback, 'today')


@router.callback_query(F.data.in_({'sched:today', 'sched:tomorrow', 'sched:week'}))
async def switch_schedule_period(callback: CallbackQuery) -> None:
    await callback.answer()
    mode = (callback.data or 'sched:today').split(':', 1)[1]
    await _handle_schedule_view(callback, mode)


@router.callback_query(F.data.startswith('sched:refresh:'))
async def refresh_group_schedule(callback: CallbackQuery) -> None:
    mode = (callback.data or 'sched:refresh:today').split(':')[-1]
    user = callback.from_user
    group = await get_group(user.id) if user else None
    if not group:
        await callback.answer('Сначала укажи учебную группу', show_alert=True)
        await _handle_schedule_view(callback, 'today')
        return

    ok = await refresh_schedule(group, anchor_date=moscow_today())
    if ok:
        await callback.answer('Расписание обновлено с сайта вуза')
    elif group.upper() == 'DEMO':
        await callback.answer('Для группы DEMO используется встроенное демо-расписание')
    else:
        await callback.answer('Сайт расписания недоступен или группа не найдена — показаны данные из БД', show_alert=True)
    await _handle_schedule_view(callback, mode)
