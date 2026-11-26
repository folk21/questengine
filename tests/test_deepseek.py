import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from questengine.ai.compatible import ProviderError
from questengine.ai.deepseek import DeepSeekMaster
from questengine.application.service import GameService
from questengine.bootstrap import main
from questengine.domain.engine import GameEngine
from questengine.persistence.sqlite import SQLiteRepository
from questengine.persistence.telegram_sessions import TelegramSessions
from questengine.interfaces.telegram import BilingualTelegramBot
from questengine.worlds.silent_bell import SILENT_BELL
from questengine.worlds.silent_bell_ru import SILENT_BELL_RU
from test_silent_bell import Dice
from test_telegram import FakeAPI


def response(content, finish='stop'):
    return io.BytesIO(json.dumps({'choices': [{'message': {'content': content}, 'finish_reason': finish}],
                                   'usage': {'prompt_tokens': 100, 'completion_tokens': 10}}).encode())


class DeepSeekTests(unittest.TestCase):
    def setUp(self):
        self.master = DeepSeekMaster('test-key')
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / 'game.db'
        self.service = GameService(GameEngine(SILENT_BELL_RU, Dice()), SQLiteRepository(self.db), self.master)
        self.view = self.service.start('game')

    def test_classifier_request(self):
        with patch('questengine.ai.compatible.urlopen', return_value=response('{"option": 0}')) as call:
            action = self.master.interpret('Пойду туда', self.view.options, 'context')
        self.assertEqual(action, self.view.options[0].action)
        req = call.call_args.args[0]
        payload = json.loads(req.data)
        self.assertEqual(req.full_url, 'https://api.deepseek.com/chat/completions')
        self.assertEqual(req.get_header('Authorization'), 'Bearer test-key')
        self.assertEqual(payload['model'], 'deepseek-flash')
        self.assertEqual(payload['thinking'], {'type': 'disabled'})
        self.assertEqual(payload['response_format'], {'type': 'json_object'})
        self.assertEqual(payload['max_tokens'], 128)

    def test_narration_request_locales(self):
        for lang, word in [('ru', 'Russian (ru)'), ('be', 'Belarusian (be)')]:
            master = DeepSeekMaster('test-key', language=lang)
            with patch('questengine.ai.compatible.urlopen', return_value=response('Story')) as call:
                self.assertEqual(master.narrate((), 'context'), 'Story')
            payload = json.loads(call.call_args.args[0].data)
            self.assertNotIn('response_format', payload)
            self.assertIn(word, payload['messages'][0]['content'])
            self.assertEqual(payload['max_tokens'], 400)

    def test_rejects_blank_truncated_and_malformed_responses(self):
        for raw in [response('   '), response('{"option": 0}', 'length'), io.BytesIO(b'{}')]:
            with patch('questengine.ai.compatible.urlopen', return_value=raw):
                with self.assertRaises(ProviderError):
                    self.master.interpret('input', self.view.options, '')

    def test_provider_failure_does_not_leak_key_or_mutate(self):
        error = HTTPError('https://api.deepseek.com', 401, 'test-key', {}, io.BytesIO(b'test-key'))
        with patch('questengine.ai.compatible.urlopen', side_effect=error):
            with self.assertRaisesRegex(ProviderError, '401') as caught:
                self.service.play('game', 'bad', 0, 'input')
        self.assertNotIn('test-key', str(caught.exception))
        self.assertEqual(self.service.view('game').state.revision, 0)

    def test_full_turn_and_idempotency(self):
        with patch('questengine.ai.compatible.urlopen', side_effect=[response('{"option": 0}'), response('История')]) as call:
            turn = self.service.play('game', 'one', 0, 'Свободное действие')
            replay = self.service.play('game', 'one', 0, 'Свободное действие')
        self.assertEqual(turn, replay)
        self.assertEqual(turn.narrative, 'История')
        self.assertEqual(turn.state.revision, 1)
        self.assertEqual(call.call_count, 2)

    def test_button_falls_back_after_timeout(self):
        with patch('questengine.ai.compatible.urlopen', side_effect=TimeoutError) as call:
            turn = self.service.play('game', 'one', 0, self.view.options[0].action)
        self.assertEqual(call.call_count, 1)
        self.assertEqual(turn.state.revision, 1)
        self.assertEqual(turn.narrative, ' '.join(e.message for e in turn.events))

    def test_smoke_check(self):
        with patch('questengine.ai.compatible.urlopen', return_value=response('{"ok": true}')) as call:
            self.master.check()
        self.assertEqual(call.call_count, 1)
        with patch('questengine.ai.compatible.urlopen', return_value=response('{"ok": 1}')):
            with self.assertRaises(ProviderError):
                self.master.check()

    def test_cli_check_without_telegram_or_database(self):
        with patch.dict(os.environ, {'DEEPSEEK_API_KEY': 'test-key'}, clear=True), patch('sys.argv', ['questengine', '--check-deepseek']), patch('questengine.ai.compatible.urlopen', return_value=response('{"ok": true}')), redirect_stdout(io.StringIO()) as stdout:
            main()
        self.assertIn('DeepSeek API check passed', stdout.getvalue())

    def test_paid_bot_requires_access_configuration(self):
        with patch.dict(os.environ, {'DEEPSEEK_API_KEY': 'test-key', 'TELEGRAM_BOT_TOKEN': '123:fake'}, clear=True), patch('sys.argv', ['questengine', '--telegram', '--deepseek', '--db', str(self.db)]), redirect_stderr(io.StringIO()) as stderr:
            with self.assertRaises(SystemExit) as caught:
                main()
        self.assertEqual(caught.exception.code, 2)
        self.assertIn('TELEGRAM_ALLOWED_CHAT_IDS', stderr.getvalue())

    def test_telegram_free_text_and_language_switch(self):
        api = FakeAPI()
        services = {w.language: GameService(GameEngine(w, Dice()), SQLiteRepository(self.db), DeepSeekMaster('test-key', language=w.language)) for w in (SILENT_BELL, SILENT_BELL_RU)}
        sessions = TelegramSessions(self.db)
        bot = BilingualTelegramBot(services, sessions, api, frozenset({42}))
        def send(text, mid, chat=42):
            bot.handle({'message': {'message_id': mid, 'chat': {'id': chat, 'type': 'private'}, 'text': text}})
        send('/id', 1, 99)
        self.assertIn('99', api.messages[-1]['text'])
        with patch('questengine.ai.compatible.urlopen', side_effect=[response('{"option": 0}'), response('Атмосферная сцена'), response('{"option": 0}'), response('Беларуская сцэна')]) as call:
            send('/start', 2)
            send('Хочу пойти дальше', 3)
            send('/language be', 4)
            send('Хачу пайсці далей', 5)
            send('unauthorized', 6, 99)
        self.assertEqual(call.call_count, 4)
        self.assertIn('Belarusian (be)', json.loads(call.call_args.args[0].data)['messages'][0]['content'])
        self.assertEqual(services['be'].view('telegram:42:0').state.revision, 2)
