import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from questengine.ai.offline import OfflineMaster
from questengine.application.service import GameService
from questengine.domain.engine import GameEngine
from questengine.interfaces.telegram import TelegramBot, TelegramError
from questengine.persistence.sqlite import SQLiteRepository
from questengine.persistence.telegram_sessions import TelegramSessions
from questengine.worlds.citadel import CITADEL


class Dice:
    def d20(self):
        return 15


class FakeAPI:
    def __init__(self):
        self.calls = []

    def call(self, method, **payload):
        self.calls.append((method, payload))
        return True

    @property
    def messages(self):
        return [payload for method, payload in self.calls if method == "sendMessage"]


class TelegramTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "game.db"
        self.api = FakeAPI()
        self.restart()

    def restart(self):
        self.service = GameService(GameEngine(CITADEL, Dice()), SQLiteRepository(self.db), OfflineMaster())
        self.sessions = TelegramSessions(self.db)
        self.bot = TelegramBot(self.service, self.sessions, self.api)

    def message(self, text, mid=1, chat=42, kind="private"):
        self.bot.handle({"update_id": mid, "message": {"message_id": mid, "chat": {"id": chat, "type": kind}, "text": text}})

    def callback(self, data, cid="a", chat=42, sender=None):
        self.bot.handle({"update_id": 100, "callback_query": {"id": cid, "from": {"id": chat if sender is None else sender}, "message": {"chat": {"id": chat, "type": "private"}}, "data": data}})

    def state(self, chat=42):
        return self.service.view(f"telegram:{chat}:{self.sessions.current(chat)}").state

    def button(self, label):
        return next(row[0]["callback_data"] for row in self.api.messages[-1]["reply_markup"]["inline_keyboard"] if row[0]["text"] == label)

    def test_start_and_buttons(self):
        self.message("/start")
        self.assertIn("HP: 80/100", self.api.messages[-1]["text"])
        data = self.button("Inspect chest")
        self.callback(data)
        self.assertIn("chest_searched", self.state().flags)
        self.assertIn("Take rusty key", str(self.api.messages[-1]))
        self.assertTrue(any(method == "answerCallbackQuery" for method, _ in self.api.calls))

    def test_stale_and_duplicate_buttons(self):
        self.message("/start")
        data = self.button("Pick lock on iron gate")
        self.callback(data)
        self.callback(data)
        self.callback(data, "second-click")
        self.assertEqual(self.state().revision, 1)
        self.assertIn("out of date", self.api.messages[-2]["text"])

    def test_free_text_duplicate_and_restart(self):
        self.message("Inspect chest", 5)
        self.restart()
        self.message("Inspect chest", 5)
        self.assertEqual(self.state().revision, 1)
        self.message("/start", 6)
        self.assertIn("Turn 1", self.api.messages[-1]["text"])

    def test_new_game_persisted_and_old_button_rejected(self):
        self.message("/start")
        old = self.button("Inspect chest")
        self.callback(old)
        self.message("/new", 10)
        self.restart()
        self.callback(old, "stale")
        self.message("Inspect chest", 8)
        self.message("/new", 10)
        self.assertEqual(self.state().revision, 0)
        self.assertEqual(self.sessions.current(42), 10)
        self.assertEqual(self.service.view("telegram:42:0").state.revision, 1)

    def test_users_are_isolated(self):
        self.message("Inspect chest", 1, 42)
        self.message("/start", 1, 99)
        self.assertEqual(self.state(42).revision, 1)
        self.assertEqual(self.state(99).revision, 0)
        self.callback(self.button("Inspect chest"), chat=99, sender=42)
        self.assertEqual(self.state(99).revision, 0)

    def test_allowlist(self):
        self.bot.allowed_chats = frozenset({42})
        self.message("/start", chat=99)
        self.assertEqual(self.api.calls, [])
        self.message("/start", chat=42)
        self.assertEqual(self.state().revision, 0)

    def test_group_ignored(self):
        self.message("/start", kind="group")
        self.assertEqual(self.api.calls, [])

    def test_full_quest(self):
        self.message("/start")
        for i, label in enumerate(("Inspect chest", "Take rusty key", "Use rusty key on iron gate", "Go to the library", "Inspect pedestal", "Take silver seal", "Go to the cellar", "Go to the guard hall", "Use silver seal on outer door", "Go to the courtyard")):
            self.callback(self.button(label), str(i))
        self.assertIn("Victory!", self.api.messages[-1]["text"])
        self.assertNotIn("reply_markup", self.api.messages[-1])

    def test_delivery_failure_does_not_reapply_turn(self):
        self.message("/start")
        original = self.api.call
        def fail(method, **payload):
            if method == "sendMessage":
                raise TelegramError(0)
            return original(method, **payload)
        with patch.object(self.api, "call", side_effect=fail), self.assertRaises(TelegramError):
            self.message("Inspect chest", 2)
        self.message("Inspect chest", 2)
        self.assertEqual(self.state().revision, 1)

    def test_long_narration_split_and_no_parse_mode(self):
        self.bot._send(42, "🙂" * 3000, [])
        self.assertEqual(len(self.api.messages), 2)
        self.assertTrue(all(len(msg["text"].encode("utf-16-le")) // 2 <= 4096 for msg in self.api.messages))
        self.assertNotIn("parse_mode", self.api.messages[-1])
