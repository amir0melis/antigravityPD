"""Task 07: generate_answer() with a fake knowledge search and a fake Ollama server.
 
Run from the project root: 
.\\.venv\\Scripts\\python.exe -m unittest discover -s tests -v

No real Ollama is needed: HTTP requests are served by httpx.MockTransport.
The fixtures are synthetic demo records, not actual university instructions.
"""
from copy import deepcopy
import json
import unittest
from unittest.mock import AsyncMock, patch
 
import httpx
 
from ai import llm
from ai.llm import generate_answer
 
# Сохраняем настоящий класс до подмены, чтобы строить клиент с MockTransport.
REAL_ASYNC_CLIENT = httpx.AsyncClient
 
 
def demo_record(record_id=1, **overrides):
    record = {
        'id': record_id,
        'category': 'documents',
        'question': 'Как заказать справку?',
        'answer': 'Демонстрационный ответ для проверки ИИ.',
        'keywords': 'справка, обучение',
        'source': f'https://example.invalid/demo/{record_id}',
        'checked_at': '2026-12-07',
        'is_demo': True,
    }
    record.update(overrides)
    return record
 
 
def ollama_reply(content='Готовый ответ модели.'):
    def handler(request):
        return httpx.Response(200, json={'message': {'role': 'assistant', 'content': content}})
    return handler
 
 
def raising(exception):
    def handler(request):
        raise exception
    return handler
 
 
class GenerateAnswerTests(unittest.IsolatedAsyncioTestCase):
    async def ask(self, question='справка', records=None, handler=None):
        """Вернуть (ответ, список HTTP-запросов к Ollama, мок поиска)."""
        requests = []
        handler = handler or ollama_reply()
 
        def recording_handler(request):
            requests.append(request)
            return handler(request)
 
        def client_factory(*args, **kwargs):
            return REAL_ASYNC_CLIENT(
                *args, transport=httpx.MockTransport(recording_handler), **kwargs
            )
 
        search = AsyncMock(return_value=[demo_record()] if records is None else records)
        with patch('ai.llm.search_knowledge', new=search), \
                patch('ai.llm.httpx.AsyncClient', new=client_factory):
            answer = await generate_answer(question)
        return answer, requests, search
 
    # --- входные данные ---
 
    async def test_blank_and_invalid_questions_need_no_search_or_model(self):
        for question in ('', ' \n ', None, 42, ['справка']):
            with self.subTest(question=question):
                answer, requests, search = await self.ask(question)
                self.assertEqual(answer, llm.EMPTY_QUESTION_MESSAGE)
                search.assert_not_awaited()
                self.assertEqual(requests, [])
 
    async def test_question_is_stripped_before_search(self):
        _, _, search = await self.ask('  Как заказать справку?  \n')
        search.assert_awaited_once_with('Как заказать справку?')
 
    # --- нет данных ---
 
    async def test_no_records_returns_message_without_calling_model(self):
        answer, requests, _ = await self.ask(records=[])
        self.assertEqual(answer, llm.NO_DATA_MESSAGE)
        self.assertEqual(requests, [])
 
    async def test_search_error_returns_message_without_leaking_details(self):
        search = AsyncMock(side_effect=RuntimeError('DB unavailable: secret-password'))
        requests = []
 
        def handler(request):
            requests.append(request)
            return ollama_reply()(request)
 
        with patch('ai.llm.search_knowledge', new=search), \
                patch('ai.llm.httpx.AsyncClient', new=lambda *a, **kw: REAL_ASYNC_CLIENT(
                    *a, transport=httpx.MockTransport(handler), **kw)):
            with self.assertLogs('ai.llm', level='ERROR'):
                answer = await generate_answer('справка')
        self.assertEqual(answer, llm.SEARCH_ERROR_MESSAGE)
        self.assertNotIn('secret-password', answer)
        self.assertEqual(requests, [])
 
    # --- успешный сценарий ---
 
    async def test_returns_model_answer_with_source(self):
        record = demo_record()
        answer, requests, _ = await self.ask(records=[record])
        self.assertEqual(len(requests), 1)
        self.assertEqual(
            answer,
            'Готовый ответ модели.\n\nИсточники:\n• https://example.invalid/demo/1',
        )
 
    async def test_model_answer_is_stripped(self):
        answer, _, _ = await self.ask(handler=ollama_reply('  \n Ответ \n '))
        self.assertTrue(answer.startswith('Ответ\n\nИсточники:'))
 
    async def test_request_goes_to_local_chat_endpoint_without_streaming(self):
        _, requests, _ = await self.ask()
        request = requests[0]
        self.assertEqual(request.method, 'POST')
        self.assertEqual(str(request.url), f'{llm.OLLAMA_URL}/api/chat')
        payload = json.loads(request.content)
        self.assertEqual(payload['model'], llm.OLLAMA_MODEL)
        self.assertIs(payload['stream'], False)
        self.assertIn('temperature', payload['options'])
 
    async def test_configured_url_and_model_are_used(self):
        with patch.object(llm, 'OLLAMA_URL', 'http://ollama.invalid:9999'), \
                patch.object(llm, 'OLLAMA_MODEL', 'demo-model'):
            _, requests, _ = await self.ask()
        self.assertEqual(str(requests[0].url), 'http://ollama.invalid:9999/api/chat')
        self.assertEqual(json.loads(requests[0].content)['model'], 'demo-model')
 
    async def test_prompt_contains_question_answer_and_source(self):
        record = demo_record(answer='Справку можно заказать в личном кабинете.')
        _, requests, _ = await self.ask('Как заказать справку?', [record])
        messages = json.loads(requests[0].content)['messages']
        self.assertEqual([m['role'] for m in messages], ['system', 'user'])
        user_prompt = messages[1]['content']
        self.assertIn('Как заказать справку?', user_prompt)
        self.assertIn('Справку можно заказать в личном кабинете.', user_prompt)
        self.assertIn('https://example.invalid/demo/1', user_prompt)
 
    async def test_system_prompt_restricts_model_to_knowledge_base(self):
        _, requests, _ = await self.ask()
        system_prompt = json.loads(requests[0].content)['messages'][0]['content']
        self.assertIn('База знаний', system_prompt)
        self.assertIn('Ничего не выдумывай', system_prompt)
 
    async def test_all_records_are_included_in_context_in_order(self):
        records = [demo_record(1, answer='Первый ответ'), demo_record(2, answer='Второй ответ')]
        _, requests, _ = await self.ask(records=records)
        user_prompt = json.loads(requests[0].content)['messages'][1]['content']
        self.assertIn('Первый ответ', user_prompt)
        self.assertIn('Второй ответ', user_prompt)
        self.assertLess(user_prompt.index('Первый ответ'), user_prompt.index('Второй ответ'))
 
    async def test_sources_are_listed_once_in_original_order(self):
        records = [
            demo_record(1, source='https://example.invalid/b'),
            demo_record(2, source='https://example.invalid/a'),
            demo_record(3, source='https://example.invalid/b'),
        ]
        answer, _, _ = await self.ask(records=records)
        sources = answer.split('Источники:\n')[1]
        self.assertEqual(
            sources,
            '• https://example.invalid/b\n• https://example.invalid/a',
        )
 
    async def test_does_not_mutate_records(self):
        records = [demo_record(1), demo_record(2, answer='  с пробелами  ')]
        original = deepcopy(records)
        await self.ask(records=records)
        self.assertEqual(records, original)
 
    # --- ошибки Ollama ---
 
    async def test_unavailable_server_returns_friendly_message(self):
        for error in (httpx.ConnectError('refused'), httpx.ConnectTimeout('timeout')):
            with self.subTest(error=type(error).__name__):
                with self.assertLogs('ai.llm', level='ERROR'):
                    answer, _, _ = await self.ask(handler=raising(error))
                self.assertEqual(answer, llm.UNAVAILABLE_MESSAGE)
 
    async def test_read_timeout_returns_generic_error(self):
        with self.assertLogs('ai.llm', level='ERROR'):
            answer, _, _ = await self.ask(handler=raising(httpx.ReadTimeout('slow')))
        self.assertEqual(answer, llm.ERROR_MESSAGE)
 
    async def test_http_errors_return_generic_error_without_leaking_details(self):
        for status in (404, 500):
            with self.subTest(status=status):
                def handler(request, status=status):
                    return httpx.Response(status, text='model not found: internal-details')
 
                with self.assertLogs('ai.llm', level='ERROR'):
                    answer, _, _ = await self.ask(handler=handler)
                self.assertEqual(answer, llm.ERROR_MESSAGE)
                self.assertNotIn('internal-details', answer)
 
    async def test_other_transport_errors_return_generic_error(self):
        with self.assertLogs('ai.llm', level='ERROR'):
            answer, _, _ = await self.ask(handler=raising(httpx.ReadError('broken pipe')))
        self.assertEqual(answer, llm.ERROR_MESSAGE)
 
    async def test_invalid_json_returns_generic_error(self):
        def handler(request):
            return httpx.Response(200, text='это не JSON')
 
        with self.assertLogs('ai.llm', level='ERROR'):
            answer, _, _ = await self.ask(handler=handler)
        self.assertEqual(answer, llm.ERROR_MESSAGE)
 
    async def test_unexpected_response_shapes_return_generic_error(self):
        bodies = [
            {},
            {'message': {}},
            {'message': {'content': ''}},
            {'message': {'content': '   \n'}},
            {'message': {'content': None}},
            {'message': {'content': 123}},
            {'message': 'строка вместо объекта'},
            ['не', 'объект'],
        ]
        for body in bodies:
            with self.subTest(body=body):
                def handler(request, body=body):
                    return httpx.Response(200, json=body)
 
                with self.assertLogs('ai.llm', level='ERROR'):
                    answer, _, _ = await self.ask(handler=handler)
                self.assertEqual(answer, llm.ERROR_MESSAGE)
 
    async def test_error_answers_have_no_sources_block(self):
        with self.assertLogs('ai.llm', level='ERROR'):
            answer, _, _ = await self.ask(handler=raising(httpx.ConnectError('refused')))
        self.assertNotIn('Источники', answer)
 
 
if __name__ == '__main__':
    unittest.main()
 