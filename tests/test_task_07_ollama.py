"""Task 07 (integration): generate_answer() against a real, running Ollama.
 
Run from the project root: 
.\\.venv\\Scripts\\python.exe -m unittest tests.test_task_07_ollama -v

Requires: `ollama serve` running at OLLAMA_URL and the model OLLAMA_MODEL pulled
(`ollama pull <model>`). If either is missing, the tests are skipped, not failed.
The knowledge search is replaced by synthetic demo records; only the model is real.
Model output is not deterministic, so assertions check key facts, not exact text.
"""
import re
import unittest
from unittest.mock import AsyncMock, patch
 
import httpx
 
from ai import llm
from ai.llm import generate_answer
 
 
def demo_record(record_id=1, **overrides):
    record = {
        'id': record_id,
        'category': 'documents',
        'question': 'Как заказать справку?',
        'answer': 'Справку можно заказать в личном кабинете в разделе «Документы». '
                  'Код услуги: ЗЕТА-4721. Срок изготовления — 3 рабочих дня.',
        'keywords': 'справка, заказать, документы',
        'source': f'https://example.invalid/demo/{record_id}',
        'checked_at': '2026-12-07',
        'is_demo': True,
    }
    record.update(overrides)
    return record
 
 
def _model_is_available(tags: dict, model: str) -> bool:
    names = {item.get('name', '') for item in tags.get('models', [])}
    return model in names or f'{model}:latest' in names or any(
        name.startswith(f'{model}:') for name in names
    )
 
 
class OllamaIntegrationTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        try:
            response = httpx.get(f'{llm.OLLAMA_URL}/api/tags', timeout=3.0)
            response.raise_for_status()
            tags = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise unittest.SkipTest(f'Ollama недоступна по адресу {llm.OLLAMA_URL}: {exc!r}')
        if not _model_is_available(tags, llm.OLLAMA_MODEL):
            raise unittest.SkipTest(
                f'Модель {llm.OLLAMA_MODEL!r} не скачана: выполните `ollama pull {llm.OLLAMA_MODEL}`'
            )
 
    async def ask(self, question, records):
        with patch('ai.llm.search_knowledge', new=AsyncMock(return_value=records)):
            return await generate_answer(question)
 
    async def test_real_model_returns_answer_based_on_context(self):
        record = demo_record()
        answer = await self.ask('Как заказать справку и какой код услуги?', [record])
        self.assertNotIn(answer, {
            llm.UNAVAILABLE_MESSAGE, llm.ERROR_MESSAGE, llm.NO_DATA_MESSAGE,
        })
        # Уникальный код есть только в контексте: модель могла взять его лишь оттуда.
        self.assertIn('4721', answer)
        self.assertIn('Источники:', answer)
        self.assertIn(record['source'], answer)
 
    async def test_real_model_answers_in_the_language_of_the_question(self):
        answer = await self.ask('Как заказать справку?', [demo_record()])
        body = answer.split('\n\nИсточники:')[0]
        self.assertRegex(body, re.compile(r'[а-яё]', re.IGNORECASE))
 
    async def test_real_model_with_several_records_lists_each_source(self):
        records = [
            demo_record(1),
            demo_record(2, question='Сколько делается справка?',
                        answer='Справка изготавливается за 3 рабочих дня.'),
        ]
        answer = await self.ask('Сколько делается справка?', records)
        self.assertIn('https://example.invalid/demo/1', answer)
        self.assertIn('https://example.invalid/demo/2', answer)
 
    async def test_no_records_does_not_call_model(self):
        with patch('ai.llm._ask_ollama', new=AsyncMock()) as ask_ollama:
            answer = await self.ask('справка', [])
        self.assertEqual(answer, llm.NO_DATA_MESSAGE)
        ask_ollama.assert_not_awaited()
 
    async def test_unknown_model_returns_generic_error(self):
        # Настоящая Ollama отвечает 404 на модель, которой нет.
        with patch.object(llm, 'OLLAMA_MODEL', 'nonexistent-model-for-tests'):
            with self.assertLogs('ai.llm', level='ERROR'):
                answer = await self.ask('справка', [demo_record()])
        self.assertEqual(answer, llm.ERROR_MESSAGE)
 
    async def test_closed_port_returns_unavailable_message(self):
        with patch.object(llm, 'OLLAMA_URL', 'http://127.0.0.1:1'):
            with self.assertLogs('ai.llm', level='ERROR'):
                answer = await self.ask('справка', [demo_record()])
        self.assertEqual(answer, llm.UNAVAILABLE_MESSAGE)
 
 
if __name__ == '__main__':
    unittest.main()
 