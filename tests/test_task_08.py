"""Task 08: real search logic with a fake repository and synthetic demo records.

Run from the project root: .venv/bin/python -m unittest discover -s tests -v
The fixtures are not actual university instructions or approved categories.
"""
from copy import deepcopy
import unittest
from unittest.mock import AsyncMock, patch

from ai.knowledge import search_knowledge


def demo_record(record_id=1, **overrides):
    record = {
        'id': record_id,
        'category': 'documents',
        'question': 'Как заказать справку?',
        'answer': 'Демонстрационный ответ для проверки поиска.',
        'keywords': 'справка, обучение',
        'source': f'https://example.invalid/demo/{record_id}',
        'checked_at': '2026-12-07',
        'is_demo': True,
    }
    record.update(overrides)
    return record


class KnowledgeSearchTests(unittest.IsolatedAsyncioTestCase):
    async def search(self, question, records, category=None):
        with patch('database.repository.get_knowledge', new=AsyncMock(return_value=records)):
            return await search_knowledge(question, category)

    async def test_finds_keyword_and_preserves_complete_record(self):
        record = demo_record()
        result = await self.search('обучение', [record])
        self.assertEqual(result, [record])
        self.assertEqual(result[0]['source'], 'https://example.invalid/demo/1')
        self.assertTrue(result[0]['is_demo'])

    async def test_finds_question_when_keywords_are_empty(self):
        record = demo_record(question='Где деканат?', keywords='')
        self.assertEqual(await self.search('деканат', [record]), [record])

    async def test_keyword_match_ranks_above_question_match(self):
        question_match = demo_record(1, question='Где деканат?', keywords='справка')
        keyword_match = demo_record(2, question='Часы работы', keywords='деканат')
        result = await self.search('деканат', [question_match, keyword_match])
        self.assertEqual([row['id'] for row in result], [2, 1])

    async def test_more_distinct_matches_rank_first(self):
        records = [
            demo_record(1, keywords='справка'),
            demo_record(2, keywords='справка обучение'),
        ]
        result = await self.search('справка обучение', records)
        self.assertEqual([row['id'] for row in result], [2, 1])

    async def test_returns_three_matches_with_stable_ties(self):
        records = [demo_record(i) for i in range(1, 6)]
        result = await self.search('обучение', records)
        self.assertEqual([row['id'] for row in result], [1, 2, 3])

    async def test_normalizes_case_yo_and_punctuation(self):
        record = demo_record(keywords='зачёт; стипендия')
        self.assertEqual(await self.search('ЗАЧЕТ?!', [record]), [record])

    async def test_empty_and_functional_queries_need_no_repository(self):
        async def unavailable_repository(category=None):
            raise AssertionError('Empty queries must not access the repository')

        with patch('database.repository.get_knowledge', new=unavailable_repository):
            for question in ('', ' \n ', '?!...', 'как и где?', '123'):
                with self.subTest(question=question):
                    self.assertEqual(await search_knowledge(question), [])

    async def test_unrelated_question_returns_nothing(self):
        self.assertEqual(await self.search('приготовить борщ', [demo_record()]), [])

    async def test_empty_repository_returns_nothing(self):
        self.assertEqual(await self.search('справка', []), [])

    async def test_answer_and_source_text_do_not_create_matches(self):
        record = demo_record(answer='Демо: борщ', source='https://example.invalid/борщ')
        self.assertEqual(await self.search('борщ', [record]), [])

    async def test_category_is_passed_to_repository_and_enforced(self):
        records = [demo_record(1, category='academic'), demo_record(2)]
        loader = AsyncMock(return_value=records)
        with patch('database.repository.get_knowledge', new=loader):
            result = await search_knowledge('обучение', 'documents')
        self.assertEqual([row['id'] for row in result], [2])
        loader.assert_awaited_once_with('documents')

    async def test_normalizes_category_and_rejects_unknown_category(self):
        record = demo_record()
        self.assertEqual(await self.search('обучение', [record], ' DOCUMENTS '), [record])
        self.assertEqual(await self.search('обучение', [record], 'unknown'), [])

    async def test_ignores_records_without_answer_or_source(self):
        records = [
            demo_record(1, answer=''), demo_record(2, source='  '),
            demo_record(3, source=None), demo_record(4, answer=None),
            demo_record(5),
        ]
        result = await self.search('обучение', records)
        self.assertEqual([row['id'] for row in result], [5])

    async def test_does_not_mutate_records_or_their_order(self):
        records = [demo_record(1, keywords='справка'), demo_record(2)]
        original = deepcopy(records)
        await self.search('справка обучение', records)
        self.assertEqual(records, original)

    async def test_repository_errors_are_not_reported_as_no_results(self):
        with patch('database.repository.get_knowledge', new=AsyncMock(side_effect=RuntimeError('DB unavailable'))):
            with self.assertRaisesRegex(RuntimeError, 'DB unavailable'):
                await search_knowledge('справка')

    async def test_invalid_argument_types_are_rejected(self):
        for question in (None, 42, ['справка']):
            with self.subTest(question=question), self.assertRaises(TypeError):
                await search_knowledge(question)
        with self.assertRaises(TypeError):
            await search_knowledge('справка', 42)
        with self.assertRaises(ValueError):
            await search_knowledge('справка', '  ')

    async def test_matches_common_russian_noun_endings(self):
        cases = [
            ('Как получить справку?', 'справка'),
            ('Информация о стипендии', 'стипендия'),
            ('Расписание консультаций', 'консультация'),
            ('Место в общежитии', 'общежитие'),
            ('Сколько баллов?', 'баллы'),
        ]
        for question, keyword in cases:
            with self.subTest(question=question):
                record = demo_record(question='Демо', keywords=keyword)
                self.assertEqual(await self.search(question, [record]), [record])

    async def test_accepts_keyword_lists_without_mutating_them(self):
        record = demo_record(keywords=['справка', 'обучение'])
        self.assertEqual(await self.search('обучение', [record]), [record])
        self.assertEqual(record['keywords'], ['справка', 'обучение'])

    async def test_does_not_match_arbitrary_substrings(self):
        for query, keyword in [('декан', 'деканат'), ('карта', 'карточка'), ('art', 'department')]:
            with self.subTest(query=query):
                record = demo_record(question='Демо', keywords=keyword)
                self.assertEqual(await self.search(query, [record]), [])

    async def test_repeated_query_words_do_not_inflate_ranking(self):
        records = [
            demo_record(1, question='Демо', keywords='обучение'),
            demo_record(2, question='Демо', keywords='справка'),
        ]
        result = await self.search('справка справка справка обучение', records)
        self.assertEqual([row['id'] for row in result], [1, 2])

    async def test_generic_words_do_not_match_unrelated_records(self):
        record = demo_record(question='Как можно получить справку?')
        self.assertEqual(await self.search('Как получить рецепт борща?', [record]), [])

    async def test_generic_service_verbs_do_not_match_unrelated_topics(self):
        cases = [
            ('Как заказать пиццу?', 'Как заказать справку?'),
            ('Как оформить подписку на кино?', 'Как оформить справку?'),
            ('Как подать объявление?', 'Как подать заявление на справку?'),
        ]
        for question, stored_question in cases:
            with self.subTest(question=question):
                record = demo_record(question=stored_question)
                self.assertEqual(await self.search(question, [record]), [])

    async def test_inflected_question_words_are_not_relevance_evidence(self):
        record = demo_record(question='В каком корпусе находится деканат?', keywords='деканат')
        self.assertEqual(await self.search('В каком кино снимается актёр?', [record]), [])
        self.assertEqual(await self.search('В каком корпусе деканат?', [record]), [record])

    async def test_number_sign_does_not_create_a_shared_word(self):
        record = demo_record(question='Где общежитие №2?', keywords='общежитие')
        self.assertEqual(await self.search('Где автобус №7?', [record]), [])
        self.assertEqual(await self.search('Где общежитие №2?', [record]), [record])

    async def test_room_number_selects_matching_room_only(self):
        records = [
            demo_record(1, question='Как найти аудиторию 1305?', keywords='аудитория'),
            demo_record(2, question='Как найти аудиторию 1307?', keywords='аудитория'),
        ]
        for room, expected_id in [('1305', 1), ('1307', 2)]:
            with self.subTest(room=room):
                result = await self.search(f'Как найти аудиторию {room}?', records)
                self.assertEqual([row['id'] for row in result], [expected_id])

    async def test_unknown_room_number_does_not_return_another_room(self):
        record = demo_record(question='Как найти аудиторию 1307?', keywords='аудитория 1307')
        for room in ('1309', '307', '13070'):
            with self.subTest(room=room):
                self.assertEqual(await self.search(f'Где аудитория {room}?', [record]), [])

    async def test_matches_numbers_in_keyword_strings_and_lists(self):
        for keywords in ('аудитория, 1307', ['аудитория', '1307']):
            with self.subTest(keywords=keywords):
                record = demo_record(question='Расположение помещения', keywords=keywords)
                self.assertEqual(await self.search('Где аудитория 1307?', [record]), [record])
                self.assertEqual(await self.search('Где аудитория 1305?', [record]), [])

    async def test_number_match_alone_does_not_make_another_topic_relevant(self):
        record = demo_record(question='Где аудитория 1307?', keywords='аудитория 1307')
        self.assertEqual(await self.search('Где автобус 1307?', [record]), [])

    async def test_numbered_answer_ranks_above_generic_guidance(self):
        generic = demo_record(1, question='Аудитория и поиск помещения',
                              keywords='аудитория, поиск, помещение')
        specific = demo_record(2, question='Аудитория 1307', keywords='')
        result = await self.search('Поиск помещения: аудитория 1307', [generic, specific])
        self.assertEqual([row['id'] for row in result], [2, 1])

    async def test_all_explicit_identifiers_must_match(self):
        records = [
            demo_record(1, question='Где аудитория 1307 в корпусе 1?', keywords='аудитория, корпус'),
            demo_record(2, question='Где аудитория 1307 в корпусе 2?', keywords='аудитория, корпус'),
        ]
        result = await self.search('Аудитория 1307, корпус 2', records)
        self.assertEqual([row['id'] for row in result], [2])

    async def test_letter_suffix_is_part_of_room_identifier(self):
        records = [
            demo_record(1, question='Аудитория 1307А', keywords='аудитория'),
            demo_record(2, question='Аудитория 1307Б', keywords='аудитория'),
        ]
        result = await self.search('Где аудитория 1307б?', records)
        self.assertEqual([row['id'] for row in result], [2])

    async def test_single_digit_identifiers_are_distinct(self):
        records = [
            demo_record(1, question='Общежитие №1', keywords='общежитие'),
            demo_record(2, question='Общежитие №2', keywords='общежитие'),
        ]
        result = await self.search('Где общежитие №2?', records)
        self.assertEqual([row['id'] for row in result], [2])

    async def test_same_room_number_can_return_multiple_buildings(self):
        records = [
            demo_record(1, question='Аудитория 1307 на Автозаводской', keywords='аудитория'),
            demo_record(2, question='Аудитория 1307 на Прянишникова', keywords='аудитория'),
        ]
        result = await self.search('Где аудитория 1307?', records)
        self.assertEqual([row['id'] for row in result], [1, 2])

    async def test_query_without_number_can_find_numbered_records(self):
        records = [
            demo_record(1, question='Аудитория 1305', keywords='аудитория'),
            demo_record(2, question='Аудитория 1307', keywords='аудитория'),
        ]
        result = await self.search('Как найти аудиторию?', records)
        self.assertEqual([row['id'] for row in result], [1, 2])


if __name__ == '__main__':
    unittest.main()
