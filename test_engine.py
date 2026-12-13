"""Mechanic and timing regressions for the deterministic rules engine."""
from collections import Counter
from copy import deepcopy
from dataclasses import FrozenInstanceError, asdict, replace
import unittest

from engine import (Card, Game, HandCard, IllegalMove, RULES, _CARDS, board,
                    effective_cost, legal_moves, make_minion, normalize, spell_damage, step)


def fixture(friendly=(), enemy=(), hand=(), **kwargs):
    def minions(items, prefix, start):
        return tuple(make_minion(x, f'{prefix}{i + 1}', play_order=start + i) if isinstance(x, str) else x
                     for i, x in enumerate(items))
    defaults = dict(friendly=minions(friendly, 'f', 1), enemy=minions(enemy, 'e', 20),
                    hand=tuple(HandCard(f'h{i + 1}', x) if isinstance(x, str) else x for i, x in enumerate(hand)),
                    enemy_deck_size=20, deck=('The Coin',) * 20, next_id=100)
    defaults.update(kwargs)
    return normalize(Game(**defaults))


def play(g, name, target=None, pos=0):
    h = next(h for h in g.hand if h.name == name)
    move = f'play {h.id} {name}'
    if _CARDS[name].kind == 'minion':
        move += f' @ {pos}'
    if target:
        move += f' -> {target}'
    return step(g, move)


def add(g, *names):
    return replace(g, hand=g.hand + tuple(HandCard(f'x{len(g.hand) + i}', n) for i, n in enumerate(names)))


def get(g, id):
    return next(m for m in g.friendly + g.enemy if m.id == id)


class CatalogAndStateTests(unittest.TestCase):
    def test_catalog_complete_frozen_and_custom_flags(self):
        spells = ('The Coin,Inner Rage,Silence,Shadowstep,Circle of Healing,Arcane Shot,Flash Heal,Whirlwind,Frostbolt,Arcane Explosion,Defile,Betrayal,Windfury,Arcane Intellect,Frost Nova,Fireball,Polymorph,Cone of Cold,Meteor').split(',')
        for name in spells:
            self.assertEqual(_CARDS[name].kind, 'spell')
        self.assertEqual(len([c for c in _CARDS.values() if c.kind == 'secret']), 12)
        self.assertEqual(len([c for c in _CARDS.values() if c.kind == 'hero_power']), 3)
        self.assertEqual({n for n, c in _CARDS.items() if c.custom}, {'Chrono Spark', 'Echo Rune', 'Soul Ledger', 'Mirror Shard', 'Phase Anchor', 'Debt Collector', 'Null Ward'})
        self.assertEqual(_CARDS['Fireball'].cost, 4)
        with self.assertRaises(FrozenInstanceError):
            _CARDS['Fireball'].cost = 0
        self.assertTrue(all(isinstance(c.tags, tuple) and isinstance(c, Card) for c in _CARDS.values()))

    def test_immutable_and_deterministic(self):
        g = fixture(friendly=('Chillwind Yeti',), hand=('Arcane Shot',), history=({'turn': 0, 'text': 'public'},))
        snapshot = asdict(g)
        a = play(g, 'Arcane Shot', 'f1')
        self.assertEqual(a, play(g, 'Arcane Shot', 'f1'))
        self.assertIsNot(a, g)
        self.assertEqual(asdict(g), snapshot)
        self.assertEqual(deepcopy(g), g)
        with self.assertRaises(FrozenInstanceError):
            g.mana = 0
        with self.assertRaises(TypeError):
            g.history[0]['text'] = 'changed'

    def test_exact_moves_and_terminal(self):
        g = fixture(hand=('Fireball',), enemy_health=6)
        with self.assertRaises(IllegalMove):
            step(g, 'play h1 Fireball -> enemy hero ')
        won = play(g, 'Fireball', 'enemy hero')
        self.assertEqual(won.outcome, 'win')
        self.assertEqual(legal_moves(won), [])
        with self.assertRaises(IllegalMove):
            step(won, 'end turn')
        self.assertEqual(step(g, 'end turn').outcome, 'loss')

    def test_simultaneous_hero_death_is_loss(self):
        g = fixture(friendly=(make_minion('Abomination', 'f1', health=1),), hand=('Whirlwind',), hero_health=2, enemy_health=2)
        self.assertEqual(play(g, 'Whirlwind').outcome, 'loss')

    def test_rules_cover_all_topics(self):
        self.assertEqual(set(RULES), {'turn_and_lethal', 'positioning', 'death_and_deathrattle', 'triggers_and_chains', 'auras_and_stat_swap', 'secrets', 'keywords_and_fatigue', 'deck_and_history'})
        self.assertIn('Hero Powers', RULES['keywords_and_fatigue'])


class SpellsAndPowersTests(unittest.TestCase):
    def test_coin_mana_cap_and_spell_discount(self):
        for mana in (0, 9, 10):
            with self.subTest(mana=mana):
                self.assertEqual(play(fixture(hand=('The Coin',), mana=mana), 'The Coin').mana, min(10, mana + 1))
        g = fixture(friendly=("Sorcerer's Apprentice", "Sorcerer's Apprentice"), hand=(HandCard('h1', 'Fireball', -1), HandCard('h2', 'Arcane Shot'), HandCard('h3', 'Wolfrider')))
        self.assertEqual([effective_cost(g, h) for h in g.hand], [1, 0, 3])
        silenced = play(add(g, 'Silence'), 'Silence', 'f1')
        self.assertEqual(effective_cost(silenced, silenced.hand[0]), 2)

    def test_direct_damage_spells_with_spell_damage_and_armor(self):
        for name, damage in [('Arcane Shot', 2), ('Frostbolt', 3), ('Fireball', 6)]:
            with self.subTest(name=name):
                g = fixture(friendly=('Kobold Geomancer',), hand=(name,), enemy_armor=2)
                result = play(g, name, 'enemy hero')
                self.assertEqual(result.enemy_health, 30 - damage + 1)
                self.assertEqual(result.enemy_armor, 0)
        g = play(fixture(enemy=('Boulderfist Ogre',), hand=('Frostbolt',)), 'Frostbolt', 'e1')
        self.assertTrue(g.enemy[0].frozen)
        self.assertEqual(g.enemy[0].health, 4)

    def test_inner_rage_survival_and_shield(self):
        for minion, hp, atk in [('Chillwind Yeti', 4, 6), ('Argent Squire', 1, 3)]:
            g = play(fixture(friendly=(minion,), hand=('Inner Rage',)), 'Inner Rage', 'f1')
            self.assertEqual((g.friendly[0].health, g.friendly[0].base_attack), (hp, atk))
            self.assertFalse(g.friendly[0].divine_shield)
        g = fixture(friendly=('Stonetusk Boar',), hand=('Inner Rage',))
        self.assertFalse(play(g, 'Inner Rage', 'f1').friendly)

    def test_healing_and_converted_healing_spell_damage(self):
        g = fixture(friendly=(make_minion('Chillwind Yeti', 'f1', health=2),), hand=('Flash Heal',), hero_health=29)
        self.assertEqual(play(g, 'Flash Heal', 'f1').friendly[0].health, 5)
        self.assertEqual(play(g, 'Flash Heal', 'friendly hero').hero_health, 30)
        g = fixture(friendly=('Auchenai Soulpriest', 'Kobold Geomancer'), hand=('Flash Heal',))
        self.assertEqual(play(g, 'Flash Heal', 'enemy hero').enemy_health, 24)

    def test_circle_heals_and_northshire_only_on_actual_minion_healing(self):
        g = fixture(friendly=('Northshire Cleric', make_minion('Chillwind Yeti', 'f2', health=2)), enemy=('Northshire Cleric',), hand=('Circle of Healing', 'Flash Heal'))
        after = play(g, 'Circle of Healing')
        self.assertEqual(len(after.deck), 19)
        self.assertEqual(after.enemy_deck_size, 19)
        self.assertEqual(get(after, 'f2').health, 5)
        self.assertEqual(len(play(after, 'Flash Heal', 'enemy hero').deck), 19)
        full = play(add(after, 'Circle of Healing'), 'Circle of Healing')
        self.assertEqual(len(full.deck), 19)

    def test_circle_auchenai_is_simultaneous_even_when_auchenai_dies(self):
        g = fixture(friendly=(make_minion('Auchenai Soulpriest', 'f1', health=4), 'Kobold Geomancer', 'Zombie Chow'), enemy=('Chillwind Yeti',), hand=('Circle of Healing',), enemy_health=20)
        after = play(g, 'Circle of Healing')
        self.assertFalse(after.friendly)
        self.assertFalse(after.enemy)
        self.assertEqual(after.enemy_health, 25)  # Chow heals after Auchenai is removed.

    def test_whirlwind_and_explosion(self):
        g = fixture(friendly=('Kobold Geomancer', 'Chillwind Yeti'), enemy=('Chillwind Yeti',), hand=('Arcane Explosion', 'Whirlwind'))
        a = play(g, 'Arcane Explosion')
        self.assertEqual(get(a, 'e1').health, 3)
        self.assertEqual(get(a, 'f2').health, 5)
        b = play(a, 'Whirlwind')
        self.assertEqual(get(b, 'e1').health, 1)
        self.assertEqual(get(b, 'f2').health, 3)

    def test_frost_nova(self):
        g = play(fixture(friendly=('Stonetusk Boar',), enemy=('Chillwind Yeti', 'Boulderfist Ogre'), hand=('Frost Nova',)), 'Frost Nova')
        self.assertTrue(all(m.frozen for m in g.enemy))
        self.assertFalse(g.friendly[0].frozen)

    def test_cone_and_meteor_adjacency(self):
        for name, expected in [('Cone of Cold', [6, 6, 6, 7]), ('Meteor', [4, None, 4, 7])]:
            with self.subTest(name=name):
                g = play(fixture(enemy=('Boulderfist Ogre',) * 4, hand=(name,)), name, 'e2')
                for i, hp in enumerate(expected):
                    ms = [m for m in g.enemy if m.id == f'e{i + 1}']
                    self.assertEqual(ms[0].health if ms else None, hp)
                    if name == 'Cone of Cold':
                        self.assertEqual(ms[0].frozen, i < 3)

    def test_betrayal_uses_effective_attack_and_poison_not_spell_damage(self):
        g = fixture(friendly=('Kobold Geomancer',), enemy=('Boulderfist Ogre', 'Emperor Cobra', 'Boulderfist Ogre', 'Dire Wolf Alpha'), hand=('Betrayal',))
        a = play(g, 'Betrayal', 'e2')
        self.assertEqual([m.id for m in a.enemy], ['e2', 'e4'])
        silenced = replace(g, enemy=tuple(replace(m, silenced=True, poisonous=False) if m.id == 'e2' else m for m in g.enemy))
        b = play(silenced, 'Betrayal', 'e2')
        self.assertEqual(get(b, 'e1').health, 5)
        g = fixture(enemy=('Chillwind Yeti', 'Dire Wolf Alpha', 'Chillwind Yeti'), hand=('Betrayal',))
        self.assertEqual(get(play(g, 'Betrayal', 'e2'), 'e1').health, 3)

    def test_hero_powers_no_spell_damage_and_one_use(self):
        for name, damage in [('Fireblast', 1), ('Lesser Heal', 2)]:
            with self.subTest(name=name):
                g = fixture(friendly=('Auchenai Soulpriest', 'Kobold Geomancer'), hero_power=name)
                a = step(g, 'power -> enemy hero')
                self.assertEqual(a.enemy_health, 30 - damage)
                self.assertEqual(a.mana, 8)
                self.assertFalse(a.power_available)
                self.assertFalse(any(m.startswith('power') for m in legal_moves(a)))
        g = fixture(hero_power='Life Tap')
        a = step(g, 'power')
        self.assertEqual((len(a.deck), len(a.hand), a.hero_health), (19, 1, 28))
        self.assertEqual(step(fixture(hero_power='Lesser Heal', hero_health=29), 'power -> friendly hero').hero_health, 30)

    def test_arcane_intellect_and_fatigue(self):
        g = fixture(hand=('Arcane Intellect',), deck=(), hero_armor=2)
        a = play(g, 'Arcane Intellect')
        self.assertEqual((a.fatigue, a.hero_armor, a.hero_health), (2, 0, 29))
        self.assertEqual(len(a.history), 3)


class PositioningKeywordsAndStatsTests(unittest.TestCase):
    def test_every_insertion_position_and_board_limit(self):
        g = fixture(friendly=('Dire Wolf Alpha', 'Flametongue Totem'), hand=('Stonetusk Boar',))
        attacks = []
        for pos in range(3):
            a = play(g, 'Stonetusk Boar', pos=pos)
            attacks.append(next(m['attack'] for m in board(a)['friendly'] if m['name'] == 'Stonetusk Boar'))
            self.assertEqual(a.friendly[pos].name, 'Stonetusk Boar')
        self.assertEqual(attacks, [2, 4, 3])
        full = fixture(friendly=('Sheep',) * 7, hand=('Stonetusk Boar', 'Mirror Shard'))
        self.assertFalse(any(m.startswith('play') for m in legal_moves(full)))

    def test_charge_rush_summoning_sickness_frozen_and_taunt(self):
        for name, hero, minion in [('Stonetusk Boar', True, True), ('Restless Mummy', False, True), ('Chillwind Yeti', False, False)]:
            with self.subTest(name=name):
                a = play(fixture(enemy=('Chillwind Yeti',), hand=(name,)), name)
                id = a.friendly[0].id
                self.assertEqual(f'attack {id} -> enemy hero' in legal_moves(a), hero)
                self.assertEqual(f'attack {id} -> e1' in legal_moves(a), minion)
        g = fixture(friendly=('Wolfrider',), enemy=('Ironfur Grizzly', 'Sheep'))
        self.assertIn('attack f1 -> e1', legal_moves(g))
        self.assertNotIn('attack f1 -> enemy hero', legal_moves(g))
        self.assertNotIn('attack f1 -> e2', legal_moves(g))
        self.assertFalse(any(x.startswith('attack') for x in legal_moves(replace(g, friendly=(replace(g.friendly[0], frozen=True),)))))

    def test_windfury_after_first_attack(self):
        g = fixture(friendly=('Chillwind Yeti',), hand=('Windfury',))
        g = step(g, 'attack f1 -> enemy hero')
        self.assertNotIn('attack f1 -> enemy hero', legal_moves(g))
        g = play(g, 'Windfury', 'f1')
        g = step(g, 'attack f1 -> enemy hero')
        self.assertEqual(g.enemy_health, 22)
        self.assertNotIn('attack f1 -> enemy hero', legal_moves(g))

    def test_divine_shield_zero_damage_and_poisonous_simultaneous(self):
        g = fixture(friendly=('Emperor Cobra',), enemy=('Argent Squire',))
        a = step(g, 'attack f1 -> e1')
        self.assertEqual(a.enemy[0].health, 1)
        self.assertFalse(a.enemy[0].divine_shield)
        self.assertEqual(a.friendly[0].health, 2)
        g = fixture(friendly=('Emperor Cobra',), enemy=('Chillwind Yeti',))
        a = step(g, 'attack f1 -> e1')
        self.assertFalse(a.friendly)
        self.assertFalse(a.enemy)
        g = fixture(enemy=('Argent Squire',), hand=('Soul Ledger',), enemy_health=5)
        self.assertEqual(play(g, 'Soul Ledger').enemy_health, 5)

    def test_crazed_alchemist_effective_attack_then_auras_reapply(self):
        g = fixture(friendly=('Flametongue Totem', make_minion('Chillwind Yeti', 'f2', health=3), 'Stormwind Champion'), hand=('Crazed Alchemist',))
        self.assertEqual(board(g)['friendly'][1]['attack'], 7)
        a = play(g, 'Crazed Alchemist', 'f2', pos=3)
        swapped = get(a, 'f2')
        self.assertEqual((swapped.base_attack, swapped.base_max_health, swapped.health), (4, 7, 8))
        self.assertEqual(board(a)['friendly'][1]['attack'], 7)

    def test_zero_attack_swap_dies(self):
        g = fixture(friendly=('Flametongue Totem',), hand=('Crazed Alchemist',))
        a = play(g, 'Crazed Alchemist', 'f1', pos=1)
        self.assertNotIn('f1', [m.id for m in a.friendly])
        self.assertEqual(a.minions_died_this_turn, 1)

    def test_stormwind_aura_removal_can_kill(self):
        g = fixture(friendly=(make_minion('Stormwind Champion', 'f1', health=1), make_minion('Sheep', 'f2', health=0)), hand=('Arcane Shot',))
        self.assertEqual(get(g, 'f2').health, 1)
        a = play(g, 'Arcane Shot', 'f1')
        self.assertFalse(a.friendly)
        self.assertEqual(a.minions_died_this_turn, 2)

    def test_silence_removes_buffs_keywords_text_but_keeps_external_auras(self):
        m = make_minion('Bone Wraith', 'f2', base_attack=6, base_max_health=8, health=7, frozen=True, divine_shield=True, windfury=True, charge=True, poisonous=True, spell_damage=2)
        g = fixture(friendly=('Dire Wolf Alpha', m, 'Stormwind Champion'), hand=('Silence',))
        a = play(g, 'Silence', 'f2')
        m = get(a, 'f2')
        self.assertEqual((m.base_attack, m.health, m.base_max_health), (2, 6, 5))
        self.assertEqual(board(a)['friendly'][1]['attack'], 4)
        self.assertTrue(m.silenced)
        for key in ('taunt', 'reborn', 'frozen', 'divine_shield', 'windfury', 'charge', 'poisonous', 'spell_damage'):
            self.assertFalse(getattr(m, key))

    def test_polymorph_no_deathrattle_or_death_count(self):
        g = fixture(enemy=('Sludge Belcher',), hand=('Polymorph',))
        a = play(g, 'Polymorph', 'e1')
        self.assertEqual((a.enemy[0].name, a.enemy[0].health, a.minions_died_this_turn), ('Sheep', 1, 0))
        self.assertFalse(a.enemy[0].taunt)

    def test_shadowstep_resets_and_preserves_cost_modifier(self):
        g = fixture(friendly=(make_minion('Wolfrider', 'f1', health=1, silenced=True, base_attack=8, charge=False, cost_mod=2),), hand=('Shadowstep',))
        a = play(g, 'Shadowstep', 'f1')
        self.assertEqual((a.hand[0].cost_mod, effective_cost(a, a.hand[0])), (0, 3))
        b = play(a, 'Wolfrider')
        self.assertEqual((b.friendly[0].base_attack, b.friendly[0].charge, b.friendly[0].silenced), (3, True, False))
        c = play(fixture(friendly=('Stonetusk Boar',), hand=('Shadowstep',)), 'Shadowstep', 'f1')
        self.assertEqual(effective_cost(c, c.hand[0]), 0)

    def test_defender_argus_new_adjacency(self):
        g = fixture(friendly=('Sheep', 'Sheep', 'Sheep'), hand=('Defender of Argus',))
        a = play(g, 'Defender of Argus', pos=1)
        self.assertEqual([(m.base_attack, m.health, m.taunt) for m in a.friendly], [(2, 2, True), (2, 3, False), (2, 2, True), (1, 1, False)])


class DeathTriggersAndChainsTests(unittest.TestCase):
    def test_deathrattles_in_global_play_order_not_board_order(self):
        for orders, expected in [((1, 2), 24), ((2, 1), 24)]:
            with self.subTest(orders=orders):
                # Enemy Chow heals friendly hero, Leper damages friendly hero.
                g = fixture(enemy=(make_minion('Zombie Chow', 'e1', health=1, play_order=orders[0]), make_minion('Leper Gnome', 'e2', play_order=orders[1])), hand=('Whirlwind',), hero_health=21)
                self.assertEqual(play(g, 'Whirlwind').hero_health, expected)
        g = fixture(enemy=(make_minion('Zombie Chow', 'e1', health=1, play_order=1), make_minion('Leper Gnome', 'e2', play_order=2)), hand=('Whirlwind',), hero_health=29)
        self.assertEqual(play(g, 'Whirlwind').hero_health, 28)
        g = replace(g, enemy=(replace(g.enemy[0], play_order=2), replace(g.enemy[1], play_order=1)))
        self.assertEqual(play(g, 'Whirlwind').hero_health, 30)

    def test_auchenai_chow_controller_and_same_death_phase(self):
        g = fixture(friendly=('Auchenai Soulpriest', make_minion('Zombie Chow', 'f2', health=1)), hand=('Whirlwind',), enemy_health=20)
        self.assertEqual(play(g, 'Whirlwind').enemy_health, 15)
        g = fixture(enemy=('Auchenai Soulpriest', make_minion('Zombie Chow', 'e2', health=1)), hand=('Whirlwind',), hero_health=20)
        self.assertEqual(play(g, 'Whirlwind').hero_health, 15)
        g = fixture(friendly=(make_minion('Auchenai Soulpriest', 'f1', health=1), make_minion('Zombie Chow', 'f2', health=1)), hand=('Whirlwind',), enemy_health=20)
        self.assertEqual(play(g, 'Whirlwind').enemy_health, 25)
        g = fixture(friendly=('Auchenai Soulpriest',), enemy=(make_minion('Zombie Chow', 'e1', health=1),), hand=('Whirlwind',), hero_health=20)
        self.assertEqual(play(g, 'Whirlwind').hero_health, 25)

    def test_deathrattle_tokens_position_reborn_and_space(self):
        g = fixture(friendly=('Sheep', make_minion('Haunted Creeper', 'f2', health=1), 'Sheep'), hand=('Arcane Shot',))
        a = play(g, 'Arcane Shot', 'f2')
        self.assertEqual([m.name for m in a.friendly], ['Sheep', 'Spectral Spider', 'Spectral Spider', 'Sheep'])
        g = fixture(friendly=(make_minion('Haunted Creeper', 'f1', health=1),) + ('Chillwind Yeti',) * 6, hand=('Arcane Shot',))
        a = play(g, 'Arcane Shot', 'f1')
        self.assertEqual(len(a.friendly), 7)
        self.assertEqual(sum(m.name == 'Spectral Spider' for m in a.friendly), 1)
        for name in ('Bone Wraith', 'Restless Mummy'):
            g = fixture(friendly=(make_minion(name, 'f1', health=1),), hand=('Arcane Shot',))
            a = play(g, 'Arcane Shot', 'f1')
            self.assertEqual((a.friendly[0].health, a.friendly[0].reborn, a.minions_died_this_turn), (1, False, 1))
            self.assertTrue(a.friendly[0].summoned_this_turn)
        g = fixture(enemy=(make_minion('Sludge Belcher', 'e1', health=1),), hand=('Arcane Shot',))
        a = play(g, 'Arcane Shot', 'e1')
        self.assertEqual((a.enemy[0].name, a.enemy[0].health, a.enemy[0].taunt), ('Slime', 2, True))

    def test_silence_suppresses_deathrattle_and_reborn(self):
        for name in ('Leper Gnome', 'Loot Hoarder', 'Bone Wraith'):
            with self.subTest(name=name):
                g = fixture(friendly=(make_minion(name, 'f1', health=1),), hand=('Silence', 'Fireball'))
                g = play(g, 'Silence', 'f1')
                a = play(g, 'Fireball', 'f1')
                self.assertFalse(a.friendly)
                self.assertEqual((a.enemy_health, len(a.deck)), (30, 20))

    def test_defile_full_chain_deathrattle_and_reborn(self):
        g = fixture(enemy=('Haunted Creeper', make_minion('Bone Wraith', 'e2', health=3), make_minion('Boulderfist Ogre', 'e3', health=5)), hand=('Defile',), friendly=('Sheep',))
        a = play(g, 'Defile')
        self.assertFalse(a.friendly)
        self.assertFalse(a.enemy)
        self.assertEqual(a.minions_died_this_turn, 7)
        self.assertEqual(len([e for e in a.history if e['type'] == 'defile']), 6)

    def test_defile_recomputes_spell_damage_after_thalnos_death(self):
        g = fixture(friendly=('Bloodmage Thalnos',), enemy=(make_minion('Chillwind Yeti', 'e1', health=4),), hand=('Defile',))
        a = play(g, 'Defile')
        self.assertEqual(a.enemy[0].health, 1)
        self.assertEqual(len(a.deck), 19)
        self.assertEqual(len([e for e in a.history if e['type'] == 'defile']), 2)

    def test_defile_cast_cap_with_patron_production(self):
        g = fixture(friendly=('Grim Patron',), hand=('Defile',))
        a = play(g, 'Defile')
        self.assertLessEqual(sum(e['type'] == 'defile' for e in a.history), 14)
        # No death in wave one: Patron produces exactly one copy; stop immediately.
        self.assertEqual([m.health for m in a.friendly], [2, 3])
        self.assertEqual(sum(e['type'] == 'defile' for e in a.history), 1)
        g = fixture(friendly=('Grim Patron', 'Sheep', make_minion('Zombie Chow', 'f3', health=2)), hand=('Defile',))
        a = play(g, 'Defile')
        self.assertEqual(sum(e['type'] == 'defile' for e in a.history), 14)

    def test_explosive_sheep_death_chain_and_abomination(self):
        g = fixture(friendly=('Explosive Sheep', 'Leper Gnome'), enemy=('Ironfur Grizzly',), hand=('Whirlwind',))
        a = play(g, 'Whirlwind')
        self.assertFalse(a.friendly)
        self.assertFalse(a.enemy)
        self.assertEqual(a.enemy_health, 28)
        g = fixture(friendly=(make_minion('Abomination', 'f1', health=1),), hand=('Whirlwind',), hero_armor=1, enemy_armor=1)
        a = play(g, 'Whirlwind')
        self.assertEqual((a.hero_health, a.enemy_health), (29, 29))

    def test_pyromancer_only_after_uncountered_spell_and_alive(self):
        g = fixture(friendly=('Wild Pyromancer', 'Kobold Geomancer'), enemy=('Chillwind Yeti',), hand=('The Coin',))
        a = play(g, 'The Coin')
        self.assertEqual((get(a, 'f1').health, get(a, 'f2').health, get(a, 'e1').health), (1, 1, 4))
        c = play(replace(g, secrets=('Counterspell',)), 'The Coin')
        self.assertEqual(get(c, 'e1').health, 5)
        d = play(fixture(friendly=('Wild Pyromancer',), enemy=('Chillwind Yeti',), hand=('Arcane Shot',)), 'Arcane Shot', 'f1')
        self.assertEqual(get(d, 'e1').health, 5)
        s = play(fixture(friendly=('Wild Pyromancer',), enemy=('Chillwind Yeti',), hand=('Silence',)), 'Silence', 'f1')
        self.assertEqual(get(s, 'e1').health, 5)

    def test_multiple_pyromancers_order_and_deaths(self):
        g = fixture(friendly=(make_minion('Wild Pyromancer', 'f1', health=1, play_order=1), make_minion('Wild Pyromancer', 'f2', health=1, play_order=2)), enemy=('Chillwind Yeti',), hand=('The Coin',))
        a = play(g, 'The Coin')
        self.assertFalse(a.friendly)
        self.assertEqual(a.enemy[0].health, 4)

    def test_acolyte_damage_lethal_draw_and_divine_shield(self):
        for shield, draws in [(False, 1), (True, 0)]:
            g = fixture(friendly=(make_minion('Acolyte of Pain', 'f1', health=1, divine_shield=shield),), hand=('Whirlwind',))
            a = play(g, 'Whirlwind')
            self.assertEqual(len(a.deck), 20 - draws)
        g = fixture(enemy=(make_minion('Acolyte of Pain', 'e1', health=1),), hand=('Whirlwind',), enemy_deck_size=0, enemy_health=1)
        self.assertEqual(play(g, 'Whirlwind').outcome, 'win')

    def test_patron_survival_right_position_full_board_and_shield(self):
        g = fixture(friendly=('Grim Patron', 'Chillwind Yeti'), hand=('Whirlwind',))
        a = play(g, 'Whirlwind')
        self.assertEqual([m.name for m in a.friendly], ['Grim Patron', 'Grim Patron', 'Chillwind Yeti'])
        self.assertEqual([m.health for m in a.friendly], [2, 3, 4])
        g = fixture(friendly=(make_minion('Grim Patron', 'f1', health=1),), hand=('Whirlwind',))
        self.assertFalse(play(g, 'Whirlwind').friendly)
        g = fixture(friendly=(make_minion('Grim Patron', 'f1', divine_shield=True),), hand=('Whirlwind',))
        self.assertEqual(len(play(g, 'Whirlwind').friendly), 1)
        g = fixture(friendly=('Grim Patron',) + ('Chillwind Yeti',) * 6, hand=('Whirlwind',))
        self.assertEqual(len(play(g, 'Whirlwind').friendly), 7)

    def test_frothing_per_instance_both_sides_shield_and_lethal(self):
        g = fixture(friendly=('Frothing Berserker', 'Argent Squire', 'Sheep'), enemy=('Chillwind Yeti', 'Frothing Berserker'), hand=('Whirlwind',))
        a = play(g, 'Whirlwind')
        self.assertEqual(get(a, 'f1').base_attack, 6)
        self.assertEqual(get(a, 'e2').base_attack, 6)
        g = fixture(friendly=(make_minion('Frothing Berserker', 'f1', health=1),), hand=('Whirlwind',))
        self.assertFalse(play(g, 'Whirlwind').friendly)

    def test_simultaneous_damage_precedes_trigger_draws_and_patron(self):
        g = fixture(friendly=(make_minion('Grim Patron', 'f1', play_order=1), make_minion('Acolyte of Pain', 'f2', health=1, play_order=2), 'Frothing Berserker'), hand=('Whirlwind',))
        a = play(g, 'Whirlwind')
        self.assertEqual([m.health for m in a.friendly if m.name == 'Grim Patron'], [2, 3])
        self.assertEqual(next(m.base_attack for m in a.friendly if m.name == 'Frothing Berserker'), 5)
        self.assertEqual(len(a.deck), 19)


class CustomCardTests(unittest.TestCase):
    def test_chrono_spark_damage_shield_survival_mana_cap(self):
        for name, mana, expected in [('Chillwind Yeti', 1, 2), ('Argent Squire', 1, 0), ('Sheep', 1, 0), ('Chillwind Yeti', 10, 10)]:
            with self.subTest(name=name, mana=mana):
                g = fixture(friendly=(name,), hand=('Chrono Spark',), mana=mana)
                self.assertEqual(play(g, 'Chrono Spark', 'f1').mana, expected)
        g = fixture(friendly=('Kobold Geomancer', 'Chillwind Yeti'), hand=('Chrono Spark',), mana=1)
        a = play(g, 'Chrono Spark', 'f2')
        self.assertEqual((get(a, 'f2').health, a.mana), (3, 2))

    def test_echo_rune_nonstacking_next_deathrattle_both_sides(self):
        g = fixture(friendly=('Leper Gnome', 'Leper Gnome'), hand=('Echo Rune', 'Echo Rune', 'Whirlwind'))
        a = play(play(play(g, 'Echo Rune'), 'Echo Rune'), 'Whirlwind')
        self.assertEqual(a.enemy_health, 24)
        self.assertFalse(a.echo_rune_active)
        g = fixture(enemy=('Loot Hoarder',), hand=('Echo Rune', 'Whirlwind'), enemy_deck_size=0, enemy_health=3)
        a = play(play(g, 'Echo Rune'), 'Whirlwind')
        self.assertEqual((a.enemy_fatigue, a.outcome), (2, 'win'))
        g = fixture(friendly=('Sheep',), hand=('Echo Rune', 'Whirlwind'))
        self.assertTrue(play(play(g, 'Echo Rune'), 'Whirlwind').echo_rune_active)

    def test_soul_ledger_deaths_and_spell_damage(self):
        g = fixture(friendly=('Kobold Geomancer', 'Sheep'), enemy=('Sheep',), hand=('Whirlwind', 'Soul Ledger'))
        a = play(play(g, 'Whirlwind'), 'Soul Ledger')
        self.assertEqual((a.minions_died_this_turn, a.enemy_health), (3, 27))
        g = fixture(friendly=('Kobold Geomancer',), hand=('Soul Ledger',), minions_died_this_turn=4)
        self.assertEqual(play(g, 'Soul Ledger').enemy_health, 25)

    def test_mirror_shard_copies_keywords_and_abilities_rightmost(self):
        for name, keyword in [('Bone Wraith', 'reborn'), ('Emperor Cobra', 'poisonous'), ('Argent Squire', 'divine_shield'), ('Restless Mummy', 'rush'), ('Kobold Geomancer', 'spell_damage')]:
            with self.subTest(name=name):
                g = play(fixture(friendly=(name,), hand=('Mirror Shard',)), 'Mirror Shard', 'f1')
                m = g.friendly[-1]
                self.assertEqual((m.base_attack, m.health, m.charge), (1, 1, True))
                self.assertTrue(getattr(m, keyword))
        g = fixture(friendly=('Leper Gnome',), hand=('Mirror Shard', 'Whirlwind'))
        a = play(play(g, 'Mirror Shard', 'f1'), 'Whirlwind')
        self.assertEqual(a.enemy_health, 26)

    def test_mirror_shard_silenced_copy_and_spellbender(self):
        g = fixture(friendly=('Leper Gnome',), hand=('Silence', 'Mirror Shard', 'Whirlwind'))
        g = play(play(g, 'Silence', 'f1'), 'Mirror Shard', 'f1')
        self.assertTrue(g.friendly[-1].silenced)
        self.assertEqual(play(g, 'Whirlwind').enemy_health, 30)
        g = fixture(friendly=('Chillwind Yeti',), hand=('Mirror Shard',), secrets=('Spellbender',))
        a = play(g, 'Mirror Shard', 'f1')
        self.assertEqual(a.friendly[-1].name, 'Spellbender Token')
        self.assertEqual((a.friendly[-1].health, a.friendly[-1].charge), (1, True))

    def test_phase_anchor_position_stack_and_silence(self):
        for pos, sd in [(0, 1), (1, 2), (2, 1)]:
            g = fixture(friendly=('Sheep', 'Sheep'), hand=('Phase Anchor',))
            self.assertEqual(spell_damage(play(g, 'Phase Anchor', pos=pos)), sd)
        g = fixture(friendly=('Phase Anchor', 'Sheep', 'Phase Anchor'), hand=('Silence',))
        self.assertEqual(spell_damage(g), 2)
        self.assertEqual(spell_damage(play(g, 'Silence', 'f1')), 1)

    def test_debt_collector_hand_threshold_and_draw_order(self):
        for extras, damage in [(0, 3), (1, 3), (2, 0)]:
            g = fixture(hand=('Debt Collector',) + ('Fireball',) * extras)
            a = play(g, 'Debt Collector')
            self.assertEqual(a.enemy_health, 30 - damage)
            self.assertEqual([e['side'] for e in a.history if e['type'] == 'draw'], ['friendly', 'friendly', 'enemy', 'enemy'])
        g = fixture(hand=('Debt Collector',), deck=(), enemy_deck_size=0, enemy_health=6)
        self.assertEqual(play(g, 'Debt Collector').outcome, 'win')


class SecretsTests(unittest.TestCase):
    def test_freezing_first_for_any_attack_preserves_cost_and_cancels(self):
        for target in ('enemy hero', 'e1'):
            g = fixture(friendly=(make_minion('Wolfrider', 'f1', cost_mod=-2),), enemy=('Chillwind Yeti',), secrets=('Vaporize', 'Freezing Trap'))
            a = step(g, 'attack f1 -> ' + target)
            self.assertFalse(a.friendly)
            self.assertEqual(a.hand[0].cost_mod, 0)
            self.assertEqual((a.enemy_health, a.enemy[0].health, a.minions_died_this_turn), (30, 5, 0))
            self.assertEqual(a.secrets, ('Vaporize',))

    def test_freezing_full_hand_destroys_with_deathrattle(self):
        g = fixture(friendly=('Leper Gnome',), hand=('Fireball',) * 10, secrets=('Freezing Trap',))
        a = step(g, 'attack f1 -> enemy hero')
        self.assertFalse(a.friendly)
        self.assertEqual((len(a.hand), a.enemy_health, a.minions_died_this_turn), (10, 28, 1))

    def test_vaporize_cancels_and_ice_barrier_armor(self):
        g = fixture(friendly=('Wolfrider',), secrets=('Vaporize', 'Ice Barrier', 'Bear Trap'))
        a = step(g, 'attack f1 -> enemy hero')
        self.assertFalse(a.friendly)
        self.assertEqual(a.secrets, ('Ice Barrier', 'Bear Trap'))
        self.assertEqual(a.enemy_armor, 0)
        g = fixture(friendly=('Wolfrider',), secrets=('Ice Barrier',))
        a = step(g, 'attack f1 -> enemy hero')
        self.assertEqual((a.enemy_health, a.enemy_armor), (30, 5))

    def test_explosive_trap_attacker_death_stops_attack_order(self):
        g = fixture(friendly=('Wolfrider',), secrets=('Explosive Trap', 'Ice Barrier', 'Bear Trap'))
        a = step(g, 'attack f1 -> enemy hero')
        self.assertEqual((a.hero_health, a.enemy_health, a.enemy_armor), (28, 30, 0))
        self.assertEqual(a.secrets, ('Ice Barrier', 'Bear Trap'))
        g = fixture(friendly=('Chillwind Yeti',), secrets=('Ice Barrier', 'Explosive Trap', 'Bear Trap'))
        a = step(g, 'attack f1 -> enemy hero')
        self.assertEqual((a.friendly[0].health, a.enemy_armor, a.enemy[0].name), (3, 4, 'Ironfur Bear'))

    def test_bear_trap_after_attack_only_ongoing_and_space(self):
        g = fixture(friendly=('Wolfrider',), secrets=('Bear Trap',), enemy_health=3)
        a = step(g, 'attack f1 -> enemy hero')
        self.assertEqual((a.outcome, a.secrets, a.enemy), ('win', ('Bear Trap',), ()))
        full = fixture(friendly=('Wolfrider',), enemy=('Sheep',) * 7, secrets=('Bear Trap',))
        self.assertEqual(step(full, 'attack f1 -> enemy hero').secrets, ('Bear Trap',))

    def test_venomstrike_before_minion_combat_space(self):
        g = fixture(friendly=('Chillwind Yeti',), enemy=('Sheep',), secrets=('Venomstrike Trap',))
        a = step(g, 'attack f1 -> e1')
        self.assertEqual([m.name for m in a.enemy], ['Venom Cobra'])
        self.assertTrue(a.enemy[0].poisonous)
        full = fixture(friendly=('Chillwind Yeti',), enemy=('Sheep',) * 7, secrets=('Venomstrike Trap',))
        self.assertEqual(step(full, 'attack f1 -> e1').secrets, ('Venomstrike Trap',))

    def test_counterspell_pays_and_does_not_trigger_pyromancer(self):
        g = fixture(friendly=('Wild Pyromancer',), hand=('Fireball',), secrets=('Counterspell', 'Spellbender'))
        a = play(g, 'Fireball', 'f1')
        self.assertEqual((a.mana, len(a.hand), a.friendly[0].health, a.secrets), (6, 0, 2, ('Spellbender',)))
        self.assertTrue(any(e['type'] == 'countered' for e in a.history))

    def test_spellbender_any_minion_target_but_not_heroes_or_full_board(self):
        g = fixture(friendly=('Chillwind Yeti',), hand=('Arcane Shot',), secrets=('Spellbender',))
        a = play(g, 'Arcane Shot', 'f1')
        self.assertEqual((a.friendly[0].health, a.enemy[0].health), (5, 1))
        b = play(g, 'Arcane Shot', 'enemy hero')
        self.assertEqual((b.enemy_health, b.secrets), (28, ('Spellbender',)))
        full = replace(g, enemy=tuple(make_minion('Sheep', f'e{i}', play_order=i + 10) for i in range(7)))
        a = play(full, 'Arcane Shot', 'f1')
        self.assertEqual((a.friendly[0].health, a.secrets), (3, ('Spellbender',)))

    def test_mirror_entity_after_battlecry_and_secret_order(self):
        g = fixture(hand=('Defender of Argus',), secrets=('Mirror Entity',))
        a = play(g, 'Defender of Argus')
        self.assertEqual((a.enemy[0].name, a.enemy[0].base_attack), ('Defender of Argus', 2))
        for secrets, enemies in [(('Snipe', 'Mirror Entity'), 0), (('Mirror Entity', 'Snipe'), 1)]:
            a = play(fixture(hand=('Bluegill Warrior',), secrets=secrets), 'Bluegill Warrior')
            self.assertEqual(len(a.enemy), enemies)
            self.assertFalse(a.friendly)

    def test_no_after_play_secret_if_battlecry_kills_played_minion(self):
        g = fixture(friendly=('Explosive Sheep',), hand=('Elven Archer',), secrets=('Snipe', 'Mirror Entity', 'Explosive Runes'))
        a = play(g, 'Elven Archer', 'f1')
        self.assertFalse(a.friendly)
        self.assertEqual(a.secrets, g.secrets)
        # A lethal Battlecry also prevents every after-play secret.
        g = fixture(hand=('Coldlight Oracle',), deck=(), hero_health=1, secrets=('Snipe', 'Mirror Entity', 'Explosive Runes'))
        a = play(g, 'Coldlight Oracle')
        self.assertEqual(a.outcome, 'loss')
        self.assertEqual(a.secrets, g.secrets)

    def test_explosive_runes_excess_including_divine_shield(self):
        for name, health, hero, survives in [('Argent Squire', 1, 25, True), ('Chillwind Yeti', 5, 29, False), ('Boulderfist Ogre', 7, 30, True)]:
            a = play(fixture(hand=(name,), secrets=('Explosive Runes',)), name)
            self.assertEqual(a.hero_health, hero)
            self.assertEqual(bool(a.friendly), survives)
            if a.friendly:
                self.assertEqual(a.friendly[0].health, health if name == 'Argent Squire' else 1)
                self.assertFalse(a.friendly[0].divine_shield)

    def test_snipe_four_damage_no_spell_damage(self):
        a = play(fixture(hand=('Chillwind Yeti',), secrets=('Snipe',)), 'Chillwind Yeti')
        self.assertEqual(a.friendly[0].health, 1)

    def test_null_ward_pays_consumes_and_grants_armor_all_powers(self):
        for name in ('Fireblast', 'Lesser Heal', 'Life Tap'):
            g = fixture(hero_power=name, secrets=('Null Ward',))
            a = step(g, 'power' if name == 'Life Tap' else 'power -> enemy hero')
            self.assertEqual((a.mana, a.power_available, a.enemy_armor, a.enemy_health, len(a.deck)), (8, False, 6, 30, 20))
            self.assertFalse(a.secrets)


class DrawAndFatigueTests(unittest.TestCase):
    def test_friendly_burn_and_accounting(self):
        g = fixture(hand=('Arcane Intellect',) + ('Fireball',) * 9, deck=('The Coin', 'Soul Ledger'), starting_deck=('The Coin', 'Soul Ledger'))
        a = play(g, 'Arcane Intellect')
        self.assertEqual(len(a.hand), 10)
        draws = [e for e in a.history if e.get('from_deck') and e.get('side') == 'friendly']
        self.assertEqual([e['burned'] for e in draws], [False, True])
        self.assertEqual(Counter(a.starting_deck), Counter(e['card'] for e in draws) + Counter(a.deck))

    def test_enemy_deck_hand_cap_and_fatigue_through_armor(self):
        a = play(fixture(hand=('Coldlight Oracle',), enemy_deck_size=1, enemy_hand_size=10, enemy_armor=2, enemy_fatigue=2), 'Coldlight Oracle')
        self.assertEqual((a.enemy_deck_size, a.enemy_hand_size, a.enemy_fatigue, a.enemy_armor, a.enemy_health), (0, 10, 3, 0, 29))

    def test_enemy_loot_hoarder_and_thalnos_fatigue_lethal(self):
        for name in ('Loot Hoarder', 'Bloodmage Thalnos'):
            g = fixture(enemy=(name,), hand=('Arcane Shot',), enemy_deck_size=0, enemy_health=1)
            self.assertEqual(play(g, 'Arcane Shot', 'e1').outcome, 'win')

    def test_coldlight_both_players_draw_in_order(self):
        g = fixture(hand=('Coldlight Oracle',), deck=(), enemy_deck_size=0)
        a = play(g, 'Coldlight Oracle')
        self.assertEqual([e['side'] for e in a.history if e['type'] == 'fatigue'], ['friendly', 'friendly', 'enemy', 'enemy'])
        self.assertEqual((a.hero_health, a.enemy_health, a.fatigue, a.enemy_fatigue), (27, 27, 2, 2))


class InteractionRegressionTests(unittest.TestCase):
    def test_silence_does_not_heal_damage_under_external_health_aura(self):
        g = fixture(friendly=('Stormwind Champion', make_minion('Chillwind Yeti', 'f2', health=2)), hand=('Silence', 'Silence'))
        self.assertEqual(get(g, 'f2').health, 3)
        a = play(g, 'Silence', 'f2')
        self.assertEqual(get(a, 'f2').health, 3)
        self.assertEqual(get(play(a, 'Silence', 'f2'), 'f2').health, 3)

    def test_targeted_battlecries_and_no_target_when_board_empty(self):
        g = fixture(friendly=('Chillwind Yeti',), hand=('Abusive Sergeant', 'Elven Archer', 'Ironbeak Owl'))
        a = play(g, 'Abusive Sergeant', 'f1', pos=1)
        self.assertEqual(get(a, 'f1').base_attack, 6)
        a = play(a, 'Elven Archer', 'enemy hero', pos=2)
        self.assertEqual(a.enemy_health, 29)
        a = play(a, 'Ironbeak Owl', 'f1', pos=3)
        self.assertEqual(get(a, 'f1').base_attack, 4)
        self.assertTrue(get(a, 'f1').silenced)
        for name in ('Abusive Sergeant', 'Crazed Alchemist', 'Ironbeak Owl'):
            self.assertEqual(play(fixture(hand=(name,)), name).friendly[0].name, name)

    def test_hero_power_and_battlecry_do_not_trigger_pyromancer(self):
        g = fixture(friendly=('Wild Pyromancer', 'Kobold Geomancer'), enemy=('Chillwind Yeti',), hand=('Elven Archer',))
        a = play(g, 'Elven Archer', 'e1', pos=2)
        self.assertEqual(get(a, 'e1').health, 4)
        self.assertEqual(get(a, 'f1').health, 2)
        a = step(a, 'power -> e1')
        self.assertEqual(get(a, 'e1').health, 3)
        self.assertEqual(get(a, 'f1').health, 2)

    def test_zero_damage_does_not_pop_shield_or_trigger_draws(self):
        g = fixture(enemy=(make_minion('Flametongue Totem', 'e1'), make_minion('Acolyte of Pain', 'e2', divine_shield=True)), hand=('Betrayal',))
        a = play(g, 'Betrayal', 'e1')
        self.assertTrue(get(a, 'e2').divine_shield)
        self.assertEqual(a.enemy_deck_size, 20)

    def test_poisonous_retaliation_only_kills_attacker(self):
        g = fixture(friendly=('Boulderfist Ogre',), enemy=(make_minion('Emperor Cobra', 'e1', health=10, base_max_health=10),))
        a = step(g, 'attack f1 -> e1')
        self.assertFalse(a.friendly)
        self.assertEqual(a.enemy[0].health, 4)

    def test_echo_does_not_duplicate_reborn(self):
        g = fixture(friendly=(make_minion('Bone Wraith', 'f1', health=1),), hand=('Echo Rune', 'Arcane Shot'))
        a = play(play(g, 'Echo Rune'), 'Arcane Shot', 'f1')
        self.assertEqual(len(a.friendly), 1)
        self.assertTrue(a.echo_rune_active)
        self.assertFalse(a.friendly[0].reborn)

    def test_secret_damage_uses_simultaneous_trigger_batch(self):
        g = fixture(friendly=('Grim Patron', 'Frothing Berserker', 'Argent Squire'), secrets=('Explosive Trap',))
        a = step(g, 'attack f1 -> enemy hero')
        self.assertEqual([m.health for m in a.friendly if m.name == 'Grim Patron'], [1, 3])
        self.assertEqual(get(a, 'f2').base_attack, 4)
        self.assertEqual(a.enemy_health, 27)

    def test_pyromancer_after_entire_defile_and_no_pyro_after_lethal(self):
        g = fixture(friendly=(make_minion('Wild Pyromancer', 'f1', health=5, base_max_health=5), 'Sheep'), enemy=(make_minion('Chillwind Yeti', 'e1', health=3),), hand=('Defile',))
        a = play(g, 'Defile')
        self.assertEqual(get(a, 'f1').health, 2)
        self.assertFalse(a.enemy)
        self.assertEqual(sum(e['type'] == 'defile' for e in a.history), 2)
        g = fixture(friendly=('Wild Pyromancer',), hand=('Fireball',), enemy_health=6)
        a = play(g, 'Fireball', 'enemy hero')
        self.assertEqual(a.outcome, 'win')
        self.assertEqual(a.friendly[0].health, 2)

    def test_mirror_entity_full_board_and_battlecry_buff_snapshot(self):
        g = fixture(friendly=('Sheep',), hand=('Crazed Alchemist',), secrets=('Mirror Entity',))
        # The new Alchemist copies its own printed stats, after changing its target.
        a = play(g, 'Crazed Alchemist', 'f1', pos=1)
        self.assertEqual((a.enemy[0].name, a.enemy[0].base_attack, a.enemy[0].health), ('Crazed Alchemist', 2, 2))
        full = fixture(enemy=('Sheep',) * 7, hand=('Chillwind Yeti',), secrets=('Mirror Entity',))
        self.assertEqual(play(full, 'Chillwind Yeti').secrets, ('Mirror Entity',))

    def test_generated_ids_never_reuse_dead_or_played_entities(self):
        g = fixture(friendly=(make_minion('Haunted Creeper', 'f1', health=1),), hand=('Arcane Shot',), next_id=1)
        a = play(g, 'Arcane Shot', 'f1')
        self.assertNotIn('f1', {m.id for m in a.friendly})
        self.assertEqual(len({m.id for m in a.friendly}), 2)


if __name__ == '__main__':
    unittest.main()
