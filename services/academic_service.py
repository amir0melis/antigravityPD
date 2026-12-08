"""Задача №10: логика учёта успеваемости и расчёта баллов."""
import math

from database import repository as repo

DEFAULT_REQUIRED_POINTS = 60.0
DEFAULT_MAX_POINTS = 100.0
ABSOLUTE_MAX_POINTS = 1000.0

PASSING_NOTE = (
    'Балльный порог сам по себе не гарантирует зачёт: учитываются также '
    'обязательные работы и требования рабочей программы дисциплины.'
)


def _check_number(value: float, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f'Значение «{field_name}» должно быть числом')
    if value < 0:
        raise ValueError(f'Значение «{field_name}» не может быть отрицательным')
    return float(value)


def _clean_num(value: float) -> int | float:
    rounded = round(float(value), 2)
    return int(rounded) if rounded.is_integer() else rounded


def calculate_points(
    current: float,
    required: float,
    maximum: float | None = None,
) -> dict:
    """Рассчитать недостающие до порога баллы и прогресс по дисциплине.

    Для 42 баллов при пороге 60 ``missing`` равен 18.
    Достижение балльного порога само по себе не гарантирует зачёт.
    """
    cur = _check_number(current, 'текущие баллы')
    req = _check_number(required, 'порог зачёта')

    if maximum is not None:
        max_pts = _check_number(maximum, 'максимум баллов')
        if max_pts <= 0 or max_pts > ABSOLUTE_MAX_POINTS:
            raise ValueError(f'Максимум должен быть в диапазоне от 1 до {int(ABSOLUTE_MAX_POINTS)}')
        if cur > max_pts:
            raise ValueError('Набранные баллы не могут превышать максимум по дисциплине')
        if req > max_pts:
            raise ValueError('Порог зачёта не может превышать максимум по дисциплине')
    else:
        if cur > ABSOLUTE_MAX_POINTS or req > ABSOLUTE_MAX_POINTS:
            raise ValueError(f'Баллы не могут превышать {int(ABSOLUTE_MAX_POINTS)}')
        max_pts = max(DEFAULT_MAX_POINTS, req, cur)

    missing = max(0.0, req - cur)
    threshold_reached = cur >= req
    progress_to_required = 100.0 if req == 0 else min(100.0, round((cur / req) * 100, 1))
    progress_to_max = 0.0 if max_pts == 0 else min(100.0, round((cur / max_pts) * 100, 1))

    return {
        'current': _clean_num(cur),
        'required': _clean_num(req),
        'maximum': _clean_num(max_pts),
        'missing': _clean_num(missing),
        'threshold_reached': threshold_reached,
        'guaranteed_pass': False,
        'progress_percent': progress_to_max,
        'threshold_percent': progress_to_required,
        'note': PASSING_NOTE,
    }


async def update_points(
    user_id: int,
    subject: str,
    points: float,
    required: float = DEFAULT_REQUIRED_POINTS,
    maximum: float = DEFAULT_MAX_POINTS,
) -> dict:
    """Добавить или обновить баллы студента по дисциплине через ``save_points()``."""
    if not isinstance(subject, str) or not subject.strip():
        raise ValueError('Название дисциплины не может быть пустым')
    clean_subject = ' '.join(subject.strip().split())
    if len(clean_subject) > 120:
        raise ValueError('Название дисциплины слишком длинное')

    calc = calculate_points(points, required, maximum=maximum)
    await repo.save_points(
        user_id=user_id,
        subject=clean_subject,
        points=calc['current'],
        required=calc['required'],
        maximum=calc['maximum'],
    )
    return {'subject': clean_subject, **calc}


async def get_student_points(user_id: int) -> list[dict]:
    """Получить сохранённые дисциплины студента с расчётом недостающих баллов."""
    rows = await repo.get_points(user_id)
    enriched: list[dict] = []
    for row in rows:
        calc = calculate_points(
            row['current_points'],
            row['required_points'],
            maximum=row['max_points'],
        )
        enriched.append({
            'id': row.get('id'),
            'subject': row['subject'],
            'current_points': calc['current'],
            'required_points': calc['required'],
            'max_points': calc['maximum'],
            **calc,
        })
    return enriched


async def get_academic_summary(user_id: int) -> dict:
    """Сформировать общую сводку успеваемости студента по всем дисциплинам."""
    items = await get_student_points(user_id)
    if not items:
        return {
            'subjects_count': 0,
            'reached_count': 0,
            'needs_work_count': 0,
            'total_current': 0,
            'total_required': 0,
            'total_maximum': 0,
            'total_missing': 0,
            'average_percent': 0.0,
            'subjects': [],
            'note': PASSING_NOTE,
        }

    total_current = sum(float(i['current']) for i in items)
    total_required = sum(float(i['required']) for i in items)
    total_maximum = sum(float(i['maximum']) for i in items)
    total_missing = sum(float(i['missing']) for i in items)
    reached_count = sum(1 for i in items if i['threshold_reached'])
    avg_percent = round((total_current / total_maximum) * 100, 1) if total_maximum > 0 else 0.0

    return {
        'subjects_count': len(items),
        'reached_count': reached_count,
        'needs_work_count': len(items) - reached_count,
        'total_current': _clean_num(total_current),
        'total_required': _clean_num(total_required),
        'total_maximum': _clean_num(total_maximum),
        'total_missing': _clean_num(total_missing),
        'average_percent': avg_percent,
        'subjects': items,
        'note': PASSING_NOTE,
    }
