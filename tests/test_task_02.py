"""Тесты задачи №2: database/database.py и database/repository.py.

Каждый тест работает с временной копией data/template.sqlite3, рабочая
data/app.sqlite3 не создаётся и не меняется. Группы, ID и баллы ниже —
тестовые данные, а не реальные.

Запуск из корня проекта:
    python -m unittest tests.test_task_02 -v
"""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import closing

from database import database, repository


class TempDbTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / 'app.sqlite3'
        self.patcher = patch.object(database, 'DB_PATH', self.db_path)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()


class InitDbTests(TempDbTestCase):
    def test_copies_template_when_missing(self):
        database.init_db(self.db_path)
        self.assertTrue(self.db_path.exists())
        self.assertEqual(self.db_path.read_bytes(), database.TEMPLATE_PATH.read_bytes())

    def test_does_not_overwrite_existing_db(self):
        database.init_db(self.db_path)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute("insert into users (telegram_id, group_number) values (1, 'ТЕСТ')")
        database.init_db(self.db_path)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            count = conn.execute('select count(*) from users').fetchone()[0]
        self.assertEqual(count, 1)

    def test_falls_back_to_schema_without_template(self):
        with patch.object(database, 'TEMPLATE_PATH', Path(self.tmp.name) / 'нет.sqlite3'):
            database.init_db(self.db_path)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            tables = {r[0] for r in conn.execute("select name from sqlite_master where type = 'table'")}
        self.assertTrue({'users', 'schedule', 'knowledge', 'rooms', 'academic'} <= tables)


class GroupTests(TempDbTestCase):
    async def test_unknown_user_has_no_group(self):
        self.assertIsNone(await repository.get_group(111))

    async def test_save_and_update_group(self):
        await repository.save_group(111, ' 261-324 ')
        self.assertEqual(await repository.get_group(111), '261-324')
        await repository.save_group(111, '261-325')
        self.assertEqual(await repository.get_group(111), '261-325')

    async def test_group_survives_reconnect(self):
        await repository.save_group(222, '261-324')
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            rows = conn.execute('select telegram_id, group_number from users').fetchall()
        self.assertEqual(rows, [(222, '261-324')])


class ReadTests(TempDbTestCase):
    async def test_lessons_filtered_and_sorted(self):
        database.init_db(self.db_path)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.executemany(
                'insert into schedule (group_number, day, time, subject, room, source, is_demo) '
                'values (?, ?, ?, ?, ?, ?, ?)',
                [('ТЕСТ', 'Понедельник', '12:20', 'Пара 2', '100', 'Демо', 1),
                 ('ТЕСТ', 'Понедельник', '09:00', 'Пара 1', '101', 'Демо', 1),
                 ('ТЕСТ', 'Вторник', '09:00', 'Другой день', '102', 'Демо', 1),
                 ('ДРУГАЯ', 'Понедельник', '09:00', 'Другая группа', '103', 'Демо', 1)])
        lessons = await repository.get_lessons('ТЕСТ', 'Понедельник')
        self.assertEqual([l['subject'] for l in lessons], ['Пара 1', 'Пара 2'])
        self.assertEqual(set(lessons[0]), {'time', 'subject', 'room', 'source', 'is_demo'})
        self.assertIs(lessons[0]['is_demo'], True)

    async def test_no_lessons(self):
        self.assertEqual(await repository.get_lessons('НЕТ', 'Понедельник'), [])

    async def test_knowledge_all_and_by_category(self):
        everything = await repository.get_knowledge()
        self.assertGreater(len(everything), 0)
        self.assertEqual(set(everything[0]), {'id', 'category', 'question', 'answer', 'keywords',
                                              'source', 'checked_at', 'is_demo'})
        navigation = await repository.get_knowledge('navigation')
        self.assertTrue(navigation)
        self.assertTrue(all(r['category'] == 'navigation' for r in navigation))
        self.assertEqual(await repository.get_knowledge('нет такой'), [])

    async def test_rooms(self):
        rooms = await repository.get_rooms()
        self.assertGreater(len(rooms), 0)
        self.assertEqual(set(rooms[0]), {'id', 'room', 'building', 'address', 'floor', 'source'})

    async def test_sql_parameters_are_not_injected(self):
        self.assertEqual(await repository.get_knowledge("x' or '1'='1"), [])


class PointsTests(TempDbTestCase):
    async def test_no_points(self):
        self.assertEqual(await repository.get_points(333), [])

    async def test_save_without_group_and_update_without_duplicates(self):
        await repository.save_points(333, 'Тестовая дисциплина', 20, 50, 100)
        await repository.save_points(333, 'Тестовая дисциплина', 60, 50, 100)
        points = await repository.get_points(333)
        self.assertEqual(points, [{'subject': 'Тестовая дисциплина', 'current_points': 60,
                                   'required_points': 50, 'max_points': 100}])
        self.assertIsNone(await repository.get_group(333))

    async def test_points_do_not_reset_group(self):
        await repository.save_group(444, '261-324')
        await repository.save_points(444, 'Тест', 10, 50, 100)
        self.assertEqual(await repository.get_group(444), '261-324')

    async def test_points_of_users_are_separate(self):
        await repository.save_points(1, 'Тест', 10, 50, 100)
        await repository.save_points(2, 'Тест', 90, 50, 100)
        self.assertEqual((await repository.get_points(1))[0]['current_points'], 10)
        self.assertEqual((await repository.get_points(2))[0]['current_points'], 90)

    async def test_invalid_points_rejected(self):
        for args in [('Тест', 120, 50, 100), ('Тест', -1, 50, 100),
                     ('Тест', 10, 150, 100), ('  ', 10, 50, 100)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                await repository.save_points(555, *args)
        self.assertEqual(await repository.get_points(555), [])


if __name__ == '__main__':
    unittest.main()
