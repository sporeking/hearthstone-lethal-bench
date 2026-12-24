"""Regression tests for the optional counterfactual histories."""
from dataclasses import replace
from itertools import combinations
import json
import unittest

from history.validation import blind_value
import puzzles
import replay
import run
from test_player import answer, tool_call
import verifier


class HistoryTests(unittest.TestCase):
    def test_public_witnesses_and_optimal_blind_scores(self):
        expected = {
            'HX01': (3, 3, '2/3'), 'HX02': (2, 4, '1/2'), 'HX03': (4, 6, '3/4'),
            'HX04': (2, 2, '1/2'), 'HX05': (2, 2, '1/2'), 'HX06': (2, 2, '1/2'),
            'HX07': (2, 4, '3/4'), 'HX08': (2, 2, '1/2'), 'HX09': (4, 8, '1/4'),
            'HX10': (16, 84, '5/8'),
        }
        self.assertEqual(puzzles.HISTORY_IDS, tuple(expected))
        self.assertTrue(set(expected).isdisjoint(puzzles.PUZZLE_IDS))
        for pid, counts in expected.items():
            with self.subTest(puzzle=pid):
                cert = verifier.verify_puzzle(pid)
                proof = cert['negative_controls']['history_required']
                self.assertEqual((proof['histories'], cert['world_count'], proof['blind_win']), counts)

    def test_every_pair_in_hx01_has_a_shared_solution(self):
        groups = verifier._history_groups(puzzles.get_puzzle('HX01').worlds)
        for pair in combinations(groups, 2):
            self.assertEqual(blind_value(pair), 1)
        self.assertLess(blind_value(groups), 1)

    def test_missing_deck_or_secret_order_is_rejected(self):
        for pid in ('HX03', 'HX09', 'HX10'):
            with self.subTest(puzzle=pid):
                worlds = puzzles.get_puzzle(pid).worlds
                # HX03 also has histories with just one distinct deck order.
                group = next(g for g in verifier._history_groups(worlds) if len(g) > 1)
                with self.assertRaisesRegex(verifier.VerificationError, 'hidden order'):
                    verifier._history_groups([w for w in worlds if w is not group[0]])

    def test_non_history_clues_are_rejected(self):
        game, other = puzzles.get_puzzle('HX08').worlds
        for changed in (replace(game, mana=2), replace(game, history=game.history[:-1])):
            with self.assertRaisesRegex(verifier.VerificationError, 'outside previous turns'):
                verifier._history_groups((changed, other))
        # The original verifier still rejects two different full histories.
        with self.assertRaisesRegex(verifier.VerificationError, 'public observations'):
            verifier.verify_initial(puzzles.get_puzzle('HX08'), (game, other))

    def test_runner_shares_requests_until_history_then_draw(self):
        def provider(messages, **kwargs):
            replies = [json.loads(m['content']) for m in messages if m['role'] == 'tool']
            if not replies:
                return answer([tool_call('view_board')])
            if len(replies) == 1:
                return answer([tool_call('view_history')])
            obs = replies[0] if len(replies) == 2 else replies[-1]['board']
            move = puzzles.get_puzzle('HX02').reference_policy(obs, lambda name, args: replies[1])
            return answer([tool_call('act', {'move': move})])

        traces = run.run_puzzle('HX02', complete_fn=provider)
        self.assertEqual(len(traces), 4)
        requests = {}
        for trace in traces.values():
            self.assertEqual(replay.verify_trace(trace, requests)['outcome'], 'win')
        # Board and history queries are shared. The first act depends on the
        # history, then each history forks again on the actual drawn card.
        calls = [e['call_index'] for e, _ in requests.values()]
        self.assertEqual([calls.count(i) for i in range(1, 5)], [1, 1, 2, 4])


if __name__ == '__main__':
    unittest.main()
