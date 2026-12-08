"""Задача №2: инициализация и подключение к SQLite."""
from pathlib import Path
import shutil
import sqlite3

from config import DB_PATH, ROOT

TEMPLATE_PATH = ROOT / 'data' / 'template.sqlite3'
SCHEMA_PATH = ROOT / 'data' / 'schema.sql'


def get_connection(path: Path | None = None) -> sqlite3.Connection:
    """Открыть соединение с SQLite с включёнными внешними ключами и Row-фабрикой."""
    target = Path(path) if path is not None else DB_PATH
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON;')
    return conn


def init_db(path: Path | None = None) -> Path:
    """Подготовить рабочую БД ``app.sqlite3``.

    Если рабочей БД ещё нет — копирует ``data/template.sqlite3`` (существующую БД
    не перезаписывает). Если шаблон отсутствует — создаёт пустую БД по ``schema.sql``.
    """
    target = Path(path) if path is not None else DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)

    if not target.exists():
        if TEMPLATE_PATH.exists() and TEMPLATE_PATH.resolve() != target.resolve():
            shutil.copy2(TEMPLATE_PATH, target)
        elif SCHEMA_PATH.exists():
            with get_connection(target) as conn:
                conn.executescript(SCHEMA_PATH.read_text(encoding='utf-8'))
        else:
            raise FileNotFoundError('Не найден ни data/template.sqlite3, ни data/schema.sql')
    elif SCHEMA_PATH.exists() and target.stat().st_size == 0:
        with get_connection(target) as conn:
            conn.executescript(SCHEMA_PATH.read_text(encoding='utf-8'))

    return target
