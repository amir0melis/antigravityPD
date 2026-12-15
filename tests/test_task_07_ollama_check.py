"""Task 07 (check): is Ollama running and is the selected model installed?
 
Run from the project root:
.\\.venv\\Scripts\\python.exe -m unittest tests.test_task_07_ollama_check -v

Unlike the integration tests, these checks FAIL (not skip) when something is
missing, and the failure message says how to fix it.
"""
import unittest
 
import httpx
 
from ai import llm
 
 
def fetch_installed_models() -> list[str]:
    """Вернуть имена моделей, которые Ollama отдаёт в /api/tags."""
    response = httpx.get(f'{llm.OLLAMA_URL}/api/tags', timeout=3.0)
    response.raise_for_status()
    return [item.get('name', '') for item in response.json().get('models', [])]
 
 
class OllamaSetupTests(unittest.TestCase):
    def test_ollama_server_is_running(self):
        try:
            fetch_installed_models()
        except httpx.HTTPError as exc:
            self.fail(
                f'Ollama недоступна по адресу {llm.OLLAMA_URL} ({exc!r}).\n'
                'Запустите сервер: `ollama serve` (или запустите приложение Ollama) '
                'и проверьте OLLAMA_URL в .env.'
            )
 
    def test_selected_model_is_installed(self):
        try:
            installed = fetch_installed_models()
        except httpx.HTTPError as exc:
            self.fail(f'Ollama недоступна по адресу {llm.OLLAMA_URL}: {exc!r}')
 
        model = llm.OLLAMA_MODEL
        matches = [
            name for name in installed
            if name == model or name == f'{model}:latest' or name.startswith(f'{model}:')
        ]
        print(f'\n[Ollama] сервер: {llm.OLLAMA_URL}')
        print(f'[Ollama] выбрана модель (OLLAMA_MODEL): {model!r}')
        print(f'[Ollama] найдено в Ollama: {matches or "ничего"}')
        print(f'[Ollama] все установленные модели: {installed or "список пуст"}')
        self.assertTrue(
            matches,
            f'Модель {model!r} (OLLAMA_MODEL) не найдена среди установленных: '
            f'{installed or "список пуст"}.\n'
            f'Скачайте её: `ollama pull {model}` или укажите в .env имя из `ollama list`.',
        )
 
 
if __name__ == '__main__':
    unittest.main()
 