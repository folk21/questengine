import logging
from dataclasses import dataclass
from uuid import uuid4

from questengine.domain.engine import GameEngine
from questengine.domain.model import Action, GameState, Option, RuleViolation
from .ports import Conflict, GameMaster, Repository, Turn


LOG = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class View:
    state: GameState
    title: str
    location: str
    inventory: tuple[str, ...]
    options: tuple[Option, ...]
    journal: tuple[str, ...] = ()


class GameService:
    def __init__(self, engine: GameEngine, repository: Repository, master: GameMaster):
        self.engine = engine
        self.repository = repository
        self.master = master

    def start(self, game_id: str | None = None) -> View:
        state = self.engine.initial_state(game_id or str(uuid4()))
        self.repository.create(state)
        return self._view(state)

    def view(self, game_id: str) -> View:
        return self._view(self.repository.load(game_id))

    def _view(self, state: GameState) -> View:
        options = self.engine.options(state)
        loc = self.engine.locations[state.location]
        return View(state, self.engine.world.title, loc.description, tuple(self.engine.items[i].name for i in sorted(state.inventory)), options, tuple(message for flag, message in self.engine.world.journal if flag in state.flags))

    def _context(self, state: GameState) -> str:
        view = self._view(state)
        return f"Location: {view.location}\nHP: {state.hp}/{state.max_hp}\nInventory: {', '.join(view.inventory)}\nStatus: {state.status}\nKnown clues: {'; '.join(view.journal)}"

    def play(self, game_id: str, request_id: str, expected_revision: int, command: Action | str) -> Turn:
        existing = self.repository.find(game_id, request_id)
        if existing is not None:
            return self._present(existing)
        state = self.repository.load(game_id)
        if state.revision != expected_revision:
            raise Conflict(self.engine.text("Game changed; refresh before submitting another action.", "Гульня змянілася. Абнаві сцэну.", "Игра изменилась. Обнови сцену."))
        if isinstance(command, str):
            if not command.strip() or len(command) > 1000:
                raise RuleViolation(self.engine.text("Enter an action of 1–1000 characters.", "Увядзі дзеянне даўжынёй 1–1000 сімвалаў.", "Введи действие длиной 1–1000 символов."))
            command = self.master.interpret(command, self.engine.options(state), self._context(state))
            if command is None:
                raise RuleViolation(self.engine.text("I could not match that action. Choose an available action or rephrase.", "Не ўдалося распазнаць дзеянне. Выберы кнопку або перафармулюй.", "Не удалось распознать действие. Выбери кнопку или переформулируй."))
        outcome = self.engine.resolve(state, command)
        turn = self.repository.commit(Turn(request_id, state.revision, outcome.state, command, outcome.events))
        return self._present(turn)

    def _present(self, turn: Turn) -> Turn:
        if turn.narrative is not None:
            return turn
        fallback = " ".join(event.message for event in turn.events)
        try:
            narrative = self.master.narrate(turn.events, self._context(turn.state)).strip()
            if not narrative or len(narrative) > 3000:
                narrative = fallback
        except Exception as exc:
            LOG.warning("Narration failed (%s); using authoritative events", type(exc).__name__)
            narrative = fallback
        return self.repository.present(turn, narrative)
