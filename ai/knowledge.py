"""Задача №8: поиск релевантных записей в базе знаний по ключевым словам."""
import re

from database.repository import get_knowledge

MAX_RESULTS = 3
MIN_SCORE = 3.5

# Общеупотребительные и вопросительные слова, совпадение по которым само по себе
# не делает запись подходящей (защита от случайных ответов на посторонние вопросы).
_STOPWORDS = {
    'а', 'без', 'более', 'будет', 'бы', 'был', 'была', 'были', 'было', 'быть',
    'в', 'вам', 'вас', 'весь', 'во', 'вот', 'все', 'всё', 'всего', 'всех', 'вы',
    'где', 'да', 'даже', 'для', 'до', 'его', 'ее', 'её', 'если', 'есть', 'еще',
    'ещё', 'же', 'за', 'здесь', 'и', 'из', 'или', 'им', 'их', 'к', 'как', 'какая',
    'какие', 'какой', 'каком', 'когда', 'кого', 'ком', 'кто', 'куда', 'ли', 'либо',
    'мне', 'много', 'могу', 'может', 'можно', 'мой', 'мои', 'моя', 'моей', 'моем',
    'мы', 'на', 'надо', 'наш', 'не', 'него', 'нее', 'неё', 'нет', 'ни', 'них', 'но',
    'ну', 'нужно', 'о', 'об', 'один', 'он', 'она', 'они', 'оно', 'от', 'очень',
    'по', 'под', 'после', 'почему', 'при', 'про', 'с', 'сам', 'свой', 'свои',
    'свою', 'себя', 'сейчас', 'сколько', 'со', 'так', 'также', 'такой', 'там',
    'тебе', 'тебя', 'тем', 'то', 'того', 'тоже', 'только', 'том', 'ты', 'у',
    'уже', 'хочу', 'чем', 'через', 'что', 'чтобы', 'чей', 'эта', 'эти', 'это',
    'этого', 'этой', 'этом', 'этот', 'эту', 'я', 'подскажи', 'скажи', 'расскажи',
    'помоги', 'пожалуйста', 'привет', 'здравствуйте', 'университет', 'вуз', 'политех',
}

# Синонимы и разговорные сокращения студентов -> канонические корни/слова из БД.
_SYNONYMS: dict[str, tuple[str, ...]] = {
    'общаг': ('общежит',),
    'общаж': ('общежит',),
    'стипух': ('стипенд',),
    'стипк': ('стипенд',),
    'академ': ('академическ',),
    'военкомат': ('арми', 'отсрочк', 'воинск'),
    'военк': ('воинск', 'отсрочк'),
    'призыв': ('отсрочк', 'арми'),
    'матпомощ': ('материальн', 'помощ'),
    'столовк': ('столов', 'буфет', 'ед', 'поест'),
    'жрат': ('поест', 'столов', 'ед'),
    'кушат': ('поест', 'столов', 'ед'),
    'микроволновк': ('разогрет', 'микроволновк'),
    'кампус': ('корпус', 'площадк'),
    'адрес': ('корпус', 'наход'),
    'доехат': ('добрат', 'доехат', 'маршрут'),
    'проехат': ('добрат', 'маршрут'),
    'коворкинг': ('библиотек', 'коворкинг', 'ноутбук'),
    'врач': ('медпункт', 'медицинск'),
    'болит': ('медпункт',),
    'плохо': ('медпункт',),
    'лк': ('личн', 'кабинет', 'лк'),
    'лмс': ('lms',),
    'хвост': ('пересдач', 'долг', 'задолженност'),
    'долг': ('пересдач', 'долг', 'задолженност'),
    'звонк': ('перв', 'пар', 'начина'),
    'экзамен': ('сесси', 'экзаменацион'),
    'сесси': ('сесси', 'зачетн', 'экзаменацион'),
}

_RUS_SUFFIX_RE = re.compile(
    r'(иями|ями|ами|иях|ого|его|ому|ему|ыми|ими|ость|ости|ение|ения|ание|ания|'
    r'ться|тся|ешь|ете|ать|ять|ить|ыть|ов|ев|ей|ий|ый|ой|ая|яя|ое|ее|ые|ие|'
    r'ам|ям|ах|ях|ом|ем|ую|юю|у|ю|а|я|о|е|ы|и|ь)$'
)


def _normalize(text: object) -> str:
    if not isinstance(text, str):
        return ''
    return text.lower().replace('ё', 'е').strip()


def _stem(token: str) -> str:
    if token.isdigit() or len(token) <= 3:
        return token
    stemmed = _RUS_SUFFIX_RE.sub('', token)
    return stemmed if len(stemmed) >= 3 else token[:4]


def _tokenize(text: object, drop_stopwords: bool = True) -> list[str]:
    norm = _normalize(text)
    if not norm:
        return []
    raw_tokens = re.findall(r'[а-яa-z0-9]+(?:-[0-9]+[а-яa-z]?)?', norm)
    tokens: list[str] = []
    for tok in raw_tokens:
        if drop_stopwords and tok in _STOPWORDS:
            continue
        if len(tok) == 1 and not tok.isdigit():
            continue
        tokens.append(tok)
    return tokens


def _stems_with_synonyms(tokens: list[str]) -> set[str]:
    stems: set[str] = set()
    for tok in tokens:
        s = _stem(tok)
        stems.add(s)
        stems.add(tok)
        for key, targets in _SYNONYMS.items():
            if tok.startswith(key) or s.startswith(key):
                stems.update(targets)
    return stems


def _stem_match(q_stem: str, doc_stems: set[str]) -> bool:
    if q_stem in doc_stems:
        return True
    if len(q_stem) >= 4:
        for ds in doc_stems:
            if len(ds) >= 4 and (ds.startswith(q_stem) or q_stem.startswith(ds)):
                return True
    return False


# Слова времени и общие слова («завтра», «сегодня», «неделя»), совпадения ТОЛЬКО по которым
# недостаточно, чтобы считать посторонний вопрос («курс биткоина завтра») учебным.
_WEAK_STEMS = {
    'сегодн', 'завтр', 'недел', 'ден', 'врем', 'начал', 'конец',
    'нов', 'друг', 'услуг', 'вопрос', 'ответ', 'данн', 'информац',
}


def _score_record(
    q_norm: str,
    q_tokens: list[str],
    q_stems: set[str],
    record: dict,
) -> float:
    question_norm = _normalize(record.get('question', ''))
    answer_norm = _normalize(record.get('answer', ''))
    raw_keywords = _normalize(record.get('keywords', ''))

    if q_norm and len(q_norm) >= 5 and q_norm == question_norm.rstrip('?.'):
        return 100.0

    kw_phrases = [p.strip() for p in re.split(r'[,;]+', raw_keywords) if p.strip()]
    kw_tokens = _tokenize(raw_keywords, drop_stopwords=True)
    q_field_tokens = _tokenize(question_norm, drop_stopwords=True)
    ans_tokens = _tokenize(answer_norm, drop_stopwords=True)

    kw_stems = {_stem(t) for t in kw_tokens} | set(kw_tokens)
    qf_stems = {_stem(t) for t in q_field_tokens} | set(q_field_tokens)
    ans_stems = {_stem(t) for t in ans_tokens} | set(ans_tokens)

    score = 0.0
    matched_query_tokens = 0
    strong_matches = 0

    # Фразовые совпадения по ключевым словам («справка об обучении», «материальная помощь»).
    for phrase in kw_phrases:
        if len(phrase) >= 4 and ' ' in phrase and phrase in q_norm:
            score += 6.0
            strong_matches += 1

    for tok in q_tokens:
        tok_stem = _stem(tok)
        is_weak = tok_stem in _WEAK_STEMS or tok in _WEAK_STEMS
        weight = 0.35 if is_weak else 1.0

        tok_variants = _stems_with_synonyms([tok])
        hit_kw = any(_stem_match(v, kw_stems) for v in tok_variants)
        hit_qf = any(_stem_match(v, qf_stems) for v in tok_variants)
        hit_ans = any(_stem_match(v, ans_stems) for v in tok_variants)

        if hit_kw or hit_qf or hit_ans:
            matched_query_tokens += 1
            if not is_weak:
                strong_matches += 1
        if hit_kw:
            score += 3.5 * weight
        if hit_qf:
            score += 2.5 * weight
        elif hit_ans:
            score += 1.0 * weight

        # Точное совпадение номера аудитории/формы («1307», «н-514», «а-107»).
        if any(ch.isdigit() for ch in tok) and (tok in kw_stems or tok in qf_stems or tok in ans_stems):
            score += 3.0
            strong_matches += 1

    if matched_query_tokens == 0 or strong_matches == 0:
        return 0.0

    # Если в запросе 3+ значимых слова, а совпало только одно без фразы — требуем уверенный хит в keywords и question.
    coverage = matched_query_tokens / max(len(q_tokens), 1)
    if len(q_tokens) >= 3 and matched_query_tokens == 1 and score < 5.5:
        return 0.0

    if matched_query_tokens >= 2:
        score += 2.0 * coverage

    return round(score, 3)


async def search_knowledge(question: str, category: str | None = None) -> list[dict]:
    """Найти до трёх наиболее подходящих записей базы знаний с источниками.

    Возвращает ``[]``, если запрос пустой, посторонний или совпадение слишком слабое.
    """
    if not isinstance(question, str) or not question.strip():
        return []

    q_norm = _normalize(question)
    q_tokens = _tokenize(q_norm, drop_stopwords=True)
    if not q_tokens:
        return []

    records = await get_knowledge(category=category)
    if not records:
        return []

    q_stems = _stems_with_synonyms(q_tokens)
    scored: list[tuple[float, int, dict]] = []
    for idx, rec in enumerate(records):
        if not isinstance(rec, dict):
            continue
        score = _score_record(q_norm, q_tokens, q_stems, rec)
        if score >= MIN_SCORE:
            scored.append((score, -idx, rec))

    if not scored:
        return []

    scored.sort(reverse=True)
    top_score = scored[0][0]
    # Отсекаем заведомо слабый «шум» относительно лидера.
    threshold = max(MIN_SCORE, top_score * 0.45)
    selected = [rec for score, _, rec in scored if score >= threshold][:MAX_RESULTS]
    return [
        {
            'id': r.get('id'),
            'category': r.get('category'),
            'question': r.get('question'),
            'answer': r.get('answer'),
            'keywords': r.get('keywords', ''),
            'source': r.get('source', ''),
            'checked_at': r.get('checked_at'),
            'is_demo': bool(r.get('is_demo', False)),
        }
        for r in selected
    ]
