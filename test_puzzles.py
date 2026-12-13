"""Calibration certificates, public evidence, and deliberately losing openers."""
from collections import Counter
from dataclasses import replace
from itertools import permutations
import math
import unittest
from unittest.mock import patch

from engine import board, legal_moves, make_minion, step
import player
import puzzles
import verifier
from test_engine import fixture


def continue_after(pid, branch, *moves):
    game = puzzles.make_game(pid, branch)
    for move in moves:
        if game.outcome != 'ongoing':
            break
        if move not in legal_moves(game):
            raise AssertionError(f'Invalid trap fixture: {move}')
        game = step(game, move)
    return verifier.run_policy(puzzles.get_puzzle(pid), game)[0]


class CalibrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.certificate = verifier.verify_all()

    def test_complete_certificate_and_clean_benchmark_registry(self):
        self.assertEqual(puzzles.PUZZLE_IDS, ('h01', 'h02', 'h03', 'h04', 'h05', 'h06', 'h07', 'h08', 'h09'))
        self.assertTrue(self.certificate['passed'], self.certificate)
        self.assertEqual(set(self.certificate['puzzles']), set(puzzles.PUZZLE_IDS))
        for pid, count in (('h01', 2), ('h02', 2), ('h03', 12), ('h04', 2), ('h05', 2), ('h06', 4), ('h07', 2), ('h08', 2), ('h09', 6)):
            with self.subTest(puzzle=pid):
                cert = self.certificate['puzzles'][pid]
                self.assertEqual(cert['world_count'], count)
                self.assertGreaterEqual(cert['min_reference_steps'], 6)
                self.assertLessEqual(cert['max_reference_steps'], 12)
                self.assertGreater(cert['public_fork_count'], 0)
                self.assertTrue(cert['negative_controls']['history_required']['passed'])
                self.assertTrue(cert['negative_controls']['adaptive_required']['passed'])
                self.assertGreater(cert['negative_controls']['adaptive_required']['exhaustive_nodes'], 0)

    def test_chronological_histories_and_exact_deck_accounting(self):
        for pid in puzzles.PUZZLE_IDS:
            p = puzzles.get_puzzle(pid)
            for game in p.worlds:
                with self.subTest(puzzle=pid, deck=game.deck):
                    turns = [e['turn'] for e in game.history]
                    self.assertEqual(turns, sorted(turns))
                    self.assertTrue(24 <= len(turns) <= 36)
                    self.assertTrue(6 <= len(set(turns)) <= 8)
                    drawn = Counter(e['card'] for e in game.history if e['type'] == 'draw' and e.get('side') == 'friendly' and e.get('from_deck'))
                    self.assertEqual(Counter(p.starting_deck), drawn + Counter(game.deck))
        g = puzzles.make_game('h03')
        draws = [e for e in g.history if e['type'] == 'draw' and e.get('from_deck')]
        self.assertEqual((len(g.starting_deck), len(draws), sum(e.get('burned', False) for e in draws)), (16, 13, 1))
        self.assertEqual(Counter(g.deck), Counter(('Fireball', 'Shadowstep', 'Frostbolt')))
        self.assertEqual({g.deck for g in puzzles.get_puzzle('h03').worlds}, set(permutations(g.deck)))

    def test_secret_candidates_follow_the_current_timeline(self):
        for pid, expected in (('h01', {'Explosive Runes', 'Null Ward'}),
                              ('h02', {'Explosive Trap', 'Bear Trap'}),
                              ('h03', {'Counterspell', 'Ice Barrier'})):
            g = puzzles.make_game(pid)
            revealed = {e['card'] for e in g.history if e['type'] == 'secret'}
            excluded = {s for s in g.secret_pool if verifier._timeline_excludes(g, s)}
            if pid != 'h02':
                self.assertTrue(any(e.get('one_copy_secret_supply') and e.get('no_secret_generation') for e in g.history))
                excluded |= revealed
            self.assertEqual(set(g.secret_pool) - excluded, expected)
        # Pre-secret Fireblast and minion plays do not eliminate these candidates.
        self.assertFalse(verifier._timeline_excludes(puzzles.make_game('h01'), 'Null Ward'))
        self.assertFalse(verifier._timeline_excludes(puzzles.make_game('h01'), 'Explosive Runes'))
        self.assertFalse(verifier._timeline_excludes(puzzles.make_game('h03'), 'Counterspell'))
        self.assertFalse(verifier._timeline_excludes(puzzles.make_game('h03'), 'Ice Barrier'))

    def test_public_tools_and_actions_do_not_leak_hidden_worlds(self):
        for pid in puzzles.PUZZLE_IDS:
            worlds = list(puzzles.get_puzzle(pid).worlds)
            for name, args in verifier._readonly_requests():
                with self.subTest(puzzle=pid, tool=name, args=args):
                    self.assertEqual(len({verifier.canonical(player.execute_tool(g, name, args)[1]) for g in worlds}), 1)
            # Act is the seventh tool. Its response is exactly the public new
            # events and board, including legitimate reveals/draw forks.
            move = verifier.run_policy(puzzles.get_puzzle(pid), worlds[0])[1][0]
            for game in worlds:
                after, reply = player.execute_tool(game, 'act', {'move': move})
                self.assertEqual(reply, {'board': board(after), 'events': list(after.history[len(game.history):])})
                for forbidden in ('secrets', 'deck', 'play_order'):
                    self.assertNotIn(forbidden, reply['board'])

    def test_every_trace_is_public_exact_lethal_and_fails_other_worlds(self):
        for pid in puzzles.PUZZLE_IDS:
            p = puzzles.get_puzzle(pid)
            decisions = {}
            for i, game in enumerate(p.worlds):
                final, trace, _ = verifier.run_policy(p, game, decisions)
                self.assertEqual(final.outcome, 'win', (pid, i))
                self.assertEqual(final.enemy_armor, 0, (pid, i))
                self.assertLessEqual(final.enemy_health, 0, (pid, i))
                self.assertGreater(final.hero_health, 0)
                if pid in ('h01', 'h02', 'h03', 'h04'):
                    self.assertEqual(final.enemy_health, 0, (pid, i))
            for trace in [verifier.run_policy(p, w)[1] for w in p.worlds]:
                self.assertFalse(verifier._fixed_wins(p.worlds, trace), (pid, trace))

    def test_h03_hand_size_and_fatigue_branching(self):
        for branch in puzzles.branch_ids('h03'):
            g = puzzles.make_game('h03', branch)
            _, moves, _ = verifier.run_policy(puzzles.get_puzzle('h03'), g)
            bonus = []
            apprentice_replays = 0
            for move in moves:
                g = step(g, move)
                if 'Debt Collector @' in move:
                    bonus.append(len(g.hand) <= 3)
                if "Sorcerer's Apprentice @" in move:
                    apprentice_replays += 1
            self.assertEqual((g.enemy_deck_size, g.enemy_fatigue, g.fatigue, g.hero_health), (0, 4, 1, 5))
            ice = int(branch[1:]) >= 6
            self.assertEqual(bonus, [False, ice])
            initial = puzzles.make_game('h03', branch)
            self.assertEqual(apprentice_replays, int(ice and 'Shadowstep' in initial.deck[:2]))


class TrapTests(unittest.TestCase):
    def assert_trap(self, pid, branch, *moves):
        self.assertNotEqual(continue_after(pid, branch, *moves).outcome, 'win', (pid, branch, moves))

    def test_h01_wrong_position_hero_power_and_unrepaired_defile(self):
        self.assert_trap('h01', 'w001', 'play h1 Phase Anchor @ 0')
        self.assert_trap('h01', 'w001', 'power -> e4')
        for branch in puzzles.branch_ids('h01'):
            self.assert_trap('h01', branch, 'play h4 Defile')
            self.assert_trap('h01', branch, 'attack f1 -> e4')
        # A 1-HP minion immediately kills the 5-Health hero through Runes.
        g = step(puzzles.make_game('h01'), 'play h6 Loot Hoarder @ 0')
        self.assertEqual((g.outcome, g.hero_health, g.fatigue), ('loss', -5, 5))

    def test_h01_cannot_win_null_ward_before_a_deferred_fireblast(self):
        # Previously, leaving the Ogre alive allowed both frontliners to hit
        # face, win Null Ward first, then finish Runes with a final Fireblast.
        moves = ('play h3 Inner Rage -> f1', 'play h7 Arcane Shot -> e4',
                 'play h2 Chrono Spark -> e4', 'play h4 Defile',
                 'play h1 Phase Anchor @ 1', 'play h5 Soul Ledger')
        for branch in puzzles.branch_ids('h01'):
            g = puzzles.make_game('h01', branch)
            for move in moves:
                g = step(g, move)
            self.assertNotIn('attack f2 -> enemy hero', legal_moves(g))
            self.assertTrue(any(m.id == 'e6' and m.taunt for m in g.enemy))

    def test_h01_extra_neighbor_cannot_repair_the_wrong_position(self):
        for branch in puzzles.branch_ids('h01'):
            g = puzzles.make_game('h01', branch)
            g = step(g, 'play h1 Phase Anchor @ 0')
            g = step(g, 'play h6 Loot Hoarder @ 0')
            self.assertNotIn('attack f31 -> e4', legal_moves(g))
            g = step(g, 'play h4 Defile')
            self.assertEqual(g.outcome, 'loss')
            self.assertEqual(g.fatigue, 5)

    def test_h02_echo_circle_and_greedy_trades(self):
        for branch in puzzles.branch_ids('h02'):
            for move in ('play h3 Echo Rune', 'play h9 Circle of Healing',
                         'play h4 Whirlwind', 'attack f5 -> e1', 'play h1 Silence -> f1'):
                with self.subTest(branch=branch, move=move):
                    self.assert_trap('h02', branch, move)
        # Even after disabling Pyromancer, Echo + AOE consumes Echo on the
        # older Hoarder rather than doubling Chow. The correct line silences it.
        g = puzzles.make_game('h02')
        for move in ('play h1 Silence -> f6', 'play h3 Echo Rune', 'play h4 Whirlwind'):
            g = step(g, move)
        rattles = [e['card'] for e in g.history if e['turn'] == 8 and e['type'] == 'deathrattle']
        self.assertEqual(rattles[:2], ['Loot Hoarder', 'Loot Hoarder'])
        self.assertFalse(g.echo_rune_active)

    def test_h03_greedy_face_mana_cap_and_draws(self):
        for branch in puzzles.branch_ids('h03')[6:]:
            for move in ('attack f1 -> enemy hero', 'play h1 The Coin',
                         'play h2 Arcane Intellect', 'play h3 Coldlight Oracle @ 1'):
                with self.subTest(branch=branch, move=move):
                    self.assert_trap('h03', branch, move)
        for branch in puzzles.branch_ids('h03')[:6]:
            self.assert_trap('h03', branch, 'play h2 Arcane Intellect')
        # A burn spell is a losing Counterspell probe after the first draw.
        self.assert_trap('h03', 'w000', 'play h4 Debt Collector @ 1', 'play h31 Fireball -> enemy hero')

    def test_h04_wrong_position_and_missing_betrayal_traps(self):
        # Putting Alchemist between Dire Wolf and Sen'jin breaks the +3 aura lock.
        self.assert_trap('h04', 'w001', 'play h1 Betrayal -> e2', 'attack f4 -> e2', 'play h3 Crazed Alchemist @ 1 -> f2')
        # Skipping Betrayal leaves two giant Taunts blocking lethal.
        self.assert_trap('h04', 'w000', 'attack f4 -> e2', 'play h2 Polymorph -> e2')
        # Wasting Arcane Shot on e2 in Venomstrike world leaves no lethal.
        self.assert_trap('h04', 'w001', 'play h1 Betrayal -> e2', 'play h5 Arcane Shot -> e2')

    def test_h05_null_ward_life_tap_and_wrong_opener_traps(self):
        # Life Tap into Null Ward grants +6 Armor and ruins exact 76 lethal.
        self.assert_trap('h05', 'w001', 'power')
        self.assert_trap('h05', 'w001', 'play h1 The Coin', 'power')
        # Casting Whirlwind first into Counterspell loses Whirlwind and fails.
        self.assert_trap('h05', 'w000', 'play h2 Whirlwind')
        # Targeting e4 instead of Grim Patron with Chrono Spark loses Patron waves.
        self.assert_trap('h05', 'w001', 'play h1 The Coin', 'play h3 Chrono Spark -> e4')

    def test_h06_spellbender_and_anchor_position_traps(self):
        # Casting Inner Rage before baiting Spellbender redirects Inner Rage to Spellbender Token!
        self.assert_trap('h06', 'w000', 'play h3 Inner Rage -> f3')
        # Putting Phase Anchor at pos 0 instead of pos 1 loses 1 Spell Damage.
        self.assert_trap('h06', 'w000', 'play h2 Chrono Spark -> e1', 'attack f4 -> enemy hero', 'attack f4 -> enemy hero', 'play h3 Inner Rage -> f3', 'play h1 Phase Anchor @ 0')
        # Skipping f4 attack leaves enemy alive at 2 Health (spells alone are insufficient).
        g = puzzles.make_game('h06', 'w000')
        for move in ('play h2 Chrono Spark -> e1', 'play h3 Inner Rage -> f3', 'play h1 Phase Anchor @ 1', 'play h31 Fireball -> enemy hero', 'play h5 Arcane Shot -> enemy hero'):
            g = step(g, move)
        self.assertEqual((g.outcome, g.enemy_health, g.mana), ('ongoing', 2, 0))

    def test_h07_snipe_skitterer_and_freezing_traps(self):
        # Playing Vilebrood Skitterer first into Snipe kills it before it can Rush-attack.
        self.assert_trap('h07', 'w000', 'play h2 Vilebrood Skitterer @ 3')
        # Attacking with Wolfrider before probing Freezing Trap bounces the finisher.
        self.assert_trap('h07', 'w001', 'play h1 Ironbeak Owl @ 3 -> e1', 'play h3 Shadowstep -> f30', 'play h31 Ironbeak Owl @ 3 -> e2', 'attack f2 -> enemy hero')

    def test_h08_play_order_fatigue_and_early_anchor_traps(self):
        # Casting Defile without silencing older Loot Hoarder (f3) causes lethal fatigue!
        self.assert_trap('h08', 'w000', 'play h1 The Coin', 'play h4 Echo Rune', 'play h5 Defile')
        # Playing Phase Anchor BEFORE Defile kills Phase Anchor in Null Ward world (loses +2 SD).
        self.assert_trap('h08', 'w001', 'play h1 The Coin', 'play h2 Phase Anchor @ 1', 'play h3 Silence -> f3', 'play h4 Echo Rune', 'play h5 Defile')
        # Casting Defile into Counterspell without baiting Coin loses Defile.
        self.assert_trap('h08', 'w000', 'play h5 Defile')

    def test_h09_custom_card_order_and_null_ward_traps(self):
        # Using Fireblast into Null Ward grants +6 Armor and breaks lethal.
        self.assert_trap('h09', 'w003', 'power -> enemy hero')
        # Playing Mirror Shard on Apprentice instead of Leper Gnome loses Deathrattle burst.
        self.assert_trap('h09', 'w002', 'play h1 Phase Anchor @ 1', 'play h2 Chrono Spark -> e1', 'play h3 Echo Rune', 'play h4 Mirror Shard -> f1')
        # Playing Debt Collector before shrinking hand misses the <=3 hand bonus in Explosive Runes.
        self.assert_trap('h09', 'w002', 'play h1 Phase Anchor @ 1', 'play h5 Debt Collector @ 2')


class NegativeControlTests(unittest.TestCase):
    def test_legacy_smoke_remains_explicitly_available(self):
        cert = verifier.verify_puzzle('smoke01')
        self.assertEqual((cert['world_count'], cert['min_reference_steps'], cert['public_fork_count']), (2, 5, 1))

    def test_counterexamples_and_play_order_history_sensitivity(self):
        for pid, failures in (('h01', 2), ('h02', 1), ('h03', 2)):
            p = puzzles.get_puzzle(pid)
            result = verifier._history_controls(p, p.worlds, p.negative_controls)
            self.assertEqual(result['reference_failures'], failures)
            if pid == 'h02':
                self.assertTrue(result['play_order_history_sensitive'])
            final, _, _ = verifier.run_policy(p, replace(p.worlds[0], history=()))
            if pid == 'h02':
                self.assertNotEqual(final.outcome, 'win')

    def test_rejects_pre_secret_decoys_as_exclusion_evidence(self):
        p = puzzles.get_puzzle('h01')
        controls = dict(p.negative_controls, timeline_excluded_secret=('Null Ward',))
        with self.assertRaisesRegex(verifier.VerificationError, 'Timeline'):
            verifier._history_controls(p, p.worlds, controls)
        no_space = tuple(replace(g, history=tuple(dict(e, enemy_space=False) if e.get('card') == 'Frostbolt' else e for e in g.history)) for g in p.worlds)
        with self.assertRaisesRegex(verifier.VerificationError, 'Timeline'):
            verifier._history_controls(p, no_space, p.negative_controls)

    def test_rejects_changed_public_boards_missing_and_false_evidence(self):
        p = puzzles.get_puzzle('h01')
        extra = p.negative_controls['history_blind_counterexample'][0]
        for changes in ({'history_blind_counterexample': ()},
                        {'history_blind_counterexample': (replace(extra, mana=1),)},
                        {'timeline_excluded_secret': ()}):
            with self.subTest(changes=changes), self.assertRaises(verifier.VerificationError):
                verifier._history_controls(p, p.worlds, dict(p.negative_controls, **changes))
        for pid, field in (('h02', 'play_order_swap'), ('h03', 'deck_accounting_counterexample')):
            p = puzzles.get_puzzle(pid)
            with self.assertRaises(verifier.VerificationError):
                verifier._history_controls(p, p.worlds, dict(p.negative_controls, **{field: False}))
        p = puzzles.get_puzzle('h03')
        extras = list(p.negative_controls['history_blind_counterexample'])
        extras[1] = replace(extras[1], deck=('Meteor',) * 3)
        with self.assertRaisesRegex(verifier.VerificationError, 'supply'):
            verifier._history_controls(p, p.worlds, dict(p.negative_controls, history_blind_counterexample=extras))

    def test_exhaustive_search_can_find_solutions_and_reject_budget_exhaustion(self):
        worlds = [fixture(hand=('The Coin', 'Fireball'), mana=4, enemy_health=6, secrets=(s,))
                  for s in ('Counterspell', 'Null Ward')]
        self.assertTrue(verifier._open_loop_exists(worlds)[0])
        # Above the normal Health cap, a "heal" can reduce enemy Health.
        # Such fixtures must bypass the ordinary damage bound.
        self.assertTrue(verifier._open_loop_exists([fixture(
            hand=('Flash Heal', 'Soul Ledger'), mana=3, enemy_health=31,
            minions_died_this_turn=30, deck=())])[0])
        for limit in (0, -1, True, 500001):
            with self.assertRaises(verifier.VerificationError):
                verifier._open_loop_exists(worlds, limit)
        with self.assertRaisesRegex(verifier.VerificationError, 'budget'):
            verifier._open_loop_exists([fixture(hand=('Stonetusk Boar',), mana=1, enemy_health=1)], 1)

    def test_damage_bounds_preserve_every_reference_win_and_decline_other_mechanics(self):
        for pid in puzzles.PUZZLE_IDS:
            p = puzzles.get_puzzle(pid)
            for g in p.worlds:
                _, trace, _ = verifier.run_policy(p, g)
                for move in trace:
                    self.assertGreaterEqual(verifier._combined_upper_bound(g), g.enemy_health + g.enemy_armor)
                    g = step(g, move)
        for g in (fixture(hand=('Coldlight Oracle',)), fixture(secrets=('Freezing Trap',)),
                  fixture(deck=('Fireball',))):
            self.assertTrue(math.isinf(verifier._damage_upper_bound(g)))

    def test_taunt_reduction_agrees_with_unpruned_search(self):
        cases = [
            fixture(enemy=('Ironfur Grizzly',), hand=('Soul Ledger',), mana=2,
                    enemy_health=5, minions_died_this_turn=5, deck=()),
            fixture(friendly=('Wolfrider',), enemy=(make_minion('Ironfur Grizzly', 'e1', health=1),),
                    hand=('Arcane Shot',), mana=1, enemy_health=3, deck=()),
            fixture(friendly=('Wolfrider',), enemy=('Ironfur Grizzly',),
                    hand=('Arcane Shot',), mana=1, enemy_health=4, deck=()),
            fixture(friendly=('Wolfrider',), enemy=(make_minion('Bone Wraith', 'e1', health=1),),
                    hand=('Arcane Shot',), mana=1, enemy_health=3, deck=()),
            fixture(friendly=('Loot Hoarder',), enemy=('Ironfur Grizzly',),
                    hand=('Defile', 'Soul Ledger'), mana=4, hero_health=1,
                    enemy_health=8, minions_died_this_turn=4, deck=()),
            fixture(friendly=('Loot Hoarder',), enemy=('Ironfur Grizzly',),
                    hand=('Defile', 'Soul Ledger'), mana=4, hero_health=1,
                    enemy_health=5, minions_died_this_turn=4, deck=()),
            fixture(friendly=('Loot Hoarder',), enemy=('Ironfur Grizzly',),
                    hand=('Defile', 'Soul Ledger'), mana=6, hero_health=1,
                    enemy_health=5, minions_died_this_turn=4, deck=(), secrets=('Counterspell',)),
            fixture(friendly=(make_minion('Wolfrider', 'f1', poisonous=True),),
                    enemy=(make_minion('Ironfur Grizzly', 'e1', health=6, base_max_health=6),),
                    hand=('Arcane Shot',), mana=1, enemy_health=2, deck=()),
        ]
        self.assertFalse(math.isinf(verifier._target_only_upper_bound(cases[0])))
        self.assertTrue(math.isinf(verifier._target_only_upper_bound(cases[-1])))
        for i, g in enumerate(cases):
            with self.subTest(case=i), patch.object(verifier, '_OPEN_LOOP_CACHE', {}):
                bounded = verifier._open_loop_exists([g])[0]
            with patch.object(verifier, '_OPEN_LOOP_CACHE', {}), patch.object(
                    verifier, '_damage_upper_bound', return_value=float('inf')):
                unpruned = verifier._open_loop_exists([g])[0]
            self.assertEqual(bounded, unpruned)

    def test_proof_state_preserves_future_reserved_ids_and_death_order(self):
        g = fixture(hand=('Stonetusk Boar',), mana=1, enemy_health=1,
                    history=({'turn': 0, 'id': 'f1', 'type': 'summon', 'text': 'old entity'},), next_id=1)
        reduced = verifier._proof_state(g)
        a, b = step(g, 'play h1 Stonetusk Boar @ 0'), step(reduced, 'play h1 Stonetusk Boar @ 0')
        self.assertEqual(a.friendly[0].id, b.friendly[0].id)
        for pid in ('h01', 'h02'):
            g = puzzles.make_game(pid)
            _, trace, _ = verifier.run_policy(puzzles.get_puzzle(pid), g)
            for move in trace:
                a = verifier._proof_state(step(g, move))
                b = verifier._proof_state(step(verifier._proof_state(g), move))
                self.assertEqual(verifier._state_key(a), verifier._state_key(b))
                g = step(g, move)


if __name__ == '__main__':
    unittest.main()
