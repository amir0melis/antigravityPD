"""Задача №6: диалог со студенческим ИИ-ассистентом (FSM без перехвата чужих разделов)."""
from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ai.llm import generate_answer
from bot.menu import render_screen

router = Router()


class ChatState(StatesGroup):
    chatting = State()


def chat_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='🏠 Выйти в главное меню', callback_data='home')],
    ])


@router.callback_query(F.data == 'chat')
async def show_section(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.set_state(ChatState.chatting)
    await render_screen(
        callback,
        '💬 Диалог со Студенческим ассистентом\n\n'
        'Напиши свой вопрос свободным текстом — например:\n'
        '• «Как заказать справку об обучении?»\n'
        '• «Где находится медпункт?»\n'
        '• «Как добраться до корпуса на Автозаводской?»\n'
        '• «Где поесть или разогреть еду?»\n\n'
        'Я отвечу по проверенной базе знаний и приложу официальные источники.\n'
        'Чтобы выйти из режима диалога, нажми кнопку ниже.',
        reply_markup=chat_keyboard(),
    )


@router.message(ChatState.chatting)
async def handle_user_question(message: Message, state: FSMContext) -> None:
    question = (message.text or '').strip()
    if not question:
        await message.answer(
            'Пожалуйста, отправь вопрос обычным текстовым сообщением.',
            reply_markup=chat_keyboard(),
        )
        return

    wait_msg = await message.answer('⏳ Ищу проверенную информацию и формирую ответ…')
    try:
        answer = await generate_answer(question)
    except Exception:
        answer = (
            '⚠️ Произошла ошибка при обращении к модулю ассистента.\n'
            'Попробуй задать вопрос ещё раз через минуту или вернись в главное меню.'
        )

    if len(answer) > 4000:
        answer = answer[:3990] + '\n…'

    try:
        await wait_msg.edit_text(
            answer,
            reply_markup=chat_keyboard(),
            disable_web_page_preview=True,
        )
    except TelegramBadRequest:
        await message.answer(
            answer,
            reply_markup=chat_keyboard(),
            disable_web_page_preview=True,
        )
