from database import repository
import math

"""Участник 11: расчёт баллов и проверенные правила дисциплин."""


def calculate_points(current: float, required: float) -> dict:
    # TODO: проверить значения и рассчитать недостающие баллы.
    if not math.isfinite(current) or not math.isfinite(required):
        raise ValueError("Некорректное числовое значение")
    result_dict = {
        "current": current,
        "required": required,
        "missing": 0.0
    }
    if current < 0 or required < 0:
        raise ValueError("Баллы не могут быть отрицательными")
    missing = max(0, required - current)
    result_dict["missing"] = missing
    return result_dict


async def get_student_points(user_id: int) -> list[dict]:
    points = await repository.get_points(user_id)
    return points

async def update_points(user_id: int, subject: str, points: float, required: float, maximum: float) -> None:
    if subject is None or subject.strip() == "":
        raise ValueError("Название дисциплины не может быть пустым")
    if not math.isfinite(points) or not math.isfinite(required) or not math.isfinite(maximum):
        raise ValueError("Некорректное числовое значение")
    if points > maximum or required > maximum:
        raise ValueError("Некорректное числовое значение")
    if points < 0 or required < 0:
        raise ValueError("Баллы не могут быть отрицательными")
    if maximum <= 0:
        raise ValueError("Максимальный балл должен быть больше нуля")

    await repository.save_points(user_id, subject.strip(), points, required, maximum)


async def get_academic_summary(user_id: int) -> dict:
    subjects = await get_student_points(user_id)
    tot_points = 0
    tot_maximum = 0
    completed_subjects = 0

    for subject in subjects:
        tot_points += subject["current_points"]
        tot_maximum += subject["max_points"]
        if subject["current_points"] >= subject["required_points"]:
            completed_subjects += 1

    progres = 0

    if tot_maximum > 0:
        progres = round(tot_points / tot_maximum * 100, 2)

    return {
        "total_subjects": len(subjects),
        "total_points": tot_points,
        "total_maximum": tot_maximum,
        "completed_subjects": completed_subjects,
        "progress": progres
    }