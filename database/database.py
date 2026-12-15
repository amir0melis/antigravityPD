"""Задача №2: инициализация рабочей SQLite-базы и подключение к ней."""
import shutil
import sqlite3
from pathlib import Path
from contextlib import closing

from config import DB_PATH

DATA_DIR = Path(__file__).resolve().parent.parent / 'data'
TEMPLATE_PATH = DATA_DIR / 'template.sqlite3'
SCHEMA_PATH = DATA_DIR / 'schema.sql'


def init_db(path: Path | None = None) -> None:
    """Создаёт рабочую БД из шаблона, если её ещё нет. Существующую не трогает."""
    db_path = Path(path) if path is not None else DB_PATH
    if db_path.exists():
        return
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if TEMPLATE_PATH.exists():
        shutil.copyfile(TEMPLATE_PATH, db_path)
        return
    # Шаблона нет: создаём пустую БД по схеме, чтобы бот всё равно запустился.
    schema = SCHEMA_PATH.read_text(encoding='utf-8')
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.executescript(schema)


def connect(path: Path | None = None) -> sqlite3.Connection:
    """Открывает рабочую БД (создав её при необходимости). Строки доступны по именам колонок."""
    db_path = Path(path) if path is not None else DB_PATH
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute('pragma foreign_keys = on')
    return conn
