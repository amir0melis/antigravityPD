"""Задача №5 (часть 1): интерфейс учёта дисциплин, баллов, сводки и прогресса."""
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.menu import back_keyboard, render_screen
from services.academic_service import (
    calculate_points,
    get_academic_summary,
    get_student_points,
    update_points,
)

router = Router()

DEFAULT_REQUIRED_POINTS = 60
DEFAULT_MAX_POINTS = 100
ABSOLUTE_MAX_POINTS = 1000

PASSING_NOTE = (
    'Балльный порог сам по себе не гарантирует зачёт: учитываются также '
    'обязательные задания и требования рабочей программы дисциплины.'
)


class AcademicState(StatesGroup):
    waiting_subject = State()
    waiting_points = State()
    waiting_quick_calc = State()


def _clean_num(value: float) -> int | float:
    rounded = round(float(value), 2)
    return int(rounded) if rounded.is_integer() else rounded


def _progress_bar(current: float, maximum: float, width: int = 10) -> str:
    if maximum <= 0:
        return '░' * width
    ratio = max(0.0, min(1.0, float(current) / float(maximum)))
    filled = round(ratio * width)
    return '█' * filled + '░' * (width - filled)


def _academic_keyboard(has_subjects: bool, detailed: bool = False) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text='➕ Добавить / изменить дисциплину', callback_data='acad:add')],
    ]
    if has_subjects:
        toggle_btn = (
            InlineKeyboardButton(text='🔼 Скрыть детали', callback_data='acad:summary')
            if detailed
            else InlineKeyboardButton(text='📋 Подробнее по порогам', callback_data='acad:details')
        )
        rows.append([
            toggle_btn,
            InlineKeyboardButton(text='✏️ Обновить баллы', callback_data='acad:edit_list'),
        ])
    rows.append([InlineKeyboardButton(text='🧮 Быстрый калькулятор баллов', callback_data='acad:calc')])
    rows.append([InlineKeyboardButton(text='🏠 Главное меню', callback_data='home')])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _format_summary_screen(items: list[dict], summary: dict, detailed: bool = False) -> str:
    if not items:
        return (
            '📊 Мои баллы за семестр\n\n'
            'У тебя пока не добавлено ни одной дисциплины.\n'
            'Нажми «➕ Добавить / изменить дисциплину», чтобы сохранить баллы и '
            'увидеть полоску прогресса и остаток до порога зачёта.'
        )

    lines = ['📊 Твои баллы за семестр\n']
    total_missing = 0.0
    for item in items:
        cur = _clean_num(item['current_points'])
        req = _clean_num(item['required_points'])
        mx = _clean_num(item['max_points'])
        calc = calculate_points(float(cur), float(req))
        missing = _clean_num(calc['missing'])
        total_missing += float(missing)
        pct = round((float(cur) / float(mx)) * 100, 1) if mx > 0 else 0.0
        bar = _progress_bar(float(cur), float(mx))
        status = '✅ порог набран' if float(cur) >= float(req) else f'⏳ до порога ещё {missing}'
        lines.append(f'📘 {item["subject"]}: {cur} / {mx}\n{bar} {pct}% ({status})')
        if detailed:
            lines.append(f'   Порог зачёта: {req} из {mx} баллов')

    tot_pts = _clean_num(summary.get('total_points', 0))
    tot_max = _clean_num(summary.get('total_maximum', 0))
    tot_subj = summary.get('total_subjects', len(items))
    done_subj = summary.get('completed_subjects', 0)
    avg_pct = summary.get('progress', 0)

    lines.append(
        f'\nИтого: {tot_pts} из {tot_max} ({avg_pct}%)\n'
        f'Порог достигнут: {done_subj} из {tot_subj} дисц.'
    )
    if total_missing > 0:
        lines.append(f'Суммарно до порогов не хватает: {_clean_num(total_missing)} балл.')
    lines.append(f'\nℹ️ {PASSING_NOTE}')
    return '\n'.join(lines)


def _parse_points_input(raw: str) -> tuple[int | float, int | float, int | float]:
    cleaned = raw.replace(',', '.').replace(';', ' ').replace('/', ' ')
    parts = [p for p in cleaned.split() if p]
    if not parts or len(parts) > 3:
        raise ValueError('Введи от одного до трёх чисел: баллы [порог] [максимум]')
    nums = [float(p) for p in parts]
    current = nums[0]
    required = nums[1] if len(nums) >= 2 else float(DEFAULT_REQUIRED_POINTS)
    maximum = nums[2] if len(nums) == 3 else max(float(DEFAULT_MAX_POINTS), required)
    if maximum > ABSOLUTE_MAX_POINTS:
        raise ValueError(f'Максимум не может превышать {ABSOLUTE_MAX_POINTS}')
    return _clean_num(current), _clean_num(required), _clean_num(maximum)


async def _show_academic_home(callback: CallbackQuery, state: FSMContext, detailed: bool = False) -> None:
    await state.clear()
    user = callback.from_user
    if not user:
        return
    try:
        items = await get_student_points(user.id)
        summary = await get_academic_summary(user.id)
    except Exception:
        await render_screen(
            callback,
            '⚠️ Не удалось загрузить данные об успеваемости. Попробуй позже.',
            reply_markup=back_keyboard(),
        )
        return

    text = _format_summary_screen(items, summary, detailed=detailed)
    kb = _academic_keyboard(has_subjects=bool(items), detailed=detailed)
    await render_screen(callback, text, reply_markup=kb)


@router.callback_query(F.data == 'academic')
async def show_section(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await _show_academic_home(callback, state, detailed=False)


@router.callback_query(F.data == 'acad:summary')
async def show_summary_compact(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await _show_academic_home(callback, state, detailed=False)


@router.callback_query(F.data == 'acad:details')
async def show_summary_detailed(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await _show_academic_home(callback, state, detailed=True)


@router.callback_query(F.data == 'acad:add')
async def start_add_subject(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.set_state(AcademicState.waiting_subject)
    await render_screen(
        callback,
        '➕ Добавление или изменение дисциплины\n\n'
        'Шаг 1 из 2: напиши название дисциплины (например: Математика или Программирование):',
        reply_markup=back_keyboard('academic'),
    )


@router.callback_query(F.data == 'acad:edit_list')
async def pick_existing_subject(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    user = callback.from_user
    if not user:
        return
    items = await get_student_points(user.id)
    if not items:
        await _show_academic_home(callback, state, detailed=False)
        return

    await state.update_data(existing_subjects=[it['subject'] for it in items])
    rows = [
        [InlineKeyboardButton(
            text=f'📘 {it["subject"]} ({_clean_num(it["current_points"])}/{_clean_num(it["max_points"])})',
            callback_data=f'acad:pick:{idx}',
        )]
        for idx, it in enumerate(items)
    ]
    rows.append([
        InlineKeyboardButton(text='← Назад', callback_data='academic'),
        InlineKeyboardButton(text='🏠 Главное меню', callback_data='home'),
    ])
    await render_screen(
        callback,
        '✏️ Выбери дисциплину, чтобы обновить её баллы:',
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith('acad:pick:'))
async def edit_picked_subject(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    data = await state.get_data()
    subjects = data.get('existing_subjects') or []
    try:
        idx = int((callback.data or 'acad:pick:0').split(':')[-1])
    except ValueError:
        idx = -1

    if idx < 0 or idx >= len(subjects):
        await _show_academic_home(callback, state)
        return

    chosen = subjects[idx]
    await state.update_data(subject=chosen)
    await state.set_state(AcademicState.waiting_points)
    await render_screen(
        callback,
        f'✏️ Дисциплина: {chosen}\n\n'
        'Введи текущие баллы (по умолчанию порог 60 из 100) или три числа через пробел:\n'
        '• 42  (42 балла, порог 60, макс. 100)\n'
        '• 42 60 100  (баллы, порог, максимум)',
        reply_markup=back_keyboard('academic'),
    )


@router.message(AcademicState.waiting_subject)
async def receive_subject_name(message: Message, state: FSMContext) -> None:
    subject = ' '.join((message.text or '').strip().split())
    if not subject or len(subject) > 120:
        await message.answer(
            '⚠️ Введи корректное название дисциплины (до 120 символов):',
            reply_markup=back_keyboard('academic'),
        )
        return

    await state.update_data(subject=subject)
    await state.set_state(AcademicState.waiting_points)
    await message.answer(
        f'📘 Дисциплина: {subject}\n\n'
        'Шаг 2 из 2: введи набранные баллы (по умолчанию порог 60, максимум 100) '
        'или укажи свои порог и максимум через пробел:\n'
        '• 42\n'
        '• 42 60\n'
        '• 42 60 100',
        reply_markup=back_keyboard('academic'),
    )


@router.message(AcademicState.waiting_points)
async def receive_subject_points(message: Message, state: FSMContext) -> None:
    raw = (message.text or '').strip()
    data = await state.get_data()
    subject = data.get('subject')
    user = message.from_user
    if not subject or not user:
        await state.clear()
        await message.answer('Сессия ввода завершена. Открой раздел заново.', reply_markup=back_keyboard('academic'))
        return

    try:
        current, required, maximum = _parse_points_input(raw)
        await update_points(user.id, subject, current, required, maximum)
        calc = calculate_points(float(current), float(required))
    except ValueError as exc:
        await message.answer(
            f'⚠️ {exc}.\n'
            'Попробуй ещё раз (например: 42 или 42 60 100):',
            reply_markup=back_keyboard('academic'),
        )
        return
    except Exception:
        await message.answer(
            '⚠️ Ошибка сохранения в базу данных. Попробуй позже.',
            reply_markup=back_keyboard('academic'),
        )
        return

    await state.clear()
    bar = _progress_bar(float(current), float(maximum))
    pct = round((float(current) / float(maximum)) * 100, 1) if maximum > 0 else 0.0
    missing = _clean_num(calc['missing'])
    verdict = (
        '✅ Балльный порог достигнут!'
        if float(current) >= float(required)
        else f'⏳ До порога ({required}) не хватает: {missing} балл.'
    )

    summary = await get_academic_summary(user.id)
    await message.answer(
        f'💾 Сохранено: {subject}\n'
        f'Баллы: {current} из {maximum} ({pct}%)\n'
        f'{bar}\n'
        f'{verdict}\n\n'
        f'ℹ️ {PASSING_NOTE}',
        reply_markup=_academic_keyboard(has_subjects=bool(summary.get('total_subjects'))),
    )


@router.callback_query(F.data == 'acad:calc')
async def prompt_quick_calculator(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.set_state(AcademicState.waiting_quick_calc)
    await render_screen(
        callback,
        '🧮 Быстрый калькулятор баллов (без сохранения)\n\n'
        'Введи текущие баллы и порог через пробел (например: 42 60):',
        reply_markup=back_keyboard('academic'),
    )


@router.message(AcademicState.waiting_quick_calc)
async def handle_quick_calculator(message: Message, state: FSMContext) -> None:
    raw = (message.text or '').strip()
    try:
        current, required, _ = _parse_points_input(raw)
        calc = calculate_points(float(current), float(required))
    except ValueError as exc:
        await message.answer(
            f'⚠️ {exc}.\nВведи два числа через пробел, например: 42 60',
            reply_markup=back_keyboard('academic'),
        )
        return

    await state.clear()
    missing = _clean_num(calc['missing'])
    verdict = (
        '✅ Порог уже набран.'
        if float(current) >= float(required)
        else f'⏳ До порога не хватает: {missing} балл.'
    )
    await message.answer(
        f'🧮 Расчёт: {current} баллов при пороге {required}\n'
        f'{verdict}\n\n'
        f'ℹ️ {PASSING_NOTE}',
        reply_markup=back_keyboard('academic'),
    )
