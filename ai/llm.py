"""Задача №7: подключение локальной языковой модели (Ollama) поверх базы знаний."""
import re

import httpx

import config
from ai.knowledge import search_knowledge

NO_INFO_RESPONSE = (
    'В проверенной базе знаний пока нет ответа на этот вопрос.\n\n'
    'Попробуй переформулировать запрос или обратись:\n'
    '• в Многофункциональный центр (МФЦ) Мосполитеха: +7 (495) 223-05-23;\n'
    '• в личный кабинет студента: https://e.mospolytech.ru/;\n'
    '• на официальный сайт университета: https://mospolytech.ru/.'
)

SYSTEM_PROMPT = (
    'Ты — вежливый и точный студенческий ассистент Московского Политеха («Учёба без квеста»). '
    'Отвечай на русском языке ТОЛЬКО на основе приведённого ниже контекста из проверенной базы знаний. '
    'Не выдумывай факты, адреса, телефоны, сроки и ссылки, которых нет в контексте. '
    'Сначала дай краткий и понятный ответ по делу (2–5 предложений или список шагов), '
    'не используй размышления вслух.'
)

_THINK_BLOCK_RE = re.compile(r'<think>.*?</think>', flags=re.DOTALL | re.IGNORECASE)


def _collect_sources(entries: list[dict]) -> list[str]:
    seen: set[str] = set()
    sources: list[str] = []
    for entry in entries:
        raw = str(entry.get('source') or '').strip()
        if not raw:
            continue
        for part in re.split(r'[;\n]+', raw):
            item = part.strip()
            if item and item not in seen:
                seen.add(item)
                sources.append(item)
    return sources


def _format_sources_block(sources: list[str]) -> str:
    if not sources:
        return ''
    lines = '\n'.join(f'• {src}' for src in sources)
    return f'\n\n📚 Источники:\n{lines}'


def _build_fallback_answer(entries: list[dict]) -> str:
    """Резервный ответ напрямую из проверенной базы знаний, если Ollama недоступна."""
    best = entries[0]
    body = str(best.get('answer') or '').strip()
    demo_note = '\n\n⚠️ Запись помечена как демонстрационная.' if best.get('is_demo') else ''
    sources = _collect_sources(entries[:1])
    return (
        f'{body}{demo_note}'
        f'{_format_sources_block(sources)}\n\n'
        'ℹ️ Ответ показан напрямую из базы знаний (локальная ИИ-модель сейчас недоступна).'
    )


def _clean_model_text(raw_text: str) -> str:
    cleaned = _THINK_BLOCK_RE.sub('', raw_text or '').strip()
    return cleaned


async def _query_ollama(question: str, entries: list[dict]) -> str | None:
    context_chunks = []
    for idx, item in enumerate(entries, start=1):
        context_chunks.append(
            f'Запись {idx}:\n'
            f'Вопрос: {item.get("question", "")}\n'
            f'Ответ: {item.get("answer", "")}\n'
            f'Источник: {item.get("source", "")}'
        )
    context_text = '\n\n'.join(context_chunks)
    user_prompt = (
        f'Контекст из базы знаний:\n{context_text}\n\n'
        f'Вопрос студента: {question.strip()}\n\n'
        'Сформулируй чёткий ответ строго по контексту.'
    )

    base_url = (config.OLLAMA_URL or 'http://127.0.0.1:11434').rstrip('/')
    payload = {
        'model': config.OLLAMA_MODEL,
        'prompt': f'{SYSTEM_PROMPT}\n\n{user_prompt}',
        'stream': False,
        'options': {'temperature': 0.2},
    }

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(f'{base_url}/api/generate', json=payload)
            if response.status_code != 200:
                return None
            data = response.json()
    except (httpx.HTTPError, ValueError):
        return None

    if not isinstance(data, dict):
        return None
    answer = _clean_model_text(str(data.get('response') or ''))
    return answer or None


async def generate_answer(question: str) -> str:
    """Сформировать ответ студенту по базе знаний с помощью Ollama и указать источники.

    Если подходящих записей в базе знаний нет — модель НЕ вызывается.
    Если Ollama не запущена или недоступна — возвращается проверенный ответ из БД с источниками.
    """
    if not isinstance(question, str) or not question.strip():
        return 'Напиши свой вопрос текстом — например: «Как заказать справку об обучении?» или «Где медпункт?».'

    entries = await search_knowledge(question)
    if not entries:
        return NO_INFO_RESPONSE

    llm_text = await _query_ollama(question, entries)
    if not llm_text:
        return _build_fallback_answer(entries)

    sources = _collect_sources(entries)
    # Если модель сама не перечислила источники, обязательно прикрепляем блок источников.
    sources_block = _format_sources_block(sources)
    if sources and not any(src in llm_text for src in sources):
        return f'{llm_text}{sources_block}'
    return llm_text
