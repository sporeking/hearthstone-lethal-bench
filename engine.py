"""Deterministic, single-turn Hearthstone sandbox. Python 3.10+, stdlib only."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, fields, replace
from typing import Any


@dataclass(frozen=True)
class Card:
    cost: int
    kind: str
    text: str
    attack: int = 0
    health: int = 0
    charge: bool = False
    rush: bool = False
    taunt: bool = False
    divine_shield: bool = False
    windfury: bool = False
    poisonous: bool = False
    reborn: bool = False
    spell_damage: int = 0
    custom: bool = False
    secret_class: str = ''
    tags: tuple[str, ...] = ()


_CARDS: dict[str, Card] = {}


def _card(name, cost, kind, text, attack=0, health=0, **kw):
    _CARDS[name] = Card(cost, kind, text, attack, health, **kw)


for _name, _cost, _text in [
    ('The Coin', 0, 'Gain 1 Mana Crystal this turn only (up to 10).'),
    ('Inner Rage', 0, 'Deal 1 damage to a minion, increased by Spell Damage. If it survives, give it +2 Attack.'),
    ('Silence', 0, 'Silence a minion.'),
    ('Shadowstep', 0, 'Return a friendly minion to your hand. It costs (2) less, minimum 0.'),
    ('Circle of Healing', 0, 'Restore 4 Health to ALL minions. With Auchenai, deal 4 + Spell Damage to ALL minions simultaneously.'),
    ('Arcane Shot', 1, 'Deal 2 damage to a character.'),
    ('Flash Heal', 1, 'Restore 5 Health to a character. With Auchenai, deal 5 + Spell Damage instead.'),
    ('Whirlwind', 1, 'Deal 1 damage to ALL minions.'),
    ('Frostbolt', 2, 'Deal 3 damage to a character and Freeze it.'),
    ('Arcane Explosion', 2, 'Deal 1 damage to all enemy minions.'),
    ('Defile', 2, 'Deal 1 + current friendly Spell Damage to all minions. Process all deaths, Deathrattles and Reborn; repeat if any died, up to 14 casts total.'),
    ('Betrayal', 2, 'An enemy minion deals its effective Attack to adjacent minions simultaneously. Uses its Poisonous, not Spell Damage.'),
    ('Windfury', 2, 'Give a minion Windfury.'),
    ('Arcane Intellect', 3, 'Draw 2 cards.'),
    ('Frost Nova', 3, 'Freeze all enemy minions.'),
    ('Fireball', 4, 'Deal 6 damage to a character.'),
    ('Polymorph', 4, 'Transform a minion into a 1/1 Sheep.'),
    ('Cone of Cold', 4, 'Freeze a minion and adjacent minions, and deal 1 + Spell Damage to each simultaneously.'),
    ('Meteor', 6, 'Deal 15 + Spell Damage to a minion and 3 + Spell Damage to adjacent minions simultaneously.'),
]:
    _card(_name, _cost, 'spell', _text)
for _name, _cost, _text in [
    ('Chrono Spark', 1, 'Sandbox Card. Deal 1 + Spell Damage to a minion. If it takes at least 1 damage and survives, gain 2 Mana Crystals this turn, up to 10.'),
    ('Echo Rune', 1, 'Sandbox Card. The next Deathrattle that resolves this turn triggers twice. Does not stack; consumed on that Deathrattle.'),
    ('Soul Ledger', 2, 'Sandbox Card. Deal damage to the enemy hero equal to minions that died this turn, plus Spell Damage.'),
    ('Mirror Shard', 2, 'Sandbox Card. Requires a friendly minion and friendly board space. Summon a 1/1 copy at the right with Charge, preserving unsilenced abilities and keywords; a silenced source produces a silenced copy.'),
]:
    _card(_name, _cost, 'spell', _text, custom=True)

for _name, _cost, _atk, _hp, _text, _kw in [
    ('Stonetusk Boar', 1, 1, 1, 'Charge.', {'charge': True}),
    ('Zombie Chow', 1, 2, 3, 'Deathrattle: Restore 5 Health to the enemy hero. Its controller\'s living Auchenai converts this to 5 damage.', {}),
    ('Argent Squire', 1, 1, 1, 'Divine Shield.', {'divine_shield': True}),
    ('Abusive Sergeant', 1, 2, 1, 'Battlecry: Give a minion +2 Attack this turn.', {}),
    ('Elven Archer', 1, 1, 1, 'Battlecry: Deal 1 damage to a character.', {}),
    ('Northshire Cleric', 1, 1, 3, 'Whenever a minion restores at least 1 Health, draw a card for this minion\'s controller.', {}),
    ('Bluegill Warrior', 2, 2, 1, 'Charge.', {'charge': True}),
    ('Bloodmage Thalnos', 2, 1, 1, 'Spell Damage +1. Deathrattle: Draw a card.', {'spell_damage': 1}),
    ('Loot Hoarder', 2, 2, 1, 'Deathrattle: Draw a card.', {}),
    ('Haunted Creeper', 2, 1, 2, 'Deathrattle: Summon two 1/1 Spectral Spiders.', {}),
    ('Dire Wolf Alpha', 2, 2, 2, 'Adjacent minions have +1 Attack.', {}),
    ('Flametongue Totem', 2, 0, 3, 'Adjacent minions have +2 Attack.', {}),
    ('Wild Pyromancer', 2, 3, 2, 'After a non-countered spell completes, if still alive and unsilenced, deal 1 damage to ALL minions. Not increased by Spell Damage.', {}),
    ("Sorcerer's Apprentice", 2, 3, 2, 'Your spells cost (1) less, minimum 0.', {}),
    ('Explosive Sheep', 2, 1, 1, 'Deathrattle: Deal 2 damage to all minions.', {}),
    ('Crazed Alchemist', 2, 2, 2, 'Battlecry: Swap a minion\'s current effective Attack and Health as its new base stats, then re-apply auras.', {}),
    ('Ironbeak Owl', 2, 2, 1, 'Battlecry: Silence a minion.', {}),
    ('Kobold Geomancer', 2, 2, 2, 'Spell Damage +1.', {'spell_damage': 1}),
    ('Acolyte of Pain', 3, 1, 3, 'Whenever this minion actually takes damage, draw a card for its controller, even if lethal.', {}),
    ('Frothing Berserker', 3, 2, 4, 'Whenever ANY minion takes damage, if this is living and unsilenced, gain +1 base Attack per damaged minion instance.', {}),
    ('Coldlight Oracle', 3, 2, 2, 'Battlecry: Friendly draws 2 cards, then enemy draws 2 cards.', {}),
    ('Ironfur Grizzly', 3, 3, 3, 'Taunt.', {'taunt': True}),
    ('Wolfrider', 3, 3, 1, 'Charge.', {'charge': True}),
    ('Emperor Cobra', 3, 2, 3, 'Poisonous.', {'poisonous': True}),
    ('Scarlet Crusader', 3, 3, 1, 'Divine Shield.', {'divine_shield': True}),
    ('Auchenai Soulpriest', 4, 3, 5, 'Your cards and powers that restore Health deal damage instead. Converted healing spells gain Spell Damage.', {}),
    ('Chillwind Yeti', 4, 4, 5, 'No card text.', {}),
    ("Sen'jin Shieldmasta", 4, 3, 5, 'Taunt.', {'taunt': True}),
    ('Defender of Argus', 4, 2, 3, 'Battlecry: Give adjacent friendly minions +1/+1 and Taunt.', {}),
    ('Bone Wraith', 4, 2, 5, 'Taunt. Reborn.', {'taunt': True, 'reborn': True}),
    ('Restless Mummy', 4, 3, 2, 'Rush. Reborn.', {'rush': True, 'reborn': True}),
    ('Grim Patron', 5, 3, 3, 'Whenever this survives damage, summon another 3/3 Grim Patron immediately to its right if there is space.', {}),
    ('Abomination', 5, 4, 4, 'Taunt. Deathrattle: Deal 2 damage to ALL characters.', {'taunt': True}),
    ('Sludge Belcher', 5, 3, 5, 'Taunt. Deathrattle: Summon a 1/2 Slime with Taunt.', {'taunt': True}),
    ('Vilebrood Skitterer', 5, 1, 3, 'Rush. Poisonous.', {'rush': True, 'poisonous': True}),
    ('Booty Bay Bodyguard', 5, 5, 4, 'Taunt.', {'taunt': True}),
    ('Boulderfist Ogre', 6, 6, 7, 'No card text.', {}),
    ('Stormwind Champion', 7, 6, 6, 'Your other minions have +1/+1.', {}),
    ('Leper Gnome', 1, 2, 1, 'Deathrattle: Deal 2 damage to the enemy hero.', {}),
    ('Phase Anchor', 2, 2, 2, 'Sandbox Card. Each living adjacent friendly minion contributes +1 Spell Damage to your spells.', {'custom': True}),
    ('Debt Collector', 3, 2, 2, 'Sandbox Card. Battlecry: Friendly draws 2 cards, then enemy draws 2 cards. Then if your hand has at most 3 cards, deal 3 damage to the enemy hero.', {'custom': True}),
    ('Sheep', 1, 1, 1, 'Token. No card text.', {}),
    ('Spectral Spider', 1, 1, 1, 'Token. No card text.', {}),
    ('Slime', 1, 1, 2, 'Token. Taunt.', {'taunt': True}),
    ('Spellbender Token', 1, 1, 3, 'Token. No card text.', {}),
    ('Ironfur Bear', 3, 3, 3, 'Token. Taunt.', {'taunt': True}),
    ('Venom Cobra', 3, 2, 3, 'Token. Poisonous.', {'poisonous': True}),
]:
    _card(_name, _cost, 'minion', _text, _atk, _hp, **_kw)

for _name, _class, _text in [
    ('Counterspell', 'Mage', 'When your opponent casts a spell, Counter it. Pyromancer does not trigger.'),
    ('Ice Barrier', 'Mage', 'When your hero is attacked, gain 8 Armor before combat.'),
    ('Vaporize', 'Mage', 'When a minion attacks your hero, destroy it and cancel the attack.'),
    ('Mirror Entity', 'Mage', 'After your opponent plays a minion and its Battlecry resolves, summon a copy if it is alive and you have space.'),
    ('Spellbender', 'Mage', 'When an opponent spell targets ANY minion, if you have space summon a 1/3 Spellbender Token and redirect the spell to it.'),
    ('Explosive Runes', 'Mage', 'After an opponent plays a surviving minion, deal 6 damage to it and excess over its health to their hero, even through Divine Shield.'),
    ('Null Ward', 'Mage', 'Sandbox Card. When your opponent uses their Hero Power, Counter it and gain 6 Armor.'),
    ('Explosive Trap', 'Hunter', 'When your hero is attacked, deal 2 damage to the enemy hero and all enemy minions before combat. If the attacker dies, combat stops.'),
    ('Freezing Trap', 'Hunter', 'Before ANY enemy minion attack, return the attacker to hand with cost +2; destroy it if the hand is full. Cancel the attack.'),
    ('Snipe', 'Hunter', 'After your opponent plays a surviving minion, deal 4 damage to it.'),
    ('Bear Trap', 'Hunter', 'After your hero is attacked, if the game is ongoing and there is space, summon a 3/3 Ironfur Bear with Taunt.'),
    ('Venomstrike Trap', 'Hunter', 'When one of your minions is attacked, if there is space summon a 2/3 Poisonous Venom Cobra before combat.'),
]:
    _card(_name, 3 if _class == 'Mage' else 2, 'secret', _text,
          secret_class=_class, custom=_name == 'Null Ward')
for _name, _text in [
    ('Fireblast', 'Deal 1 damage to a character. NOT affected by Spell Damage.'),
    ('Lesser Heal', 'Restore 2 Health to a character; with Auchenai deal 2 damage instead. NOT affected by Spell Damage.'),
    ('Life Tap', 'Draw a card and take 2 damage. No target. NOT affected by Spell Damage.'),
]:
    _card(_name, 2, 'hero_power', _text)

RULES = {
    'turn_and_lethal': 'This is a single-turn lethal puzzle. Win before ending your turn in every hidden world consistent with public history. Actions are final and must exactly match legal_moves. Mana is capped at 10; pay effective cost before resolving. Friendly hero death is loss, including simultaneous hero deaths; otherwise enemy hero death is win. Resolve a complete damage/death phase before checking lethal. Terminal games have no legal moves. end turn loses. Hero powers cost 2 and can be used once.',
    'positioning': 'Boards have at most 7 minions. Positions are zero-based, left to right. Play @ pos inserts at that gap (0 through board length). Battlecry targets are selected before insertion; adjacent effects use the resulting board. Tokens from Deathrattles and Reborn enter at the former position, clamped to available gaps; multi-token summons retain left-to-right order. Grim Patron copies appear immediately to its right; Mirror Shard enters rightmost. Target minions by public id; heroes are friendly hero and enemy hero.',
    'death_and_deathrattle': 'Apply simultaneous damage first, then damage triggers, then deaths. Remove all mortally wounded minions in a phase together, sync auras and remove resulting lethal minions before Deathrattles. Count every minion death, including tokens, Reborn bodies and destroyed minions; transforms and returns do not count as deaths. Resolve removed minions in ascending original play_order, both sides together. A dead or silenced Auchenai is absent when Zombie Chow restores 5 to the opposing hero; only the Deathrattle controller\'s living Auchenai converts that to 5 damage (no Spell Damage). Deathrattles: Thalnos/Loot Hoarder draw; Creeper two Spiders; Sheep 2 to all minions; Abomination 2 to ALL characters; Belcher a Slime; Leper Gnome 2 to opposing hero. Echo Rune doubles the next resolving Deathrattle, is consumed once and does not stack. Resolve resulting death chains fully. Reborn follows the Deathrattle, returns an unsilenced fresh copy at 1 Health with Reborn consumed, subject to space. Silence suppresses Deathrattles and Reborn.',
    'triggers_and_chains': 'Spell Damage augments friendly spell damage, including Auchenai-converted Flash Heal and Circle, not healing, attacks, Betrayal, Battlecries, secrets, Deathrattles, fatigue or Hero Powers. Defile deals 1 + CURRENT friendly Spell Damage to ALL minions each wave; run all deaths, Deathrattles, aura deaths and Reborn, then repeat if any died, at most 14 waves. Simultaneous AOE includes Whirlwind, Explosion, Defile, Pyromancer, Sheep, Abomination, Cone, Meteor, Betrayal, Explosive Trap and converted Circle. Shields pop and prevent damage and Poisonous. After all damage is applied, fire damaged Acolyte draws (even lethal) and surviving Patron copies in ascending play_order, then living unsilenced Frothings each gain +1 base Attack per minion damage instance; resolve deaths. After a non-countered spell fully completes, each still-living unsilenced friendly Pyromancer in play_order deals 1 to ALL minions, processing deaths after each; no Spell Damage. Chrono Spark grants 2 temporary mana only for actual damage to a surviving minion. Soul Ledger damage is deaths this turn + Spell Damage. Debt Collector draws friendly 2 then enemy 2, then deals 3 if friendly hand size <=3.',
    'auras_and_stat_swap': 'Unsilenced living Dire Wolf gives adjacent allies +1 Attack; Flametongue +2; Stormwind gives other allies +1/+1. Each living ally adjacent to an unsilenced Phase Anchor contributes +1 friendly Spell Damage; multiple anchors stack. Aura health deltas change current and maximum health together; losing an aura can kill a minion. Crazed Alchemist reads current effective Attack and current Health, sets base_attack=old Health, base_max_health=old effective Attack, health=old effective Attack, aura_hp_applied=0, then immediately reapplies auras. Zero new Health dies. Silence removes card abilities, keywords, enchantments and buffs, resets printed base stats and caps health, while external auras still apply. Polymorph replaces a minion with a fresh Sheep without Deathrattle or death count. Shadowstep resets a minion on return, preserves prior hand cost_mod and subtracts 2; full hand destroys it. Mirror Shard preserves source unsilenced card abilities and keywords, makes base stats 1/1 and grants Charge, or preserves silenced state for a silenced source.',
    'secrets': 'Secret identities and deck order are hidden. Reveal/remove a secret only when its condition can trigger. For attacks, Freezing Trap is checked first for ANY minion attack (return +2 cost or destroy on full hand, cancel). For hero attacks, process Vaporize (destroy/cancel), Ice Barrier (+8 armor), Explosive Trap (2 to friendly hero and all friendly minions, deaths; stop if attacker dies) in their order in secrets. Minion attacks check Venomstrike (space required) before combat. Combat marks attacks_used then deals simultaneous effective Attack and retaliation; Poisonous kills a minion only if actual damage >=1. After hero combat, Bear Trap summons only if ongoing and space. On minion play: pay, insert/sync, Battlecry, deaths, then if ongoing process Mirror Entity, Snipe (4), Explosive Runes (6) in secret order, deaths after each; stop triggering on a dead played minion. Runes excess is max(0,6-health before hit), even if Divine Shield absorbs the minion damage. Spells pay/remove, then Counterspell stops everything including Pyromancer; otherwise Spellbender redirects ANY minion-targeted spell, including friendly-only spells, when enemy board has space; execute, deaths, Pyromancers. Hero Power pays 2 and consumes availability, then Null Ward counters and grants enemy 6 armor. Friendly secret cards are not playable in this single-turn sandbox: enemy secrets are configured in hidden worlds.',
    'keywords_and_fatigue': 'Charge can attack immediately; Rush can attack minions immediately but heroes only if present before this turn. Frozen minions cannot attack. Windfury grants two total attacks this turn, even if granted after an attack. Taunt restricts minion attacks to enemy Taunts. Divine Shield prevents a positive damage instance; zero damage does not pop it. Poisonous requires actual minion damage. Reborn is once, at 1 Health. Armor absorbs hero damage first; hero Health caps at 30. Healing a damaged minion by >=1 triggers all living unsilenced Northshire Clerics in play_order, drawing for each controller; hero healing never triggers Clerics. Friendly draws remove the first deck card, publicly record it, burn it if hand already 10; with an empty deck increment fatigue and deal that value through armor. Enemy draws decrement enemy_deck_size, increment enemy_hand_size capped at 10; empty enemy deck increments enemy_fatigue and damages enemy hero through armor. Coldlight/Collector draw friendly 2, then enemy 2. Hero Powers never benefit from Spell Damage; Lesser Heal converts under friendly Auchenai.',
    'deck_and_history': 'view_board exposes sizes, never deck order, remaining deck multiset, hidden secret identities or play_order. view_decklist exposes only the configured starting deck counts and enemy secret pool. Deduce remaining cards from public draw events, including burned cards: starting_deck equals drawn_from_deck_in_history plus remaining world.deck exactly. Generated and returned cards are not deck draws. view_history supports turn, text query, offset and limit over public events. Pre-game history is evidence that can eliminate otherwise plausible secret/deck worlds. Histories, observations and legal moves must be identical across worlds with the same public history. Inspect card_info and rule topics for sandbox-specific mechanics.',
}


class FrozenDict(dict):
    """JSON-serializable immutable public history event."""
    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self

    def _blocked(self, *args, **kwargs):
        raise TypeError('immutable event')
    __setitem__ = __delitem__ = clear = pop = popitem = setdefault = update = __ior__ = _blocked


def _freeze(value):
    if isinstance(value, dict):
        return FrozenDict({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(v) for v in value)
    return value


@dataclass(frozen=True)
class HandCard:
    id: str
    name: str
    cost_mod: int = 0


@dataclass(frozen=True)
class Minion:
    id: str
    name: str
    base_attack: int
    base_max_health: int
    health: int
    play_order: int = 0
    attacks_used: int = 0
    summoned_this_turn: bool = False
    frozen: bool = False
    silenced: bool = False
    charge: bool = False
    rush: bool = False
    taunt: bool = False
    divine_shield: bool = False
    windfury: bool = False
    poisonous: bool = False
    reborn: bool = False
    spell_damage: int = 0
    aura_hp_applied: int = 0
    cost_mod: int = 0
    printed_attack: int = -1
    printed_health: int = -1

    def __post_init__(self):
        c = _CARDS[self.name]
        if self.printed_attack < 0:
            object.__setattr__(self, 'printed_attack', c.attack)
        if self.printed_health < 0:
            object.__setattr__(self, 'printed_health', c.health)


def make_minion(name: str, id: str, **kwargs) -> Minion:
    c = _CARDS[name]
    values = {k: getattr(c, k) for k in ('charge', 'rush', 'taunt', 'divine_shield', 'windfury', 'poisonous', 'reborn', 'spell_damage')}
    values.update(base_attack=c.attack, base_max_health=c.health, health=c.health)
    values.update(kwargs)
    return Minion(id=id, name=name, **values)


@dataclass(frozen=True)
class Game:
    mana: int = 10
    hero_health: int = 30
    hero_armor: int = 0
    enemy_health: int = 30
    enemy_armor: int = 0
    hero_power: str = 'Fireblast'
    power_available: bool = True
    fatigue: int = 0
    enemy_fatigue: int = 0
    deck: tuple[str, ...] = ()
    enemy_deck_size: int = 0
    enemy_hand_size: int = 0
    secrets: tuple[str, ...] = ()
    secret_pool: tuple[str, ...] = ()
    starting_deck: tuple[str, ...] | None = None
    friendly: tuple[Minion, ...] = ()
    enemy: tuple[Minion, ...] = ()
    hand: tuple[HandCard, ...] = ()
    history: tuple[dict, ...] = ()
    minions_died_this_turn: int = 0
    echo_rune_active: bool = False
    outcome: str = 'ongoing'
    turn: int = 1
    next_id: int = 1
    next_play_order: int = 1

    def __post_init__(self):
        for name in ('deck', 'secrets', 'secret_pool', 'friendly', 'enemy', 'hand', 'history'):
            object.__setattr__(self, name, tuple(_freeze(x) for x in getattr(self, name)))
        if self.starting_deck is not None:
            object.__setattr__(self, 'starting_deck', tuple(self.starting_deck))
        orders = [m.play_order for m in self.friendly + self.enemy]
        object.__setattr__(self, 'next_play_order', max([self.next_play_order] + [x + 1 for x in orders]))


class IllegalMove(ValueError):
    pass


def _active(m, name):
    return m.name == name and not m.silenced and m.health > 0


def _attack(board, m):
    i = next(i for i, other in enumerate(board) if other.id == m.id)
    bonus = sum(1 if _active(other, 'Dire Wolf Alpha') else 2 if _active(other, 'Flametongue Totem') else 0
                for j, other in enumerate(board) if abs(i - j) == 1)
    bonus += sum(1 for other in board if other.id != m.id and _active(other, 'Stormwind Champion'))
    return max(0, m.base_attack + bonus)


def spell_damage(game):
    board = game.friendly
    total = sum(m.spell_damage for m in board if not m.silenced and m.health > 0)
    for i, m in enumerate(board):
        if _active(m, 'Phase Anchor'):
            total += sum(1 for j in (i - 1, i + 1) if 0 <= j < len(board) and board[j].health > 0)
    return total


def effective_cost(game, h):
    c = _CARDS[h.name]
    reduction = sum(_active(m, "Sorcerer's Apprentice") for m in game.friendly) if c.kind in ('spell', 'secret') else 0
    return max(0, c.cost + h.cost_mod - reduction)


def _targets(game, name):
    all_minions = [m.id for m in game.friendly + game.enemy]
    characters = ['friendly hero', 'enemy hero'] + all_minions
    if name in ('Arcane Shot', 'Flash Heal', 'Frostbolt', 'Fireball', 'Elven Archer', 'Fireblast', 'Lesser Heal'):
        return characters
    if name in ('Shadowstep', 'Mirror Shard'):
        return [m.id for m in game.friendly] if name != 'Mirror Shard' or len(game.friendly) < 7 else []
    if name == 'Betrayal':
        return [m.id for m in game.enemy]
    if name in ('Inner Rage', 'Silence', 'Windfury', 'Polymorph', 'Cone of Cold', 'Meteor', 'Chrono Spark', 'Abusive Sergeant', 'Crazed Alchemist', 'Ironbeak Owl'):
        return all_minions
    return [None]


def legal_moves(game: Game) -> list[str]:
    if game.outcome != 'ongoing':
        return []
    moves = []
    for h in game.hand:
        c = _CARDS[h.name]
        if effective_cost(game, h) > game.mana or c.kind not in ('spell', 'minion'):
            continue
        if c.kind == 'minion' and len(game.friendly) >= 7:
            continue
        targets = _targets(game, h.name)
        # A targeted Battlecry is optional only if there is no valid pre-play target.
        if c.kind == 'minion' and not targets:
            targets = [None]
        positions = range(len(game.friendly) + 1) if c.kind == 'minion' else [None]
        for pos in positions:
            for target in targets:
                move = f'play {h.id} {h.name}'
                if pos is not None:
                    move += f' @ {pos}'
                if target is not None:
                    move += f' -> {target}'
                moves.append(move)
    taunts = [m.id for m in game.enemy if m.taunt]
    for m in game.friendly:
        if m.frozen or m.attacks_used >= (2 if m.windfury else 1) or _attack(game.friendly, m) <= 0:
            continue
        if m.summoned_this_turn and not (m.charge or m.rush):
            continue
        targets = taunts or [x.id for x in game.enemy] + (['enemy hero'] if not m.summoned_this_turn or m.charge else [])
        moves.extend(f'attack {m.id} -> {target}' for target in targets)
    if game.power_available and game.mana >= 2:
        for target in _targets(game, game.hero_power):
            moves.append('power' + (f' -> {target}' if target else ''))
    moves.append('end turn')
    return moves


def board(game: Game) -> dict[str, Any]:
    def visible(ms):
        result = []
        for pos, m in enumerate(ms):
            left = max(0, (2 if m.windfury else 1) - m.attacks_used)
            ready = bool(left and not m.frozen and _attack(ms, m) > 0 and (not m.summoned_this_turn or m.charge or m.rush))
            d = {k: getattr(m, k) for k in ('id', 'name', 'base_attack', 'health', 'taunt', 'divine_shield', 'frozen', 'windfury', 'poisonous', 'reborn', 'silenced', 'charge', 'rush', 'spell_damage')}
            d.update(pos=pos, attack=_attack(ms, m), max_health=m.base_max_health + m.aura_hp_applied,
                     ready=ready, attacks_left=left)
            result.append(d)
        return result
    keys = ('mana', 'hero_health', 'hero_armor', 'enemy_health', 'enemy_armor', 'hero_power', 'power_available', 'fatigue', 'enemy_fatigue', 'enemy_deck_size', 'enemy_hand_size', 'minions_died_this_turn', 'echo_rune_active', 'outcome')
    result = {k: getattr(game, k) for k in keys}
    result.update(deck_size=len(game.deck), secret_count=len(game.secrets), friendly_spell_damage=spell_damage(game),
                  friendly=visible(game.friendly), enemy=visible(game.enemy),
                  hand=[{'id': h.id, 'name': h.name, 'cost': effective_cost(game, h), 'base_cost': _CARDS[h.name].cost} for h in game.hand],
                  legal_moves=legal_moves(game))
    return result


class _Resolution:
    """Private mutable transaction; no object in the input Game is modified."""
    def __init__(self, game):
        for f in fields(Game):
            value = getattr(game, f.name)
            setattr(self, f.name, list(value) if f.name in ('friendly', 'enemy', 'hand', 'history', 'deck', 'secrets') else value)
        self.resolving = False
        self.sync()

    def finish(self):
        self.check_outcome()
        return Game(**{f.name: getattr(self, f.name) for f in fields(Game)})

    def event(self, type, text, **kw):
        self.history.append(_freeze(dict(turn=self.turn, type=type, text=text, **kw)))

    def check_outcome(self):
        if self.hero_health <= 0:
            self.outcome = 'loss'
        elif self.enemy_health <= 0:
            self.outcome = 'win'

    def locate(self, id):
        for side in ('friendly', 'enemy'):
            for i, m in enumerate(getattr(self, side)):
                if m.id == id:
                    return side, i, m
        return None

    def change(self, id, **kw):
        found = self.locate(id)
        if found:
            side, i, m = found
            getattr(self, side)[i] = replace(m, **kw)

    def sync(self):
        for side in ('friendly', 'enemy'):
            ms = getattr(self, side)
            for i, m in enumerate(ms):
                bonus = sum(1 for x in ms if x.id != m.id and _active(x, 'Stormwind Champion'))
                if bonus != m.aura_hp_applied:
                    ms[i] = replace(m, health=m.health + bonus - m.aura_hp_applied, aura_hp_applied=bonus)

    def fresh_id(self, prefix):
        occupied = ({m.id for m in self.friendly + self.enemy} | {h.id for h in self.hand}
                    | {e['id'] for e in self.history if isinstance(e.get('id'), str)})
        while f'{prefix}{self.next_id}' in occupied:
            self.next_id += 1
        id = f'{prefix}{self.next_id}'
        self.next_id += 1
        return id

    def summon(self, name, side, pos=None, template=None, **kw):
        ms = getattr(self, side)
        if len(ms) >= 7:
            return None
        id = self.fresh_id('f' if side == 'friendly' else 'e')
        order = self.next_play_order
        self.next_play_order += 1
        if template:
            m = replace(template, id=id, play_order=order, attacks_used=0, summoned_this_turn=True, aura_hp_applied=0, **kw)
        else:
            m = make_minion(name, id, play_order=order, summoned_this_turn=True, **kw)
        ms.insert(len(ms) if pos is None else min(max(0, pos), len(ms)), m)
        self.sync()
        self.event('summon', f'{side} summons {name}.', side=side, card=name, id=id)
        return id

    def damage_hero(self, side, amount):
        amount = max(0, amount)
        health = 'hero_health' if side == 'friendly' else 'enemy_health'
        armor = 'hero_armor' if side == 'friendly' else 'enemy_armor'
        absorbed = min(getattr(self, armor), amount)
        setattr(self, armor, getattr(self, armor) - absorbed)
        setattr(self, health, getattr(self, health) - amount + absorbed)

    def draw(self, side, count=1):
        for _ in range(count):
            if side == 'friendly':
                if self.deck:
                    name = self.deck.pop(0)
                    burned = len(self.hand) >= 10
                    self.event('draw', f'friendly {"burns" if burned else "draws"} {name}.', side=side, card=name, from_deck=True, burned=burned)
                    if not burned:
                        self.hand.append(HandCard(self.fresh_id('h'), name))
                else:
                    self.fatigue += 1
                    self.damage_hero(side, self.fatigue)
                    self.event('fatigue', f'friendly takes {self.fatigue} fatigue.', side=side, amount=self.fatigue)
            elif self.enemy_deck_size:
                self.enemy_deck_size -= 1
                self.enemy_hand_size = min(10, self.enemy_hand_size + 1)
                self.event('draw', 'enemy draws a card.', side=side, from_deck=True)
            else:
                self.enemy_fatigue += 1
                self.damage_hero(side, self.enemy_fatigue)
                self.event('fatigue', f'enemy takes {self.enemy_fatigue} fatigue.', side=side, amount=self.enemy_fatigue)

    def batch(self, pairs, poisonous=False, resolve=True):
        damaged = []
        for id, amount in pairs:
            found = self.locate(id)
            if not found or amount <= 0:
                continue
            side, _, m = found
            if m.divine_shield:
                self.change(id, divine_shield=False)
            else:
                self.change(id, health=0 if poisonous is True or isinstance(poisonous, set) and id in poisonous else m.health - amount)
                damaged.append((side, m))
        for side, before in sorted(damaged, key=lambda pair: pair[1].play_order):
            found = self.locate(before.id)
            if not found or before.silenced:
                continue
            m = found[2]
            if m.name == 'Acolyte of Pain':
                self.draw(side)
            elif m.name == 'Grim Patron' and m.health > 0:
                self.summon('Grim Patron', side, found[1] + 1)
        for m in sorted(self.friendly + self.enemy, key=lambda m: m.play_order):
            if _active(m, 'Frothing Berserker') and damaged:
                self.change(m.id, base_attack=m.base_attack + len(damaged))
        if resolve:
            self.deaths()
        return {m.id for _, m in damaged}

    def damage(self, target, amount, poisonous=False, resolve=True):
        if target in ('friendly hero', 'enemy hero'):
            self.damage_hero(target.split()[0], amount)
            if resolve:
                self.deaths()
            return set()
        return self.batch([(target, amount)], poisonous, resolve)

    def all_damage(self, amount, sides=('friendly', 'enemy'), heroes=False):
        if heroes:
            for side in sides:
                self.damage_hero(side, amount)
        return self.batch([(m.id, amount) for side in sides for m in getattr(self, side)])

    def auchenai(self, side):
        return any(_active(m, 'Auchenai Soulpriest') for m in getattr(self, side))

    def heal(self, target, amount, side='friendly', is_spell=False):
        if self.auchenai(side):
            self.damage(target, amount + (spell_damage(self) if is_spell and side == 'friendly' else 0))
            return
        if target in ('friendly hero', 'enemy hero'):
            attr = 'hero_health' if target == 'friendly hero' else 'enemy_health'
            setattr(self, attr, min(30, getattr(self, attr) + amount))
            return
        found = self.locate(target)
        if not found:
            return
        m = found[2]
        restored = min(amount, m.base_max_health + m.aura_hp_applied - m.health)
        if restored > 0:
            self.change(target, health=m.health + restored)
            for cleric in sorted(self.friendly + self.enemy, key=lambda x: x.play_order):
                if _active(cleric, 'Northshire Cleric'):
                    self.draw(self.locate(cleric.id)[0])

    def deaths(self):
        if self.resolving:
            return
        self.resolving = True
        try:
            while True:
                pending = []
                while True:
                    wave = [(side, i, m) for side in ('friendly', 'enemy') for i, m in enumerate(getattr(self, side)) if m.health <= 0]
                    if not wave:
                        break
                    ids = {m.id for _, _, m in wave}
                    for side in ('friendly', 'enemy'):
                        setattr(self, side, [m for m in getattr(self, side) if m.id not in ids])
                    self.minions_died_this_turn += len(wave)
                    for side, pos, m in sorted(wave, key=lambda x: x[2].play_order):
                        self.event('death', f'{side} {m.name} dies.', side=side, card=m.name, id=m.id)
                        pending.append((side, pos, m))
                    self.sync()
                if not pending:
                    break
                for side, pos, m in sorted(pending, key=lambda x: x[2].play_order):
                    if not m.silenced and m.name in ('Zombie Chow', 'Bloodmage Thalnos', 'Loot Hoarder', 'Haunted Creeper', 'Explosive Sheep', 'Abomination', 'Sludge Belcher', 'Leper Gnome'):
                        repeats = 2 if self.echo_rune_active else 1
                        self.echo_rune_active = False
                        for _ in range(repeats):
                            self.event('deathrattle', f'{side} {m.name} Deathrattle.', side=side, card=m.name)
                            other = 'enemy' if side == 'friendly' else 'friendly'
                            if m.name == 'Zombie Chow':
                                self.heal(other + ' hero', 5, side)
                            elif m.name in ('Bloodmage Thalnos', 'Loot Hoarder'):
                                self.draw(side)
                            elif m.name == 'Haunted Creeper':
                                self.summon('Spectral Spider', side, pos)
                                self.summon('Spectral Spider', side, pos + 1)
                            elif m.name == 'Sludge Belcher':
                                self.summon('Slime', side, pos)
                            elif m.name in ('Explosive Sheep', 'Abomination'):
                                self.all_damage(2, heroes=m.name == 'Abomination')
                            elif m.name == 'Leper Gnome':
                                self.damage_hero(other, 2)
                    if m.reborn and not m.silenced:
                        self.summon(m.name, side, pos, health=1, reborn=False)
                self.sync()
        finally:
            self.resolving = False
        self.check_outcome()

    def silence(self, id):
        found = self.locate(id)
        if not found:
            return
        m = found[2]
        self.change(id, base_attack=m.printed_attack, base_max_health=m.printed_health,
                    health=min(m.health, m.printed_health + m.aura_hp_applied), aura_hp_applied=m.aura_hp_applied,
                    silenced=True, frozen=False, charge=False, rush=False, taunt=False, divine_shield=False,
                    windfury=False, poisonous=False, reborn=False, spell_damage=0)
        self.sync()
        self.deaths()

    def return_hand(self, id, delta):
        found = self.locate(id)
        if not found:
            return
        side, pos, m = found
        if len(self.hand) >= 10:
            self.change(id, health=0)
            self.deaths()
            return
        getattr(self, side).pop(pos)
        self.hand.append(HandCard(self.fresh_id('h'), m.name, m.cost_mod + delta))
        self.event('return', f'{m.name} returns to hand with cost modifier {m.cost_mod + delta}.', card=m.name)
        self.sync()
        self.deaths()

    def reveal(self, name):
        self.secrets.remove(name)
        self.event('secret', f'Enemy reveals {name}.', card=name)

    def battlecry(self, name, id, target):
        if name in ('Coldlight Oracle', 'Debt Collector'):
            self.draw('friendly', 2)
            self.draw('enemy', 2)
            if name == 'Debt Collector' and len(self.hand) <= 3:
                self.damage_hero('enemy', 3)
        elif name == 'Elven Archer' and target:
            self.damage(target, 1)
        elif name == 'Abusive Sergeant' and target and self.locate(target):
            m = self.locate(target)[2]
            self.change(target, base_attack=m.base_attack + 2)
        elif name == 'Ironbeak Owl' and target:
            self.silence(target)
        elif name == 'Crazed Alchemist' and target and self.locate(target):
            side, _, m = self.locate(target)
            atk = _attack(getattr(self, side), m)
            self.change(target, base_attack=m.health, base_max_health=atk, health=atk, aura_hp_applied=0)
            self.sync()
        elif name == 'Defender of Argus':
            pos = self.locate(id)[1]
            for i in (pos - 1, pos + 1):
                if 0 <= i < len(self.friendly):
                    m = self.friendly[i]
                    self.change(m.id, base_attack=m.base_attack + 1, base_max_health=m.base_max_health + 1, health=m.health + 1, taunt=True)
        self.deaths()

    def spell(self, name, target):
        sd = spell_damage(self)
        if name == 'The Coin':
            self.mana = min(10, self.mana + 1)
        elif name in ('Arcane Shot', 'Frostbolt', 'Fireball'):
            self.damage(target, {'Arcane Shot': 2, 'Frostbolt': 3, 'Fireball': 6}[name] + sd)
            if name == 'Frostbolt' and self.locate(target):
                self.change(target, frozen=True)
        elif name in ('Inner Rage', 'Chrono Spark'):
            damaged = self.damage(target, 1 + sd)
            found = self.locate(target)
            if found and found[2].health > 0:
                if name == 'Inner Rage':
                    self.change(target, base_attack=found[2].base_attack + 2)
                elif target in damaged:
                    self.mana = min(10, self.mana + 2)
        elif name == 'Silence':
            self.silence(target)
        elif name == 'Shadowstep':
            self.return_hand(target, -2)
        elif name == 'Flash Heal':
            self.heal(target, 5, is_spell=True)
        elif name == 'Circle of Healing':
            if self.auchenai('friendly'):
                self.all_damage(4 + sd)
            else:
                for m in list(self.friendly + self.enemy):
                    self.heal(m.id, 4, is_spell=True)
        elif name in ('Whirlwind', 'Arcane Explosion'):
            self.all_damage(1 + sd, ('enemy',) if name == 'Arcane Explosion' else ('friendly', 'enemy'))
        elif name == 'Defile':
            for wave in range(14):
                before = self.minions_died_this_turn
                self.event('defile', f'Defile wave {wave + 1}.', wave=wave + 1)
                self.all_damage(1 + spell_damage(self))
                if self.minions_died_this_turn == before:
                    break
        elif name in ('Betrayal', 'Cone of Cold', 'Meteor'):
            found = self.locate(target)
            if found:
                side, pos, m = found
                ms = getattr(self, side)
                adjacent = [x for i, x in enumerate(ms) if abs(i - pos) == 1]
                if name == 'Betrayal':
                    self.batch([(x.id, _attack(ms, m)) for x in adjacent], m.poisonous and not m.silenced)
                else:
                    targets = adjacent + [m]
                    if name == 'Cone of Cold':
                        for x in targets:
                            self.change(x.id, frozen=True)
                    self.batch([(x.id, (15 if x.id == target else 3) + sd if name == 'Meteor' else 1 + sd) for x in targets])
        elif name == 'Windfury':
            self.change(target, windfury=True)
        elif name == 'Arcane Intellect':
            self.draw('friendly', 2)
        elif name == 'Frost Nova':
            for m in list(self.enemy):
                self.change(m.id, frozen=True)
        elif name == 'Polymorph':
            found = self.locate(target)
            if found:
                side, pos, m = found
                getattr(self, side)[pos] = make_minion('Sheep', m.id, play_order=m.play_order, attacks_used=m.attacks_used, summoned_this_turn=m.summoned_this_turn)
                self.sync()
        elif name == 'Echo Rune':
            self.echo_rune_active = True
        elif name == 'Soul Ledger':
            self.damage_hero('enemy', self.minions_died_this_turn + sd)
        elif name == 'Mirror Shard':
            found = self.locate(target)
            if found:
                m = found[2]
                self.summon(m.name, 'friendly', template=m, base_attack=1, base_max_health=1, health=1, printed_attack=1, printed_health=1, charge=True, cost_mod=0)
        self.deaths()

    def play(self, h, pos, target):
        c = _CARDS[h.name]
        self.mana -= effective_cost(self, h)
        self.hand.remove(h)
        self.event('play', f'Play {h.name}.', side='friendly', card=h.name, id=h.id)
        if c.kind == 'spell':
            if 'Counterspell' in self.secrets:
                self.reveal('Counterspell')
                self.event('countered', f'{h.name} is countered.', card=h.name)
                return
            if self.locate(target) and 'Spellbender' in self.secrets and len(self.enemy) < 7:
                self.reveal('Spellbender')
                target = self.summon('Spellbender Token', 'enemy')
            self.spell(h.name, target)
            if self.outcome == 'ongoing':
                pyros = [m.id for m in sorted(self.friendly, key=lambda m: m.play_order) if _active(m, 'Wild Pyromancer')]
                for id in pyros:
                    found = self.locate(id)
                    if found and _active(found[2], 'Wild Pyromancer') and self.outcome == 'ongoing':
                        self.all_damage(1)
        else:
            id = self.summon(h.name, 'friendly', pos, cost_mod=h.cost_mod)
            self.battlecry(h.name, id, target)
            for secret in list(self.secrets):
                if self.outcome != 'ongoing' or not self.locate(id):
                    break
                if secret == 'Mirror Entity' and len(self.enemy) < 7:
                    self.reveal(secret)
                    m = self.locate(id)[2]
                    self.summon(m.name, 'enemy', template=m, health=m.health - m.aura_hp_applied)
                elif secret in ('Snipe', 'Explosive Runes'):
                    self.reveal(secret)
                    hp = self.locate(id)[2].health
                    if secret == 'Explosive Runes':
                        self.damage_hero('friendly', max(0, 6 - hp))
                    self.damage(id, 4 if secret == 'Snipe' else 6)
                self.deaths()

    def attack(self, id, target):
        if 'Freezing Trap' in self.secrets:
            self.reveal('Freezing Trap')
            self.return_hand(id, 2)
            return
        hero_attack = target == 'enemy hero'
        for secret in list(self.secrets):
            if not self.locate(id) or self.outcome != 'ongoing':
                return
            if hero_attack and secret == 'Vaporize':
                self.reveal(secret)
                self.change(id, health=0)
                self.deaths()
                return
            if hero_attack and secret == 'Ice Barrier':
                self.reveal(secret)
                self.enemy_armor += 8
            if hero_attack and secret == 'Explosive Trap':
                self.reveal(secret)
                self.damage_hero('friendly', 2)
                self.all_damage(2, ('friendly',))
            if not hero_attack and secret == 'Venomstrike Trap' and len(self.enemy) < 7:
                self.reveal(secret)
                self.summon('Venom Cobra', 'enemy')
        if not self.locate(id) or self.outcome != 'ongoing':
            return
        attacker = self.locate(id)[2]
        atk = _attack(self.friendly, attacker)
        self.change(id, attacks_used=attacker.attacks_used + 1)
        if hero_attack:
            self.damage_hero('enemy', atk)
        else:
            found = self.locate(target)
            if not found:
                return
            defender = found[2]
            retaliation = _attack(self.enemy, defender)
            # Both hits precede every on-damage trigger.
            pairs = [(target, atk), (id, retaliation)]
            # Mark poison lethality while retaining a single simultaneous trigger batch.
            poison_ids = {target} if attacker.poisonous and atk > 0 and not defender.divine_shield else set()
            if defender.poisonous and retaliation > 0 and not attacker.divine_shield:
                poison_ids.add(id)
            self.batch(pairs, resolve=False, poisonous=poison_ids)
        self.deaths()
        if hero_attack and self.outcome == 'ongoing' and 'Bear Trap' in self.secrets and len(self.enemy) < 7:
            self.reveal('Bear Trap')
            self.summon('Ironfur Bear', 'enemy')

    def power(self, target):
        self.mana -= 2
        self.power_available = False
        self.event('power', f'Use {self.hero_power}.', card=self.hero_power)
        if 'Null Ward' in self.secrets:
            self.reveal('Null Ward')
            self.enemy_armor += 6
            return
        if self.hero_power == 'Fireblast':
            self.damage(target, 1)
        elif self.hero_power == 'Lesser Heal':
            self.heal(target, 2)
        else:
            self.draw('friendly')
            self.damage_hero('friendly', 2)
        self.deaths()


def normalize(game: Game) -> Game:
    """Apply initial auras and death checks without mutating a supplied fixture."""
    r = _Resolution(game)
    r.deaths()
    return r.finish()


def step(game: Game, move: str) -> Game:
    if not isinstance(move, str) or move not in legal_moves(game):
        raise IllegalMove('Move must exactly match a legal_moves entry.')
    r = _Resolution(game)
    if move == 'end turn':
        r.event('end_turn', 'End turn without lethal.')
        r.outcome = 'loss'
    elif move.startswith('attack '):
        id, target = move[7:].split(' -> ', 1)
        r.event('attack', f'{id} attacks {target}.', attacker=id, target=target)
        r.attack(id, target)
    elif move.startswith('power'):
        r.power(move.split(' -> ', 1)[1] if ' -> ' in move else None)
    else:
        prefix, _, target = move.partition(' -> ')
        id = prefix.split(' ', 2)[1]
        h = next(h for h in game.hand if h.id == id)
        pos = int(prefix.rsplit(' @ ', 1)[1]) if ' @ ' in prefix else None
        r.play(h, pos, target or None)
    return r.finish()
