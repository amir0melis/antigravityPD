"""Сквозные модульные и интеграционные тесты всех задач проекта (№1–№10 + интерфейс)."""
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiogram import Dispatcher

from ai import knowledge as kb
from ai import llm
from bot import academic as bot_academic
from bot import chat as bot_chat
from bot import documents as bot_documents
from bot import menu as bot_menu
from bot import navigation as bot_navigation
from bot import schedule as bot_schedule
from database import database as db
from database import repository as repo
from services import academic_service as acad_svc
from services import navigation_service as nav_svc
from services import schedule_service as sched_svc


class TempDbTestCase(unittest.IsolatedAsyncioTestCase):
    """Базовый класс тестов с изолированной временной копией template.sqlite3."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.test_db = Path(self._tmp.name) / 'test_app.sqlite3'
        self._db_patch = patch.object(db, 'DB_PATH', self.test_db)
        self._db_patch.start()
        db.init_db()

    def tearDown(self) -> None:
        self._db_patch.stop()
        self._tmp.cleanup()


class Task01And02DatabaseTests(TempDbTestCase):
    async def test_init_db_copies_template_and_does_not_overwrite(self):
        self.assertTrue(self.test_db.exists())
        await repo.save_group(100500, '261-324')
        # Повторный вызов init_db() не должен затирать сохранённую группу.
        db.init_db()
        self.assertEqual(await repo.get_group(100500), '261-324')

    async def test_init_db_falls_back_to_schema_when_template_missing(self):
        empty_target = Path(self._tmp.name) / 'from_schema.sqlite3'
        with patch.object(db, 'TEMPLATE_PATH', Path(self._tmp.name) / 'nonexistent.sqlite3'):
            db.init_db(empty_target)
        self.assertTrue(empty_target.exists())
        with db.get_connection(empty_target) as conn:
            tables = {
                r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
        self.assertTrue({'users', 'schedule', 'knowledge', 'rooms', 'academic'} <= tables)

    async def test_group_save_update_and_validation(self):
        self.assertIsNone(await repo.get_group(777))
        await repo.save_group(777, '241-321')
        self.assertEqual(await repo.get_group(777), '241-321')
        await repo.save_group(777, '261-324')
        self.assertEqual(await repo.get_group(777), '261-324')
        with self.assertRaises(ValueError):
            await repo.save_group(-1, '261-324')
        with self.assertRaises(ValueError):
            await repo.save_group(777, '   ')

    async def test_knowledge_and_rooms_populated_per_requirements(self):
        rooms = await repo.get_rooms()
        self.assertGreaterEqual(len(rooms), 15)
        for cat in ('schedule', 'academic', 'documents', 'navigation'):
            items = await repo.get_knowledge(cat)
            self.assertGreaterEqual(len(items), 10, f'В категории {cat} меньше 10 вопросов')

    async def test_save_and_get_points_without_duplicates_and_fk_safe(self):
        # Пользователя 999111 ещё нет в users — save_points обязан создать запись без ошибки FK.
        await repo.save_points(999111, 'Математика', 42, 60, 100)
        await repo.save_points(999111, 'математика', 75, 60, 100)
        pts = await repo.get_points(999111)
        self.assertEqual(len(pts), 1)
        self.assertEqual(pts[0]['current_points'], 75)
        with self.assertRaises(ValueError):
            await repo.save_points(999111, 'Математика', 120, 60, 100)
        with self.assertRaises(ValueError):
            await repo.save_points(999111, 'Математика', -5, 60, 100)

    async def test_real_rooms_work_with_task_11_navigation(self):
        res_1307 = await nav_svc.find_room('1307')
        self.assertEqual({r['building'] for r in res_1307}, {'АВ', 'ПР'})
        res_v207 = await nav_svc.find_room('в 207')
        self.assertEqual(len(res_v207), 1)
        self.assertEqual(res_v207[0]['address'], 'Большая Семёновская, 38')


class Task07And08AiTests(TempDbTestCase):
    async def test_search_knowledge_finds_relevant_and_rejects_offtopic(self):
        docs = await kb.search_knowledge('Как заказать справку об обучении?', category='documents')
        self.assertGreaterEqual(len(docs), 1)
        self.assertLessEqual(len(docs), 3)
        self.assertTrue(docs[0]['source'])

        med = await kb.search_knowledge('где врач или медпункт')
        self.assertTrue(any('А-107' in r['answer'] for r in med))

        # На посторонний вопрос должен возвращаться пустой список [], а не случайная запись.
        self.assertEqual(await kb.search_knowledge('рецепт борща с чесноком и пампушками'), [])
        self.assertEqual(await kb.search_knowledge('курс биткоина к доллару завтра'), [])
        self.assertEqual(await kb.search_knowledge('   '), [])

    async def test_generate_answer_skips_ollama_when_no_knowledge(self):
        with patch.object(llm, '_query_ollama', AsyncMock()) as mock_ollama:
            reply = await llm.generate_answer('рецепт пиццы пепперони в духовке')
        mock_ollama.assert_not_awaited()
        self.assertIn('нет ответа', reply.lower())

    async def test_generate_answer_uses_ollama_and_appends_sources(self):
        fake_response = MagicMock()
        fake_response.status_code = 200
        fake_response.json.return_value = {
            'response': '<think>скрытые мысли</think>Медпункт находится на Б. Семёновской, 38, ауд. А-107.'
        }
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value.post = AsyncMock(return_value=fake_response)

        with patch('ai.llm.httpx.AsyncClient', return_value=mock_client):
            reply = await llm.generate_answer('Где находится медпункт?')

        self.assertNotIn('<think>', reply)
        self.assertIn('А-107', reply)
        self.assertIn('Источники:', reply)
        self.assertIn('mospolytech.ru', reply)

    async def test_generate_answer_falls_back_gracefully_when_ollama_down(self):
        with patch.object(llm, '_query_ollama', AsyncMock(return_value=None)):
            reply = await llm.generate_answer('Где находится медпункт?')
        self.assertIn('А-107', reply)
        self.assertIn('Источники:', reply)


class Task09ScheduleTests(TempDbTestCase):
    async def test_demo_schedule_works_offline_by_iso_date(self):
        # 2026-12-07 — понедельник.
        lessons = await sched_svc.get_schedule('DEMO', '2026-12-07')
        self.assertGreaterEqual(len(lessons), 1)
        self.assertTrue(lessons[0]['is_demo'])

    async def test_refresh_schedule_parses_api_and_preserves_old_data_on_error(self):
        sample_payload = {
            'status': 'ok',
            'group': {'title': '261-324', 'dateFrom': '2026-09-14', 'dateTo': '2027-01-10'},
            'grid': {
                '1': {
                    '1': [{
                        'sbj': 'Линейная алгебра',
                        'type': 'Лекция',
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
        with patch.object(sched_svc, '_fetch_remote_payload', AsyncMock(return_value=sample_payload)):
            ok = await sched_svc.refresh_schedule('261-324', anchor_date=date(2026, 12, 7))
        self.assertTrue(ok)

        monday_lessons = await sched_svc.get_schedule('261-324', '2026-12-07')
        self.assertEqual(len(monday_lessons), 1)
        self.assertIn('Линейная алгебра', monday_lessons[0]['subject'])
        self.assertEqual(monday_lessons[0]['room'], 'Пр1311')

        # При сбое обновления старые данные не должны стираться!
        with patch.object(sched_svc, '_fetch_remote_payload', AsyncMock(return_value=None)):
            ok_after_fail = await sched_svc.refresh_schedule('261-324', anchor_date=date(2026, 12, 7))
        self.assertFalse(ok_after_fail)
        still_there = await sched_svc.get_schedule('261-324', '2026-12-07')
        self.assertEqual(len(still_there), 1)


class Task10AcademicTests(TempDbTestCase):
    async def test_calculate_points_42_of_60_and_validation(self):
        res = acad_svc.calculate_points(42, 60)
        self.assertEqual(res['missing'], 18)
        self.assertFalse(res['threshold_reached'])
        self.assertFalse(res['guaranteed_pass'])

        passed = acad_svc.calculate_points(75, 60)
        self.assertEqual(passed['missing'], 0)
        self.assertTrue(passed['threshold_reached'])
        # Балльный порог сам по себе не гарантирует зачёт!
        self.assertFalse(passed['guaranteed_pass'])

        for bad_args in ((-1, 60), (40, -10), (120, 60, 100), (50, 110, 100), (True, 60)):
            with self.assertRaises(ValueError):
                acad_svc.calculate_points(*bad_args)

    async def test_update_get_and_summary_flow(self):
        uid = 555777
        await acad_svc.update_points(uid, 'Математика', 42, 60, 100)
        await acad_svc.update_points(uid, 'Информатика', 88, 60, 100)
        summary = await acad_svc.get_academic_summary(uid)
        self.assertEqual(summary['subjects_count'], 2)
        self.assertEqual(summary['reached_count'], 1)
        self.assertEqual(summary['total_current'], 130)
        self.assertEqual(summary['total_missing'], 18)


class BotHandlersSmokeTests(TempDbTestCase):
    async def test_all_routers_attach_and_key_handlers_execute(self):
        dp = Dispatcher()
        dp.include_routers(
            bot_menu.router,
            bot_schedule.router,
            bot_academic.router,
            bot_documents.router,
            bot_navigation.router,
            bot_chat.router,
        )
        self.assertEqual(len(dp.sub_routers), 6)

        # Проверяем, что ни один роутер не вешает «жадный» перехватчик всех текстовых сообщений без FSM-состояния.
        for r in (bot_academic.router, bot_documents.router, bot_navigation.router, bot_chat.router):
            for handler in r.message.handlers:
                self.assertTrue(
                    len(handler.filters) > 0,
                    f'Роутер {r} содержит message-хендлер без фильтра состояния/команды!',
                )

        # Проверяем команду /start для нового пользователя -> запрос группы.
        state = MagicMock()
        state.clear = AsyncMock()
        state.set_state = AsyncMock()
        state.get_data = AsyncMock(return_value={})
        state.update_data = AsyncMock()

        msg = MagicMock()
        msg.from_user = MagicMock(id=321654, first_name='Амир')
        msg.text = 'DEMO'
        msg.answer = AsyncMock()
        msg.edit_text = AsyncMock()

        await bot_menu.start(msg, state)
        state.set_state.assert_awaited_with(bot_menu.MenuState.waiting_group)

        # Сохранение группы DEMO и вызов раздела расписания.
        await bot_menu.process_group_input(msg, state)
        self.assertEqual(await repo.get_group(321654), 'DEMO')


if __name__ == '__main__':
    unittest.main()
