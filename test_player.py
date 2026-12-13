"""Public schemas, noninterference, verifier, provider, and offline roundtrips."""
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from engine import RULES, _CARDS, board, legal_moves, step
import player
import provider
import puzzles
import replay
import run
import verifier
from test_engine import fixture, play


class PublicToolsTests(unittest.TestCase):
    def setUp(self):
        self.g = puzzles.make_game('smoke01')

    def call(self, name, args=None):
        return player.execute_tool(self.g, name, {} if args is None else args)[1]

    def test_seven_strict_schemas_and_required_fields(self):
        self.assertEqual(len(player.TOOLS), 7)
        self.assertEqual(set(player.READ_ONLY_TOOLS), {'view_board', 'view_history', 'card_info', 'search_cards', 'view_decklist', 'view_rules'})
        for tool in player.TOOLS:
            self.assertEqual(tool['type'], 'function')
            self.assertIs(tool['function']['parameters']['additionalProperties'], False)
        for name, required in [('card_info', 'name'), ('act', 'move')]:
            schema = next(t['function']['parameters'] for t in player.TOOLS if t['function']['name'] == name)
            self.assertIn(required, schema['required'])
            with self.assertRaises(player.ToolError):
                self.call(name, {})

    def test_board_exact_fields_and_no_private_fields(self):
        b = self.call('view_board')
        self.assertEqual(set(b), {'mana', 'hero_health', 'hero_armor', 'enemy_health', 'enemy_armor', 'hero_power', 'power_available', 'fatigue', 'enemy_fatigue', 'deck_size', 'enemy_deck_size', 'enemy_hand_size', 'secret_count', 'minions_died_this_turn', 'echo_rune_active', 'friendly_spell_damage', 'friendly', 'enemy', 'hand', 'outcome', 'legal_moves'})
        expected = {'pos', 'id', 'name', 'attack', 'base_attack', 'health', 'max_health', 'ready', 'attacks_left', 'taunt', 'divine_shield', 'frozen', 'windfury', 'poisonous', 'reborn', 'silenced', 'charge', 'rush', 'spell_damage'}
        for minion in b['friendly'] + b['enemy']:
            self.assertEqual(set(minion), expected)
        self.assertEqual(set(b['hand'][0]), {'id', 'name', 'cost', 'base_cost'})
        text = json.dumps(b)
        for hidden in ('play_order', 'deck_multiset', 'Null Ward', 'Counterspell', 'Soul Ledger'):
            self.assertNotIn(hidden, text)

    def test_history_filter_query_pagination_and_counts(self):
        self.assertEqual(self.call('view_history')['total'], 4)
        self.assertEqual(self.call('view_history', {'query': 'DRAW'})['total'], 2)
        result = self.call('view_history', {'turn': 0, 'offset': 1, 'limit': 1})
        self.assertEqual((result['total'], result['returned']), (4, 1))
        self.assertEqual(result['events'][0]['card'], 'Counterspell')
        self.assertEqual(self.call('view_history', {'offset': 1000})['events'], [])
        self.assertEqual(self.call('view_history', {'limit': 0})['returned'], 0)
        self.assertEqual(self.call('view_history', {'turn': 100})['total'], 0)

    def test_card_info_exact_and_search_compact_max25(self):
        for name, card in _CARDS.items():
            with self.subTest(name=name):
                self.assertEqual(self.call('card_info', {'name': name}), {'name': name, **asdict(card)})
        found = self.call('search_cards')
        self.assertEqual(len(found), 25)
        self.assertEqual(set(found[0]), {'name', 'cost', 'kind', 'custom'})
        custom = self.call('search_cards', {'custom_only': True})
        self.assertEqual(len(custom), 7)
        self.assertTrue(all(c['custom'] for c in custom))
        self.assertEqual(len(self.call('search_cards', {'kind': 'secret', 'secret_class': 'Hunter'})), 5)
        self.assertEqual(self.call('search_cards', {'query': 'chrono'})[0]['name'], 'Chrono Spark')
        self.assertEqual(self.call('search_cards', {'query': 'not-a-card'}), [])

    def test_rules_index_exact_topic_and_decklist_accounting(self):
        self.assertEqual(set(self.call('view_rules')), set(RULES))
        for topic, text in RULES.items():
            self.assertEqual(self.call('view_rules', {'topic': topic}), {'topic': topic, 'text': text})
        decklist = self.call('view_decklist')
        self.assertEqual(decklist['starting_deck'], dict(Counter(self.g.starting_deck)))
        self.assertEqual(decklist['enemy_secret_pool'], ['Counterspell', 'Null Ward'])
        self.assertNotIn('remaining_deck', decklist)
        self.assertIsNone(player.execute_tool(fixture(starting_deck=None), 'view_decklist', {})[1]['starting_deck'])

    def test_arguments_reject_invalid_types_values_names(self):
        invalid = [('card_info', {}), ('card_info', {'name': 'fake'}), ('card_info', {'name': 1}),
                   ('act', {}), ('act', {'move': ''}), ('view_board', {'extra': 1}),
                   ('view_history', {'offset': -1}), ('view_history', {'limit': True}),
                   ('search_cards', {'custom_only': 1}), ('search_cards', {'kind': 'weapon'}),
                   ('view_rules', {'topic': 'fake'}), ('nope', {}), ('view_board', []), ('view_board', False)]
        for name, args in invalid:
            with self.subTest(name=name, args=args):
                with self.assertRaises(player.ToolError):
                    self.call(name, args)
                next_game, result = player.safe_execute_tool(self.g, name, args)
                self.assertIs(next_game, self.g)
                self.assertIn('error', result)

    def test_act_events_and_executor(self):
        move = self.g and 'play h1 Stonetusk Boar @ 1'
        next_game, reply = player.execute_tool(self.g, 'act', {'move': move})
        self.assertEqual(reply['board'], board(next_game))
        self.assertEqual(reply['events'], list(next_game.history[len(self.g.history):]))
        executor = player.ToolExecutor(self.g)
        self.assertEqual(executor.call('act', {'move': move}), reply)
        self.assertEqual(executor.game, next_game)

    def test_all_readonly_tools_identical_across_hidden_worlds(self):
        worlds = [puzzles.make_game('smoke01', b) for b in puzzles.branch_ids('smoke01')]
        # Include completely different active secrets with the same public count.
        worlds.append(replace(worlds[0], secrets=('Counterspell',)))
        for name, args in verifier._readonly_requests():
            with self.subTest(tool=name, args=args):
                observations = [run.dumps(player.execute_tool(w, name, args)[1]) for w in worlds]
                self.assertEqual(len(set(observations)), 1)

    def test_noninterference_through_common_history_then_public_draw_fork(self):
        worlds = [puzzles.make_game('smoke01', b) for b in puzzles.branch_ids('smoke01')]
        for move in ['play h1 Stonetusk Boar @ 1', 'attack f10 -> enemy hero', 'attack f3 -> enemy hero']:
            worlds = [step(w, move) for w in worlds]
            for name in ('view_board', 'view_history', 'view_decklist'):
                self.assertEqual(run.dumps(player.execute_tool(worlds[0], name, {})[1]), run.dumps(player.execute_tool(worlds[1], name, {})[1]))
        worlds = [step(w, 'play h2 Defile') for w in worlds]
        self.assertNotEqual(board(worlds[0]), board(worlds[1]))
        self.assertEqual({w.hand[0].name for w in worlds}, {'Arcane Shot', 'Soul Ledger'})


class PuzzleVerifierTests(unittest.TestCase):
    def test_smoke_certificate_negative_controls_and_branch_registry(self):
        p = verifier.verify_puzzle('smoke01')
        self.assertTrue(p['passed'], p)
        self.assertEqual((p['world_count'], p['public_fork_count'], p['min_reference_steps'], p['max_reference_steps']), (2, 1, 5, 5))
        self.assertTrue(p['negative_controls']['history_required']['passed'])
        self.assertTrue(p['negative_controls']['adaptive_required']['passed'])
        self.assertGreater(p['negative_controls']['adaptive_required']['exhaustive_nodes'], 0)
        self.assertEqual(puzzles.make_game('smoke01', 0), puzzles.make_game('smoke01', 'w000'))
        with self.assertRaises(ValueError):
            puzzles.make_game('smoke01', -1)

    def test_invalid_initial_states_rejected(self):
        p = puzzles.get_puzzle('smoke01')
        g = puzzles.make_game('smoke01')
        cases = [[g, g], [replace(g, deck=('Fireball', 'Soul Ledger'))],
                 [replace(g, secret_pool=('fake',))], [replace(g, enemy_deck_size=-1)],
                 [replace(g, hand=g.hand + (g.hand[0],))],
                 [g, replace(g, enemy_health=29)]]
        for worlds in cases:
            with self.subTest(worlds=len(worlds)):
                with self.assertRaises(verifier.VerificationError):
                    verifier.verify_initial(p, worlds)

    def test_burned_cards_count_but_generated_and_returned_do_not(self):
        g = fixture(hand=('Arcane Intellect',) + ('Fireball',) * 9, deck=('The Coin', 'Soul Ledger'), starting_deck=('The Coin', 'Soul Ledger'))
        a = play(g, 'Arcane Intellect')
        verifier.verify_initial(None, [a])
        broken = replace(a, history=tuple(e for e in a.history if not e.get('burned')))
        with self.assertRaises(verifier.VerificationError):
            verifier.verify_initial(None, [broken])

    def test_policy_receives_public_only_and_helper_cannot_act(self):
        p = puzzles.get_puzzle('smoke01')
        seen = []
        def policy(obs, helper):
            seen.append(obs)
            self.assertIsInstance(obs, dict)
            self.assertNotIn('secrets', obs)
            self.assertNotIn('deck', obs)
            with self.assertRaises(verifier.VerificationError):
                helper('act', {'move': 'end turn'})
            return 'end turn'
        verifier.run_policy(replace(p, reference_policy=policy), puzzles.make_game('smoke01'))
        self.assertEqual(len(seen), 1)

    def test_positioning_and_history_counterexamples_fail(self):
        p = puzzles.get_puzzle('smoke01')
        g = puzzles.make_game('smoke01')
        def wrong_position(obs, helper):
            return p.reference_policy(obs, helper).replace('Stonetusk Boar @ 1', 'Stonetusk Boar @ 3')
        final, _, _ = verifier.run_policy(replace(p, reference_policy=wrong_position), g)
        self.assertNotEqual(final.outcome, 'win')
        final, _, _ = verifier.run_policy(p, replace(g, history=()))
        self.assertNotEqual(final.outcome, 'win')
        self.assertTrue(verifier._open_loop_exists([fixture(hand=('Fireball',), enemy_health=6)])[0])

    def test_verifier_cli_json(self):
        with patch.object(verifier, 'PUZZLE_IDS', ('smoke01',)), patch('sys.stdout', new_callable=io.StringIO) as stdout:
            self.assertEqual(verifier.main(), 0)
        self.assertTrue(json.loads(stdout.getvalue())['passed'])


class ProviderTests(unittest.TestCase):
    @staticmethod
    def connection(body, status=200):
        connection = Mock()
        response = connection.getresponse.return_value
        response.status = status
        source = io.BytesIO(body)
        response.read.side_effect = source.read
        response.readline.side_effect = source.readline
        return connection

    @staticmethod
    def stream(chunks, done=True):
        # Multiline data, CRLF, metadata and comments are valid SSE framing.
        body = b': keepalive\r\n\r\nevent: message\r\nid: 1\r\n'
        for chunk in chunks:
            for line in json.dumps(chunk, ensure_ascii=False, indent=2).splitlines():
                body += b'data: ' + line.encode('utf-8') + b'\r\n'
            body += b'\r\n: ping\r\n\r\n'
        return body + (b'data: [DONE]\r\n\r\n' if done else b'')

    def test_environment_key_and_shlex_llmenv(self):
        with patch.dict(provider.os.environ, {provider.KEY_NAME: 'env-secret'}, clear=True):
            self.assertEqual(provider._key(), 'env-secret')
        with tempfile.TemporaryDirectory() as tmp, patch.dict(provider.os.environ, {}, clear=True), patch.object(provider.Path, 'home', return_value=Path(tmp)):
            for text in ["export OPENCODE_GO_API_KEY='quoted secret' # comment\n", 'OPENCODE_GO_API_KEY="quoted secret"\n']:
                (Path(tmp) / '.llmenv').write_text(text)
                self.assertEqual(provider._key(), 'quoted secret')
            (Path(tmp) / '.llmenv').write_text('export OPENCODE_GO_API_KEY=\nOTHER=x\n"unterminated')
            with self.assertRaises(provider.ProviderError):
                provider._key()

    def test_payload_headers_and_success_return(self):
        message = {'role': 'assistant', 'content': 'ok', 'reasoning_content': 'thought',
                   'tool_calls': [tool_call('view_board')]}
        connection = self.connection(b'\n' + json.dumps({'model': 'model', 'choices': [{'message': message, 'finish_reason': 'stop'}], 'usage': None}, indent=2).encode())
        messages = [{'role': 'user', 'content': 'private prompt'}]
        with patch.object(provider, '_key', return_value='key-secret'), patch.object(provider.http.client, 'HTTPSConnection', return_value=connection) as https:
            result = provider.complete(messages, player.TOOLS, session_id='session')
        https.assert_called_once_with('opencode.ai', timeout=240)
        args, kwargs = connection.request.call_args
        self.assertEqual(args, ('POST', '/zen/go/v1/chat/completions'))
        payload = json.loads(kwargs['body'])
        self.assertEqual(payload, {'model': 'deepseek-v4.1-flash', 'messages': messages, 'reasoning_effort': 'high',
                                   'tools': player.TOOLS, 'stream': True, 'stream_options': {'include_usage': True}})
        self.assertEqual(kwargs['headers'], {'Authorization': 'Bearer key-secret', 'Content-Type': 'application/json', 'x-opencode-session': 'session', 'User-Agent': 'llm-homework-hearthstone-v2/1.0'})
        self.assertEqual(result, {'message': message, 'model': 'model', 'usage': {}, 'finish_reason': 'stop'})
        connection.close.assert_called_once()

    def test_stream_assembles_content_reasoning_indexed_tools_and_final_usage(self):
        usage = {'prompt_tokens': 10, 'completion_tokens': 20, 'total_tokens': 30,
                 'completion_tokens_details': {'reasoning_tokens': 15}}
        chunks = [
            {'model': 'stream-model', 'usage': None, 'choices': [{'index': 0, 'delta': {'role': 'assistant', 'content': None, 'reasoning_content': '先'}}]},
            {'choices': [{'index': 1, 'delta': {'content': 'ignored'}, 'finish_reason': 'stop'},
                         {'index': 0, 'delta': {'content': 'Inspect ', 'reasoning_content': '思考', 'tool_calls': [
                             {'index': 1, 'id': 'call_', 'type': 'function', 'function': {'name': 'view_', 'arguments': '{'}}]}}]},
            {'choices': [{'index': 0, 'delta': {'tool_calls': [
                {'index': 1, 'id': 'b', 'function': {'name': 'board', 'arguments': '}'}},
                {'index': 0, 'id': 'call_a', 'type': 'function', 'function': {'name': 'card_', 'arguments': '{"na'}}]}}]},
            {'choices': [{'index': 0, 'delta': {'content': 'now.', 'reasoning_content': None, 'tool_calls': [
                {'index': 0, 'function': {'name': 'info', 'arguments': 'me":"Defile"}'}}]}}]},
            {'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'tool_calls'}]},
            {'choices': [], 'usage': usage},
        ]
        connection = self.connection(self.stream(chunks) + b'unread data after DONE')
        with patch.object(provider, '_key', return_value='key-secret'), patch.object(provider.http.client, 'HTTPSConnection', return_value=connection):
            result = provider.complete([], session_id='test')
        self.assertEqual(result, {'message': {'role': 'assistant', 'content': 'Inspect now.', 'reasoning_content': '先思考', 'tool_calls': [
            {'id': 'call_a', 'type': 'function', 'function': {'name': 'card_info', 'arguments': '{"name":"Defile"}'}},
            {'id': 'call_b', 'type': 'function', 'function': {'name': 'view_board', 'arguments': '{}'}}]},
            'model': 'stream-model', 'usage': usage, 'finish_reason': 'tool_calls'})
        connection.getresponse.return_value.read.assert_not_called()
        self.assertNotIn('tools', json.loads(connection.request.call_args.kwargs['body']))
        connection.close.assert_called_once()

    def test_stream_null_content_and_missing_usage_without_done(self):
        chunks = [{'model': 'model', 'choices': [{'delta': {'content': None, 'reasoning_content': 'thinking'}}]},
                  {'choices': [{'delta': {}, 'finish_reason': 'length'}]}]
        connection = self.connection(self.stream(chunks, done=False))
        with patch.object(provider, '_key', return_value='key-secret'), patch.object(provider.http.client, 'HTTPSConnection', return_value=connection) as https:
            result = provider.complete([], session_id='test', max_tokens=99, timeout=7, reasoning_effort='medium')
        self.assertEqual(result, {'message': {'role': 'assistant', 'content': None, 'reasoning_content': 'thinking'},
                                  'model': 'model', 'usage': {}, 'finish_reason': 'length'})
        https.assert_called_once_with(provider.HOST, timeout=7)
        payload = json.loads(connection.request.call_args.kwargs['body'])
        self.assertEqual((payload['max_tokens'], payload['reasoning_effort']), (99, 'medium'))
        connection.close.assert_called_once()

    def test_retryable_statuses_succeed_on_third_attempt(self):
        success = self.stream([{'model': 'model', 'choices': [{'delta': {'content': 'ok'}, 'finish_reason': 'stop'}]}])
        for status in (429, 500, 502, 503, 504, 524):
            with self.subTest(status=status):
                connections = [self.connection(b'private body key-secret', status), self.connection(b'', status), self.connection(success)]
                def backoff(delay):
                    connections[sleep.call_count - 1].close.assert_called_once()
                with patch.object(provider, '_key', return_value='key-secret'), patch.object(provider.http.client, 'HTTPSConnection', side_effect=connections) as https, patch.object(provider.time, 'sleep', side_effect=backoff) as sleep:
                    result = provider.complete([{'content': 'private prompt'}], session_id='same-session')
                self.assertEqual(result['message']['content'], 'ok')
                self.assertEqual(https.call_count, 3)
                self.assertEqual([c.args for c in sleep.call_args_list], [(0.5,), (1.0,)])
                for connection in connections:
                    connection.close.assert_called_once()
                    self.assertEqual(connection.request.call_args, connections[0].request.call_args)
                for connection in connections[:2]:
                    connection.getresponse.return_value.read.assert_not_called()
                    connection.getresponse.return_value.readline.assert_not_called()

    def test_status_retries_are_bounded_and_classified(self):
        connections = [self.connection(b'private body key-secret', 503) for _ in range(3)]
        with patch.object(provider, '_key', return_value='key-secret'), patch.object(provider.http.client, 'HTTPSConnection', side_effect=connections) as https, patch.object(provider.time, 'sleep') as sleep:
            with self.assertRaisesRegex(provider.ProviderError, '^Provider returned HTTP 503\\.$'):
                provider.complete([], session_id='test')
        self.assertEqual(https.call_count, 3)
        self.assertEqual(sleep.call_count, 2)
        for connection in connections:
            connection.close.assert_called_once()

    def test_transient_network_errors_retry_and_then_succeed(self):
        errors = [TimeoutError('private prompt key-secret'), ConnectionResetError('private body'),
                  provider.http.client.RemoteDisconnected('private body'), provider.http.client.IncompleteRead(b'private body')]
        success = json.dumps({'model': 'model', 'choices': [{'message': {'content': 'ok'}, 'finish_reason': 'stop'}]}).encode()
        for error in errors:
            with self.subTest(error=type(error).__name__):
                connections = [Mock(), Mock(), self.connection(success)]
                connections[0].request.side_effect = error
                connections[1].getresponse.side_effect = error
                with patch.object(provider, '_key', return_value='key-secret'), patch.object(provider.http.client, 'HTTPSConnection', side_effect=connections) as https, patch.object(provider.time, 'sleep') as sleep:
                    result = provider.complete([], session_id='test')
                self.assertEqual(result['message']['content'], 'ok')
                self.assertEqual(https.call_count, 3)
                self.assertEqual(sleep.call_count, 2)
                for connection in connections:
                    connection.close.assert_called_once()

    def test_stream_disconnect_retries_discard_partial_content_and_tools(self):
        partial = [{'model': 'model', 'choices': [{'delta': {'content': 'discard', 'reasoning_content': 'discard',
                    'tool_calls': [{'index': 0, 'id': 'discard', 'function': {'name': 'act', 'arguments': '{'}}]}}]}]
        success = self.stream([{'model': 'model', 'choices': [{'delta': {'content': 'ok'}, 'finish_reason': 'stop'}]}])
        for disconnect in ('eof', 'timeout'):
            with self.subTest(disconnect=disconnect):
                connections = [self.connection(self.stream(partial, done=False)), self.connection(success)]
                if disconnect == 'timeout':
                    read = connections[0].getresponse.return_value.readline.side_effect
                    def readline():
                        line = read()
                        if not line:
                            raise TimeoutError('private prompt')
                        return line
                    connections[0].getresponse.return_value.readline.side_effect = readline
                with patch.object(provider, '_key', return_value='key-secret'), patch.object(provider.http.client, 'HTTPSConnection', side_effect=connections) as https, patch.object(provider.time, 'sleep') as sleep:
                    result = provider.complete([], session_id='test')
                self.assertEqual(result, {'message': {'role': 'assistant', 'content': 'ok'}, 'model': 'model', 'usage': {}, 'finish_reason': 'stop'})
                self.assertEqual(https.call_count, 2)
                sleep.assert_called_once_with(0.5)
                for connection in connections:
                    connection.close.assert_called_once()

    def test_errors_safe_and_connection_closed(self):
        for status, body in [(403, b'private body key-secret'), (200, b'invalid private prompt'), (200, b'{}'), (200, b'{"choices":[],"model":"x"}')]:
            with self.subTest(status=status, body=body):
                connection = self.connection(body, status)
                with patch.object(provider, '_key', return_value='key-secret'), patch.object(provider.http.client, 'HTTPSConnection', return_value=connection) as https, patch.object(provider.time, 'sleep') as sleep:
                    with self.assertRaises(provider.ProviderError) as exc:
                        provider.complete([{'content': 'private prompt'}], session_id='test')
                for secret in ('key-secret', 'private', 'body', 'prompt'):
                    self.assertNotIn(secret, str(exc.exception))
                expected = {403: 'HTTP 403'}.get(status, {b'{}': 'KeyError', b'{"choices":[],"model":"x"}': 'IndexError'}.get(body, 'JSONDecodeError'))
                self.assertIn(expected, str(exc.exception))
                https.assert_called_once()
                sleep.assert_not_called()
                connection.close.assert_called_once()
        with patch.object(provider, '_key', return_value='key-secret'), patch.object(provider.http.client, 'HTTPSConnection', side_effect=OSError('key-secret private prompt')) as https, patch.object(provider.time, 'sleep') as sleep:
            with self.assertRaisesRegex(provider.ProviderError, '^Provider network or response error \\(OSError\\)\\.$'):
                provider.complete([], session_id='test')
        self.assertEqual(https.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_malformed_stream_is_classified_without_leaking_or_retrying(self):
        bodies = [b'data: private prompt key-secret\n\n', self.stream([{'error': {'message': 'private body key-secret'}}]),
                  self.stream([{'model': 'model', 'choices': [{'delta': {'tool_calls': [{'index': -1}]}}]}])]
        for body in bodies:
            with self.subTest(body=body):
                connection = self.connection(body)
                with patch.object(provider, '_key', return_value='key-secret'), patch.object(provider.http.client, 'HTTPSConnection', return_value=connection) as https, patch.object(provider.time, 'sleep') as sleep:
                    with self.assertRaises(provider.ProviderError) as exc:
                        provider.complete([], session_id='test')
                self.assertRegex(str(exc.exception), r'\((JSONDecodeError|ValueError)\)\.$')
                for secret in ('key-secret', 'private', 'body', 'prompt'):
                    self.assertNotIn(secret, str(exc.exception))
                https.assert_called_once()
                sleep.assert_not_called()
                connection.close.assert_called_once()


def tool_call(name, args=None, id='call'):
    return {'id': id, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args or {})}}


def answer(calls=None, finish='tool_calls', usage=None):
    message = {'role': 'assistant', 'content': None}
    if calls is not None:
        message['tool_calls'] = calls
    return {'message': message, 'model': 'mock-model', 'usage': usage or {'prompt_tokens': 10, 'completion_tokens': 2, 'total_tokens': 12}, 'finish_reason': finish}


class RunnerReplayTests(unittest.TestCase):
    def policy_provider(self, messages, tools, **kwargs):
        self.assertEqual(tools, player.TOOLS)
        self.assertEqual(kwargs['timeout'], 240)
        self.assertIsNone(kwargs['max_tokens'])
        if len(messages) == 2:
            self.assertEqual(messages, run.initial_messages('smoke01'))
            self.assertNotIn('Initial board', messages[1]['content'])
            self.assertNotIn('hero_health', messages[1]['content'])
            return answer([tool_call('view_board', id='b'), tool_call('view_history', id='h'),
                           tool_call('view_decklist', id='d'), tool_call('view_rules', {'topic': 'death_and_deathrattle'}, id='r'),
                           tool_call('search_cards', {'custom_only': True}, id='s'),
                           tool_call('card_info', {'name': 'Defile'}, id='i'), tool_call('card_info', {'name': 'Soul Ledger'}, id='c')])
        obs, history = None, None
        for message in messages:
            if message['role'] == 'tool':
                reply = json.loads(message['content'])
                if isinstance(reply, dict):
                    if 'legal_moves' in reply:
                        obs = reply
                    if 'board' in reply:
                        obs = reply['board']
                    if 'total' in reply and 'events' in reply:
                        history = reply
        move = puzzles.get_puzzle('smoke01').reference_policy(obs, lambda name, args: history)
        return answer([tool_call('act', {'move': move})])

    def test_mocked_branching_run_replay_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'run'
            # Patch the real client entry point: this is a complete offline run.
            with patch.object(provider, 'complete', side_effect=self.policy_provider) as complete:
                summary = run.run(out, puzzles=('smoke01',), workers=2)
            self.assertTrue(summary['overall']['all_won'])
            self.assertEqual(summary['overall']['outcome_counts'], {'win': 2})
            # 1 inspection + 4 shared moves + 2 separate follow-ups = 7 calls.
            self.assertEqual((summary['overall']['request_count'], complete.call_count), (7, 7))
            self.assertEqual(summary['overall']['usage']['total_tokens'], 84)
            self.assertEqual(summary['overall']['tool_calls']['act'], 6)
            self.assertEqual(summary['overall']['tool_calls']['card_info'], 2)
            checked = replay.verify_run(out)
            self.assertTrue(checked['passed'])
            self.assertEqual(checked['trace_count'], 2)
            self.assertEqual(checked['summary'], summary)
            traces = [json.loads(p.read_text().splitlines()[-1]) for p in out.glob('*.jsonl')]
            self.assertTrue(all(t['calls'] == 6 and t['outcome'] == 'win' for t in traces))
            with self.assertRaises(FileExistsError):
                run.run(out, puzzles=('smoke01',), complete_fn=self.policy_provider)

    def test_stopped_truncated_provider_error_and_loss(self):
        providers = {'stopped': lambda *a, **k: answer([], 'stop'),
                     'truncated': lambda *a, **k: answer([], 'length'),
                     'loss': lambda *a, **k: answer([tool_call('act', {'move': 'end turn'})])}
        def error(*args, **kwargs):
            raise provider.ProviderError('safe')
        providers['provider_error'] = error
        for expected, fn in providers.items():
            with self.subTest(outcome=expected), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / 'out'
                summary = run.run(out, puzzles=('smoke01',), complete_fn=fn)
                self.assertEqual(summary['overall']['outcome_counts'], {expected: 2})
                self.assertTrue(replay.verify_run(out)['passed'])
                self.assertEqual(summary['overall']['request_count'], 1)
                if expected == 'provider_error':
                    for path in out.glob('*.jsonl'):
                        events = [json.loads(line) for line in path.read_text().splitlines()]
                        self.assertEqual(next(e for e in events if e['type'] == 'response')['error'], 'safe')

    def test_provider_error_diagnostics_and_legacy_errors_replay(self):
        for diagnostic in ('Provider returned HTTP 524.', 'Provider network or response error (TimeoutError).', 'Provider request failed.'):
            with self.subTest(diagnostic=diagnostic), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / 'out'
                with patch.object(provider, 'complete', side_effect=provider.ProviderError(diagnostic)):
                    run.run(out, puzzles=('smoke01',))
                self.assertTrue(replay.verify_run(out)['passed'])
                events = [json.loads(line) for line in next(out.glob('*.jsonl')).read_text().splitlines()]
                self.assertEqual(events[2]['error'], diagnostic)
                for invalid in (None, 503, {'message': diagnostic}):
                    changed = deepcopy(events)
                    changed[2]['error'] = invalid
                    with self.assertRaises(replay.ReplayError):
                        replay.verify_trace(changed)
                events[2]['result'] = answer([], 'stop')
                with self.assertRaises(replay.ReplayError):
                    replay.verify_trace(events)

    def test_call_limit_replays_at_48(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            summary = run.run(out, puzzles=('smoke01',), complete_fn=lambda *a, **k: answer([tool_call('view_board')]))
            self.assertEqual(summary['overall']['outcome_counts'], {'limit': 2})
            self.assertEqual(summary['overall']['request_count'], run.MAX_CALLS)
            self.assertEqual(run.MAX_CALLS, 48)
            self.assertTrue(replay.verify_run(out)['passed'])

    def test_length_with_tool_calls_continues_and_multiple_acts_rejected(self):
        count = 0
        def fn(*args, **kwargs):
            nonlocal count
            count += 1
            if count == 1:
                return answer([tool_call('act', {'move': 'end turn'}, 'a'), tool_call('view_board', id='b'), tool_call('act', {'move': 'end turn'}, 'c')], 'length')
            return answer([], 'stop')
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            summary = run.run(out, puzzles=('smoke01',), complete_fn=fn)
            self.assertEqual(summary['overall']['outcome_counts'], {'stopped': 2})
            self.assertEqual(summary['overall']['request_count'], 2)
            events = [json.loads(x) for x in next(out.glob('*.jsonl')).read_text().splitlines()]
            tool_events = [e for e in events if e['type'] == 'tool']
            self.assertIn('error', tool_events[0]['reply'])
            self.assertIn('error', tool_events[2]['reply'])
            self.assertTrue(replay.verify_run(out)['passed'])

    def test_bad_json_unknown_tool_invalid_move_logged_and_replayed(self):
        calls = [tool_call('act', {'move': 'invalid'}), tool_call('unknown'), tool_call('card_info')]
        calls[0]['function']['arguments'] = '{invalid'
        count = 0
        def fn(*args, **kwargs):
            nonlocal count
            count += 1
            return answer(calls) if count == 1 else answer([], 'stop')
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            run.run(out, puzzles=('smoke01',), complete_fn=fn)
            self.assertTrue(replay.verify_run(out)['passed'])
        game = puzzles.make_game('smoke01')
        for call in [tool_call('act', {'move': 'invalid'}), tool_call('view_board'), None, {}, {'function': {'name': 'act', 'arguments': 12}}]:
            next_game, _ = run.apply_call(game, call)
            self.assertEqual(next_game, game)

    def test_replay_rejects_tampered_tool_final_request_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            run.run(out, puzzles=('smoke01',), complete_fn=self.policy_provider)
            trace_path = next(out.glob('*.jsonl'))
            original = trace_path.read_text()
            events = [json.loads(x) for x in original.splitlines()]
            edits = []
            changed = deepcopy(events)
            next(e for e in changed if e['type'] == 'tool')['reply']['mana'] = 999
            edits.append(changed)
            changed = deepcopy(events)
            changed[-1]['outcome'] = 'loss'
            edits.append(changed)
            changed = deepcopy(events)
            changed[-1]['board']['enemy_health'] = 30
            edits.append(changed)
            changed = deepcopy(events)
            changed[1]['messages'][1]['content'] += ' leaked secret'
            edits.append(changed)
            changed = deepcopy(events)
            tool_index = next(i for i, e in enumerate(changed) if e['type'] == 'tool')
            del changed[tool_index]
            edits.append(changed)
            for changed in edits:
                with self.subTest(edit=edits.index(changed)):
                    trace_path.write_text(''.join(json.dumps(e) + '\n' for e in changed))
                    with self.assertRaises(replay.ReplayError):
                        replay.verify_run(out)
            trace_path.write_text(original)
            summary_path = out / 'summary.json'
            summary = json.loads(summary_path.read_text())
            summary['overall']['usage']['total_tokens'] += 1
            summary_path.write_text(json.dumps(summary))
            with self.assertRaises(replay.ReplayError):
                replay.verify_run(out)

    def test_replay_rejects_missing_branch_and_unknown_extra_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            run.run(out, puzzles=('smoke01',), complete_fn=lambda *a, **k: answer([], 'stop'))
            path = next(out.glob('*.jsonl'))
            original = path.read_text()
            path.unlink()
            with self.assertRaises(replay.ReplayError):
                replay.verify_run(out)
            path.write_text(original)
            (out / 'extra.jsonl').write_text(original)
            with self.assertRaises(replay.ReplayError):
                replay.verify_run(out)

    def test_cli_options_and_replay_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            with patch.object(provider, 'complete', return_value=answer([], 'stop')), patch('sys.stdout', new_callable=io.StringIO) as stdout:
                run.main(['--out', str(out), '--puzzles', 'smoke01', '--workers', '2', '--max-tokens', '99'])
                self.assertEqual(json.loads(stdout.getvalue())['overall']['outcome_counts'], {'stopped': 2})
            with patch('sys.stdout', new_callable=io.StringIO) as stdout:
                self.assertEqual(replay.main([str(out)]), 0)
                self.assertTrue(json.loads(stdout.getvalue())['passed'])
            with patch('sys.stdout', new_callable=io.StringIO):
                self.assertEqual(replay.main([str(out / 'missing')]), 1)
        for kwargs in ({'workers': 0}, {'max_tokens': 0}, {'puzzles': ()}, {'puzzles': ('missing',)}):
            with self.assertRaises(ValueError):
                run.run('/tmp/unused-hearthstone-test-path', **kwargs)

    def test_player_cli(self):
        with patch('builtins.input', side_effect=['{"name":"view_board"}', '{bad', EOFError]), patch('sys.stdout', new_callable=io.StringIO) as stdout:
            player.main(['smoke01'])
        self.assertIn('legal_moves', stdout.getvalue())
        self.assertIn('error', stdout.getvalue())

    def test_json_null_arguments_are_rejected(self):
        game = puzzles.make_game('smoke01')
        with self.assertRaises(player.ToolError):
            player.execute_tool(game, 'view_board', None)
        for raw in ('null', '[]', 'false', '1', '"text"'):
            call = tool_call('view_board')
            call['function']['arguments'] = raw
            same, reply = run.apply_call(game, call)
            self.assertIs(same, game)
            self.assertIn('error', reply)


if __name__ == '__main__':
    unittest.main()
