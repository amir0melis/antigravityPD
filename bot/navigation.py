"""Задача №4 (часть 2): интерфейс навигации по аудиториям и корпусам (по макету Miro)."""
import re

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.menu import back_keyboard, render_screen
from services.navigation_service import find_building, find_room

router = Router()

_KNOWN_BUILDINGS = (
    ('Б. Семёновская (А, Б, В, Н)', 'Семёновская'),
    ('Автозаводская (АВ)', 'АВ'),
    ('Прянишникова (ПР)', 'ПР'),
    ('Павла Корчагина (ПК)', 'ПК'),
)

_URL_RE = re.compile(r'https?://[^\s;]+')


class NavigationState(StatesGroup):
    waiting_room = State()
    waiting_building = State()


def navigation_home_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='🔢 По номеру аудитории', callback_data='nav:by_room')],
        [InlineKeyboardButton(text='🏢 По корпусу / адресу', callback_data='nav:by_building')],
        [InlineKeyboardButton(text='🏠 Главное меню', callback_data='home')],
    ])


def _extract_first_url(source: object) -> str | None:
    if not isinstance(source, str):
        return None
    match = _URL_RE.search(source)
    return match.group(0).rstrip('.,)') if match else None


def _result_keyboard(source: object = None, back_target: str = 'navigation') -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    url = _extract_first_url(source)
    if url:
        rows.append([InlineKeyboardButton(text='🗺 Открыть карту / источник ↗', url=url)])
    rows.append([
        InlineKeyboardButton(text='🔢 Другая аудитория', callback_data='nav:by_room'),
        InlineKeyboardButton(text='🏢 Корпуса', callback_data='nav:by_building'),
    ])
    rows.append([
        InlineKeyboardButton(text='← Назад', callback_data=back_target),
        InlineKeyboardButton(text='🏠 Главное меню', callback_data='home'),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _format_room_card(item: dict) -> str:
    floor = item.get('floor')
    floor_str = str(floor) if floor is not None else 'не указан'
    source = item.get('source') or 'Справочник кампуса'
    return (
        f'📍 Аудитория {item.get("room")}\n\n'
        f'🏢 Корпус: {item.get("building")}\n'
        f'🪜 Этаж: {floor_str}\n'
        f'🗺 Адрес: {item.get("address") or "не указан"}\n'
        f'🔗 Источник: {source}'
    )


def _format_buildings_list(items: list[dict]) -> str:
    lines = ['🏢 Найденные учебные корпуса:\n']
    for item in items:
        bldg = item.get('building') or '—'
        addr = item.get('address') or 'адрес не указан'
        src = item.get('source') or ''
        src_line = f'\n   🔗 {src}' if src else ''
        lines.append(f'• Корпус {bldg} — {addr}{src_line}')
    return '\n\n'.join(lines)


@router.callback_query(F.data == 'navigation')
async def show_section(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.clear()
    await render_screen(
        callback,
        '🧭 Поиск помещений и корпусов\n\n'
        'Помогу найти нужную аудиторию, этаж и адрес учебного корпуса.\n'
        'Выбери способ поиска:',
        reply_markup=navigation_home_keyboard(),
    )


@router.callback_query(F.data == 'nav:by_room')
async def prompt_room(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.set_state(NavigationState.waiting_room)
    await render_screen(
        callback,
        '🔢 Поиск по номеру аудитории\n\n'
        'Напиши номер аудитории (например: 1307, В-207, Н-514, ПК-213, А-107):',
        reply_markup=back_keyboard('navigation'),
    )


@router.message(NavigationState.waiting_room)
async def handle_room_query(message: Message, state: FSMContext) -> None:
    query = (message.text or '').strip()
    if not query:
        await message.answer(
            'Введи номер аудитории текстом (например: 1307 или В-207):',
            reply_markup=back_keyboard('navigation'),
        )
        return

    try:
        matches = await find_room(query)
    except Exception:
        await message.answer(
            '⚠️ Не удалось выполнить поиск из-за ошибки базы данных. Попробуй позже.',
            reply_markup=back_keyboard('navigation'),
        )
        return

    if not matches:
        await message.answer(
            f'🔎 Аудитория «{query}» в справочнике не найдена.\n\n'
            'Проверь написание (примеры из базы: 1307, В-207, ПК-213, 1311, Н-514, А-107) '
            'или воспользуйся картой кампуса «ПолиНа»: https://mpunav.ru/',
            reply_markup=_result_keyboard('https://mpunav.ru/'),
            disable_web_page_preview=True,
        )
        return

    if len(matches) == 1:
        await state.clear()
        item = matches[0]
        await message.answer(
            _format_room_card(item),
            reply_markup=_result_keyboard(item.get('source')),
            disable_web_page_preview=True,
        )
        return

    # Найдено несколько аудиторий в разных корпусах -> предлагаем выбрать корпус кнопкой.
    buildings = [str(m['building']) for m in matches]
    await state.update_data(room_query=query, buildings=buildings)
    rows = [
        [InlineKeyboardButton(
            text=f'🏢 Корпус {m["building"]} ({m.get("address") or ""})',
            callback_data=f'nav:pick:{idx}',
        )]
        for idx, m in enumerate(matches)
    ]
    rows.append([
        InlineKeyboardButton(text='← Назад', callback_data='nav:by_room'),
        InlineKeyboardButton(text='🏠 Главное меню', callback_data='home'),
    ])
    await message.answer(
        f'Найдено несколько аудиторий по запросу «{query}».\nУточни учебный корпус:',
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith('nav:pick:'))
async def pick_room_building(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    data = await state.get_data()
    room_query = data.get('room_query', '')
    buildings = data.get('buildings') or []
    try:
        idx = int((callback.data or 'nav:pick:0').split(':')[-1])
    except ValueError:
        idx = -1

    if not room_query or idx < 0 or idx >= len(buildings):
        await render_screen(
            callback,
            'Сессия выбора устарела. Введи номер аудитории заново:',
            reply_markup=navigation_home_keyboard(),
        )
        return

    chosen_building = buildings[idx]
    try:
        results = await find_room(room_query, building=chosen_building)
    except Exception:
        await render_screen(
            callback,
            '⚠️ Ошибка при чтении справочника аудиторий.',
            reply_markup=navigation_home_keyboard(),
        )
        return

    await state.clear()
    if not results:
        await render_screen(
            callback,
            'Аудитория в выбранном корпусе не найдена.',
            reply_markup=navigation_home_keyboard(),
        )
        return

    item = results[0]
    await render_screen(
        callback,
        _format_room_card(item),
        reply_markup=_result_keyboard(item.get('source')),
    )


@router.callback_query(F.data == 'nav:by_building')
async def prompt_building(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.set_state(NavigationState.waiting_building)
    rows = [
        [InlineKeyboardButton(text=f'🏢 {label}', callback_data=f'nav:bldg:{code}')]
        for label, code in _KNOWN_BUILDINGS
    ]
    rows.append([
        InlineKeyboardButton(text='← Назад', callback_data='navigation'),
        InlineKeyboardButton(text='🏠 Главное меню', callback_data='home'),
    ])
    await render_screen(
        callback,
        '🏢 Поиск корпуса\n\n'
        'Выбери площадку кнопкой ниже или напиши название корпуса / улицу '
        '(например: АВ, Н, Прянишникова, Большая Семёновская):',
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith('nav:bldg:'))
async def quick_building_lookup(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    query = (callback.data or '').split(':', 2)[-1]
    try:
        results = await find_building(query)
    except Exception:
        await render_screen(
            callback,
            '⚠️ Не удалось загрузить список корпусов.',
            reply_markup=back_keyboard('nav:by_building'),
        )
        return

    await state.clear()
    if not results:
        await render_screen(
            callback,
            f'По запросу «{query}» корпусов в базе пока нет.',
            reply_markup=back_keyboard('nav:by_building'),
        )
        return

    first_source = results[0].get('source')
    await render_screen(
        callback,
        _format_buildings_list(results),
        reply_markup=_result_keyboard(first_source, back_target='nav:by_building'),
    )


@router.message(NavigationState.waiting_building)
async def handle_building_query(message: Message, state: FSMContext) -> None:
    query = (message.text or '').strip()
    if not query:
        await message.answer(
            'Напиши код корпуса или часть адреса (например: ПК или Автозаводская):',
            reply_markup=back_keyboard('navigation'),
        )
        return

    try:
        results = await find_building(query)
    except Exception:
        await message.answer(
            '⚠️ Ошибка при обращении к базе данных.',
            reply_markup=back_keyboard('navigation'),
        )
        return

    if not results:
        await message.answer(
            f'🔎 Корпус по запросу «{query}» не найден.\n'
            'Попробуй ввести: АВ, ПР, ПК, А, В, Н или название улицы.',
            reply_markup=back_keyboard('nav:by_building'),
        )
        return

    await state.clear()
    await message.answer(
        _format_buildings_list(results),
        reply_markup=_result_keyboard(results[0].get('source'), back_target='nav:by_building'),
        disable_web_page_preview=True,
    )
