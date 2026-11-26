import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from questengine.ai.compatible import CompatibleMaster
from questengine.ai.offline import OfflineMaster
from questengine.application.service import GameService
from questengine.domain.engine import GameEngine
from questengine.domain.model import Action, ActionKind, RuleViolation, Status
from questengine.interfaces.telegram import TelegramBot
from questengine.persistence.sqlite import SQLiteRepository
from questengine.persistence.telegram_sessions import TelegramSessions
from questengine.worlds.silent_bell import SILENT_BELL
from test_telegram import FakeAPI


class Dice:
    roll = 1

    def d20(self):
        return self.roll


A = ActionKind
COMMON = [(A.MOVE, 'square'), (A.MOVE, 'inn'), (A.INSPECT, 'wall_map'),
          (A.TAKE, 'map'), (A.INTERACT, 'ask_inn'), (A.MOVE, 'square'),
          (A.MOVE, 'mill'), (A.INSPECT, 'mill_floor'), (A.TAKE, 'key'),
          (A.TAKE, 'rope'), (A.INTERACT, 'talk_miller')]
ARCHIVE = [(A.INTERACT, 'ask_head'), (A.INSPECT, 'well'), (A.INTERACT, 'get_permit'),
           (A.TAKE, 'permit'), (A.INTERACT, 'show_permit'), (A.MOVE, 'archive'),
           (A.INSPECT, 'order'), (A.INTERACT, 'ask_archivist'), (A.TAKE, 'register'),
           (A.MOVE, 'square')]
ISLAND = [(A.MOVE, 'station'), (A.MOVE, 'hut'), (A.INTERACT, 'ask_healer'),
          (A.INTERACT, 'ask_bog'), (A.MOVE, 'marsh'), (A.INTERACT, 'repair_boat'),
          (A.MOVE, 'island'), (A.INSPECT, 'cross'), (A.INTERACT, 'open_box'),
          (A.TAKE, 'names'), (A.MOVE, 'marsh'), (A.MOVE, 'hut'), (A.MOVE, 'station'),
          (A.MOVE, 'square')]
CRYPT = [(A.MOVE, 'church'), (A.INSPECT, 'altar'), (A.INTERACT, 'moon'),
         (A.MOVE, 'crypt'), (A.INSPECT, 'niche'), (A.TAKE, 'seal'),
         (A.INTERACT, 'open_tunnel'), (A.MOVE, 'tunnel')]
DAM = [(A.MOVE, 'dam'), (A.INTERACT, 'talk_guard'), (A.TAKE, 'lever'),
       (A.INTERACT, 'safe_sluice'), (A.MOVE, 'tunnel')]
SANCTUARY = [(A.INTERACT, 'secure_tunnel'), (A.MOVE, 'sanctuary'), (A.INTERACT, 'talk_sister')]


class SilentBellTests(unittest.TestCase):
    def setUp(self):
        self.engine = GameEngine(SILENT_BELL, Dice())
        self.state = self.engine.initial_state('test')

    def steps(self, sequence):
        for kind, target in sequence:
            self.state = self.engine.resolve(self.state, Action(kind, target)).state

    def test_truth_full_quest(self):
        self.steps(COMMON + [(A.MOVE, 'square')] + ARCHIVE + ISLAND + CRYPT + SANCTUARY)
        self.steps([(A.INTERACT, 'compare_evidence'), (A.INTERACT, 'choose_truth')])
        with self.assertRaises(RuleViolation):
            self.steps([(A.INTERACT, 'choose_silence')])
        self.steps([(A.MOVE, 'truth_ending')])
        self.assertEqual(self.state.status, Status.WON)
        self.assertEqual(self.state.hp, 80)
        self.assertEqual(self.state.revision, 50)
        self.assertEqual(self.engine.options(self.state), ())

    def test_silence_and_evidence_required(self):
        self.steps(COMMON + DAM + SANCTUARY)
        with self.assertRaises(RuleViolation):
            self.steps([(A.INTERACT, 'compare_evidence')])
        self.steps([(A.INTERACT, 'choose_silence'), (A.MOVE, 'silence_ending')])
        self.assertEqual(self.state.status, Status.WON)

    def test_escape_and_no_shortcuts(self):
        with self.assertRaises(RuleViolation):
            self.steps([(A.MOVE, 'sanctuary')])
        self.steps(COMMON + DAM)
        with self.assertRaises(RuleViolation):
            self.steps([(A.MOVE, 'crypt')])
        self.steps(SANCTUARY + [(A.INTERACT, 'choose_escape'), (A.MOVE, 'escape_ending')])
        self.assertEqual(self.state.status, Status.WON)

    def test_wrong_symbol_does_not_open_crypt(self):
        self.steps(COMMON + [(A.MOVE, 'square'), (A.MOVE, 'church'), (A.INSPECT, 'altar'), (A.INTERACT, 'sun')])
        with self.assertRaises(RuleViolation):
            self.steps([(A.MOVE, 'crypt')])
        self.steps([(A.INTERACT, 'moon'), (A.MOVE, 'crypt')])

    def test_dice_failure_and_safe_alternative(self):
        self.steps(COMMON + DAM)
        result = self.engine.resolve(self.state, Action(A.INTERACT, 'cross_tunnel'))
        self.assertEqual(result.state.hp, 68)
        self.assertIn('12', result.events[0].message)
        self.assertNotIn('passage_safe', result.state.flags)
        self.state = result.state
        self.steps([(A.INTERACT, 'secure_tunnel')])
        self.assertIn('passage_safe', self.state.flags)
        self.assertEqual(self.state.hp, 68)

    def test_belarusian_telegram_full_quest_and_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / 'game.db'
            api = FakeAPI()
            service = GameService(self.engine, SQLiteRepository(db), OfflineMaster())
            bot = TelegramBot(service, TelegramSessions(db), api)
            bot.handle({'message': {'message_id': 1, 'chat': {'id': 42, 'type': 'private'}, 'text': '/start'}})
            self.assertIn('Здароўе: 80/100', api.messages[-1]['text'])
            game_id = 'telegram:42:0'
            for i, (kind, target) in enumerate(COMMON + DAM + SANCTUARY + [(A.INTERACT, 'choose_escape'), (A.MOVE, 'escape_ending')]):
                view = service.view(game_id)
                label = next(o.label for o in view.options if o.action == Action(kind, target))
                data = next(row[0]['callback_data'] for row in api.messages[-1]['reply_markup']['inline_keyboard'] if row[0]['text'] == label)
                bot.handle({'callback_query': {'id': str(i), 'from': {'id': 42}, 'message': {'chat': {'id': 42, 'type': 'private'}}, 'data': data}})
                if i == 5:
                    service = GameService(self.engine, SQLiteRepository(db), OfflineMaster())
                    bot = TelegramBot(service, TelegramSessions(db), api)
            self.assertEqual(service.view(game_id).state.status, Status.WON)
            self.assertIn('Апошні цягнік', service.engine.locations[service.view(game_id).state.location].name)
            self.assertIn('Прыгода завершана', api.messages[-1]['text'])
            self.assertNotIn('reply_markup', api.messages[-1])

    def test_model_prompt_language(self):
        master = CompatibleMaster('http://localhost', 'fake', 'fake', language='be')
        with patch.object(master, '_ask', return_value='Вынік') as ask:
            master.narrate((), 'context')
        self.assertIn('Belarusian', ask.call_args.args[0])
