"""Интеграционные тесты задач №3, №4, №5, №6 и №9 поверх готовых модулей команды."""
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiogram import Dispatcher

from ai import llm
from bot import academic as bot_academic
from bot import chat as bot_chat
from bot import documents as bot_documents
from bot import menu as bot_menu
from bot import navigation as bot_navigation
from bot import schedule as bot_schedule
from database import database, repository
from services import schedule_service as sched_svc


class TempDbIntegrationCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / 'app.sqlite3'
        self._patcher = patch.object(database, 'DB_PATH', self.db_path)
        self._patcher.start()
        database.init_db(self.db_path)

    def tearDown(self) -> None:
        self._patcher.stop()
        self._tmp.cleanup()


class ScheduleServiceTests(TempDbIntegrationCase):
    async def test_refresh_and_get_schedule_with_non_destructive_fallback(self):
        payload = {
            'status': 'ok',
            'group': {'title': '261-324', 'dateFrom': '2026-09-14', 'dateTo': '2027-01-10'},
            'grid': {
                '1': {
                    '1': [{
                        'sbj': 'Линейная алгебра',
                        'type': 'Практика',
                        'teacher': 'Иванов И. И.',
                        'df': '2026-09-01',
                        'dt': '2027-01-10',
                        'shortRooms': ['Пр1311'],
                        'location': 'Прянишникова',
                        'week': '',
                    }],
                },
            },
        }
        with patch.object(sched_svc, '_fetch_remote_payload', AsyncMock(return_value=payload)):
            self.assertTrue(await sched_svc.refresh_schedule('261-324', anchor_date=date(2026, 12, 7)))

        lessons = await sched_svc.get_schedule('261-324', '2026-12-07')
        self.assertEqual(len(lessons), 1)
        self.assertIn('Линейная алгебра', lessons[0]['subject'])
        self.assertEqual(lessons[0]['room'], 'Пр1311')

        # При ошибке сети старое расписание не стирается.
        with patch.object(sched_svc, '_fetch_remote_payload', AsyncMock(return_value=None)):
            self.assertFalse(await sched_svc.refresh_schedule('261-324', anchor_date=date(2026, 12, 7)))
        self.assertEqual(len(await sched_svc.get_schedule('261-324', '2026-12-07')), 1)


class BotModulesIntegrationTests(TempDbIntegrationCase):
    def _mock_state(self, data: dict | None = None) -> MagicMock:
        st = MagicMock()
        st.clear = AsyncMock()
        st.set_state = AsyncMock()
        st.update_data = AsyncMock()
        st.get_data = AsyncMock(return_value=data or {})
        return st

    def _mock_msg(self, text: str = '', user_id: int = 12345) -> MagicMock:
        msg = MagicMock()
        msg.from_user = MagicMock(id=user_id, first_name='Амир')
        msg.text = text
        msg.answer = AsyncMock()
        msg.edit_text = AsyncMock()
        return msg

    async def test_routers_attach_without_greedy_handlers(self):
        dp = Dispatcher()
        dp.include_routers(
            bot_menu.router,
            bot_schedule.router,
            bot_academic.router,
            bot_documents.router,
            bot_navigation.router,
            bot_chat.router,
        )
        for r in (bot_academic.router, bot_documents.router, bot_navigation.router, bot_chat.router):
            for h in r.message.handlers:
                self.assertTrue(len(h.filters) > 0)

    async def test_menu_saves_group(self):
        state = self._mock_state()
        msg = self._mock_msg('261-324', user_id=777001)
        await bot_menu.start(msg, state)
        state.set_state.assert_awaited_with(bot_menu.MenuState.waiting_group)
        await bot_menu.process_group_input(msg, state)
        self.assertEqual(await repository.get_group(777001), '261-324')

    async def test_academic_ui_works_with_teammate_10_service(self):
        state = self._mock_state({'subject': 'Математика'})
        msg = self._mock_msg('42 60 100', user_id=777002)
        await bot_academic.receive_subject_points(msg, state)
        reply_text = msg.answer.await_args.args[0]
        self.assertIn('Математика', reply_text)
        self.assertIn('18', reply_text)

        items = await repository.get_points(777002)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['current_points'], 42)

    async def test_documents_buttons_all_resolve_in_teammate_8_search(self):
        for idx, (label, query) in enumerate(bot_documents.DOCUMENT_SERVICES):
            with self.subTest(idx=idx, label=label):
                found = await bot_documents.search_knowledge(query, category='documents')
                self.assertTrue(found, f'Кнопка «{label}» не нашла запись в БД')

    async def test_chat_falls_back_to_kb_when_ollama_unavailable(self):
        with patch.object(llm, '_ask_ollama', AsyncMock(side_effect=llm.httpx.ConnectError('down'))):
            reply = await bot_chat._answer_with_kb_fallback('Где находится медпункт университета?')
        self.assertIn('А-107', reply)
        self.assertIn('Источники:', reply)


if __name__ == '__main__':
    unittest.main()
