"""Задача №8: поиск проверенных записей для ИИ и раздела справок."""
import re
import unicodedata

from database import repository


_WORDS = re.compile(r'[^\W_]+', re.UNICODE)
_STOP_WORDS = frozenset('''
    а без бы был была были было в вам вас весь во вот вы где да для до его
    ее если есть еще же за зачем здесь и из или им их к как какая какие
    какой когда кто куда ли мне мной мы на надо наш не него нее нет ни но
    ну о об он она они оно от по под пожалуйста при про с со так там то
    тоже тут ты у уже что чтобы это эта эти этот я мой моя мое мои можно
    нужно нужен нужна нужны получить получать сделать узнать подскажите
    расскажите какого какому каком каким какими какую каких кого кому кем
    ком чего чем почему откуда сколько скольких должен должна должны
    требуется заказать заказывать оформить оформлять подать подавать
    находится находятся находиться расположен расположена расположены
    расположено найти искать the a an and are as at be by can do for from how i in is it
    of on or please that the this to what when where which who with you
    get find request
'''.split())
_RUSSIAN_WORD = re.compile(r'[а-я]+')
# Ограниченная нормализация окончаний, не полноценный морфологический анализ.
# Длинные окончания проверяются первыми; короткие основы не сокращаются.
_ENDINGS = (
    'иями', 'ями', 'ами', 'иях', 'иям', 'ого', 'ему', 'ому', 'ыми', 'ими',
    'ией', 'ия', 'ию', 'ие', 'ии', 'ий', 'ая', 'яя', 'ое', 'ее', 'ые',
    'ый', 'ой', 'ую', 'юю', 'ых', 'их', 'ах', 'ях', 'ом', 'ем', 'ей',
    'ов', 'ев', 'ам', 'ям', 'а', 'я', 'у', 'ю', 'ы', 'и', 'е', 'о',
)


def _stem(word: str) -> str:
    if _RUSSIAN_WORD.fullmatch(word):
        for ending in _ENDINGS:
            if word.endswith(ending) and len(word) - len(ending) >= 4:
                return word[:-len(ending)]
    return word


def _terms(text: str) -> set[str]:
    # NFC не превращает служебные символы вроде № в слова (NFKC даёт "No").
    normalized = unicodedata.normalize('NFC', text).casefold().replace('ё', 'е')
    return {_stem(word) for word in _WORDS.findall(normalized)
            if (len(word) >= 2 or word.isdecimal()) and word not in _STOP_WORDS}


def _text(value: object) -> str:
    return value if isinstance(value, str) else ''


def _keyword_terms(value: object) -> set[str]:
    if isinstance(value, (list, tuple)):
        value = ' '.join(item for item in value if isinstance(item, str))
    return _terms(_text(value))


async def search_knowledge(question: str, category: str | None = None) -> list[dict]:
    """Вернуть до трёх записей с ответом и источником, не изменяя их.

    Ищем только в keywords и question: случайное слово внутри длинного
    ответа не должно делать запись релевантной. Совпадения в keywords
    имеют больший вес. При равном весе сохраняется порядок из БД.
    Номера сравниваются целиком: запись про 1305 не отвечает на вопрос
    про 1307. Точное совпадение номера приоритетнее общей инструкции.
    Ошибки репозитория передаются вызывающему коду, а не скрываются за [].
    """
    if not isinstance(question, str):
        raise TypeError('question must be a string')
    if category is not None:
        if not isinstance(category, str):
            raise TypeError('category must be a string or None')
        category = category.strip().casefold()
        if not category:
            raise ValueError('category must not be blank')

    query = _terms(question)
    query_words = {term for term in query if term.isalpha()}
    query_identifiers = query - query_words
    if not query_words:
        return []

    records = await repository.get_knowledge(category)
    ranked = []
    for record in records:
        if category is not None and _text(record.get('category')).strip().casefold() != category:
            continue
        if not _text(record.get('answer')).strip() or not _text(record.get('source')).strip():
            continue
        keyword_terms = _keyword_terms(record.get('keywords'))
        question_terms = _terms(_text(record.get('question')))
        keyword_matches = query_words & keyword_terms
        question_matches = query_words & question_terms
        score = 3 * len(keyword_matches) + len(question_matches)
        if not score:
            continue
        record_identifiers = {term for term in keyword_terms | question_terms
                              if not term.isalpha()}
        if query_identifiers and record_identifiers and not query_identifiers <= record_identifiers:
            continue
        # Номер уточняет совпадение по теме, но сам по себе не доказывает
        # релевантность: автобус 1307 не должен находить аудиторию 1307.
        identifier_matches = len(query_identifiers & record_identifiers)
        ranked.append((identifier_matches, score, record))

    ranked.sort(key=lambda item: item[:2], reverse=True)
    return [record for _, _, record in ranked[:3]]
