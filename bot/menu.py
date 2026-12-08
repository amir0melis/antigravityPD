"""Задача №3: главное меню, регистрация/смена учебной группы, помощь и контакты."""
import re

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from database.repository import get_group, save_group

router = Router()

_GROUP_RE = re.compile(r'^(?:DEMO|[0-9А-ЯЁA-Z]{2,5}-[0-9А-ЯЁA-Z]{2,6})$', re.IGNORECASE)

HELP_TEXT = (
    'ℹ️ Помощь и контакты\n\n'
    'Я помогаю студентам Московского Политеха быстро ориентироваться в учёбе:\n'
    '• 📅 Расписание — пары на сегодня, завтра и неделю (по твоей группе).\n'
    '• 📊 Мои баллы — учёт дисциплин, прогресс и расчёт баллов до зачёта.\n'
    '• 📄 Справки и ЛК — проверенные инструкции по услугам МФЦ и ссылка в ЛК.\n'
    '• 🧭 Навигация — поиск аудиторий, этажей и адресов учебных корпусов.\n'
    '• 💬 Задать вопрос — ответ ИИ-ассистента по проверенной базе знаний.\n\n'
    '📞 Полезные контакты вуза:\n'
    '• МФЦ для студентов: +7 (495) 223-05-23\n'
    '  (БС — ауд. В-207, АВ — ауд. 2315, ПК — ауд. ПК-213, ПР — ауд. 1311)\n'
    '• Личный кабинет: https://e.mospolytech.ru/\n'
    '• Техподдержка: https://help.mospolytech.ru/\n'
    '• Навигатор по кампусу «ПолиНа»: https://mpunav.ru/'
)


class MenuState(StatesGroup):
    waiting_group = State()


def home_keyboard(group: str | None = None) -> InlineKeyboardMarkup:
    group_label = f'👥 Группа: {group}' if group else '👥 Указать группу'
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text='📅 Расписание', callback_data='schedule'),
            InlineKeyboardButton(text='📊 Мои баллы', callback_data='academic'),
        ],
        [
            InlineKeyboardButton(text='📄 Справки и ЛК', callback_data='documents'),
            InlineKeyboardButton(text='🧭 Навигация', callback_data='navigation'),
        ],
        [InlineKeyboardButton(text='💬 Задать вопрос', callback_data='chat')],
        [
            InlineKeyboardButton(text=group_label, callback_data='change_group'),
            InlineKeyboardButton(text='ℹ️ Помощь / Контакты', callback_data='help'),
        ],
    ])


def back_keyboard(back_callback: str | None = None) -> InlineKeyboardMarkup:
    row = []
    if back_callback:
        row.append(InlineKeyboardButton(text='← Назад', callback_data=back_callback))
    row.append(InlineKeyboardButton(text='🏠 Главное меню', callback_data='home'))
    return InlineKeyboardMarkup(inline_keyboard=[row])


async def render_screen(
    target: Message | CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    prefer_edit: bool = True,
) -> None:
    """Единый помощник отрисовки экрана (редактирует сообщение по кнопке или шлёт новое)."""
    if isinstance(target, CallbackQuery):
        msg = target.message
        if isinstance(msg, Message):
            if prefer_edit:
                try:
                    await msg.edit_text(
                        text,
                        reply_markup=reply_markup,
                        disable_web_page_preview=True,
                    )
                    return
                except TelegramBadRequest as exc:
                    if 'message is not modified' in str(exc).lower():
                        return
            await msg.answer(text, reply_markup=reply_markup, disable_web_page_preview=True)
    elif isinstance(target, Message):
        await target.answer(text, reply_markup=reply_markup, disable_web_page_preview=True)


def _welcome_text(first_name: str | None, group: str | None) -> str:
    greeting = f'👋 Привет, {first_name}!' if first_name else '👋 Привет!'
    group_line = f'Твоя учебная группа: {group}.' if group else 'Учебная группа пока не указана.'
    return (
        f'{greeting}\n\n'
        'Я — твой Студенческий ассистент «Учёба без квеста».\n'
        'Помогу быстро узнать расписание, проверить баллы, найти аудиторию '
        'или получить инструкцию по справкам.\n\n'
        f'{group_line}\n'
        'Выбери нужный раздел ниже 👇'
    )


def _is_valid_group(raw: str) -> bool:
    return bool(_GROUP_RE.match(raw.strip()))


@router.message(CommandStart())
async def start(message: Message, state: FSMContext) -> None:
    await state.clear()
    user = message.from_user
    user_id = user.id if user else 0
    first_name = user.first_name if user else None

    try:
        group = await get_group(user_id) if user_id > 0 else None
    except Exception:
        group = None

    if not group and user_id > 0:
        await state.set_state(MenuState.waiting_group)
        greeting = f'👋 Привет, {first_name}!' if first_name else '👋 Привет!'
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text='Пропустить → Главное меню', callback_data='home')],
        ])
        await message.answer(
            f'{greeting}\n\n'
            'Я — твой Студенческий ассистент «Учёба без квеста».\n'
            'Для начала напиши номер своей учебной группы (например, 261-324 или DEMO), '
            'чтобы я запомнил её для расписания:',
            reply_markup=kb,
        )
        return

    await message.answer(
        _welcome_text(first_name, group),
        reply_markup=home_keyboard(group),
        disable_web_page_preview=True,
    )


@router.message(Command('menu'))
async def menu_cmd(message: Message, state: FSMContext) -> None:
    await state.clear()
    user = message.from_user
    group = await get_group(user.id) if user else None
    await message.answer(
        _welcome_text(user.first_name if user else None, group),
        reply_markup=home_keyboard(group),
        disable_web_page_preview=True,
    )


@router.message(Command('help'))
async def help_cmd(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(HELP_TEXT, reply_markup=back_keyboard(), disable_web_page_preview=True)


@router.callback_query(F.data == 'home')
async def home(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.clear()
    user = callback.from_user
    try:
        group = await get_group(user.id) if user else None
    except Exception:
        group = None
    await render_screen(
        callback,
        _welcome_text(user.first_name if user else None, group),
        reply_markup=home_keyboard(group),
    )


@router.callback_query(F.data == 'help')
async def show_help(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.clear()
    await render_screen(callback, HELP_TEXT, reply_markup=back_keyboard())


@router.callback_query(F.data == 'change_group')
async def ask_group(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    user = callback.from_user
    current = await get_group(user.id) if user else None
    await state.set_state(MenuState.waiting_group)
    current_note = f'Текущая группа: {current}.\n' if current else ''
    await render_screen(
        callback,
        f'👥 Смена учебной группы\n\n{current_note}'
        'Введи номер группы в формате 261-324 (или DEMO для демонстрационного расписания):',
        reply_markup=back_keyboard(),
    )


@router.message(MenuState.waiting_group)
async def process_group_input(message: Message, state: FSMContext) -> None:
    raw = (message.text or '').strip().upper()
    if not raw or not _is_valid_group(raw):
        await message.answer(
            '⚠️ Некорректный формат номера группы.\n'
            'Введи номер с дефисом, например: 261-324 (или DEMO для теста):',
            reply_markup=back_keyboard(),
        )
        return

    user = message.from_user
    if not user:
        return
    try:
        await save_group(user.id, raw)
    except Exception:
        await message.answer(
            '⚠️ Не удалось сохранить группу из-за ошибки базы данных. Попробуй ещё раз.',
            reply_markup=back_keyboard(),
        )
        return

    await state.clear()
    await message.answer(
        f'✅ Группа {raw} сохранена!\n\n{_welcome_text(user.first_name, raw)}',
        reply_markup=home_keyboard(raw),
        disable_web_page_preview=True,
    )
