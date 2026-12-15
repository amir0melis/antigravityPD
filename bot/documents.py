"""Задача №5 (часть 2): интерфейс справок и студенческих услуг (через базу знаний)."""
import re

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ai.knowledge import search_knowledge
from bot.menu import back_keyboard, render_screen

router = Router()

LK_URL = 'https://e.mospolytech.ru/'
MFC_URL = 'https://mospolytech.ru/obuchauschimsya/uslugi-mnogofunkcionalnogo-centra/'

DOCUMENT_SERVICES: tuple[tuple[str, str], ...] = (
    ('🪖 Отсрочка от армии (форма 4 / 10)', 'Как получить отсрочку от армии, если поступил из другого региона и переехал в общежитие?'),
    ('💳 Стипендия (в т.ч. на платном)', 'Можно ли получать стипендию, если учишься на платной основе?'),
    ('🤝 Материальная помощь', 'Как получить материальную помощь от университета, если возникли серьёзные финансовые трудности?'),
    ('🪪 Смена паспортных данных', 'Как изменить паспортные данные, если получил новый паспорт уже после поступления?'),
    ('📝 Характеристика для работодателя', 'Как получить характеристику из университета для работодателя или другой организации?'),
    ('🏠 Общежитие и академ. отпуск', 'Можно ли остаться в общежитии, если оформляешь академический отпуск?'),
    ('🔄 Переселение в другое общежитие', 'Можно ли переселиться в другое общежитие, если не устраивают условия проживания?'),
    ('⚠️ Не работает ЛК или LMS в дедлайн', 'Что делать, если личный кабинет или LMS не работают в последний день подачи важного заявления или сдачи задания?'),
    ('📬 Услуги нет в личном кабинете', 'Куда подавать заявление, если нужной административной услуги нет в личном кабинете?'),
)

_URL_RE = re.compile(r'https?://[^\s;]+')


class DocumentsState(StatesGroup):
    waiting_query = State()


def documents_menu_keyboard() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text=label, callback_data=f'doc:svc:{idx}')]
        for idx, (label, _) in enumerate(DOCUMENT_SERVICES)
    ]
    rows.append([InlineKeyboardButton(text='🔎 Найти услугу по тексту', callback_data='doc:search')])
    rows.append([
        InlineKeyboardButton(text='🌐 Личный кабинет ↗', url=LK_URL),
        InlineKeyboardButton(text='🏛 Каталог МФЦ ↗', url=MFC_URL),
    ])
    rows.append([InlineKeyboardButton(text='🏠 Главное меню', callback_data='home')])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _extract_urls(source: object) -> list[str]:
    if not isinstance(source, str):
        return []
    found: list[str] = []
    for raw in _URL_RE.findall(source):
        clean = raw.rstrip('.,)')
        if clean not in found:
            found.append(clean)
    return found


def _instruction_keyboard(source: object) -> InlineKeyboardMarkup:
    urls = _extract_urls(source)
    primary_url = urls[0] if urls else LK_URL
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text='🌐 Перейти на официальный ресурс ↗', url=primary_url)],
    ]
    if primary_url != LK_URL:
        rows.append([InlineKeyboardButton(text='👤 Открыть личный кабинет ↗', url=LK_URL)])
    rows.append([
        InlineKeyboardButton(text='← К списку справок', callback_data='documents'),
        InlineKeyboardButton(text='🏠 Главное меню', callback_data='home'),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _format_document_entry(entry: dict) -> str:
    question = entry.get('question') or 'Инструкция'
    answer = entry.get('answer') or ''
    source = entry.get('source') or MFC_URL
    demo_note = '\n\n⚠️ Демонстрационная запись.' if entry.get('is_demo') else ''
    return (
        f'📄 {question}\n\n'
        f'{answer}{demo_note}\n\n'
        f'🔗 Источник: {source}'
    )


@router.callback_query(F.data == 'documents')
async def show_section(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.clear()
    await render_screen(
        callback,
        '📄 Справки, заявления и личный кабинет\n\n'
        'Выбери нужную услугу, чтобы получить проверенную инструкцию и ссылку '
        'на официальный сервис вуза (бот не собирает паспортные и персональные данные):',
        reply_markup=documents_menu_keyboard(),
    )


@router.callback_query(F.data.startswith('doc:svc:'))
async def show_service_instruction(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.clear()
    try:
        idx = int((callback.data or 'doc:svc:0').split(':')[-1])
    except ValueError:
        idx = -1

    if idx < 0 or idx >= len(DOCUMENT_SERVICES):
        await render_screen(callback, 'Услуга не найдена.', reply_markup=documents_menu_keyboard())
        return

    _, query = DOCUMENT_SERVICES[idx]
    try:
        results = await search_knowledge(query, category='documents')
    except Exception:
        await render_screen(
            callback,
            '⚠️ Не удалось загрузить инструкцию из базы знаний. Попробуй позже.',
            reply_markup=back_keyboard('documents'),
        )
        return

    if not results:
        await render_screen(
            callback,
            'Инструкция по выбранной услуге пока не добавлена в базу знаний.\n'
            f'Проверь каталог услуг МФЦ: {MFC_URL}',
            reply_markup=_instruction_keyboard(MFC_URL),
        )
        return

    best = results[0]
    await render_screen(
        callback,
        _format_document_entry(best),
        reply_markup=_instruction_keyboard(best.get('source')),
    )


@router.callback_query(F.data == 'doc:search')
async def prompt_document_search(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.set_state(DocumentsState.waiting_query)
    await render_screen(
        callback,
        '🔎 Поиск по справкам и документам\n\n'
        'Напиши, какая справка или заявление тебе нужны '
        '(например: «отсрочка от армии», «материальная помощь», «МФЦ забрать справку»):',
        reply_markup=back_keyboard('documents'),
    )


@router.message(DocumentsState.waiting_query)
async def handle_document_search(message: Message, state: FSMContext) -> None:
    query = (message.text or '').strip()
    if not query:
        await message.answer(
            'Напиши название справки или услуги текстом:',
            reply_markup=back_keyboard('documents'),
        )
        return

    try:
        results = await search_knowledge(query, category='documents')
        if not results:
            results = await search_knowledge(query)
    except Exception:
        await message.answer(
            '⚠️ Ошибка при поиске в базе знаний. Попробуй позже.',
            reply_markup=back_keyboard('documents'),
        )
        return

    if not results:
        await message.answer(
            f'По запросу «{query}» готовой инструкции в базе знаний не найдено.\n'
            f'Попробуй выбрать услугу из списка или открой каталог МФЦ: {MFC_URL}',
            reply_markup=_instruction_keyboard(MFC_URL),
            disable_web_page_preview=True,
        )
        return

    await state.clear()
    best = results[0]
    await message.answer(
        _format_document_entry(best),
        reply_markup=_instruction_keyboard(best.get('source')),
        disable_web_page_preview=True,
    )
