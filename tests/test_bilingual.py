import sqlite3
import tempfile
from contextlib import closing
import unittest
from pathlib import Path
from unittest.mock import patch

from questengine.ai.compatible import CompatibleMaster
from questengine.ai.offline import OfflineMaster
from questengine.application.service import GameService
from questengine.domain.engine import GameEngine
from questengine.domain.model import Action, Status
from questengine.interfaces.telegram import BilingualTelegramBot
from questengine.persistence.sqlite import SQLiteRepository
from questengine.persistence.telegram_sessions import TelegramSessions
from questengine.worlds.silent_bell import SILENT_BELL
from questengine.worlds.silent_bell_ru import SILENT_BELL_RU
from test_silent_bell import COMMON, ARCHIVE, ISLAND, CRYPT, SANCTUARY, DAM, Dice, A
from test_telegram import FakeAPI


class BilingualTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / 'game.db'
        self.api = FakeAPI()
        self.restart()

    def restart(self):
        self.sessions = TelegramSessions(self.db)
        self.services = {w.language: GameService(GameEngine(w, Dice()), SQLiteRepository(self.db), OfflineMaster())
                         for w in (SILENT_BELL, SILENT_BELL_RU)}
        self.bot = BilingualTelegramBot(self.services, self.sessions, self.api)

    def message(self, text, mid=1, chat=42):
        self.bot.handle({'message': {'message_id': mid, 'chat': {'id': chat, 'type': 'private'}, 'text': text}})

    def callback(self, data, cid='lang', chat=42, sender=None):
        self.bot.handle({'callback_query': {'id': cid, 'data': data, 'from': {'id': chat if sender is None else sender},
                                           'message': {'chat': {'id': chat, 'type': 'private'}}}})

    def view(self, lang='ru', chat=42):
        return self.services[lang].view(f'telegram:{chat}:{self.sessions.current(chat)}')

    def test_language_menu_persistence_and_isolation(self):
        self.message('/start')
        self.assertIn('Здоровье: 80/100', self.api.messages[-1]['text'])
        self.message('/language', 2)
        buttons = self.api.messages[-1]['reply_markup']['inline_keyboard']
        self.assertEqual([r[0]['callback_data'] for r in buttons], ['lang:ru', 'lang:be'])
        self.callback('lang:be', sender=99)
        self.assertIsNone(self.sessions.language(42))
        self.callback('lang:be')
        self.assertEqual(self.sessions.language(42), 'be')
        self.assertIn('Здароўе', self.api.messages[-1]['text'])
        self.message('/start', chat=99)
        self.assertIn('Здоровье', self.api.messages[-1]['text'])
        self.restart()
        self.message('/status', 3)
        self.assertIn('Здароўе', self.api.messages[-1]['text'])
        self.message('/new', 4)
        self.assertEqual(self.sessions.language(42), 'be')
        self.message('/lang ru', 5)
        self.assertIn('Здоровье', self.api.messages[-1]['text'])

    def test_existing_save_and_buttons_survive_switch(self):
        service = self.services['be']
        service.start('telegram:42:7')
        self.sessions.activate(42, 7)
        service.play('telegram:42:7', 'old', 0, Action(A.MOVE, 'square'))
        service.play('telegram:42:7', 'old2', 1, Action(A.INSPECT, 'well'))
        before = self.view('be').state
        self.message('/language be', 8)
        options = self.api.messages[-1]['reply_markup']['inline_keyboard']
        old = next(r[0]['callback_data'] for r in options if r[0]['text'] == 'Распытаць старасту пра Ганну')
        self.message('/language ru', 9)
        self.assertEqual(before, self.view().state)
        self.message('/journal', 10)
        self.assertIn('Чёрная лента', self.api.messages[-1]['text'])
        self.callback(old, 'old-button')
        self.assertIn('head_heard', self.view().state.flags)
        self.assertIn('Староста говорит', self.api.messages[-2]['text'])
        self.callback(old, 'second-old-button')
        self.assertEqual(self.view().state.revision, 3)

    def test_full_quest_switching_languages(self):
        self.message('/start')
        route = COMMON + [(A.MOVE, 'square')] + ARCHIVE + ISLAND + CRYPT + SANCTUARY + [(A.INTERACT, 'compare_evidence'), (A.INTERACT, 'choose_truth'), (A.MOVE, 'truth_ending')]
        for i, (kind, target) in enumerate(route):
            language = 'be' if i % 2 else 'ru'
            self.message('/language ' + language, i + 2)
            view = self.view(language)
            other = self.view('ru' if language == 'be' else 'be')
            self.assertEqual(view.state, other.state)
            self.assertEqual([o.action for o in view.options], [o.action for o in other.options])
            label = next(o.label for o in view.options if o.action == Action(kind, target))
            data = next(r[0]['callback_data'] for r in self.api.messages[-1]['reply_markup']['inline_keyboard'] if r[0]['text'] == label)
            self.callback(data, f'action-{i}')
        self.assertEqual(self.view().state.status, Status.WON)
        self.assertEqual(self.view().state.revision, 50)
        self.message('/language ru', 100)
        self.assertIn('Приключение завершено', self.api.messages[-1]['text'])

    def test_russian_other_endings_and_failure(self):
        for choice, ending in [('choose_silence', 'silence_ending'), ('choose_escape', 'escape_ending')]:
            engine = self.services['ru'].engine
            state = engine.initial_state(choice)
            for kind, target in COMMON + DAM:
                state = engine.resolve(state, Action(kind, target)).state
            failure = engine.resolve(state, Action(A.INTERACT, 'cross_tunnel'))
            self.assertIn('Потеряно здоровья: 12', failure.events[0].message)
            for kind, target in SANCTUARY + [(A.INTERACT, choice), (A.MOVE, ending)]:
                outcome = engine.resolve(state, Action(kind, target))
                state = outcome.state
            self.assertEqual(state.status, Status.WON)
            self.assertIn('Финал:', outcome.events[-1].message)

    def test_legacy_session_schema(self):
        old_db = self.db.with_name('old.db')
        with closing(sqlite3.connect(old_db)) as con, con:
            con.execute('CREATE TABLE telegram_sessions (chat_id INTEGER PRIMARY KEY, generation INTEGER NOT NULL)')
            con.execute('INSERT INTO telegram_sessions VALUES (42, 17)')
        sessions = TelegramSessions(old_db)
        self.assertEqual(sessions.current(42), 17)
        sessions.set_language(42, 'be')
        self.assertEqual(sessions.current(42), 17)
        self.assertEqual(sessions.language(42), 'be')

    def test_russian_prompt(self):
        master = CompatibleMaster('http://localhost', 'fake', 'fake', language='ru')
        with patch.object(master, '_ask', return_value='Результат') as ask:
            master.narrate((), 'context')
        self.assertIn('Russian (ru)', ask.call_args.args[0])

    def test_language_command_registered(self):
        self.bot._register_commands()
        calls = [p for m, p in self.api.calls if m == 'setMyCommands']
        self.assertEqual(len(calls), 3)
        self.assertTrue(all(any(c['command'] == 'language' for c in p['commands']) for p in calls))
