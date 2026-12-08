"""Тесты задачи №11: services/navigation_service.py.

ВНИМАНИЕ: все таблицы, номера аудиторий и адреса ниже — ДЕМОНСТРАЦИОННЫЕ ДАННЫЕ
для проверки логики поиска, а не реальный справочник Московского Политеха.

Запуск из корня проекта:
    python -m unittest tests.test_task_11 -v
"""
import sqlite3
import unittest
from unittest.mock import AsyncMock, patch

from services import navigation_service as nav

# Демонстрационные данные, включающие форматы из макета Miro («Корпус А (Главный)»,
# «Б-410», «312», «лаб. 205») и типовые варианты обозначений аудиторий и корпусов.
DEMO_ROOMS = [
    {'id': 1, 'room': 'Н405', 'building': 'Н', 'address': 'Демо-улица, 1', 'floor': 4, 'source': 'Демо'},
    {'id': 2, 'room': 'Н-405а', 'building': 'Н', 'address': 'Демо-улица, 1', 'floor': 4, 'source': 'Демо'},
    {'id': 3, 'room': 'Н-204/1', 'building': 'Н', 'address': 'Демо-улица, 1', 'floor': 2, 'source': 'Демо'},
    {'id': 4, 'room': '2041', 'building': 'Н', 'address': 'Демо-улица, 1', 'floor': 2, 'source': 'Демо'},
    {'id': 5, 'room': 'Б405', 'building': 'Б', 'address': 'Тестовый проспект, 2', 'floor': 4, 'source': 'Демо'},
    {'id': 6, 'room': '410', 'building': 'Корпус А (Главный)', 'address': 'Примерная улица, 3', 'floor': 4, 'source': 'Демо'},
    {'id': 7, 'room': 'Б-410', 'building': 'Корпус Б (Лабораторный)', 'address': 'Учебный проезд, 5', 'floor': 4, 'source': 'Демо'},
    {'id': 8, 'room': '312', 'building': 'Корпус А (Главный)', 'address': 'Примерная улица, 3', 'floor': 3, 'source': 'Демо'},
    {'id': 9, 'room': 'В-101', 'building': 'Корпус В (Спортивный)', 'address': 'Автозаводская демо-улица, 16', 'floor': 1, 'source': 'Демо'},
    {'id': 10, 'room': '101', 'building': 'Пр', 'address': 'Учебная улица, 4', 'floor': 1, 'source': 'Демо'},
    {'id': 11, 'room': '1-311', 'building': 'Корпус 1', 'address': 'Демо-шоссе, 10', 'floor': 3, 'source': 'Демо'},
    {'id': 12, 'room': '205', 'building': 'Корпус 1', 'address': 'Демо-шоссе, 10', 'floor': 2, 'source': 'Демо'},
    {'id': 13, 'room': 'Столовая', 'building': 'Корпус А (Главный)', 'address': 'Примерная улица, 3', 'floor': 1, 'source': 'Демо'},
    {'id': 14, 'room': '105', 'building': 'БС', 'address': 'ул. Большая Семёновская, д. 38', 'floor': 1, 'source': 'Демо'},
    {'id': 15, 'room': '105', 'building': 'МС', 'address': 'ул. Малая Семёновская, д. 12', 'floor': 1, 'source': 'Демо'},
    {'id': 16, 'room': '210', 'building': 'СокрБС', 'address': 'ул. Б. Семёновская, 38А', 'floor': 2, 'source': 'Демо'},
    # Запись только о корпусе без номера аудитории: учитывается в find_building, но не в find_room.
    {'id': 17, 'room': None, 'building': 'Корпус Г (Библиотека)', 'address': 'Демо-переулок, 7', 'floor': None, 'source': 'Демо'},
    # Некорректные записи: должны игнорироваться и не ломать поиск.
    {'id': 18, 'room': '', 'building': 'Н', 'address': 'Демо-улица, 1', 'floor': 1, 'source': 'Демо'},
    {'id': 19, 'room': '999', 'building': None, 'address': None, 'floor': None, 'source': 'Демо'},
    {'id': 20, 'room': None, 'building': 'Пустой корпус', 'address': '', 'floor': None, 'source': 'Демо'},
    'не словарь',
]


def rooms_mock(data=DEMO_ROOMS):
    return patch.object(nav, 'get_rooms', AsyncMock(return_value=data))


class FindRoomTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_match_returns_expected_dict_format(self):
        with rooms_mock():
            result = await nav.find_room('Н405')
        self.assertEqual(
            result,
            [{'room': 'Н405', 'building': 'Н', 'floor': 4, 'address': 'Демо-улица, 1', 'source': 'Демо'}],
        )

    async def test_input_variants_prefixes_and_latin_lookalikes(self):
        variants = [
            'н405',
            ' Н 405 ',
            'Н-405',
            'ауд. Н405',
            'Аудитория № Н-405',
            'каб. н405',
            'помещение н405',
            'H405',   # латинская H
            'h-405',  # латинская h
        ]
        with rooms_mock():
            for value in variants:
                with self.subTest(value=value):
                    result = await nav.find_room(value)
                    self.assertEqual([r['room'] for r in result], ['Н405'])

        # Форматы из макета Miro («лаб. 205», «В-101» с латинской B, «Б/410»).
        with rooms_mock():
            self.assertEqual([r['room'] for r in await nav.find_room('лаб. 205')], ['205'])
            self.assertEqual([r['room'] for r in await nav.find_room('B-101')], ['В-101'])
            self.assertEqual([r['room'] for r in await nav.find_room('Б/410')], ['Б-410'])

    async def test_slash_subroom_does_not_collide_with_four_digit_room(self):
        with rooms_mock():
            slash_res = await nav.find_room('204 / 1')
            four_digit_res = await nav.find_room('2041')
        self.assertEqual([r['room'] for r in slash_res], ['Н-204/1'])
        self.assertEqual([r['room'] for r in four_digit_res], ['2041'])

    async def test_miro_mockup_room_410_and_building_selection_flow(self):
        with rooms_mock():
            # Пользователь ввёл просто «410» — находятся оба корпуса для выбора кнопками у №4.
            all_410 = await nav.find_room('410')
            self.assertEqual(
                {(r['room'], r['building']) for r in all_410},
                {('410', 'Корпус А (Главный)'), ('Б-410', 'Корпус Б (Лабораторный)')},
            )
            # После выбора корпуса Б бот вызывает find_room('410', building=...).
            only_b = await nav.find_room('410', building='Корпус Б (Лабораторный)')
            self.assertEqual(
                [(r['room'], r['building']) for r in only_b],
                [('Б-410', 'Корпус Б (Лабораторный)')],
            )
            # Явный ввод «Б-410» сразу находит нужный корпус и не цепляет «410» из корпуса А.
            direct_b = await nav.find_room('Б-410')
            self.assertEqual([(r['room'], r['building']) for r in direct_b], [('Б-410', 'Корпус Б (Лабораторный)')])

    async def test_prefix_match_when_db_stores_bare_room_number(self):
        # В БД лежит {'room': '410', 'building': 'Корпус Б'}, а студент ввёл «Б-410».
        custom_rooms = [
            {'id': 1, 'room': '410', 'building': 'Корпус А (Главный)', 'address': 'Демо, 1', 'floor': 4, 'source': 'Демо'},
            {'id': 2, 'room': '410', 'building': 'Корпус Б (Лабораторный)', 'address': 'Демо, 2', 'floor': 4, 'source': 'Демо'},
            {'id': 3, 'room': '311', 'building': 'Корпус 1', 'address': 'Демо, 3', 'floor': 3, 'source': 'Демо'},
            {'id': 4, 'room': '311', 'building': 'Корпус 2', 'address': 'Демо, 4', 'floor': 3, 'source': 'Демо'},
        ]
        with rooms_mock(custom_rooms):
            res_b = await nav.find_room('Б-410')
            res_1 = await nav.find_room('1-311')
        self.assertEqual([r['building'] for r in res_b], ['Корпус Б (Лабораторный)'])
        self.assertEqual([r['building'] for r in res_1], ['Корпус 1'])

    async def test_numeric_building_prefix_and_letter_suffix_rooms(self):
        with rooms_mock():
            self.assertEqual([r['room'] for r in await nav.find_room('1-311')], ['1-311'])
            self.assertEqual([r['room'] for r in await nav.find_room('1311')], ['1-311'])
            self.assertEqual([r['room'] for r in await nav.find_room('311')], ['1-311'])
            self.assertEqual([r['room'] for r in await nav.find_room('405а')], ['Н-405а'])
            self.assertEqual(
                {(r['room'], r['building']) for r in await nav.find_room('405')},
                {('Н405', 'Н'), ('Б405', 'Б')},
            )

    async def test_named_room_and_building_filter(self):
        with rooms_mock():
            canteen = await nav.find_room('столовая')
            self.assertEqual([(r['room'], r['building']) for r in canteen], [('Столовая', 'Корпус А (Главный)')])
            filtered = await nav.find_room('105', building='Семёновская 38')
            self.assertEqual([r['building'] for r in filtered], ['БС'])
            self.assertEqual(await nav.find_room('Н405', 'Б'), [])

    async def test_not_found_and_empty_or_invalid_inputs(self):
        with rooms_mock():
            self.assertEqual(await nav.find_room('111'), [])   # пример с макета Miro
            self.assertEqual(await nav.find_room('40'), [])    # часть номера не считается совпадением
            for bad in ('', '   ', '---', '///', 'ауд.', '№', None, True, False, [], {}):
                with self.subTest(bad=bad):
                    self.assertEqual(await nav.find_room(bad), [])
            for bad_building in ('???', True):
                with self.subTest(bad_building=bad_building):
                    self.assertEqual(await nav.find_room('Н405', bad_building), [])

    async def test_integer_input_and_dirty_whitespace_trimming(self):
        dirty = [
            {'id': 1, 'room': ' 312 ', 'building': ' Корпус А ', 'address': ' Улица, 1 ', 'floor': 3, 'source': ' Демо '},
            {'id': 2, 'room': 'Н405', 'building': ' Н ', 'address': 'Демо, 2', 'floor': 0, 'source': ''},
            {'id': 3, 'room': 'Н405', 'building': 'Н', 'address': 'Демо, 2', 'floor': None, 'source': 'Сайт'},
        ]
        with rooms_mock(dirty):
            res_312 = await nav.find_room(312)
            res_405 = await nav.find_room('Н405')
        self.assertEqual(
            res_312,
            [{'room': '312', 'building': 'Корпус А', 'floor': 3, 'address': 'Улица, 1', 'source': 'Демо'}],
        )
        # Дубликат убран, floor=0 сохранён, пустой source дополнен из второй записи.
        self.assertEqual(
            res_405,
            [{'room': 'Н405', 'building': 'Н', 'floor': 0, 'address': 'Демо, 2', 'source': 'Сайт'}],
        )


class FindBuildingTests(unittest.IsolatedAsyncioTestCase):
    async def test_by_code_descriptive_name_and_prefix(self):
        with rooms_mock():
            self.assertEqual([r['building'] for r in await nav.find_building('н')], ['Н'])
            self.assertEqual([r['building'] for r in await nav.find_building('H')], ['Н'])  # латинская H
            self.assertEqual([r['building'] for r in await nav.find_building('Корпус Пр')], ['Пр'])
            self.assertEqual([r['building'] for r in await nav.find_building('корп. №1')], ['Корпус 1'])
            self.assertEqual([r['building'] for r in await nav.find_building(1)], ['Корпус 1'])
            self.assertEqual([r['building'] for r in await nav.find_building('глав')], ['Корпус А (Главный)'])
            self.assertEqual([r['building'] for r in await nav.find_building('Лабор')], ['Корпус Б (Лабораторный)'])
            self.assertEqual([r['building'] for r in await nav.find_building('Библиот')], ['Корпус Г (Библиотека)'])

    async def test_by_address_and_street_initials(self):
        with rooms_mock():
            self.assertEqual([r['building'] for r in await nav.find_building('тестовый')], ['Б'])
            self.assertEqual(
                {r['building'] for r in await nav.find_building('улица')},
                {'Н', 'Корпус А (Главный)', 'Корпус В (Спортивный)', 'Пр'},
            )
            self.assertEqual(
                [r['building'] for r in await nav.find_building('г. Москва, ул. Семеновская, дом 38')],
                ['БС'],
            )
            self.assertEqual([r['building'] for r in await nav.find_building('Семеновская 99')], [])
            # Инициалы улицы: «Б. Семёновская» находит Большую, но не Малую.
            self.assertEqual(
                {r['building'] for r in await nav.find_building('Б. Семёновская')},
                {'БС', 'СокрБС'},
            )
            # И наоборот: «Большая Семёновская» находит «ул. Б. Семёновская, 38А».
            self.assertEqual(
                {r['building'] for r in await nav.find_building('Большая Семёновская')},
                {'БС', 'СокрБС'},
            )
            # Внутренняя подстрока адреса (от 3 символов).
            self.assertEqual([r['building'] for r in await nav.find_building('завод')], ['Корпус В (Спортивный)'])

    async def test_short_queries_do_not_match_unrelated_addresses(self):
        with rooms_mock():
            self.assertEqual([r['building'] for r in await nav.find_building('а')], ['Корпус А (Главный)'])
            self.assertEqual([r['building'] for r in await nav.find_building('1')], ['Корпус 1'])
            self.assertEqual([r['building'] for r in await nav.find_building('ул. 1')], [])

    async def test_deduplication_enriches_source_and_handles_invalid_inputs(self):
        dup_buildings = [
            {'id': 1, 'room': 'Н101', 'building': 'Н', 'address': 'Демо, 1', 'floor': 1, 'source': ''},
            {'id': 2, 'room': 'Н405', 'building': 'Н', 'address': 'Демо, 1', 'floor': 4, 'source': 'Официальный сайт'},
        ]
        with rooms_mock(dup_buildings):
            self.assertEqual(
                await nav.find_building('Н'),
                [{'room': None, 'building': 'Н', 'floor': None, 'address': 'Демо, 1', 'source': 'Официальный сайт'}],
            )
        with rooms_mock():
            for bad in ('Луна', '', '   ', '---', None, True, False, [], {}):
                with self.subTest(bad=bad):
                    self.assertEqual(await nav.find_building(bad), [])


class SqliteIntegrationAndErrorsTests(unittest.IsolatedAsyncioTestCase):
    async def test_works_directly_with_sqlite_row_records(self):
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        try:
            conn.execute(
                'CREATE TABLE rooms (id INTEGER PRIMARY KEY, room TEXT, building TEXT, address TEXT, floor INTEGER, source TEXT)'
            )
            conn.executemany(
                'INSERT INTO rooms (room, building, address, floor, source) VALUES (?, ?, ?, ?, ?)',
                [
                    ('Н405', 'Н', 'Демо-улица, 1', 4, 'Демо SQLite'),
                    ('Б-410', 'Корпус Б (Лабораторный)', 'Тестовый проезд, 5', 4, 'Демо SQLite'),
                ],
            )
            rows = conn.execute('SELECT id, room, building, address, floor, source FROM rooms').fetchall()
        finally:
            conn.close()

        with rooms_mock(rows):
            room_res = await nav.find_room('ауд. H-405')
            bldg_res = await nav.find_building('лаборатор')
        self.assertEqual(
            room_res,
            [{'room': 'Н405', 'building': 'Н', 'floor': 4, 'address': 'Демо-улица, 1', 'source': 'Демо SQLite'}],
        )
        self.assertEqual(
            bldg_res,
            [{'room': None, 'building': 'Корпус Б (Лабораторный)', 'floor': None,
              'address': 'Тестовый проезд, 5', 'source': 'Демо SQLite'}],
        )

    async def test_empty_directory_and_database_errors(self):
        for empty_data in ([], None):
            with rooms_mock(empty_data):
                self.assertEqual(await nav.find_room('Н405'), [])
                self.assertEqual(await nav.find_building('Н'), [])

        with patch.object(nav, 'get_rooms', AsyncMock(side_effect=sqlite3.OperationalError('no such table: rooms'))):
            with self.assertRaises(sqlite3.OperationalError):
                await nav.find_room('Н405')
            with self.assertRaises(sqlite3.OperationalError):
                await nav.find_building('Н')


if __name__ == '__main__':
    unittest.main()
