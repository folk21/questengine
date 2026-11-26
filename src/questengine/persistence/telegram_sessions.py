import sqlite3
from contextlib import closing
from pathlib import Path


class TelegramSessions:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with closing(self._connect()) as con, con:
            con.execute("""CREATE TABLE IF NOT EXISTS telegram_sessions (
                chat_id INTEGER PRIMARY KEY, generation INTEGER NOT NULL
            )""")

            con.execute("""CREATE TABLE IF NOT EXISTS telegram_languages (
                chat_id INTEGER PRIMARY KEY, language TEXT NOT NULL CHECK(language IN ('ru', 'be'))
            )""")

    def language(self, chat_id: int) -> str | None:
        with closing(self._connect()) as con:
            row = con.execute("SELECT language FROM telegram_languages WHERE chat_id = ?", (chat_id,)).fetchone()
            return row[0] if row else None

    def set_language(self, chat_id: int, language: str) -> None:
        if language not in {"ru", "be"}:
            raise ValueError("Unsupported language")
        with closing(self._connect()) as con, con:
            con.execute("""INSERT INTO telegram_languages VALUES (?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET language = excluded.language""", (chat_id, language))

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    def current(self, chat_id: int) -> int:
        with closing(self._connect()) as con:
            row = con.execute("SELECT generation FROM telegram_sessions WHERE chat_id = ?", (chat_id,)).fetchone()
            return row[0] if row else 0

    def activate(self, chat_id: int, generation: int) -> int:
        with closing(self._connect()) as con, con:
            con.execute("""INSERT INTO telegram_sessions VALUES (?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET generation = excluded.generation
                WHERE excluded.generation > telegram_sessions.generation""", (chat_id, generation))
            return con.execute("SELECT generation FROM telegram_sessions WHERE chat_id = ?", (chat_id,)).fetchone()[0]
