import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Iterator

from questengine.application.ports import Conflict, Turn
from questengine.domain.model import Action, ActionKind, Event, GameState, Status


def encode_state(state: GameState) -> str:
    data = asdict(state)
    data["inventory"] = sorted(state.inventory)
    data["flags"] = sorted(state.flags)
    return json.dumps(data)


def decode_state(payload: str) -> GameState:
    data = json.loads(payload)
    data["inventory"] = frozenset(data["inventory"])
    data["flags"] = frozenset(data["flags"])
    data["status"] = Status(data["status"])
    return GameState(**data)


def decode_turn(row: sqlite3.Row) -> Turn:
    action = json.loads(row["action"])
    return Turn(row["request_id"], row["before_revision"], decode_state(row["state"]), Action(ActionKind(action["kind"]), action["target"], action["item"]), tuple(Event(**e) for e in json.loads(row["events"])), row["narrative"])


class SQLiteRepository:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with self._connection() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS games (
                    id TEXT PRIMARY KEY, revision INTEGER NOT NULL, state TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS turns (
                    game_id TEXT NOT NULL REFERENCES games(id), request_id TEXT NOT NULL,
                    before_revision INTEGER NOT NULL, state TEXT NOT NULL,
                    action TEXT NOT NULL, events TEXT NOT NULL, narrative TEXT,
                    PRIMARY KEY (game_id, request_id), UNIQUE (game_id, before_revision)
                );
            """)

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        try:
            with con:
                yield con
        finally:
            con.close()

    def create(self, state: GameState) -> None:
        with self._connection() as con:
            try:
                con.execute("INSERT INTO games VALUES (?, ?, ?)", (state.game_id, state.revision, encode_state(state)))
            except sqlite3.IntegrityError as exc:
                raise Conflict("A game with that ID already exists.") from exc

    def load(self, game_id: str) -> GameState:
        with self._connection() as con:
            row = con.execute("SELECT state FROM games WHERE id = ?", (game_id,)).fetchone()
            if row is None:
                raise KeyError(game_id)
            return decode_state(row["state"])

    def _find(self, con: sqlite3.Connection, game_id: str, request_id: str) -> Turn | None:
        row = con.execute("SELECT * FROM turns WHERE game_id = ? AND request_id = ?", (game_id, request_id)).fetchone()
        return decode_turn(row) if row else None

    def find(self, game_id: str, request_id: str) -> Turn | None:
        with self._connection() as con:
            return self._find(con, game_id, request_id)

    def commit(self, turn: Turn) -> Turn:
        state = turn.state
        if state.revision != turn.before + 1:
            raise ValueError("Invalid turn revision")
        with self._connection() as con:
            con.execute("BEGIN IMMEDIATE")
            existing = self._find(con, state.game_id, turn.request_id)
            if existing is not None:
                return existing
            updated = con.execute("UPDATE games SET state = ?, revision = ? WHERE id = ? AND revision = ?", (encode_state(state), state.revision, state.game_id, turn.before))
            if updated.rowcount != 1:
                raise Conflict("Concurrent turn; refresh the game.")
            con.execute("INSERT INTO turns VALUES (?, ?, ?, ?, ?, ?, ?)", (state.game_id, turn.request_id, turn.before, encode_state(state), json.dumps(asdict(turn.action)), json.dumps([asdict(e) for e in turn.events]), turn.narrative))
            return turn

    def present(self, turn: Turn, narrative: str) -> Turn:
        with self._connection() as con:
            con.execute("UPDATE turns SET narrative = ? WHERE game_id = ? AND request_id = ? AND narrative IS NULL", (narrative, turn.state.game_id, turn.request_id))
            existing = self._find(con, turn.state.game_id, turn.request_id)
            if existing is None:
                raise KeyError(turn.request_id)
            return existing
