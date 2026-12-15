"""Участник 12: поиск корпусов и аудиторий."""


"""Задача №11: логика навигации (поиск аудиторий и корпусов).

Данные берутся из справочника аудиторий через ``get_rooms()`` (задача №2).
Ожидаемый формат записи в таблице ``rooms`` (см. docs/TASKS.md)::

    {'id': 1, 'room': 'Н405', 'building': 'Н', 'address': '...', 'floor': 4, 'source': '...'}

Обе функции возвращают список словарей с ключами ``room``, ``building``, ``floor``,
``address``, ``source``. Если совпадений нет или запрос пустой — возвращается ``[]``.
Ошибки доступа к БД не скрываются: их обрабатывает интерфейс (задача №4),
чтобы не выдавать технический сбой за отсутствие аудитории.
"""
from collections.abc import Mapping
import re
import sqlite3

from database.repository import get_rooms

# Латинские буквы, визуально совпадающие с русскими: пользователи часто вводят
# «H405» или «B-101» в английской раскладке вместо «Н405» и «В-101».
_LATIN_TO_CYRILLIC = str.maketrans({
    'A': 'А', 'B': 'В', 'C': 'С', 'E': 'Е', 'H': 'Н', 'K': 'К', 'M': 'М',
    'O': 'О', 'P': 'Р', 'T': 'Т', 'X': 'Х', 'Y': 'У',
    'a': 'а', 'b': 'в', 'c': 'с', 'e': 'е', 'h': 'н', 'k': 'к', 'm': 'м',
    'o': 'о', 'p': 'р', 't': 'т', 'x': 'х', 'y': 'у',
})

# Поясняющие слова перед номером аудитории, не являющиеся частью номера.
_ROOM_PREFIX = re.compile(
    r'^(?:(?:аудитория|ауд|кабинет|каб|лаборатория|лаб|помещение|пом)\b\.?\s*|№\s*)+'
)

# Служебные слова в названии корпуса: «Корпус А» и «А» — один и тот же корпус.
_BUILDING_STOPWORDS = {'корпус', 'корп'}

# Слова в адресе, которые не несут различительной нагрузки при поиске.
_ADDRESS_FILLER = {'г', 'город', 'москва', 'ул', 'улица', 'д', 'дом'}

# Сокращения адресных слов, которые не должны работать как инициалы названия улицы.
_NON_STREET_ABBR = {'г', 'ул', 'д'}

# Минимальная длина запроса/слова для поиска по префиксу или подстроке адреса,
# чтобы одна буква («а») не находила «Автозаводскую».
_MIN_PREFIX_LEN = 3

_RESULT_KEYS = ('room', 'building', 'floor', 'address', 'source')


def _is_valid_input(value: object) -> bool:
    """Допускаем только строки и целые числа, но не bool (в Python bool — подкласс int)."""
    return isinstance(value, (str, int)) and not isinstance(value, bool)


def _base(text: object) -> str:
    """Базовая нормализация: латиница -> кириллица, нижний регистр, ё -> е."""
    if not _is_valid_input(text):
        return ''
    return str(text).translate(_LATIN_TO_CYRILLIC).lower().replace('ё', 'е').strip()


def _clean_field(value: object) -> object:
    """Убрать лишние пробелы по краям строковых полей БД, сохранив числа и None."""
    return value.strip() if isinstance(value, str) else value


def _normalize_room_str(text: object) -> str:
    """Убрать префикс «ауд./лаб./№» и пробелы вокруг «/» в дробных номерах."""
    value = _ROOM_PREFIX.sub('', _base(text)).strip()
    return re.sub(r'(\d[а-яa-z]?)\s*/\s*(\d+)', r'\1/\2', value)


def _room_key(text: object) -> str:
    """Ключ номера аудитории: «Ауд. № Н-405» -> «н405», «204 / 1» -> «204/1»."""
    value = _normalize_room_str(text)
    # Сохраняем «/» только в дробных номерах (204/1), чтобы не смешивать с «2041»;
    # разделитель после буквенного префикса (Б/410) склеивается в «б410».
    value = re.sub(r'(\d[а-яa-z]?)/(\d+)', '\\1\x00\\2', value)
    value = re.sub(r'[^а-яa-z0-9\x00]+', '', value)
    return value.replace('\x00', '/')


def _split_room(text: object) -> tuple[str, str]:
    """Разделить номер на (префикс_корпуса, чистый_номер) для неполного ввода.

    Примеры: «Н-405а» -> ('н', '405а'), «1-311» -> ('1', '311'),
    «312» -> ('', '312'), «Столовая» -> ('', '').
    """
    normalized = _normalize_room_str(text)
    digit_building = re.match(r'^(\d)\s*[-.]\s*(\d{2,3}[а-яa-z]?(?:/\d+)?)$', normalized)
    if digit_building:
        return digit_building.group(1), digit_building.group(2)

    key = _room_key(text)
    alpha_building = re.match(r'^([а-яa-z]{1,4})(\d+[а-яa-z]?(?:/\d+)?)$', key)
    if alpha_building:
        return alpha_building.group(1), alpha_building.group(2)

    if re.match(r'^\d+[а-яa-z]?(?:/\d+)?$', key):
        return '', key

    return '', ''


def _words(text: object) -> list[str]:
    return re.findall(r'[а-яa-z0-9]+', _base(text))


def _building_tokens(text: object) -> list[str]:
    """Токены названия корпуса без служебного слова «корпус»."""
    words = _words(text)
    stripped = [w for w in words if w not in _BUILDING_STOPWORDS]
    return stripped or words


def _token_matches(query_token: str, target_token: str) -> bool:
    return query_token == target_token or (
        len(query_token) >= _MIN_PREFIX_LEN and target_token.startswith(query_token)
    )


def _building_matches(query: object, building: object) -> bool:
    """Совпадает ли запрос с названием корпуса из справочника."""
    q_tokens = _building_tokens(query)
    b_tokens = _building_tokens(building)
    if not q_tokens or not b_tokens:
        return False
    if ''.join(q_tokens) == ''.join(b_tokens):
        return True
    return all(any(_token_matches(qt, bt) for bt in b_tokens) for qt in q_tokens)


def _as_record(record: object) -> Mapping | dict | None:
    """Поддержать dict, любые Mapping и sqlite3.Row (который не наследуется от Mapping)."""
    if isinstance(record, Mapping):
        return record
    if isinstance(record, sqlite3.Row):
        return {key: record[key] for key in record.keys()}
    return None


def _address_token_matches(query_token: str, address_word: str, allow_abbr_expand: bool) -> bool:
    if _token_matches(query_token, address_word):
        return True
    # Совпадение по инициалу улицы: «Б. Семёновская» <-> «Большая Семёновская».
    if address_word not in _NON_STREET_ABBR:
        if len(query_token) == 1 and query_token.isalpha() and address_word.startswith(query_token):
            return True
        if (allow_abbr_expand and len(address_word) == 1 and address_word.isalpha()
                and len(query_token) >= _MIN_PREFIX_LEN and query_token.startswith(address_word)):
            return True
    return False


def _record_matches_building(query: object, record: Mapping) -> bool:
    """Проверка совпадения по названию корпуса или по адресу (в том числе в связке)."""
    if not _is_valid_input(query) or not _words(query):
        return False
    if _building_matches(query, record.get('building')):
        return True

    raw_tokens = _building_tokens(query)
    filtered = [w for w in raw_tokens if w not in _ADDRESS_FILLER]
    addr_tokens = filtered or raw_tokens
    if not any(len(t) >= _MIN_PREFIX_LEN for t in addr_tokens):
        return False

    norm_query = re.sub(r'\s+', ' ', _base(query))
    norm_address = re.sub(r'\s+', ' ', _base(record.get('address')))
    if len(norm_query) >= _MIN_PREFIX_LEN and norm_query in norm_address:
        return True

    addr_words = _words(record.get('address'))
    bldg_words = _building_tokens(record.get('building'))
    allow_abbr_expand = len(addr_tokens) >= 2
    return all(
        any(_address_token_matches(qt, aw, allow_abbr_expand) for aw in addr_words)
        or any(_token_matches(qt, bw) for bw in bldg_words)
        for qt in addr_tokens
    )


def _room_matches(q_key: str, q_prefix: str, q_number: str, record: Mapping) -> bool:
    r_key = _room_key(record.get('room'))
    if r_key == q_key:
        return True
    # Пользователь ввёл с буквой/цифрой корпуса («Б-410», «1-311»), а в БД номер без префикса («410»).
    if q_prefix and r_key == q_number and _building_matches(q_prefix, record.get('building')):
        return True
    # Пользователь ввёл только цифры номера («405» -> «Н405», «Б405»).
    if not q_prefix and q_number:
        _, r_number = _split_room(record.get('room'))
        if r_number == q_number:
            return True
    return False


def _to_result(record: Mapping) -> dict:
    return {key: _clean_field(record.get(key)) for key in _RESULT_KEYS}


def _unique(items: list[dict], key, enrich_fields: tuple[str, ...] = ()) -> list[dict]:
    """Удалить дубликаты, сохранив порядок справочника и дополнив пустые поля."""
    by_key: dict[tuple, dict] = {}
    result: list[dict] = []
    for item in items:
        marker = key(item)
        existing = by_key.get(marker)
        if existing is None:
            by_key[marker] = item
            result.append(item)
        else:
            for field in enrich_fields:
                if existing.get(field) in (None, '') and item.get(field) not in (None, ''):
                    existing[field] = item[field]
    return result


async def find_room(room: str, building: str | None = None) -> list[dict]:
    """Найти аудиторию по номеру и, при необходимости, отфильтровать по корпусу.

    Понимает разные варианты ввода: «Н405», «н 405», «Б-410», «ауд. № Н405»,
    «лаб. 205», латинские буквы вместо русских («H405», «B-101»), дробные
    номера («204 / 1»). Если введены только цифры и буква в БД не отделена,
    возвращаются подходящие аудитории из всех корпусов.
    """
    q_key = _room_key(room)
    if not q_key:
        return []

    has_building_filter = False
    if building is not None:
        if isinstance(building, str) and not building.strip():
            pass
        elif not _is_valid_input(building) or not _words(building):
            return []
        else:
            has_building_filter = True

    raw_rooms = await get_rooms() or []
    records = [
        rec for rec in (_as_record(r) for r in raw_rooms)
        if rec is not None and _room_key(rec.get('room')) and _words(rec.get('building'))
    ]
    if has_building_filter:
        records = [r for r in records if _record_matches_building(building, r)]

    q_prefix, q_number = _split_room(room)
    results = [
        _to_result(r) for r in records
        if _room_matches(q_key, q_prefix, q_number, r)
    ]
    return _unique(
        results,
        key=lambda r: (_room_key(r['room']), _base(r['building']), _base(r['address'])),
        enrich_fields=('floor', 'source'),
    )


async def find_building(query: str) -> list[dict]:
    """Найти корпус по названию или части адреса.

    Возвращает каждый корпус один раз с полями ``building``, ``address``,
    ``source`` (``room`` и ``floor`` равны ``None``, так как относятся к
    конкретной аудитории, а не к корпусу в целом).
    """
    if not _is_valid_input(query) or not _words(query):
        return []

    raw_rooms = await get_rooms() or []
    records = [
        rec for rec in (_as_record(r) for r in raw_rooms)
        if rec is not None
        and _words(rec.get('building'))
        and (_room_key(rec.get('room')) or _base(rec.get('address')))
    ]

    found = [
        {
            'room': None,
            'building': _clean_field(r.get('building')),
            'floor': None,
            'address': _clean_field(r.get('address')),
            'source': _clean_field(r.get('source')),
        }
        for r in records
        if _record_matches_building(query, r)
    ]
    return _unique(
        found,
        key=lambda r: (_base(r['building']), _base(r['address'])),
        enrich_fields=('source',),
    )
