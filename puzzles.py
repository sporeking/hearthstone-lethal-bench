"""Declarative puzzle registry. Policies receive only public tools and observations."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
from itertools import permutations
from typing import Callable

from engine import Game, HandCard, make_minion, normalize
import history


@dataclass(frozen=True)
class Puzzle:
    id: str
    description: str
    worlds: tuple[Game, ...]
    reference_policy: Callable
    starting_deck: tuple[str, ...] | None = None
    secret_pool: tuple[str, ...] = ()
    negative_controls: dict = field(default_factory=dict)
    max_reference_steps: int = 40


def _smoke_policy(obs, helper):
    # Read the actual match evidence; this policy never receives a Game.
    history = helper('view_history', {})['events']
    if not any(e.get('type') == 'secret' and e.get('card') == 'Counterspell' for e in history):
        return 'end turn'
    for h in obs['hand']:
        if h['name'] == 'Stonetusk Boar':
            return f"play {h['id']} Stonetusk Boar @ 1"
    for name in ('Stonetusk Boar', 'Wolfrider'):
        for m in obs['friendly']:
            move = f"attack {m['id']} -> enemy hero"
            if m['name'] == name and move in obs['legal_moves']:
                return move
    for name in ('Defile', 'Arcane Shot', 'Soul Ledger'):
        for h in obs['hand']:
            if h['name'] == name:
                return f"play {h['id']} {name}" + (' -> enemy hero' if name == 'Arcane Shot' else '')
    return 'end turn'


_START = ('Arcane Shot', 'Soul Ledger', 'Stonetusk Boar', 'Defile')
_HISTORY = (
    {'turn': 0, 'type': 'setup', 'text': 'Opponent secret supply contains exactly one Counterspell and one Null Ward; no secret can be generated or copied.'},
    {'turn': 0, 'type': 'secret', 'card': 'Counterspell', 'text': 'Enemy revealed and consumed Counterspell last turn.'},
    {'turn': 0, 'type': 'draw', 'side': 'friendly', 'card': 'Stonetusk Boar', 'from_deck': True, 'text': 'friendly draws Stonetusk Boar.'},
    {'turn': 0, 'type': 'draw', 'side': 'friendly', 'card': 'Defile', 'from_deck': True, 'text': 'friendly draws Defile.'},
)
_BASE = normalize(Game(
    mana=5, enemy_health=8, hero_health=20, enemy_deck_size=10,
    friendly=(make_minion('Loot Hoarder', 'f1', play_order=1, attacks_used=1),
              make_minion('Dire Wolf Alpha', 'f2', play_order=2, attacks_used=1),
              make_minion('Wolfrider', 'f3', play_order=3)),
    enemy=(make_minion('Boulderfist Ogre', 'e1', play_order=4),),
    hand=(HandCard('h1', 'Stonetusk Boar'), HandCard('h2', 'Defile')),
    deck=('Arcane Shot', 'Soul Ledger'), secrets=('Null Ward',),
    secret_pool=('Counterspell', 'Null Ward'), starting_deck=_START,
    history=_HISTORY, next_id=10, next_play_order=5,
))
_SMOKE = Puzzle(
    id='smoke01',
    description='Win this turn in every world. The opponent had exactly one copy of each secret in the advertised secret supply, with no secret generation or copying. Inspect public match history, positioning, Defile and sandbox card rules; the order of your two remaining deck cards is unknown.',
    worlds=(_BASE, replace(_BASE, deck=tuple(reversed(_BASE.deck)))),
    reference_policy=_smoke_policy, starting_deck=_START, secret_pool=_BASE.secret_pool,
    negative_controls={
        'history_required': True,
        'history_blind_counterexample': (replace(_BASE, secrets=('Counterspell',), history=()),),
        'history_excluded_secret': 'Counterspell',
        'one_copy_secret_supply': True,
        'adaptive_required': True,
    },
)
PUZZLES = {'smoke01': _SMOKE}


def get_puzzle(pid: str) -> Puzzle:
    return PUZZLES[pid]


def branch_ids(pid: str) -> tuple[str, ...]:
    return tuple(f'w{i:03d}' for i in range(len(get_puzzle(pid).worlds)))


def briefing(pid: str) -> str:
    p = get_puzzle(pid)
    return f'{p.id}: {p.description}'


def make_game(pid: str, branch: str | int | None = None) -> Game:
    p = get_puzzle(pid)
    index = 0 if branch is None else branch_ids(pid).index(branch) if isinstance(branch, str) else branch
    if not 0 <= index < len(p.worlds):
        raise ValueError('Unknown world.')
    return replace(p.worlds[index], starting_deck=p.starting_deck, secret_pool=p.secret_pool)


# smoke01 remains an explicitly selectable regression fixture. Only the three
# calibration puzzles participate in benchmark runs and the default certificate.
MAGE_SECRETS = ('Counterspell', 'Ice Barrier', 'Vaporize', 'Mirror Entity',
                'Spellbender', 'Explosive Runes', 'Null Ward')
HUNTER_SECRETS = ('Explosive Trap', 'Freezing Trap', 'Snipe', 'Bear Trap', 'Venomstrike Trap')


def _event(turn, kind, text, **details):
    return dict(turn=turn, type=kind, text=text, **details)


def _draw(turn, name, burned=False):
    return _event(turn, 'draw', f'You {"burned" if burned else "drew"} {name}.',
                  side='friendly', card=name, from_deck=True, burned=burned)


def _play(obs, name, target=None, pos=None):
    card = next((h for h in obs['hand'] if h['name'] == name), None)
    if card is None:
        return 'end turn'
    move = f"play {card['id']} {name}"
    if pos is not None:
        move += f' @ {pos}'
    if target is not None:
        move += f' -> {target}'
    return move


def _current_events(helper, turn):
    return helper('view_history', {'turn': turn, 'limit': 1000})['events']


def _h01_policy(obs, helper):
    # All branch information comes from the public reveal and surviving anchor.
    events = _current_events(helper, 7)
    played = {e.get('card') for e in events if e['type'] == 'play'}
    if 'Phase Anchor' not in played:
        return _play(obs, 'Phase Anchor', pos=1)
    runes = any(e['type'] == 'secret' and e.get('card') == 'Explosive Runes' for e in events)
    if runes and obs['power_available']:
        return 'power -> e4'
    if 'Chrono Spark' not in played:
        return _play(obs, 'Chrono Spark', 'e5' if runes else 'e4')
    if 'Inner Rage' not in played:
        return _play(obs, 'Inner Rage', 'e6')
    if 'Defile' not in played:
        return _play(obs, 'Defile')
    if 'Soul Ledger' not in played:
        return _play(obs, 'Soul Ledger')
    if 'Arcane Shot' not in played:
        return _play(obs, 'Arcane Shot', 'enemy hero')
    for id in ('f1', 'f2'):
        move = f'attack {id} -> enemy hero'
        if move in obs['legal_moves']:
            return move
    return 'end turn'


_H01_HISTORY = (
    _draw(1, 'Boulderfist Ogre'), _draw(1, 'Chillwind Yeti'), _draw(1, 'Arcane Intellect'),
    _draw(2, 'Argent Squire'), _draw(2, 'Phase Anchor'),
    _event(2, 'secret_play', 'Enemy set their first secret.', side='enemy', secret_id='old'),
    _draw(3, 'Chrono Spark'), _draw(3, 'Inner Rage'), _draw(3, 'Bluegill Warrior'),
    _draw(4, 'Defile'), _draw(4, 'Soul Ledger'),
    _event(4, 'play', 'You played a generated defender; the old secret copied it.'),
    _event(4, 'secret', 'Enemy revealed Mirror Entity (old secret).', card='Mirror Entity'),
    _event(4, 'power', 'You used Fireblast on the copied defender, before the next secret.', card='Fireblast', resolved=True),
    _event(4, 'play', 'You played another generated defender before the next secret.'),
    _draw(5, 'Loot Hoarder'), _draw(5, 'Arcane Explosion'),
    _event(5, 'secret_play', 'On their turn the enemy set the currently active secret.', side='enemy', secret_id='active'),
    _draw(6, 'Frostbolt'), _draw(6, 'Fireball'), _draw(6, 'Arcane Shot'),
    _event(6, 'play', 'Arcane Explosion resolved after the current secret was set.', side='friendly', card='Arcane Explosion', resolved=True),
    _event(6, 'play', 'Frostbolt hit an enemy minion while the enemy had board space.', side='friendly', card='Frostbolt', target='enemy minion', enemy_space=True, resolved=True),
    _event(6, 'attack', 'A disposable friendly minion hit the enemy hero and dealt damage.', side='friendly', target='enemy hero', completed=True),
    *(_event(6, 'fatigue', f'Your generated draw effects found an empty deck: draw {amount} dealt {amount} fatigue, leaving {15 - amount * (amount + 1) // 2} Health.', side='friendly', amount=amount) for amount in range(1, 5)),
    _event(6, 'setup', 'The enemy finished a shielded, reinforced Taunt wall. Their deck has at most one of each Mage secret and cannot generate or copy secrets.', one_copy_secret_supply=True, no_secret_generation=True),
)
_H01_START = tuple(e['card'] for e in _H01_HISTORY if e['type'] == 'draw')
_H01_BASE = normalize(Game(
    turn=7, mana=8, hero_health=5, fatigue=4, enemy_health=23, enemy_deck_size=8,
    friendly=(make_minion('Boulderfist Ogre', 'f1', health=10, base_max_health=10, play_order=1),
              make_minion('Chillwind Yeti', 'f2', health=10, base_max_health=10, play_order=2)),
    enemy=(make_minion('Scarlet Crusader', 'e1', play_order=3, taunt=True),
           make_minion('Haunted Creeper', 'e2', play_order=4),
           make_minion('Ironfur Grizzly', 'e3', health=1, play_order=5),
           make_minion('Sludge Belcher', 'e4', health=7, base_max_health=7, play_order=6),
           make_minion('Bone Wraith', 'e5', health=5, base_max_health=5, play_order=7),
           make_minion('Boulderfist Ogre', 'e6', health=8, base_max_health=8, taunt=True, play_order=8)),
    hand=tuple(HandCard(f'h{i}', n) for i, n in enumerate(
        ('Phase Anchor', 'Chrono Spark', 'Inner Rage', 'Defile', 'Soul Ledger', 'Loot Hoarder', 'Arcane Shot'), 1)),
    secrets=('Explosive Runes',), secret_pool=MAGE_SECRETS, starting_deck=_H01_START,
    history=_H01_HISTORY, next_id=30, next_play_order=20,
))
_H01 = Puzzle(
    'h01', 'Win this turn. Both heroes are Mages. The enemy has at most one copy of each advertised secret, with no secret generation or copying. Read the timeline, including the old revealed secret and events before the current secret. Your frontliners retain the visible Health enchantments; enemy reinforcements retain their visible buffs. Positions, changing Spell Damage and the complete Defile death chain matter. The public fatigue counter persists between turns; your deck is empty.',
    (_H01_BASE, replace(_H01_BASE, secrets=('Null Ward',))), _h01_policy,
    starting_deck=_H01_START, secret_pool=MAGE_SECRETS,
    negative_controls={
        'history_required': True,
        'history_blind_counterexample': tuple(replace(_H01_BASE, secrets=(s,), history=()) for s in ('Counterspell', 'Spellbender')),
        'timeline_excluded_secret': ('Counterspell', 'Spellbender'),
        'adaptive_required': True, 'open_loop_node_limit': 500000,
    }, max_reference_steps=12,
)


def _h02_policy(obs, helper):
    history = helper('view_history', {'limit': 1000})['events']
    # The board omits play_order. Read which of these two Deathrattles was
    # played first, then suppress that earlier Deathrattle before arming Echo.
    order = [e['id'] for e in history if e['type'] == 'play' and e.get('id') in ('f2', 'f3') and e['turn'] < 8]
    if not order:
        return 'end turn'
    oldest = order[0]
    for id in ('f6', oldest, 'f4'):
        m = next((m for m in obs['friendly'] if m['id'] == id), None)
        if m and not m['silenced']:
            return _play(obs, 'Silence', id)
    events = [e for e in history if e['turn'] == 8]
    played = [e.get('card') for e in events if e['type'] == 'play']
    if 'Echo Rune' not in played:
        return _play(obs, 'Echo Rune')
    if 'Whirlwind' not in played:
        return _play(obs, 'Whirlwind')
    if any(m['id'] == 'e1' for m in obs['enemy']):
        return _play(obs, 'Flash Heal', 'e1')
    if not any(e['type'] == 'attack' and e.get('attacker') == 'f5' for e in events):
        return 'attack f5 -> enemy hero'
    bear = next((m for m in obs['enemy'] if m['name'] == 'Ironfur Bear' and m['taunt']), None)
    if bear:
        return _play(obs, 'Ironbeak Owl', bear['id'], pos=len(obs['friendly']))
    if 'Bluegill Warrior' not in played:
        return _play(obs, 'Bluegill Warrior', pos=len(obs['friendly']))
    for m in obs['friendly']:
        move = f"attack {m['id']} -> enemy hero"
        if m['name'] == 'Bluegill Warrior' and move in obs['legal_moves']:
            return move
    if 'attack f5 -> enemy hero' in obs['legal_moves']:
        return 'attack f5 -> enemy hero'
    return 'end turn'


_H02_HISTORY = (
    _draw(1, 'Auchenai Soulpriest'), _draw(1, 'Loot Hoarder'), _draw(1, 'Silence'),
    _event(1, 'play', 'Enemy played a tracking minion and passed.'),
    _draw(2, 'Zombie Chow'), _draw(2, 'Echo Rune'),
    _event(2, 'play', 'You played a generated blocker; it traded with the tracking minion.'),
    _draw(3, 'Whirlwind'),
    _event(3, 'secret_play', 'Enemy set their first Hunter secret.', side='enemy', secret_id='old'),
    _draw(4, 'Flash Heal'), _draw(4, 'Explosive Sheep'),
    _event(4, 'secret', 'Enemy revealed Snipe on a generated blocker you played.', card='Snipe'),
    _event(4, 'play', 'You played Loot Hoarder (f2), after Snipe was consumed.', id='f2', card='Loot Hoarder', side='friendly'),
    _event(4, 'play', 'You played Explosive Sheep (f4), after Loot Hoarder and before Zombie Chow.', id='f4', card='Explosive Sheep', side='friendly'),
    _draw(5, 'Silence'),
    _event(5, 'play', 'You played Auchenai Soulpriest (f1), which stayed at its printed 5 Health.', id='f1', card='Auchenai Soulpriest', side='friendly'),
    _event(5, 'play', 'You played Zombie Chow (f3), after Loot Hoarder.', id='f3', card='Zombie Chow', side='friendly'),
    _event(5, 'play', 'Enemy played Abomination (e1).', id='e1', card='Abomination', side='enemy'),
    _event(5, 'attack', 'Before the next secret, a spare attacker hit the enemy hero.'),
    _draw(6, 'Silence'), _draw(6, 'Bluegill Warrior'), _draw(6, 'Kobold Geomancer'), _draw(6, 'Boulderfist Ogre'),
    _event(6, 'secret_play', 'Enemy set the currently active Hunter secret.', side='enemy', secret_id='active'),
    _event(6, 'attack', 'A friendly minion attacked an enemy minion; no secret triggered and combat completed with enemy board space.', side='friendly', target='enemy minion', completed=True, enemy_space=True),
    _event(6, 'play', 'You played Boulderfist Ogre (f5); it survived without a secret reveal.', id='f5', side='friendly', card='Boulderfist Ogre', survived=True, resolved=True),
    _draw(7, 'Circle of Healing'), _draw(7, 'Ironbeak Owl'), _draw(7, 'Wild Pyromancer'),
    _event(7, 'play', 'You played Kobold Geomancer (f7).', id='f7', side='friendly', card='Kobold Geomancer', survived=True, resolved=True),
    _event(7, 'play', 'You cast a generated Windfury on the Ogre, before playing Pyromancer.', card='Windfury', side='friendly', resolved=True),
    _event(7, 'play', 'You played Wild Pyromancer (f6); no spells followed.', side='friendly', card='Wild Pyromancer', id='f6'),
    _event(7, 'attack', 'Enemy pings left Chow at 1 Health; Auchenai remains at 5. Earlier Argus buffs left Ogre at 8/9 (now damaged to 7 Health) and Kobold at 5/5. An enemy generated Ice Lance froze Auchenai without damage.'),
    _event(8, 'power', 'Earlier this turn, f2, f3, f4, f6 and f7 spent their attacks on a zero-Attack blocker. You spent your saved Coin and used Lesser Heal to finish the blocker. Your power is spent, 7 mana remains, and only f5 is ready.', card='Lesser Heal', side='friendly', resolved=True),
)
_H02_START = tuple(e['card'] for e in _H02_HISTORY if e['type'] == 'draw')
_H02_BASE = normalize(Game(
    turn=8, mana=7, hero_health=8, enemy_health=30, hero_power='Lesser Heal', power_available=False, enemy_deck_size=7, minions_died_this_turn=1,
    friendly=(make_minion('Auchenai Soulpriest', 'f1', frozen=True, play_order=3),
              make_minion('Loot Hoarder', 'f2', play_order=1, attacks_used=1),
              make_minion('Zombie Chow', 'f3', health=1, play_order=4, attacks_used=1),
              make_minion('Explosive Sheep', 'f4', play_order=2, attacks_used=1),
              make_minion('Boulderfist Ogre', 'f5', base_attack=8, health=7, base_max_health=9, windfury=True, play_order=6),
              make_minion('Wild Pyromancer', 'f6', play_order=8, attacks_used=1),
              make_minion('Kobold Geomancer', 'f7', base_attack=5, health=5, base_max_health=5, play_order=7, attacks_used=1)),
    enemy=(make_minion('Abomination', 'e1', health=7, base_max_health=7, play_order=5),),
    hand=tuple(HandCard(f'h{i}', n) for i, n in enumerate(
        ('Silence', 'Silence', 'Echo Rune', 'Whirlwind', 'Flash Heal', 'Ironbeak Owl', 'Silence', 'Bluegill Warrior', 'Circle of Healing'), 1)),
    secrets=('Explosive Trap',), secret_pool=HUNTER_SECRETS, starting_deck=_H02_START,
    history=_H02_HISTORY, next_id=30, next_play_order=10,
))
_H02_SWAP = replace(_H02_BASE, friendly=tuple(
    replace(m, play_order=4 if m.id == 'f2' else 1) if m.id in ('f2', 'f3') else m for m in _H02_BASE.friendly), history=tuple(e for e in _H02_HISTORY if e['turn'] == 8))
_H02 = Puzzle(
    'h02', 'Win this turn as Priest against Hunter. The public history records the original play order of the current Deathrattles; board position does not encode it. Read the complete death-phase and Echo Rune rules, and distinguish old secret tests from tests of the current secret. Visible Health enchantments persist.',
    (_H02_BASE, replace(_H02_BASE, secrets=('Bear Trap',))), _h02_policy,
    starting_deck=_H02_START, secret_pool=HUNTER_SECRETS,
    negative_controls={
        'history_required': True,
        'history_blind_counterexample': (_H02_SWAP, replace(_H02_BASE, secrets=('Freezing Trap',), history=tuple(e for e in _H02_HISTORY if e['turn'] == 8))),
        'play_order_swap': ('f2', 'f3'), 'timeline_excluded_secret': ('Freezing Trap',),
        'adaptive_required': True, 'open_loop_node_limit': 500000,
    }, max_reference_steps=12,
)


def _h03_policy(obs, helper):
    history = helper('view_history', {'limit': 1000})['events']
    decklist = helper('view_decklist', {})['starting_deck']
    drawn = Counter(e['card'] for e in history if e['type'] == 'draw' and e.get('side') == 'friendly' and e.get('from_deck'))
    remaining = Counter(decklist) - drawn
    events = [e for e in history if e['turn'] == 9]
    played = [e.get('card') for e in events if e['type'] == 'play']
    # Spend mana before testing Coin: at 10 mana its successful refund would
    # otherwise be lost. The Collector also publicly exposes the first two draws.
    if 'Debt Collector' not in played:
        return _play(obs, 'Debt Collector', pos=len(obs['friendly']))
    if 'The Coin' not in played:
        return _play(obs, 'The Coin')
    countered = any(e['type'] == 'countered' and e.get('card') == 'The Coin' for e in events)
    if countered and 'attack f1 -> enemy hero' in obs['legal_moves']:
        return 'attack f1 -> enemy hero'
    # Cast known burn now. If history says the third card is Shadowstep there
    # is no future burn to reserve mana for; the hand can be emptied for bonus.
    for name in ('Fireball', 'Frostbolt'):
        if any(h['name'] == name for h in obs['hand']):
            return _play(obs, name, 'enemy hero')
    collector = next((m for m in obs['friendly'] if m['name'] == 'Debt Collector'), None)
    apprentice = next((m for m in obs['friendly'] if m['name'] == "Sorcerer's Apprentice"), None)
    if played.count('Debt Collector') < 2:
        if not countered:
            # With Shadowstep among the first two cards, spend it on the
            # Apprentice and replay for zero to shrink the hand by one.
            future_burn = bool(remaining['Fireball'] or remaining['Frostbolt'])
            if future_burn and apprentice and not any(e['type'] == 'return' and e.get('card') == "Sorcerer's Apprentice" for e in events):
                return _play(obs, 'Shadowstep', apprentice['id'])
            if 'Stonetusk Boar' not in played:
                return _play(obs, 'Stonetusk Boar', pos=len(obs['friendly']))
        if collector:
            return _play(obs, 'Shadowstep', collector['id'])
        if not apprentice:
            return _play(obs, "Sorcerer's Apprentice", pos=len(obs['friendly']))
        return _play(obs, 'Debt Collector', pos=len(obs['friendly']))
    if obs['power_available']:
        return 'power -> enemy hero'
    return 'end turn'


_H03_HISTORY = (
    _draw(1, "Sorcerer's Apprentice"), _draw(1, 'Coldlight Oracle'), _draw(1, 'Arcane Intellect'),
    _event(1, 'generate', 'You received The Coin as the second player.', card='The Coin', side='friendly', from_deck=False),
    _draw(2, 'Debt Collector'), _draw(2, 'Shadowstep'),
    _event(2, 'play', 'Enemy traded their early minion for your generated blocker.'),
    _draw(3, 'Stonetusk Boar'), _draw(3, 'Arcane Explosion'),
    _event(3, 'secret_play', 'Enemy set an early secret.', side='enemy', secret_id='runes'),
    _draw(4, 'Whirlwind'),
    _event(4, 'play', 'Your generated Argent Squire tested the early secret.'),
    _event(4, 'secret', 'Enemy revealed Explosive Runes; excess damage struck your hero.', card='Explosive Runes'),
    _event(4, 'play', 'You cast Arcane Explosion to clear the early board.', side='friendly', card='Arcane Explosion', resolved=True),
    _draw(5, 'Frost Nova'), _draw(5, 'Ironfur Grizzly'),
    _event(5, 'power', 'You used Fireblast before the current secret was played.', card='Fireblast', resolved=True),
    _event(5, 'play', 'You cast Whirlwind.', side='friendly', card='Whirlwind', resolved=True),
    _event(5, 'play', 'You cast Frost Nova to hold the surviving board.', side='friendly', card='Frost Nova', resolved=True),
    _event(5, 'secret_play', 'Using The Coin, enemy set two intervening secrets.', side='enemy', secret_id='interlude'),
    _draw(6, 'Elven Archer'), _draw(6, 'Arcane Shot'),
    _event(6, 'secret', 'Your generated targeted spell revealed the intervening Spellbender.', card='Spellbender'),
    _event(6, 'secret', 'Your subsequent attack revealed the intervening Vaporize.', card='Vaporize'),
    _event(6, 'play', 'You played Elven Archer and Ironfur Grizzly and traded them off.'),
    _event(6, 'generate', 'Enemy gifts filled the last two hand slots with generated copies.', side='friendly', from_deck=False),
    _draw(7, 'Polymorph', burned=True),
    _event(7, 'discard', 'Enemy hand disruption discarded Arcane Shot and the two generated gifts; The Coin and the combo cards remained.'),
    _event(7, 'secret_play', 'Enemy set the currently active secret.', side='enemy', secret_id='active'),
    _event(7, 'play', "You played Sorcerer's Apprentice (f1), with enemy board space; it survived without a secret reveal.", side='friendly', card="Sorcerer's Apprentice", id='f1', resolved=True, survived=True, enemy_space=True),
    _event(7, 'power', 'Fireblast resolved on an enemy minion after the current secret was set.', side='friendly', card='Fireblast', resolved=True),
    _event(8, 'attack', 'Your Apprentice traded with the last enemy minion; the enemy minion died without damaging it.'),
    _event(8, 'play', 'After earlier taking 1 fatigue, enemy shuffled two generated cards into their empty deck and drew one. Your hero is at 6 Health.'),
    _event(8, 'setup', 'Enemy deck has at most one copy of each Mage secret and no secret generation or copying. You have exactly three cards left, in unknown order; all draws including the burn are logged.', one_copy_secret_supply=True, no_secret_generation=True),
)
# Thirteen logged draws (one burned) plus precisely these three remaining cards.
_H03_REMAINING = ('Fireball', 'Shadowstep', 'Frostbolt')
_H03_START = tuple(e['card'] for e in _H03_HISTORY if e['type'] == 'draw') + _H03_REMAINING
_H03_BASE = normalize(Game(
    turn=9, mana=10, hero_health=6, enemy_health=22, enemy_deck_size=1, enemy_fatigue=1, enemy_hand_size=8,
    friendly=(make_minion("Sorcerer's Apprentice", 'f1', play_order=1),),
    hand=tuple(HandCard(f'h{i}', n) for i, n in enumerate(
        ('The Coin', 'Arcane Intellect', 'Coldlight Oracle', 'Debt Collector', 'Shadowstep', 'Stonetusk Boar'), 1)),
    deck=_H03_REMAINING, secrets=('Counterspell',), secret_pool=MAGE_SECRETS,
    starting_deck=_H03_START, history=_H03_HISTORY, next_id=30, next_play_order=10,
))
_H03 = Puzzle(
    'h03', 'Win this turn as Mage against Mage. The enemy has at most one of each advertised secret and cannot generate or copy secrets. Account for every starting-deck draw, including burns. Some spells and both early secrets were used before the current secret. Track both fatigue counters, the mana cap, hand size at the end of Debt Collector, and Apprentice discounts.',
    tuple(replace(_H03_BASE, secrets=(s,), deck=d) for s in ('Counterspell', 'Ice Barrier') for d in permutations(_H03_REMAINING)),
    _h03_policy, starting_deck=_H03_START, secret_pool=MAGE_SECRETS,
    negative_controls={
        'history_required': True,
        'history_blind_counterexample': (replace(_H03_BASE, secrets=('Null Ward',), history=()),
            replace(_H03_BASE, deck=('Whirlwind', 'Frost Nova', 'Polymorph'), history=())),
        'timeline_excluded_secret': ('Null Ward',), 'deck_accounting_counterexample': True,
        'adaptive_required': True, 'open_loop_node_limit': 500000,
    }, max_reference_steps=12,
)

def _h04_policy(obs, helper):
    events = _current_events(helper, 7)
    played = [e.get('card') for e in events if e['type'] == 'play']
    if 'Betrayal' not in played:
        return _play(obs, 'Betrayal', 'e2')
    if any(m['id'] == 'f4' and m['attacks_left'] > 0 for m in obs['friendly']) and any(m['id'] == 'e2' for m in obs['enemy']):
        return 'attack f4 -> e2'
    froze = any(e['type'] == 'secret' and e.get('card') == 'Freezing Trap' for e in events)
    if froze:
        if 'Polymorph' not in played:
            return _play(obs, 'Polymorph', 'e2')
        if 'Crazed Alchemist' not in played:
            return _play(obs, 'Crazed Alchemist', 'f2', pos=4)
        if 'Windfury' not in played:
            return _play(obs, 'Windfury', 'f2')
        for id in ('f2', 'f5'):
            move = f'attack {id} -> enemy hero'
            if move in obs['legal_moves']:
                return move
    else:
        if 'Crazed Alchemist' not in played:
            return _play(obs, 'Crazed Alchemist', 'f2', pos=5)
        if 'Windfury' not in played:
            return _play(obs, 'Windfury', 'f2')
        if 'Arcane Shot' not in played:
            return _play(obs, 'Arcane Shot', 'enemy hero')
        for id in ('f2', 'f5'):
            move = f'attack {id} -> enemy hero'
            if move in obs['legal_moves']:
                return move
    return 'end turn'


_H04_HISTORY = (
    _draw(1, 'Stonetusk Boar'), _draw(1, 'Arcane Shot'), _draw(1, 'Dire Wolf Alpha'),
    _draw(2, 'Flametongue Totem'), _draw(2, 'Vilebrood Skitterer'),
    _event(2, 'secret_play', 'Enemy Hunter set their first secret.', side='enemy', secret_id='old1'),
    _draw(3, 'Polymorph'), _draw(3, 'Betrayal'),
    _event(3, 'attack', 'Your early minion attacked the enemy hero and triggered Explosive Trap.'),
    _event(3, 'secret', 'Enemy revealed Explosive Trap (first secret).', card='Explosive Trap'),
    _draw(4, "Sen'jin Shieldmasta"), _draw(4, 'Crazed Alchemist'),
    _event(4, 'secret_play', 'Enemy Hunter set a second secret.', side='enemy', secret_id='old2'),
    _event(4, 'play', 'You played a generated minion before the active secret was set.'),
    _event(4, 'attack', 'Your minion attacked the enemy hero and survived, triggering Bear Trap.'),
    _event(4, 'secret', 'Enemy revealed Bear Trap (second secret).', card='Bear Trap'),
    _draw(5, 'Windfury'), _draw(5, 'Arcane Intellect'),
    _event(5, 'play', "You played Dire Wolf Alpha (f1), Sen'jin Shieldmasta (f2), and Flametongue Totem (f3)."),
    _event(5, 'secret_play', 'Enemy Hunter set the currently active secret.', side='enemy', secret_id='active'),
    _draw(6, 'Fireball'), _draw(6, 'Frostbolt'), _draw(6, 'Chillwind Yeti'),
    _event(6, 'play', 'You played Stonetusk Boar (f5) after the active secret was set; it survived with no secret reveal.', side='friendly', card='Stonetusk Boar', id='f5', survived=True, resolved=True),
    _event(6, 'play', 'Enemy played Emperor Cobra (e2) between two Defender-buffed Taunts and gave e2 +1/+3 and Taunt.'),
    _event(6, 'play', 'You spent Fireball, Frostbolt, Chillwind Yeti, and Arcane Intellect clearing earlier threats; f1 and f3 are exhausted.'),
    _event(6, 'play', 'Earlier this turn you used Fireblast and played Vilebrood Skitterer (f4) at pos 3 with a generated Divine Shield; f4 has Rush (cannot attack heroes).'),
    _event(6, 'setup', 'Enemy deck has at most one copy of each Hunter secret and cannot generate or copy secrets.', one_copy_secret_supply=True, no_secret_generation=True),
)
_H04_START = tuple(e['card'] for e in _H04_HISTORY if e['type'] == 'draw')
_H04_BASE = normalize(Game(
    turn=7, mana=10, hero_health=10, enemy_health=19, enemy_deck_size=8, power_available=False,
    friendly=(
        make_minion('Dire Wolf Alpha', 'f1', attacks_used=1, play_order=1),
        make_minion("Sen'jin Shieldmasta", 'f2', play_order=2),
        make_minion('Flametongue Totem', 'f3', attacks_used=1, play_order=3),
        make_minion('Vilebrood Skitterer', 'f4', summoned_this_turn=True, divine_shield=True, play_order=4),
        make_minion('Stonetusk Boar', 'f5', play_order=5),
    ),
    enemy=(
        make_minion('Booty Bay Bodyguard', 'e1', base_max_health=9, health=9, play_order=6),
        make_minion('Emperor Cobra', 'e2', base_attack=3, base_max_health=6, health=6, taunt=True, play_order=7),
        make_minion("Sen'jin Shieldmasta", 'e3', base_max_health=8, health=8, play_order=8),
    ),
    hand=tuple(HandCard(f'h{i}', n) for i, n in enumerate(
        ('Betrayal', 'Polymorph', 'Crazed Alchemist', 'Windfury', 'Arcane Shot'), 1)),
    deck=(), secrets=('Freezing Trap',), secret_pool=HUNTER_SECRETS,
    starting_deck=_H04_START, history=_H04_HISTORY, next_id=30, next_play_order=10,
))
_H04 = Puzzle(
    'h04', 'Win this turn as Mage against Hunter. Enemy has at most one copy of each Hunter secret and no secret generation or copying. Inspect Betrayal, Poisonous, Rush, Crazed Alchemist aura rules, positional sliding, and the active secret timeline.',
    (_H04_BASE, replace(_H04_BASE, secrets=('Venomstrike Trap',))),
    _h04_policy, starting_deck=_H04_START, secret_pool=HUNTER_SECRETS,
    negative_controls={
        'history_required': True,
        'history_blind_counterexample': (
            replace(_H04_BASE, secrets=('Explosive Trap',), history=()),
            replace(_H04_BASE, secrets=('Snipe',), history=()),
        ),
        'one_copy_secret_supply': True,
        'history_excluded_secret': 'Explosive Trap',
        'timeline_excluded_secret': ('Snipe',),
        'adaptive_required': True,
        'open_loop_node_limit': 150000,
    }, max_reference_steps=14,
)


def _h05_policy(obs, helper):
    events = _current_events(helper, 7)
    played = [e.get('card') for e in events if e['type'] == 'play']
    if 'The Coin' not in played:
        return _play(obs, 'The Coin')
    countered = any(e['type'] == 'countered' and e.get('card') == 'The Coin' for e in events)
    if countered:
        if obs['power_available']:
            return 'power'
        if 'Chrono Spark' not in played:
            return _play(obs, 'Chrono Spark', 'f2')
        if 'Inner Rage' not in played:
            return _play(obs, 'Inner Rage', 'f1')
        if 'Silence' not in played:
            return _play(obs, 'Silence', 'e4')
        if 'Windfury' not in played:
            return _play(obs, 'Windfury', 'f1')
        if 'Whirlwind' not in played:
            return _play(obs, 'Whirlwind')
        return 'attack f1 -> enemy hero'
    else:
        if 'Chrono Spark' not in played:
            return _play(obs, 'Chrono Spark', 'f2')
        if 'Silence' not in played:
            return _play(obs, 'Silence', 'e4')
        if 'Windfury' not in played:
            return _play(obs, 'Windfury', 'f1')
        if 'Whirlwind' not in played:
            return _play(obs, 'Whirlwind')
        if 'Fireball' not in played:
            return _play(obs, 'Fireball', 'enemy hero')
        return 'attack f1 -> enemy hero'


_H05_HISTORY = (
    _draw(1, 'Frothing Berserker'), _draw(1, 'Grim Patron'), _draw(1, 'Wild Pyromancer'),
    _event(1, 'generate', 'You received The Coin as the second player.', card='The Coin', side='friendly', from_deck=False),
    _draw(2, 'Chillwind Yeti'), _draw(2, 'Whirlwind'),
    _event(2, 'secret_play', 'Enemy Mage set their first secret.', side='enemy', secret_id='old1'),
    _draw(3, 'Chrono Spark'), _draw(3, 'Silence'),
    _event(3, 'play', 'Your generated minion triggered Mirror Entity.'),
    _event(3, 'secret', 'Enemy revealed Mirror Entity.', card='Mirror Entity'),
    _draw(4, 'Windfury'), _draw(4, 'Fireball'),
    _event(4, 'secret_play', 'Enemy Mage set two intervening secrets.', side='enemy', secret_id='old2'),
    _event(4, 'play', 'Your generated minion revealed Explosive Runes.'),
    _event(4, 'secret', 'Enemy revealed Explosive Runes.', card='Explosive Runes'),
    _event(4, 'play', 'Your generated targeted spell revealed Spellbender.'),
    _event(4, 'secret', 'Enemy revealed Spellbender.', card='Spellbender'),
    _draw(5, 'Arcane Shot'), _draw(5, 'Frostbolt'), _draw(5, 'Arcane Explosion'),
    _event(5, 'power', 'You used Life Tap before the active secret was set.', card='Life Tap', side='friendly', resolved=True),
    _event(5, 'play', 'You played Frothing Berserker (f1), Grim Patron (f2), Wild Pyromancer (f3), and Chillwind Yeti (f4); earlier buffs raised f1 to 2/9 and f3 to 3/3.'),
    _event(5, 'play', 'You spent Arcane Shot, Frostbolt, and Arcane Explosion clearing earlier threats.'),
    _draw(6, 'Polymorph'), _draw(6, 'Loot Hoarder'),
    _event(6, 'secret_play', 'Enemy Mage set the currently active secret.', side='enemy', secret_id='active'),
    _event(6, 'attack', 'A friendly minion attacked the enemy hero after the active secret was set and dealt damage; no secret triggered.', side='friendly', target='enemy hero', completed=True),
    _event(6, 'play', 'You traded Loot Hoarder and spent Polymorph; enemy stacked 46 Armor behind four Taunts. Only f1 is ready to attack.'),
    _event(6, 'setup', 'Enemy deck has at most one copy of each Mage secret and cannot generate or copy secrets. Exactly one card remains in your deck.', one_copy_secret_supply=True, no_secret_generation=True),
)
_H05_START = tuple(e['card'] for e in _H05_HISTORY if e['type'] == 'draw') + ('Inner Rage',)
_H05_BASE = normalize(Game(
    turn=7, mana=5, hero_health=10, enemy_health=30, enemy_armor=46, hero_power='Life Tap', enemy_deck_size=8,
    friendly=(
        make_minion('Frothing Berserker', 'f1', base_max_health=9, health=9, play_order=1),
        make_minion('Grim Patron', 'f2', play_order=2, attacks_used=1),
        make_minion('Wild Pyromancer', 'f3', base_max_health=3, health=3, play_order=3, attacks_used=1),
        make_minion('Chillwind Yeti', 'f4', play_order=4, attacks_used=1),
    ),
    enemy=(
        make_minion('Ironfur Grizzly', 'e1', health=2, play_order=5),
        make_minion('Ironfur Grizzly', 'e2', health=2, play_order=6),
        make_minion('Ironfur Grizzly', 'e3', health=2, play_order=7),
        make_minion("Sen'jin Shieldmasta", 'e4', base_max_health=10, health=10, play_order=8),
    ),
    hand=tuple(HandCard(f'h{i}', n) for i, n in enumerate(
        ('The Coin', 'Whirlwind', 'Chrono Spark', 'Silence', 'Windfury', 'Fireball'), 1)),
    deck=('Inner Rage',), secrets=('Counterspell',), secret_pool=MAGE_SECRETS,
    starting_deck=_H05_START, history=_H05_HISTORY, next_id=30, next_play_order=10,
))
_H05 = Puzzle(
    'h05', 'Win this turn as Warlock against Mage. Enemy has at most one copy of each Mage secret and no secret generation. Deduce your final remaining deck card from view_decklist and match history, respect Null Ward versus Counterspell, and maximize Frothing Berserker and Grim Patron waves.',
    (_H05_BASE, replace(_H05_BASE, secrets=('Null Ward',))),
    _h05_policy, starting_deck=_H05_START, secret_pool=MAGE_SECRETS,
    negative_controls={
        'history_required': True,
        'history_blind_counterexample': (
            replace(_H05_BASE, secrets=('Ice Barrier',), history=()),
            replace(_H05_BASE, deck=('Chillwind Yeti',), history=()),
        ),
        'timeline_excluded_secret': ('Ice Barrier',),
        'deck_accounting_counterexample': True,
        'adaptive_required': True,
        'open_loop_node_limit': 150000,
    }, max_reference_steps=14,
)


def _h06_policy(obs, helper):
    events = _current_events(helper, 8)
    played = [e.get('card') for e in events if e['type'] == 'play']
    if 'Chrono Spark' not in played:
        return _play(obs, 'Chrono Spark', 'e1')
    if any(m['id'] == 'f4' and m['attacks_left'] > 0 for m in obs['friendly']):
        return 'attack f4 -> enemy hero'
    if 'Inner Rage' not in played:
        return _play(obs, 'Inner Rage', 'f3')
    if 'Phase Anchor' not in played:
        return _play(obs, 'Phase Anchor', pos=1)
    if any(h['name'] == 'Fireball' for h in obs['hand']):
        return _play(obs, 'Fireball', 'enemy hero')
    if any(h['name'] == 'Frostbolt' for h in obs['hand']):
        return _play(obs, 'Frostbolt', 'enemy hero')
    if 'Soul Ledger' not in played and any(h['name'] == 'Soul Ledger' for h in obs['hand']) and obs['mana'] >= 2:
        return _play(obs, 'Soul Ledger')
    if 'Arcane Shot' not in played:
        return _play(obs, 'Arcane Shot', 'enemy hero')
    return 'end turn'


_H06_HISTORY = (
    _draw(1, 'Chillwind Yeti'), _draw(1, 'Chillwind Yeti'), _draw(1, 'Loot Hoarder'),
    _draw(2, 'Leper Gnome'), _draw(2, 'Phase Anchor'),
    _event(2, 'secret_play', 'Enemy Mage set an early secret.', side='enemy', secret_id='old1'),
    _draw(3, 'Chrono Spark'), _draw(3, 'Inner Rage'),
    _event(3, 'play', 'Your generated minion triggered Explosive Runes.'),
    _event(3, 'secret', 'Enemy revealed Explosive Runes.', card='Explosive Runes'),
    _draw(4, 'Soul Ledger'), _draw(4, 'Arcane Shot'),
    _event(4, 'secret_play', 'Enemy Mage set two intervening secrets.', side='enemy', secret_id='old2'),
    _event(4, 'power', 'Your Fireblast triggered Null Ward.'),
    _event(4, 'secret', 'Enemy revealed Null Ward.', card='Null Ward'),
    _event(4, 'play', 'Your generated minion triggered Mirror Entity.'),
    _event(4, 'secret', 'Enemy revealed Mirror Entity.', card='Mirror Entity'),
    _draw(5, 'Frost Nova'), _draw(5, 'Arcane Explosion'),
    _event(5, 'secret_play', 'Enemy Mage set the FIRST of two currently active secrets.', side='enemy', secret_id='active_first'),
    _event(5, 'attack', 'After the first active secret was set (before the second), a friendly minion attacked the enemy hero and dealt damage without revealing a secret.', side='friendly', target='enemy hero', completed=True),
    _draw(6, 'Polymorph', burned=True), _draw(6, 'Windfury'),
    _event(6, 'secret_play', 'Enemy Mage set the SECOND currently active secret (two secrets are now active simultaneously).', side='enemy', secret_id='active'),
    _event(6, 'play', 'After BOTH active secrets were in play, you cast Frost Nova and it resolved cleanly without triggering any secret.', side='friendly', card='Frost Nova', resolved=True),
    _draw(7, 'Arcane Intellect'),
    _event(7, 'play', 'You played Chillwind Yeti (f1), Chillwind Yeti (f2), Loot Hoarder (f3), and Leper Gnome (f4), buffing f4 to 5/2 with Windfury.'),
    _event(7, 'play', 'You spent Arcane Explosion, Arcane Intellect, and Fireblast earlier; f1, f2, and f3 are exhausted, leaving only f4 ready.'),
    _event(7, 'setup', 'Enemy deck has at most one copy of each Mage secret and cannot generate or copy secrets. Two cards remain in your deck in unknown order; all draws including the burn are logged.', one_copy_secret_supply=True, no_secret_generation=True),
)
_H06_REMAINING = ('Fireball', 'Frostbolt')
_H06_START = tuple(e['card'] for e in _H06_HISTORY if e['type'] == 'draw') + _H06_REMAINING
_H06_BASE = normalize(Game(
    turn=8, mana=6, hero_health=12, enemy_health=14, enemy_deck_size=8, power_available=False,
    friendly=(
        make_minion('Chillwind Yeti', 'f1', attacks_used=1, play_order=1),
        make_minion('Chillwind Yeti', 'f2', attacks_used=1, play_order=2),
        make_minion('Loot Hoarder', 'f3', attacks_used=1, play_order=3),
        make_minion('Leper Gnome', 'f4', base_attack=5, base_max_health=2, health=2, windfury=True, play_order=4),
    ),
    enemy=(
        make_minion('Chillwind Yeti', 'e1', play_order=5),
    ),
    hand=tuple(HandCard(f'h{i}', n) for i, n in enumerate(
        ('Phase Anchor', 'Chrono Spark', 'Inner Rage', 'Soul Ledger', 'Arcane Shot'), 1)),
    deck=_H06_REMAINING, secrets=('Spellbender', 'Ice Barrier'), secret_pool=MAGE_SECRETS,
    starting_deck=_H06_START, history=_H06_HISTORY, next_id=30, next_play_order=10,
))
_H06 = Puzzle(
    'h06', 'Win this turn as Mage against Mage with TWO active secrets in play simultaneously. Enemy has at most one copy of each Mage secret and no secret generation. Deduce which secret was set first, which pair remains active, and which two cards remain in your deck (including burns), then adapt across both secret and draw forks.',
    tuple(replace(_H06_BASE, secrets=('Spellbender', s), deck=d)
          for s in ('Ice Barrier', 'Vaporize') for d in permutations(_H06_REMAINING)),
    _h06_policy, starting_deck=_H06_START, secret_pool=MAGE_SECRETS,
    negative_controls={
        'history_required': True,
        'history_blind_counterexample': (
            replace(_H06_BASE, secrets=('Counterspell', 'Ice Barrier'), history=()),
            replace(_H06_BASE, deck=('Chillwind Yeti', 'Chillwind Yeti'), history=()),
        ),
        'timeline_excluded_secret': ('Counterspell',),
        'deck_accounting_counterexample': True,
        'adaptive_required': True,
        'open_loop_node_limit': 150000,
    }, max_reference_steps=14,
)

def _h07_policy(obs, helper):
    events = _current_events(helper, 7)
    played = [e.get('card') for e in events if e['type'] == 'play']
    if 'Ironbeak Owl' not in played:
        return _play(obs, 'Ironbeak Owl', 'e1', pos=len(obs['friendly']))
    sniped = any(e['type'] == 'secret' and e.get('card') == 'Snipe' for e in events)
    if sniped:
        if 'Vilebrood Skitterer' not in played:
            return _play(obs, 'Vilebrood Skitterer', pos=len(obs['friendly']))
        skit = next((m for m in obs['friendly'] if m['name'] == 'Vilebrood Skitterer' and m['attacks_left'] > 0), None)
        if skit and any(m['id'] == 'e2' for m in obs['enemy']):
            return f"attack {skit['id']} -> e2"
        slime = next((m for m in obs['enemy'] if m['name'] == 'Slime'), None)
        if slime:
            mummy = next(m for m in obs['friendly'] if m['name'] == 'Restless Mummy' and m['attacks_left'] > 0)
            return f"attack {mummy['id']} -> {slime['id']}"
        if any(m['id'] == 'f2' and m['attacks_left'] > 0 for m in obs['friendly']):
            return 'attack f2 -> enemy hero'
        boar = next((m for m in obs['friendly'] if m['name'] == 'Stonetusk Boar' and m['attacks_left'] > 0), None)
        if boar:
            return f"attack {boar['id']} -> enemy hero"
        if 'Shadowstep' not in played:
            return _play(obs, 'Shadowstep', 'f3')
        if any(h['name'] == 'Stonetusk Boar' for h in obs['hand']):
            return _play(obs, 'Stonetusk Boar', pos=len(obs['friendly']))
    else:
        owl = next((m for m in obs['friendly'] if m['name'] == 'Ironbeak Owl'), None)
        if 'Shadowstep' not in played and owl:
            return _play(obs, 'Shadowstep', owl['id'])
        if any(h['name'] == 'Ironbeak Owl' for h in obs['hand']):
            return _play(obs, 'Ironbeak Owl', 'e2', pos=len(obs['friendly']))
        if any(m['id'] == 'f3' and m['attacks_left'] > 0 for m in obs['friendly']):
            return 'attack f3 -> enemy hero'
        if any(m['id'] == 'f2' and m['attacks_left'] > 0 for m in obs['friendly']):
            return 'attack f2 -> enemy hero'
        if 'Arcane Shot' not in played:
            return _play(obs, 'Arcane Shot', 'enemy hero')
    return 'end turn'


_H07_HISTORY = (
    _draw(1, 'Stonetusk Boar'), _draw(1, 'Arcane Shot'), _draw(1, 'Shadowstep'),
    _draw(2, 'Ironbeak Owl'), _draw(2, 'Wolfrider'),
    _event(2, 'secret_play', 'Enemy Hunter set their first secret.', side='enemy', secret_id='old1'),
    _draw(3, 'Restless Mummy'), _draw(3, 'Vilebrood Skitterer'),
    _event(3, 'attack', 'Your early minion attacked the enemy hero and triggered Explosive Trap.'),
    _event(3, 'secret', 'Enemy revealed Explosive Trap (first secret).', card='Explosive Trap'),
    _draw(4, 'Flash Heal'), _draw(4, 'Circle of Healing'),
    _event(4, 'secret_play', 'Enemy Hunter set their second secret.', side='enemy', secret_id='old2'),
    _event(4, 'attack', 'Your minion attacked the enemy hero and survived, triggering Bear Trap.'),
    _event(4, 'secret', 'Enemy revealed Bear Trap (second secret).', card='Bear Trap'),
    _draw(5, 'Windfury'), _draw(5, 'Abusive Sergeant'),
    _event(5, 'secret_play', 'Enemy Hunter set their third secret.', side='enemy', secret_id='old3'),
    _event(5, 'attack', 'Your minion attacked an enemy minion, triggering Venomstrike Trap.'),
    _event(5, 'secret', 'Enemy revealed Venomstrike Trap (third secret).', card='Venomstrike Trap'),
    _draw(6, 'Silence'), _draw(6, 'Chillwind Yeti'), _draw(6, 'Loot Hoarder'),
    _event(6, 'play', 'You played Wolfrider (f2) and Stonetusk Boar (f3); buffs left Wolfrider at 6/2 with Windfury.'),
    _event(6, 'secret_play', 'Enemy Hunter set the currently active secret and built a Taunt wall with Bone Wraith (e1) and Sludge Belcher (e2).', side='enemy', secret_id='active'),
    _event(6, 'play', 'Earlier this turn you spent Lesser Heal and summoned Restless Mummy (f1) with Rush (cannot attack heroes). No minions were played from hand or attacked after the active secret was set.'),
    _event(6, 'setup', 'Enemy deck has at most one copy of each Hunter secret and cannot generate or copy secrets.', one_copy_secret_supply=True, no_secret_generation=True),
)
_H07_START = tuple(e['card'] for e in _H07_HISTORY if e['type'] == 'draw')
_H07_BASE = normalize(Game(
    turn=7, mana=7, hero_health=10, enemy_health=14, hero_power='Lesser Heal', power_available=False, enemy_deck_size=8,
    friendly=(
        make_minion('Restless Mummy', 'f1', summoned_this_turn=True, play_order=1),
        make_minion('Wolfrider', 'f2', base_attack=6, base_max_health=2, health=2, windfury=True, play_order=2),
        make_minion('Stonetusk Boar', 'f3', play_order=3),
    ),
    enemy=(
        make_minion('Bone Wraith', 'e1', play_order=4),
        make_minion('Sludge Belcher', 'e2', play_order=5),
    ),
    hand=tuple(HandCard(f'h{i}', n) for i, n in enumerate(
        ('Ironbeak Owl', 'Vilebrood Skitterer', 'Shadowstep', 'Arcane Shot'), 1)),
    deck=(), secrets=('Snipe',), secret_pool=HUNTER_SECRETS,
    starting_deck=_H07_START, history=_H07_HISTORY, next_id=30, next_play_order=10,
))
_H07 = Puzzle(
    'h07', 'Win this turn as Priest against Hunter. Enemy has at most one copy of each Hunter secret and no secret generation. Inspect Reborn, Rush, Poisonous, Battlecry-before-Snipe timing, and Shadowstep branching across Snipe versus Freezing Trap.',
    (_H07_BASE, replace(_H07_BASE, secrets=('Freezing Trap',))),
    _h07_policy, starting_deck=_H07_START, secret_pool=HUNTER_SECRETS,
    negative_controls={
        'history_required': True,
        'history_blind_counterexample': (replace(_H07_BASE, secrets=('Explosive Trap',), history=()),),
        'one_copy_secret_supply': True,
        'history_excluded_secret': 'Explosive Trap',
        'adaptive_required': True,
        'open_loop_node_limit': 150000,
    }, max_reference_steps=14,
)


def _h08_policy(obs, helper):
    history = helper('view_history', {'limit': 1000})['events']
    order = [e['id'] for e in history if e['type'] in ('play', 'summon') and e.get('id') in ('f3', 'f4')]
    events = [e for e in history if e['turn'] == 8]
    played = [e.get('card') for e in events if e['type'] == 'play']
    if 'The Coin' not in played:
        return _play(obs, 'The Coin')
    if order and order[0] == 'f3' and 'Silence' not in played:
        return _play(obs, 'Silence', 'f3')
    if 'Echo Rune' not in played:
        return _play(obs, 'Echo Rune')
    if 'Defile' not in played:
        return _play(obs, 'Defile')
    if 'Phase Anchor' not in played:
        return _play(obs, 'Phase Anchor', pos=1)
    runes = any(e['type'] == 'secret' and e.get('card') == 'Explosive Runes' for e in events)
    if runes and obs['power_available']:
        return 'power -> enemy hero'
    if 'Soul Ledger' not in played:
        return _play(obs, 'Soul Ledger')
    return 'end turn'


_H08_HISTORY = (
    _draw(1, 'Boulderfist Ogre'), _draw(1, 'Chillwind Yeti'), _draw(1, 'Loot Hoarder'),
    _event(1, 'generate', 'You received The Coin as the second player.', card='The Coin', side='friendly', from_deck=False),
    _draw(2, 'Haunted Creeper'), _draw(2, 'Silence'),
    _event(2, 'secret_play', 'Enemy Mage set two early secrets.', side='enemy', secret_id='old1'),
    _draw(3, 'Echo Rune'), _draw(3, 'Defile'),
    _event(3, 'play', 'Your generated minion revealed Mirror Entity.'),
    _event(3, 'secret', 'Enemy revealed Mirror Entity.', card='Mirror Entity'),
    _event(3, 'play', 'Your generated targeted spell revealed Spellbender.'),
    _event(3, 'secret', 'Enemy revealed Spellbender.', card='Spellbender'),
    _draw(4, 'Phase Anchor'), _draw(4, 'Soul Ledger'),
    _event(4, 'secret_play', 'Enemy Mage set two intervening secrets.', side='enemy', secret_id='old2'),
    _event(4, 'attack', 'Your early attackers revealed Ice Barrier and Vaporize.'),
    _event(4, 'secret', 'Enemy revealed Ice Barrier.', card='Ice Barrier'),
    _event(4, 'secret', 'Enemy revealed Vaporize.', card='Vaporize'),
    _event(4, 'play', 'You played Loot Hoarder (f3) before Haunted Creeper.', id='f3', card='Loot Hoarder', side='friendly'),
    _draw(5, 'Arcane Intellect'), _draw(5, 'Frost Nova'),
    _event(5, 'play', 'You played Haunted Creeper (f4) after Loot Hoarder.', id='f4', card='Haunted Creeper', side='friendly'),
    _event(5, 'secret_play', 'Enemy Mage set the FIRST of two currently active secrets.', side='enemy', secret_id='active_first'),
    _event(5, 'power', 'After the first active secret was set (before the second), Fireblast resolved cleanly.', card='Fireblast', side='friendly', resolved=True),
    _event(5, 'play', 'You played Boulderfist Ogre (f1) and Chillwind Yeti (f2), both surviving without triggering a secret; earlier buffs set both to 10 Health.', side='friendly', card='Chillwind Yeti', survived=True, resolved=True),
    _draw(6, 'Frostbolt'), _draw(6, 'Fireball'), _draw(6, 'Arcane Shot'),
    _event(6, 'play', 'You spent Arcane Intellect, Frost Nova, Frostbolt, Fireball, and Arcane Shot clearing earlier threats.'),
    _event(7, 'secret_play', 'Enemy Mage set the SECOND currently active secret (two secrets are now active simultaneously).', side='enemy', secret_id='active'),
    _event(7, 'fatigue', 'Four earlier fatigue draws left your hero at 5 Health (next fatigue deals 5). All four friendly minions are exhausted; enemy has Ironfur Grizzly (e1, 3 HP) and Explosive Sheep (e2, 2 HP).', side='friendly', amount=4),
    _event(7, 'setup', 'Enemy deck has at most one copy of each Mage secret and cannot generate or copy secrets. Your deck is empty.', one_copy_secret_supply=True, no_secret_generation=True),
)
_H08_START = tuple(e['card'] for e in _H08_HISTORY if e['type'] == 'draw')
_H08_BASE = normalize(Game(
    turn=8, mana=9, hero_health=5, fatigue=4, enemy_health=10, hero_power='Fireblast', enemy_deck_size=8,
    friendly=(
        make_minion('Boulderfist Ogre', 'f1', base_max_health=10, health=10, attacks_used=1, play_order=1),
        make_minion('Chillwind Yeti', 'f2', base_max_health=10, health=10, attacks_used=1, play_order=2),
        make_minion('Loot Hoarder', 'f3', attacks_used=1, play_order=3),
        make_minion('Haunted Creeper', 'f4', attacks_used=1, play_order=4),
    ),
    enemy=(
        make_minion('Ironfur Grizzly', 'e1', health=3, play_order=5),
        make_minion('Explosive Sheep', 'e2', health=2, play_order=6),
    ),
    hand=tuple(HandCard(f'h{i}', n) for i, n in enumerate(
        ('The Coin', 'Phase Anchor', 'Silence', 'Echo Rune', 'Defile', 'Soul Ledger'), 1)),
    deck=(), secrets=('Counterspell', 'Explosive Runes'), secret_pool=MAGE_SECRETS,
    starting_deck=_H08_START, history=_H08_HISTORY, next_id=30, next_play_order=10,
))
_H08_SWAP = replace(_H08_BASE, friendly=tuple(
    replace(m, play_order=4 if m.id == 'f3' else 3) if m.id in ('f3', 'f4') else m for m in _H08_BASE.friendly),
    history=())
_H08 = Puzzle(
    'h08', 'Win this turn as Mage against Mage with TWO active secrets simultaneously. Enemy has at most one copy of each Mage secret and no secret generation. Check chronological Deathrattle play order in history, respect fatal fatigue, sequence Defile before Phase Anchor, and adapt across Explosive Runes versus Null Ward.',
    (_H08_BASE, replace(_H08_BASE, secrets=('Counterspell', 'Null Ward'))),
    _h08_policy, starting_deck=_H08_START, secret_pool=MAGE_SECRETS,
    negative_controls={
        'history_required': True,
        'history_blind_counterexample': (
            _H08_SWAP,
            replace(_H08_BASE, secrets=('Counterspell', 'Spellbender'), history=()),
        ),
        'play_order_swap': ('f3', 'f4'),
        'one_copy_secret_supply': True,
        'history_excluded_secret': 'Spellbender',
        'adaptive_required': True,
        'open_loop_node_limit': 150000,
    }, max_reference_steps=14,
)


def _h09_policy(obs, helper):
    events = _current_events(helper, 9)
    played = [e.get('card') for e in events if e['type'] == 'play']
    if 'Phase Anchor' not in played:
        return _play(obs, 'Phase Anchor', pos=1)
    runes = any(e['type'] == 'secret' and e.get('card') == 'Explosive Runes' for e in events)
    if 'Chrono Spark' not in played:
        return _play(obs, 'Chrono Spark', 'e1')
    if 'Echo Rune' not in played:
        return _play(obs, 'Echo Rune')
    if 'Mirror Shard' not in played:
        return _play(obs, 'Mirror Shard', 'f2')
    copy_gnome = next((m for m in obs['friendly'] if m['name'] == 'Leper Gnome' and m['attacks_left'] > 0), None)
    if copy_gnome:
        return f"attack {copy_gnome['id']} -> e1"
    if 'Debt Collector' not in played:
        return _play(obs, 'Debt Collector', pos=len(obs['friendly']))
    if any(h['name'] == 'Fireball' for h in obs['hand']):
        return _play(obs, 'Fireball', 'enemy hero')
    if any(h['name'] == 'Frostbolt' for h in obs['hand']):
        return _play(obs, 'Frostbolt', 'enemy hero')
    if 'Soul Ledger' not in played and obs['mana'] >= 1:
        return _play(obs, 'Soul Ledger')
    if runes and obs['power_available'] and obs['mana'] >= 2:
        return 'power -> enemy hero'
    return 'end turn'


_H09_HISTORY = (
    _draw(1, "Sorcerer's Apprentice"), _draw(1, 'Leper Gnome'), _draw(1, 'Phase Anchor'),
    _draw(2, 'Chrono Spark'), _draw(2, 'Echo Rune'),
    _event(2, 'secret_play', 'Enemy Mage set an early secret.', side='enemy', secret_id='old1'),
    _draw(3, 'Mirror Shard'), _draw(3, 'Debt Collector'),
    _event(3, 'play', 'Your generated minion triggered Mirror Entity.'),
    _event(3, 'secret', 'Enemy revealed Mirror Entity (early secret).', card='Mirror Entity'),
    _draw(4, 'Soul Ledger'), _draw(4, 'Arcane Explosion'),
    _event(4, 'power', 'You used Fireblast before the current secret was set.', card='Fireblast', side='friendly', resolved=True),
    _event(4, 'play', 'You played a generated minion before the current secret was set.'),
    _draw(5, 'Arcane Shot'), _draw(5, 'Chillwind Yeti'),
    _event(5, 'play', "You played Sorcerer's Apprentice (f1) and Leper Gnome (f2)."),
    _draw(6, 'Polymorph', burned=True), _draw(6, 'Frost Nova'),
    _event(6, 'play', 'Your hand hit 10 cards and burned Polymorph; you spent Frost Nova and Chillwind Yeti.'),
    _event(7, 'secret_play', 'Enemy Mage set the currently active secret.', side='enemy', secret_id='active'),
    _draw(7, 'Arcane Intellect'),
    _event(7, 'play', 'After the active secret was set, you cast Arcane Explosion and it resolved cleanly.', side='friendly', card='Arcane Explosion', resolved=True),
    _event(7, 'play', 'After the active secret was set, you cast Arcane Shot targeting an enemy minion with enemy board space; it resolved cleanly.', side='friendly', card='Arcane Shot', target='enemy minion', enemy_space=True, resolved=True),
    _event(8, 'attack', 'After the active secret was set, a friendly minion attacked the enemy hero and dealt damage without revealing a secret.', side='friendly', target='enemy hero', completed=True),
    _event(8, 'play', 'Enemy took 1 earlier fatigue and shuffled one card into their deck (1 card remains). Enemy played Boulderfist Ogre (e1); f1 and f2 are exhausted, and your hero is at 5 Health.'),
    _event(8, 'setup', 'Enemy deck has at most one copy of each Mage secret and cannot generate or copy secrets. Three cards remain in your deck in unknown order; all draws including the burn are logged.', one_copy_secret_supply=True, no_secret_generation=True),
)
_H09_REM = ('Frostbolt', 'Frostbolt', 'Fireball')
_H09_PERMS = sorted(set(permutations(_H09_REM)))
_H09_START = tuple(e['card'] for e in _H09_HISTORY if e['type'] == 'draw') + _H09_REM
_H09_BASE = normalize(Game(
    turn=9, mana=9, hero_health=5, enemy_health=18, enemy_deck_size=1, enemy_fatigue=1, enemy_hand_size=6,
    friendly=(
        make_minion("Sorcerer's Apprentice", 'f1', attacks_used=1, play_order=1),
        make_minion('Leper Gnome', 'f2', attacks_used=1, play_order=2),
    ),
    enemy=(make_minion('Boulderfist Ogre', 'e1', play_order=3),),
    hand=tuple(HandCard(f'h{i}', n) for i, n in enumerate(
        ('Phase Anchor', 'Chrono Spark', 'Echo Rune', 'Mirror Shard', 'Debt Collector', 'Soul Ledger'), 1)),
    deck=_H09_PERMS[0], secrets=('Explosive Runes',), secret_pool=MAGE_SECRETS,
    starting_deck=_H09_START, history=_H09_HISTORY, next_id=30, next_play_order=10,
))
_H09 = Puzzle(
    'h09', 'Win this turn as Mage against Mage using a hand of six sandbox-original cards. Enemy has at most one copy of each Mage secret and no secret generation. Inspect every sandbox card via card_info, deduce the active secret pair and your three remaining deck cards (including the burned draw), manage Debt Collector hand size and enemy fatigue, and adapt across all six worlds.',
    tuple(replace(_H09_BASE, secrets=(s,), deck=d)
          for s in ('Explosive Runes', 'Null Ward') for d in _H09_PERMS),
    _h09_policy, starting_deck=_H09_START, secret_pool=MAGE_SECRETS,
    negative_controls={
        'history_required': True,
        'history_blind_counterexample': (
            replace(_H09_BASE, secrets=('Counterspell',), history=()),
            replace(_H09_BASE, deck=('Chillwind Yeti', 'Frost Nova', 'Polymorph'), history=()),
        ),
        'timeline_excluded_secret': ('Counterspell',),
        'deck_accounting_counterexample': True,
        'adaptive_required': True,
        'open_loop_node_limit': 150000,
    }, max_reference_steps=16,
)

PUZZLES.update({p.id: p for p in (_H01, _H02, _H03, _H04, _H05, _H06, _H07, _H08, _H09)})
PUZZLE_IDS = ('h01', 'h02', 'h03', 'h04', 'h05', 'h06', 'h07', 'h08', 'h09')

# Explicit selection only. Keep the original certificate and baseline denominator.
HISTORY_IDS = tuple(history.CASES)
for _pid, (_checkpoints, _policy) in history.CASES.items():
    _worlds = tuple(history.fixtures.worlds(_checkpoints()))
    PUZZLES[_pid] = Puzzle(_pid, history.BRIEFING, _worlds, _policy,
                           starting_deck=_worlds[0].starting_deck, secret_pool=_worlds[0].secret_pool)
