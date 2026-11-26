import json
import logging
import re
import time
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from questengine.application.ports import Conflict
from questengine.application.service import GameService, View
from questengine.domain.model import Action, RuleViolation, Status


LOG = logging.getLogger(__name__)
CALLBACK = re.compile(r"q:(\d{1,12}):(\d{1,12}):(\d{1,4})", re.ASCII)
HELP = (
    "/start — Start or resume your adventure\n"
    "/status — Show the current scene\n"
    "/new — Start a new adventure (the old save is retained)\n"
    "/journal — Show discovered clues\n"
    "/help — Show this help\n\n"
    "Tap an action or type its label. In AI mode, you can describe an action in your own words."
)


HELP_BE = (
    "/start — Пачаць або працягнуць прыгоду\n"
    "/status — Паказаць бягучую сцэну\n"
    "/new — Пачаць новую гульню (старыя захаванні застануцца)\n"
    "/journal — Дзённік знойдзеных падказак\n"
    "/help — Даведка\n\n"
    "Націскай кнопкі або ўводзь іх назвы. У рэжыме AI можна апісваць дзеянні сваімі словамі."
)


HELP_RU = (
    "/start — Начать или продолжить приключение\n"
    "/status — Показать текущую сцену\n"
    "/new — Начать новую игру (старые сохранения останутся)\n"
    "/journal — Дневник найденных улик\n"
    "/help — Справка\n\n"
    "Нажимай кнопки или вводи их названия. В режиме AI можно описывать действия своими словами."
)


class Sessions(Protocol):
    def current(self, chat_id: int) -> int: ...
    def activate(self, chat_id: int, generation: int) -> int: ...


class LocalizedSessions(Sessions, Protocol):
    def language(self, chat_id: int) -> str | None: ...
    def set_language(self, chat_id: int, language: str) -> None: ...


class BotAPI(Protocol):
    def call(self, method: str, **payload: object) -> object: ...


class TelegramError(RuntimeError):
    def __init__(self, code: int, retry_after: int = 0):
        super().__init__(f"Telegram API error {code}")
        self.code = code
        self.retry_after = retry_after


class TelegramAPI:
    def __init__(self, token: str):
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
            raise ValueError("Invalid Telegram bot token format")
        self._base = f"https://api.telegram.org/bot{token}/"

    def call(self, method: str, **payload: object) -> object:
        req = Request(self._base + method, data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urlopen(req, timeout=35) as response:
                body = json.load(response)
        except HTTPError as exc:
            try:
                with exc:
                    body = json.load(exc)
                delay = int(body.get("parameters", {}).get("retry_after", 0))
            except (ValueError, TypeError, AttributeError, OSError):
                delay = 0
            raise TelegramError(exc.code, delay) from None
        except (URLError, OSError, ValueError):
            raise TelegramError(0) from None
        if not isinstance(body, dict) or not body.get("ok"):
            raise TelegramError(int(body.get("error_code", 0)) if isinstance(body, dict) else 0)
        return body.get("result")


class TelegramBot:
    def __init__(self, service: GameService, sessions: Sessions, api: BotAPI, allowed_chats: frozenset[int] | None = None):
        self.service = service
        self.sessions = sessions
        self.api = api
        self.allowed_chats = allowed_chats
        self.text = service.engine.text
        self.prefix = self.text("q", "qb", "qb")

    def _allowed(self, chat_id: int) -> bool:
        return self.allowed_chats is None or chat_id in self.allowed_chats

    @staticmethod
    def _game_id(chat_id: int, generation: int) -> str:
        return f"telegram:{chat_id}:{generation}"

    def _view(self, chat_id: int, generation: int) -> View:
        game_id = self._game_id(chat_id, generation)
        try:
            return self.service.view(game_id)
        except KeyError:
            try:
                return self.service.start(game_id)
            except Conflict:
                return self.service.view(game_id)

    def _send(self, chat_id: int, text: str, keyboard: list | None = None) -> None:
        # 1900 code points fit below Telegram's 4096 UTF-16-unit limit.
        chunks = [text[i:i + 1900] for i in range(0, len(text), 1900)] or [" "]
        for index, chunk in enumerate(chunks):
            args = {"chat_id": chat_id, "text": chunk}
            if index == len(chunks) - 1 and keyboard is not None:
                args["reply_markup"] = {"inline_keyboard": keyboard}
            self.api.call("sendMessage", **args)

    def _scene(self, chat_id: int, generation: int, view: View) -> None:
        state = view.state
        text = (f"{view.title} | {self.text('Turn', 'Ход', 'Ход')} {state.revision}\n\n{view.location}\n\n"
                f"{self.text('HP', 'Здароўе', 'Здоровье')}: {state.hp}/{state.max_hp}\n{self.text('Inventory', 'Заплечнік', 'Рюкзак')}: {', '.join(view.inventory) or self.text('empty', 'пусты', 'пусто')}")
        keyboard = [[{"text": option.label, "callback_data": f"{self.prefix}:{generation}:{state.revision}:{i}"}]
                    for i, option in enumerate(view.options)]
        if state.status != Status.ACTIVE:
            text += "\n\n" + self.text("Victory!" if state.status == Status.WON else "Game over.", "Прыгода завершана." if state.status == Status.WON else "Гульня скончана.", "Приключение завершено." if state.status == Status.WON else "Игра окончена.") + self.text(" Use /new to play again.", " Каб пачаць зноў, увядзі /new.", " Чтобы начать заново, введи /new.")
        self._send(chat_id, text, keyboard or None)

    def _play(self, chat_id: int, generation: int, view: View, request_id: str, command: Action | str) -> None:
        try:
            turn = self.service.play(view.state.game_id, request_id, view.state.revision, command)
        except (RuleViolation, Conflict) as exc:
            self._send(chat_id, self.text(str(exc), "Сцэна змянілася. Выберы актуальнае дзеянне.", "Сцена изменилась. Выбери актуальное действие.") if isinstance(exc, Conflict) else str(exc))
        except (OSError, ValueError, KeyError) as exc:
            LOG.warning("Turn request failed (%s)", type(exc).__name__)
            self._send(chat_id, self.text("Unable to complete the request. Your current game is shown below.", "Не ўдалося выканаць запыт. Ніжэй — бягучая сцэна.", "Не удалось выполнить запрос. Ниже — текущая сцена."))
        else:
            events = "\n".join(
                f"D20: {e.roll} / DC {e.difficulty} — {e.message}" if e.roll is not None else e.message
                for e in turn.events
            )
            narrative = turn.narrative or ""
            self._send(chat_id, events if narrative == " ".join(e.message for e in turn.events) else f"{narrative}\n\n{self.text('Game events', 'Падзеі', 'События')}:\n{events}")
        self._scene(chat_id, generation, self._view(chat_id, generation))

    def handle(self, update: dict) -> None:
        if "callback_query" in update:
            callback = update["callback_query"]
            self._callback(callback, f"tg:callback:{callback['id']}")
        elif "message" in update:
            message = update["message"]
            self._message(message, f"tg:message:{message['message_id']}")

    def _message(self, message: dict, request_id: str) -> None:
        chat = message.get("chat", {})
        if chat.get("type") != "private" or not isinstance(message.get("text"), str):
            return
        chat_id, message_id = chat["id"], message["message_id"]
        text = message["text"].strip()
        command = text.split(maxsplit=1)[0].split("@", 1)[0].lower() if text else ""
        if command == "/id":
            self._send(chat_id, f"Telegram chat ID: {chat_id}")
            return
        if not self._allowed(chat_id):
            return
        generation = self.sessions.current(chat_id)
        if command == "/journal":
            view = self._view(chat_id, generation)
            clues = "\n".join(f"• {clue}" for clue in view.journal) or self.text("No clues yet.", "Пакуль няма падказак.", "Пока нет улик.")
            self._send(chat_id, self.text("Journal", "Дзённік расследавання", "Дневник расследования") + "\n\n" + clues)
            return
        if command == "/help":
            self._send(chat_id, self.text(HELP, HELP_BE, HELP_RU))
            return
        if command == "/new":
            if message_id > generation:
                self._view(chat_id, message_id)
                generation = self.sessions.activate(chat_id, message_id)
            self._scene(chat_id, generation, self._view(chat_id, generation))
            return
        if command in {"/start", "/status"}:
            self._scene(chat_id, generation, self._view(chat_id, generation))
            return
        if command.startswith("/"):
            self._send(chat_id, self.text(HELP, HELP_BE, HELP_RU))
            return
        if message_id <= generation:
            return
        view = self._view(chat_id, generation)
        self._play(chat_id, generation, view, request_id, text)

    def _callback(self, callback: dict, request_id: str) -> None:
        try:
            self.api.call("answerCallbackQuery", callback_query_id=callback["id"])
        except TelegramError as exc:
            if exc.code != 400:
                raise
        chat = callback.get("message", {}).get("chat", {})
        if chat.get("type") != "private" or callback.get("from", {}).get("id") != chat.get("id"):
            return
        chat_id = chat["id"]
        if not self._allowed(chat_id):
            return
        generation = self.sessions.current(chat_id)
        data = callback.get("data") or ""
        match = CALLBACK.fullmatch("q:" + data.split(":", 1)[1]) if data.startswith(self.prefix + ":") else None
        view = self._view(chat_id, generation)
        if not match:
            self._send(chat_id, self.text("Invalid action. Please choose a current option.", "Няправільнае дзеянне. Выберы актуальную кнопку.", "Неверное действие. Выбери актуальную кнопку."))
        else:
            selected_generation, revision, index = map(int, match.groups())
            if selected_generation == generation and revision == view.state.revision and 0 <= index < len(view.options):
                self._play(chat_id, generation, view, request_id, view.options[index].action)
                return
            self._send(chat_id, self.text("This button is out of date. Please use the current scene.", "Гэтая кнопка састарэла. Скарыстайся бягучай сцэнай.", "Эта кнопка устарела. Воспользуйся текущей сценой."))
        self._scene(chat_id, generation, view)

    def _register_commands(self) -> None:
        self.api.call("setMyCommands", commands=[
            {"command": name, "description": description} for name, description in (
                ("start", self.text("Start or resume", "Пачаць або працягнуць", "Начать или продолжить")), ("status", self.text("Current scene", "Бягучая сцэна", "Текущая сцена")),
                ("new", self.text("New adventure", "Новая прыгода", "Новое приключение")), ("journal", self.text("Discovered clues", "Дзённік расследавання", "Дневник расследования")), ("help", self.text("Help", "Даведка", "Справка")))])
    def poll(self) -> None:
        self.api.call("getMe")
        self._register_commands()
        offset = None
        print("QuestEngine Telegram bot is running. Press Ctrl+C to stop.", flush=True)
        while True:
            try:
                args = {"timeout": 20, "allowed_updates": ["message", "callback_query"]}
                if offset is not None:
                    args["offset"] = offset
                updates = self.api.call("getUpdates", **args)
                for update in updates:
                    try:
                        self.handle(update)
                    except TelegramError as exc:
                        if exc.code not in {400, 403}:
                            raise
                        LOG.warning("Update delivery rejected (HTTP %s)", exc.code)
                    offset = update["update_id"] + 1
            except TelegramError as exc:
                if exc.code in {401, 404, 409}:
                    raise
                LOG.warning("Telegram connection error (%s); retrying", exc.code)
                time.sleep(max(2, min(300, exc.retry_after)))


class BilingualTelegramBot(TelegramBot):
    """Route each private chat to a locale-specific service sharing one game store."""

    def __init__(self, services: dict[str, GameService], sessions: LocalizedSessions,
                 api: BotAPI, allowed_chats: frozenset[int] | None = None,
                 default_language: str = "ru"):
        if set(services) != {"ru", "be"} or default_language not in services:
            raise ValueError("Expected Russian and Belarusian game services")
        if any(service.engine.world.language != language for language, service in services.items()):
            raise ValueError("Mismatched service language")
        if len({(s.engine.world.id, s.engine.world.version) for s in services.values()}) != 1:
            raise ValueError("Language services must share a world identity")
        super().__init__(services[default_language], sessions, api, allowed_chats)
        self.localized_sessions = sessions
        self.default_language = default_language
        self.bots = {lang: TelegramBot(service, sessions, api, allowed_chats) for lang, service in services.items()}

    def _language(self, chat_id: int) -> str:
        return self.localized_sessions.language(chat_id) or self.default_language

    def _language_menu(self, chat_id: int) -> None:
        current = self._language(chat_id)
        self._send(chat_id, "Выбери язык / Абяры мову", [
            [{"text": ("✓ " if current == lang else "") + label, "callback_data": f"lang:{lang}"}]
            for lang, label in (("ru", "Русский"), ("be", "Беларуская"))
        ])

    def _select_language(self, chat_id: int, language: str) -> None:
        self.localized_sessions.set_language(chat_id, language)
        bot = self.bots[language]
        bot._send(chat_id, bot.text("", "Мова: беларуская. Прагрэс захаваны.", "Язык: русский. Прогресс сохранён."))
        generation = self.sessions.current(chat_id)
        bot._scene(chat_id, generation, bot._view(chat_id, generation))

    def handle(self, update: dict) -> None:
        if "callback_query" in update:
            callback = update["callback_query"]
            chat = callback.get("message", {}).get("chat", {})
            if chat.get("type") != "private" or callback.get("from", {}).get("id") != chat.get("id"):
                return
            chat_id = chat["id"]
            if not self._allowed(chat_id):
                return
            data = callback.get("data") or ""
            if data.startswith("lang:"):
                try:
                    self.api.call("answerCallbackQuery", callback_query_id=callback["id"])
                except TelegramError as exc:
                    if exc.code != 400:
                        raise
                language = data.split(":", 1)[1]
                if language in self.bots:
                    self._select_language(chat_id, language)
                else:
                    self._language_menu(chat_id)
                return
        elif "message" in update:
            message = update["message"]
            chat = message.get("chat", {})
            if chat.get("type") != "private" or not isinstance(message.get("text"), str):
                return
            chat_id = chat["id"]
            parts = message["text"].strip().split(maxsplit=1)
            command = parts[0].split("@", 1)[0].lower() if parts else ""
            if command == "/id":
                self._send(chat_id, f"Telegram chat ID: {chat_id}")
                return
            if not self._allowed(chat_id):
                return
            if command in {"/language", "/lang"}:
                if len(parts) == 2 and parts[1].lower() in self.bots:
                    self._select_language(chat_id, parts[1].lower())
                else:
                    self._language_menu(chat_id)
                return
            if command == "/help":
                bot = self.bots[self._language(chat_id)]
                bot._send(chat_id, bot.text(HELP, HELP_BE, HELP_RU) + "\n\n" +
                          bot.text("", "/language — Змяніць мову", "/language — Сменить язык"))
                return
        else:
            return
        self.bots[self._language(chat_id)].handle(update)

    def _register_commands(self) -> None:
        for language in (None, "ru", "be"):
            bot = self.bots[language or self.default_language]
            commands = [
                {"command": name, "description": bot.text(en, be, ru)}
                for name, en, be, ru in (
                    ("start", "Start or resume", "Пачаць або працягнуць", "Начать или продолжить"),
                    ("status", "Current scene", "Бягучая сцэна", "Текущая сцена"),
                    ("new", "New adventure", "Новая прыгода", "Новое приключение"),
                    ("journal", "Discovered clues", "Дзённік расследавання", "Дневник расследования"),
                    ("language", "Change language", "Змяніць мову", "Сменить язык"),
                    ("help", "Help", "Даведка", "Справка"),
                )
            ]
            payload = {"language_code": language} if language else {}
            self.api.call("setMyCommands", commands=commands, **payload)
