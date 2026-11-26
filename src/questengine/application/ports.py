from dataclasses import dataclass
from typing import Protocol

from questengine.domain.model import Action, Event, GameState, Option


@dataclass(frozen=True, slots=True)
class Turn:
    request_id: str
    before: int
    state: GameState
    action: Action
    events: tuple[Event, ...]
    narrative: str | None = None


class Conflict(RuntimeError):
    pass


class Repository(Protocol):
    def create(self, state: GameState) -> None: ...
    def load(self, game_id: str) -> GameState: ...
    def find(self, game_id: str, request_id: str) -> Turn | None: ...
    def commit(self, turn: Turn) -> Turn: ...
    def present(self, turn: Turn, narrative: str) -> Turn: ...


class GameMaster(Protocol):
    def interpret(self, text: str, options: tuple[Option, ...], context: str) -> Action | None: ...
    def narrate(self, events: tuple[Event, ...], context: str) -> str: ...
