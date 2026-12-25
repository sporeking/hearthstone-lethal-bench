"""Puzzle invariants, public-information policy validation and negative controls."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, fields, replace
import json
import os
import sys

from engine import Game, RULES, _CARDS, board, legal_moves, step
from player import READ_ONLY_TOOLS, execute_tool
from puzzles import HISTORY_IDS, PUZZLE_IDS, branch_ids, get_puzzle, make_game
from history.validation import blind_value, compatible_orders


class VerificationError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise VerificationError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def public_observation(game):
    return {'board': board(game), 'history': execute_tool(game, 'view_history', {'limit': len(game.history)})[1],
            'decklist': execute_tool(game, 'view_decklist', {})[1]}


def _readonly_requests():
    return [('view_board', {}), ('view_history', {}), ('view_history', {'turn': 0}),
            ('view_history', {'query': 'draw', 'offset': 1, 'limit': 2}), ('view_decklist', {}), ('view_rules', {})] + [
        ('view_rules', {'topic': t}) for t in RULES] + [('search_cards', {}), ('search_cards', {'custom_only': True})] + [
        ('search_cards', {'kind': k}) for k in ('spell', 'minion', 'secret', 'hero_power')] + [
        ('search_cards', {'secret_class': c}) for c in ('Mage', 'Hunter')] + [
        ('card_info', {'name': name}) for name in _CARDS]


def verify_initial(puzzle, worlds):
    require(bool(worlds), 'Puzzle has no worlds.')
    physical = [canonical(asdict(g)) for g in worlds]
    require(len(set(physical)) == len(physical), 'Duplicate physical worlds.')
    for g in worlds:
        require(0 <= g.mana <= 10 and len(g.friendly) <= 7 and len(g.enemy) <= 7 and len(g.hand) <= 10,
                'Invalid board/resources.')
        require(g.outcome == 'ongoing' and g.hero_health > 0 and g.enemy_health > 0, 'Invalid initial outcome.')
        require(g.hero_power in _CARDS and _CARDS[g.hero_power].kind == 'hero_power', 'Invalid hero power.')
        require(all(x >= 0 for x in (g.fatigue, g.enemy_fatigue, g.enemy_deck_size, g.enemy_hand_size)), 'Negative counter.')
        require(g.enemy_hand_size <= 10, 'Enemy hand overflow.')
        ids = [m.id for m in g.friendly + g.enemy] + [h.id for h in g.hand]
        require(len(ids) == len(set(ids)), 'Duplicate entity ids.')
        names = list(g.starting_deck or ()) + [h.name for h in g.hand] + [m.name for m in g.friendly + g.enemy] + list(g.deck) + list(g.secrets) + list(g.secret_pool)
        require(all(name in _CARDS for name in names), 'Unknown card in puzzle.')
        require(all(_CARDS[x].kind == 'secret' for x in g.secrets + g.secret_pool), 'Invalid secret.')
        require(len(g.secrets) == len(set(g.secrets)), 'Duplicate active secret.')
        if g.starting_deck is not None:
            drawn = Counter(e['card'] for e in g.history if e.get('type') == 'draw' and e.get('side') == 'friendly' and e.get('from_deck'))
            require(Counter(g.starting_deck) == drawn + Counter(g.deck), 'Exact starting deck accounting failed.')
    require(len({canonical(public_observation(g)) for g in worlds}) == 1, 'Initial public observations differ.')
    for name, args in _readonly_requests():
        replies = [canonical(execute_tool(g, name, args)[1]) for g in worlds]
        require(len(set(replies)) == 1, f'Hidden information leak via {name}.')


def run_policy(puzzle, game, decisions=None):
    trace = []
    observations = []
    for _ in range(puzzle.max_reference_steps):
        if game.outcome != 'ongoing':
            break
        def helper(name, args=None):
            require(name in READ_ONLY_TOOLS, 'Policy helper cannot act.')
            return execute_tool(game, name, args or {})[1]
        obs = board(game)
        fingerprint = canonical(public_observation(game))
        move = puzzle.reference_policy(obs, helper)
        if decisions is not None:
            require(fingerprint not in decisions or decisions[fingerprint] == move, 'Policy decisions differ for identical public observations.')
            decisions[fingerprint] = move
        observations.append(fingerprint)
        if move not in legal_moves(game):
            return game, trace, observations
        trace.append(move)
        game = step(game, move)
    return game, trace, observations


def _fixed_wins(worlds, moves):
    for game in worlds:
        for move in moves:
            if game.outcome != 'ongoing':
                break
            if move not in legal_moves(game):
                return False
            game = step(game, move)
        if game.outcome != 'win':
            return False
    return True


_POSITION_CARDS = {'Phase Anchor', 'Dire Wolf Alpha', 'Flametongue Totem',
                   'Defender of Argus', 'Grim Patron', 'Betrayal', 'Cone of Cold', 'Meteor'}
_BOUNDED_CARDS = {
    'Boulderfist Ogre', 'Chillwind Yeti', 'Scarlet Crusader', 'Haunted Creeper',
    'Ironfur Grizzly', 'Sludge Belcher', 'Bone Wraith', 'Argent Squire',
    'Phase Anchor', 'Stonetusk Boar', 'Chrono Spark', 'Inner Rage', 'Defile',
    'Soul Ledger', 'Silence', 'Echo Rune', 'Whirlwind', 'Flash Heal',
    'Circle of Healing', 'Auchenai Soulpriest', 'Loot Hoarder', 'Zombie Chow',
    'Explosive Sheep', 'Abomination', 'Bluegill Warrior', 'Spectral Spider',
    'Slime', 'Ironfur Bear', 'Spellbender Token', 'Fireball', 'Frostbolt',
    'Arcane Shot', 'The Coin', 'Wild Pyromancer', 'Kobold Geomancer', 'Wolfrider', 'Ironbeak Owl',
}
_TARGET_ONLY_CARDS = {
    'Boulderfist Ogre', 'Chillwind Yeti', 'Phase Anchor', 'Wolfrider',
    'Chrono Spark', 'Inner Rage', 'Defile', 'Soul Ledger', 'Arcane Shot',
    'Fireball', 'Frostbolt', 'The Coin', 'Scarlet Crusader', 'Haunted Creeper',
    'Ironfur Grizzly', 'Sludge Belcher', 'Bone Wraith', 'Spectral Spider',
    'Slime', 'Spellbender Token', 'Loot Hoarder',
}


def _target_only_upper_bound(g):
    """Relaxed damage allocation when no AOE can resolve in a winning line.

    Either win with burn alone, or spend enough damage to remove every Taunt
    before attacking face. Allocate each source freely to face or the Taunt
    health pool, ignoring overkill, retaliation, order, mana caps and survival.
    Grant maximal Spell Damage and all possible Ledger deaths for free.
    Thus this is an upper bound, not a heuristic assessment of a position.

    This restricted repertoire has no silence, transform, enemy fatigue,
    Poisonous attacks, attack resets or damaging Deathrattles. Each later
    action kills at most one enemy, leaving room for its guaranteed Slime or
    Bone Wraith Reborn. Other repertoires bypass this reduction entirely.
    """
    names = {m.name for m in g.friendly + g.enemy} | {h.name for h in g.hand}
    # In this closed repertoire nothing heals the hero, grants a shield,
    # removes a Deathrattle or returns/transforms a minion. A 1-Health Hoarder
    # with a fatal next fatigue draw cannot die in a winning line. Defile
    # therefore cannot resolve. Counterspell may consume it as a probe; the
    # relaxation already grants all other spells uncountered and ignores that
    # probe's mana cost, so that possibility remains safely overestimated.
    fatal_hoarder = (g.hero_power == 'Fireblast'
                     and g.fatigue + 1 >= g.hero_health + g.hero_armor
                     and all(m.spell_damage >= 0 for m in g.friendly)
                     and any(m.name == 'Loot Hoarder' and not m.silenced
                             and not m.divine_shield and m.health == 1 for m in g.friendly))
    if (g.deck or g.enemy_health > 30 or not names <= _TARGET_ONLY_CARDS
            or any(h.name == 'Defile' for h in g.hand) and not fatal_hoarder
            or set(g.secrets) - {'Counterspell', 'Explosive Runes', 'Spellbender', 'Null Ward'}
            or any(m.poisonous or m.reborn and (m.charge or _CARDS[m.name].charge) for m in g.friendly)
            or any(m.reborn and not m.silenced and m.name != 'Bone Wraith' for m in g.enemy)
            or any(m.name == 'Loot Hoarder' for m in g.enemy)
            or any(m.health <= 0 for m in g.friendly + g.enemy)):
        return float('inf')
    taunts = [m for m in g.enemy if m.taunt]
    if not taunts:
        return float('inf')
    need = sum(m.health + int(m.divine_shield)
               + (2 if m.name == 'Sludge Belcher' and not m.silenced else 0)
               + int(m.reborn and not m.silenced and _CARDS[m.name].taunt) for m in taunts)
    hand = Counter(h.name for h in g.hand)
    sd = sum(max(m.spell_damage, _CARDS[m.name].spell_damage) for m in g.friendly if not m.silenced)
    sd += sum(_CARDS[h.name].spell_damage for h in g.hand)
    sd += 2 * (sum(m.name == 'Phase Anchor' and not m.silenced for m in g.friendly) + hand['Phase Anchor'])
    deaths = g.minions_died_this_turn + int('Spellbender' in g.secrets) + 2 * int(g.echo_rune_active)
    for m in g.friendly + g.enemy:
        deaths += (1 + int(m.reborn and not m.silenced)) * (1 + (
            {'Haunted Creeper': 2, 'Sludge Belcher': 1}.get(m.name, 0) if not m.silenced else 0))
    for h in g.hand:
        c = _CARDS[h.name]
        if c.kind == 'minion':
            deaths += (1 + int(c.reborn)) * (1 + {'Haunted Creeper': 2, 'Sludge Belcher': 1}.get(h.name, 0))
    items, burn = [], []
    for m in g.friendly:
        if not m.summoned_this_turn or m.charge or m.rush:
            for _ in range(max(0, (2 if m.windfury else 1) - m.attacks_used)):
                attack = max(0, m.base_attack, m.printed_attack)
                items.append((0, attack, attack))
    for h in g.hand:
        c = _CARDS[h.name]
        cost = max(0, c.cost + h.cost_mod)
        if c.charge:
            items.append((cost, c.attack, c.attack))
        elif h.name in ('Fireball', 'Frostbolt', 'Arcane Shot'):
            damage = {'Fireball': 6, 'Frostbolt': 3, 'Arcane Shot': 2}[h.name] + sd
            items.append((cost, damage, damage))
            burn.append((cost, damage))
        elif h.name == 'Soul Ledger':
            items.append((cost, deaths + sd, 0))
            burn.append((cost, deaths + sd))
        elif h.name == 'Chrono Spark':
            items.append((0, 0, 1 + sd))
        elif h.name == 'Inner Rage':
            bonus = 2 * max([1] + [2 if m.windfury else 1 for m in g.friendly])
            items.append((cost, bonus, 1 + sd))
    if g.power_available and g.hero_power == 'Fireblast':
        items.append((2, 1, 1))
        burn.append((2, 1))
    budget = g.mana + hand['The Coin'] + sum(max(0, 2 - max(0, 1 + h.cost_mod)) for h in g.hand if h.name == 'Chrono Spark')
    dp = {(0, 0): 0}
    for cost, face, clear in items:
        following = dict(dp)
        for (mana, cleared), value in dp.items():
            if mana + cost <= budget:
                k = mana + cost, cleared
                following[k] = max(following.get(k, -1), value + face)
                if clear:
                    k = mana + cost, min(need, cleared + clear)
                    following[k] = max(following.get(k, -1), value)
        dp = following
    direct = [0] * (budget + 1)
    for cost, damage in burn:
        for mana in range(budget, cost - 1, -1):
            direct[mana] = max(direct[mana], direct[mana - cost] + damage)
    return max(direct[budget], max((v for (_, cleared), v in dp.items() if cleared == need), default=0))


def _damage_upper_bound(g):
    """An admissible bound for a closed, empty-deck repertoire.

    Grant every mana refund, ignore Taunt/retaliation/own fatigue, let every
    eligible attacker connect, every Chow convert, every possible minion die,
    and every Ledger retain maximal Spell Damage even while counting its aura
    sources as dead. Echo gets both its best damage and its best token bonus.
    These mutually incompatible benefits deliberately overestimate damage.
    Other repertoires (draw combos, returns, copies, growing Attack, etc.) get
    no bound at all. This prunes only provably unwinnable states.
    """
    names = {m.name for m in g.friendly + g.enemy} | {h.name for h in g.hand}
    if (g.deck or g.enemy_health > 30 or not names <= _BOUNDED_CARDS
            or set(g.secrets) - {'Null Ward', 'Explosive Runes', 'Counterspell', 'Spellbender', 'Explosive Trap', 'Bear Trap'}
            or any(m.name == 'Loot Hoarder' for m in g.enemy)
            or any(m.reborn and (m.charge or _CARDS[m.name].charge) for m in g.friendly)):
        return float('inf')
    hand = Counter(h.name for h in g.hand)
    minions = g.friendly + g.enemy
    # Future Charge attackers; other newly played minions cannot attack.
    attacks = sum(max(m.base_attack, m.printed_attack) * max(0, (2 if m.windfury else 1) - m.attacks_used)
                  for m in g.friendly if not m.summoned_this_turn or m.charge or m.rush)
    attacks += 2 * hand['Inner Rage'] * max([1] + [2 if m.windfury else 1 for m in g.friendly])
    sd = sum(max(m.spell_damage, _CARDS[m.name].spell_damage) for m in g.friendly if not m.silenced)
    sd += sum(_CARDS[h.name].spell_damage for h in g.hand)
    sd += 2 * (sum(m.name == 'Phase Anchor' and not m.silenced for m in g.friendly) + hand['Phase Anchor'])
    auchenai = any(m.name == 'Auchenai Soulpriest' and not m.silenced for m in g.friendly) or hand['Auchenai Soulpriest']
    echoes = int(g.echo_rune_active) + hand['Echo Rune']
    deaths = g.minions_died_this_turn + sum(s in ('Bear Trap', 'Spellbender') for s in g.secrets)
    rattles = []
    for side, ms in (('friendly', g.friendly), ('enemy', g.enemy)):
        for m in ms:
            lives = 1 + int(m.reborn and not m.silenced)
            deaths += lives
            if not m.silenced:
                deaths += lives * {'Haunted Creeper': 2, 'Sludge Belcher': 1}.get(m.name, 0)
                damage = 2 if m.name == 'Abomination' else 5 if m.name == 'Zombie Chow' and side == 'friendly' and auchenai else 0
                rattles.extend([damage] * lives)
    for h in g.hand:
        c = _CARDS[h.name]
        if c.kind == 'minion':
            lives = 1 + int(c.reborn)
            deaths += lives * (1 + {'Haunted Creeper': 2, 'Sludge Belcher': 1}.get(h.name, 0))
            rattles.extend([2 if h.name == 'Abomination' else 5 if h.name == 'Zombie Chow' and auchenai else 0] * lives)
    deaths += 2 * echoes
    power = (1 if g.hero_power == 'Fireblast' else 2 if g.hero_power == 'Lesser Heal' and auchenai else 0) if g.power_available else 0
    best_rattle = max(rattles, default=0)
    items = [(2, power)] if power else []
    for h in g.hand:
        c = _CARDS[h.name]
        damage = {'Fireball': 6 + sd, 'Frostbolt': 3 + sd, 'Arcane Shot': 2 + sd,
                  'Flash Heal': 5 + sd if auchenai else 0, 'Soul Ledger': deaths + sd,
                  'Echo Rune': best_rattle}.get(h.name, 0)
        if c.charge:
            damage += c.attack * (2 if c.windfury else 1)
        if damage:
            items.append((max(0, c.cost + h.cost_mod), damage))
    # Also grant all possible mana refunds without requiring a valid target.
    budget = g.mana + hand['The Coin'] + sum(max(0, 2 - max(0, 1 + h.cost_mod)) for h in g.hand if h.name == 'Chrono Spark')
    dp = [0] * (budget + 1)
    for cost, damage in items:
        for mana in range(budget, cost - 1, -1):
            dp[mana] = max(dp[mana], dp[mana - cost] + damage)
    simple = attacks + dp[budget] + sum(rattles) + int(g.echo_rune_active) * best_rattle
    return min(simple, _target_only_upper_bound(g))


def _aura_windfury_upper_bound(g):
    """Sound admissible bound for positional-aura + Crazed Alchemist + Windfury boards."""
    allowed = {
        'Dire Wolf Alpha', 'Flametongue Totem', 'Stormwind Champion', 'Crazed Alchemist',
        'Windfury', 'Betrayal', 'Polymorph', 'Silence', 'Ironbeak Owl', 'Arcane Shot',
        'Frostbolt', 'Fireball', 'The Coin', 'Chrono Spark', 'Inner Rage', 'Abusive Sergeant',
        'Stonetusk Boar', 'Bluegill Warrior', 'Wolfrider', 'Vilebrood Skitterer',
        'Scarlet Crusader', 'Argent Squire', "Sen'jin Shieldmasta", 'Booty Bay Bodyguard',
        'Ironfur Grizzly', 'Emperor Cobra', 'Boulderfist Ogre', 'Chillwind Yeti', 'Sheep',
        'Venom Cobra', 'Ironfur Bear', 'Elven Archer',
    }
    names = {m.name for m in g.friendly + g.enemy} | {h.name for h in g.hand}
    if (g.deck or g.enemy_health > 30 or not names <= allowed
            or set(g.secrets) - {'Freezing Trap', 'Venomstrike Trap', 'Snipe', 'Explosive Trap', 'Bear Trap', 'Ice Barrier', 'Vaporize', 'Counterspell', 'Null Ward'}):
        return float('inf')
    hand = Counter(h.name for h in g.hand)
    budget = g.mana + hand['The Coin'] + sum(max(0, 2 - max(0, 1 + h.cost_mod)) for h in g.hand if h.name == 'Chrono Spark')
    flames = sum(m.name == 'Flametongue Totem' and not m.silenced for m in g.friendly) + hand['Flametongue Totem']
    wolves = sum(m.name == 'Dire Wolf Alpha' and not m.silenced for m in g.friendly) + hand['Dire Wolf Alpha']
    storms = sum(m.name == 'Stormwind Champion' and not m.silenced for m in g.friendly) + hand['Stormwind Champion']
    max_aura = 2 * flames + wolves + storms
    has_alch = any(h.name == 'Crazed Alchemist' and max(0, 2 + h.cost_mod) <= budget for h in g.hand)
    wf_count = sum(h.name == 'Windfury' and max(0, 2 + h.cost_mod) <= budget for h in g.hand)
    has_silence = any(h.name in ('Silence', 'Ironbeak Owl') for h in g.hand)
    max_buff = 2 * hand['Inner Rage'] + 2 * hand['Abusive Sergeant']
    total = 0
    wf_bonuses = []
    for m in g.friendly:
        if m.summoned_this_turn and not m.charge:
            continue
        if m.frozen and not has_silence:
            continue
        pot = m.base_attack + max_aura + max_buff
        if has_alch:
            pot = max(pot, m.health + storms + max_aura + max_buff)
        base_rem = max(0, (2 if m.windfury else 1) - m.attacks_used)
        total += base_rem * pot
        if not m.windfury and m.attacks_used < 2:
            wf_bonuses.append(pot)
    for h in g.hand:
        c = _CARDS[h.name]
        if c.charge and max(0, c.cost + h.cost_mod) <= budget:
            pot = c.attack + max_aura + max_buff
            total += pot
            wf_bonuses.append(pot)
    if wf_count:
        wf_bonuses.sort(reverse=True)
        total += sum(wf_bonuses[:wf_count])
    for h in g.hand:
        if max(0, _CARDS[h.name].cost + h.cost_mod) <= budget:
            total += {'Fireball': 6, 'Frostbolt': 3, 'Arcane Shot': 2, 'Elven Archer': 1}.get(h.name, 0)
    if g.power_available and g.hero_power == 'Fireblast' and budget >= 2:
        total += 1
    return total


def _frothing_upper_bound(g):
    """Sound admissible bound for Frothing Berserker + Grim Patron + Pyromancer boards."""
    allowed = {
        'Frothing Berserker', 'Grim Patron', 'Wild Pyromancer', 'Argent Squire',
        'Ironfur Grizzly', "Sen'jin Shieldmasta", 'Booty Bay Bodyguard', 'Chillwind Yeti',
        'Boulderfist Ogre', 'The Coin', 'Whirlwind', 'Inner Rage', 'Chrono Spark',
        'Silence', 'Windfury', 'Soul Ledger', 'Abusive Sergeant', 'Arcane Shot', 'Frostbolt', 'Fireball',
    }
    pool = [h.name for h in g.hand] + list(g.deck)
    names = {m.name for m in g.friendly + g.enemy} | set(pool)
    if (g.enemy_health > 30 or not names <= allowed
            or set(g.secrets) - {'Counterspell', 'Null Ward', 'Ice Barrier', 'Vaporize'}
            or any(m.name == 'Wild Pyromancer' and m.divine_shield for m in g.friendly)):
        return float('inf')
    c_pool = Counter(pool)
    budget = g.mana + c_pool['The Coin'] + sum(max(0, 2 - max(0, 1 + h.cost_mod)) for h in g.hand if h.name == 'Chrono Spark') + c_pool['Chrono Spark']
    pyro_hp = sum(m.health for m in g.friendly if m.name == 'Wild Pyromancer' and not m.silenced) + 2 * c_pool['Wild Pyromancer']
    num_spells = sum(_CARDS[n].kind == 'spell' for n in pool)
    # Without healing or Divine Shield on Pyromancer, Pyromancer can trigger at most
    # pyro_hp times (and at most num_spells times), plus each Whirlwind cast is an AOE wave.
    max_aoe = c_pool['Whirlwind'] + (min(pyro_hp, num_spells) if pyro_hp else 0)
    single_pings = c_pool['Inner Rage'] + c_pool['Chrono Spark'] + c_pool['Arcane Shot'] + c_pool['Frostbolt'] + c_pool['Fireball']
    max_board = min(14, 7 + len(g.enemy))
    # Any non-frothing minion attacks could also damage up to 2 minions per combat.
    other_attacks = sum(max(0, (2 if m.windfury else 1) - m.attacks_used) for m in g.friendly if m.name != 'Frothing Berserker' and (not m.summoned_this_turn or m.charge or m.rush))
    frothing_gain = max_aoe * max_board + single_pings + 2 * other_attacks
    has_wf = c_pool['Windfury'] > 0 and budget >= 2
    max_buff = 2 * c_pool['Inner Rage'] + 2 * c_pool['Abusive Sergeant']
    total = 0
    wf_bonuses = []
    for m in g.friendly:
        if m.summoned_this_turn and not m.charge:
            continue
        pot = m.base_attack + max_buff + (frothing_gain if m.name == 'Frothing Berserker' and not m.silenced else 0)
        rem = max(0, (2 if m.windfury else 1) - m.attacks_used)
        total += rem * pot
        if not m.windfury and m.attacks_used < 2:
            wf_bonuses.append(pot)
    if has_wf:
        wf_bonuses.sort(reverse=True)
        total += sum(wf_bonuses[:c_pool['Windfury']])
    if c_pool['Soul Ledger'] and budget >= 2:
        total += (g.minions_died_this_turn + 14) * c_pool['Soul Ledger']
    total += 2 * c_pool['Arcane Shot'] + 3 * c_pool['Frostbolt'] + (6 * c_pool['Fireball'] if budget >= 4 else 0)
    return total


def _custom_combo_upper_bound(g):
    """Sound admissible bound for custom sandbox combo puzzles (Mirror Shard, Debt Collector, Echo Rune, Phase Anchor, Soul Ledger)."""
    allowed = {
        "Sorcerer's Apprentice", 'Chillwind Yeti', 'Boulderfist Ogre', 'Leper Gnome',
        'Phase Anchor', 'Chrono Spark', 'Echo Rune', 'Mirror Shard', 'Debt Collector',
        'Soul Ledger', 'Frostbolt', 'Fireball', 'Arcane Shot', 'The Coin',
    }
    names = {m.name for m in g.friendly + g.enemy} | {h.name for h in g.hand} | set(g.deck)
    if (g.enemy_health > 30 or not names <= allowed
            or set(g.secrets) - {'Explosive Runes', 'Null Ward', 'Counterspell', 'Ice Barrier', 'Vaporize', 'Spellbender'}):
        return float('inf')
    hand = Counter(h.name for h in g.hand)
    max_draws = 2 * hand['Debt Collector']
    reachable_deck = list(g.deck[:max_draws])
    pool = [h.name for h in g.hand] + reachable_deck
    c_pool = Counter(pool)
    apprentices = sum(m.name == "Sorcerer's Apprentice" and not m.silenced for m in g.friendly) + c_pool["Sorcerer's Apprentice"]
    def min_cost(name, cost_mod=0):
        c = _CARDS[name]
        disc = apprentices if c.kind == 'spell' else 0
        return max(0, c.cost + cost_mod - disc)
    budget = g.mana + c_pool['The Coin'] + sum(max(0, 2 - min_cost('Chrono Spark', h.cost_mod)) for h in g.hand if h.name == 'Chrono Spark') + 2 * reachable_deck.count('Chrono Spark')
    # Max possible Spell Damage (each Phase Anchor gives at most +2; Mirror Shard can only copy Phase Anchor if one exists or can be played).
    anchors = sum(m.name == 'Phase Anchor' and not m.silenced for m in g.friendly) + c_pool['Phase Anchor']
    max_sd = 2 * (anchors + (c_pool['Mirror Shard'] if anchors > 0 else 0))
    # Enemy fatigue damage from Debt Collector draws (at most 2 per Debt Collector).
    e_deck, e_fat, fat_dmg = g.enemy_deck_size, g.enemy_fatigue, 0
    for _ in range(2 * c_pool['Debt Collector']):
        if e_deck > 0:
            e_deck -= 1
        else:
            e_fat += 1
            fat_dmg += e_fat
    # Debt Collector bonus (+3 each).
    dc_bonus = 3 * c_pool['Debt Collector']
    # Friendly ready attackers + Mirror Shard copies (1/1 Charge, may copy Leper Gnome for +2 DR).
    attack_dmg = sum(m.base_attack * max(0, (2 if m.windfury else 1) - m.attacks_used)
                     for m in g.friendly if not m.summoned_this_turn or m.charge)
    has_leper = any(m.name == 'Leper Gnome' and not m.silenced for m in g.friendly) or c_pool['Leper Gnome'] > 0
    echoes = int(g.echo_rune_active) + c_pool['Echo Rune']
    # Without AOE, each single-target damage source (spells/power/ready attacks/mirror copies) can kill at most 1 minion.
    ready_attacks = sum(max(0, (2 if m.windfury else 1) - m.attacks_used) for m in g.friendly if not m.summoned_this_turn or m.charge or m.rush)
    dmg_actions = ready_attacks + c_pool['Mirror Shard'] + c_pool['Chrono Spark'] + c_pool['Fireball'] + c_pool['Frostbolt'] + c_pool['Arcane Shot'] + int(g.power_available and g.hero_power == 'Fireblast') + int('Explosive Runes' in g.secrets)
    lepers_possible = min(sum(m.name == 'Leper Gnome' and not m.silenced for m in g.friendly) + (c_pool['Mirror Shard'] if has_leper else 0), dmg_actions)
    mirror_count = c_pool['Mirror Shard']
    rattle_dmg = 2 * (lepers_possible + (min(echoes, lepers_possible) if has_leper else 0))
    attack_dmg += mirror_count  # 1/1 Charge copy attack
    max_deaths = g.minions_died_this_turn + min(len(g.friendly) + len(g.enemy) + sum(_CARDS[n].kind == 'minion' for n in pool) + mirror_count + int('Spellbender' in g.secrets), dmg_actions)
    # Direct spells + Fireblast via knapsack over budget!
    items = []
    for h in g.hand:
        dmg = {'Fireball': 6 + max_sd, 'Frostbolt': 3 + max_sd, 'Arcane Shot': 2 + max_sd,
               'Soul Ledger': max_deaths + max_sd}.get(h.name, 0)
        if dmg:
            items.append((min_cost(h.name, h.cost_mod), dmg))
    for n in reachable_deck:
        dmg = {'Fireball': 6 + max_sd, 'Frostbolt': 3 + max_sd, 'Arcane Shot': 2 + max_sd,
               'Soul Ledger': max_deaths + max_sd}.get(n, 0)
        if dmg:
            items.append((min_cost(n), dmg))
    if g.power_available and g.hero_power == 'Fireblast' and 'Null Ward' not in g.secrets:
        items.append((2, 1))
    dp = [0] * (budget + 1)
    for cost, dmg in items:
        if cost <= budget:
            for m in range(budget, cost - 1, -1):
                dp[m] = max(dp[m], dp[m - cost] + dmg)
    return fat_dmg + dc_bonus + attack_dmg + rattle_dmg + dp[budget]


def _combined_upper_bound(g):
    return min(_damage_upper_bound(g), _aura_windfury_upper_bound(g), _frothing_upper_bound(g), _custom_combo_upper_bound(g))


def _position_independent(worlds):
    # Include cards that can still be drawn or copied. None of the other card
    # rules inspects adjacency. Thus all insertion gaps are equivalent here.
    return all(not (_POSITION_CARDS & ({m.name for m in g.friendly + g.enemy}
                | {h.name for h in g.hand} | set(g.deck)))
               and len({m.play_order for m in g.friendly + g.enemy if _ordered_trigger(m)})
                   == sum(_ordered_trigger(m) for m in g.friendly + g.enemy) for g in worlds)


def _ordered_trigger(m):
    return not m.silenced and (m.reborn or m.name in {
        'Zombie Chow', 'Bloodmage Thalnos', 'Loot Hoarder', 'Haunted Creeper',
        'Explosive Sheep', 'Abomination', 'Sludge Belcher', 'Leper Gnome',
        'Acolyte of Pain', 'Grim Patron', 'Frothing Berserker', 'Northshire Cleric',
        'Wild Pyromancer',
    })


def _proof_state(game, positions=False):
    """Discard only information that cannot affect future engine transitions.

    History is read by fresh_id, but only its reserved entity IDs matter. Keep
    even future-numbered reservations, so this also works for arbitrary fixtures.
    Actions cannot query history in an open-loop proof. Hand ordering never
    affects costs, burn, targets or IDs; board ordering is retained unless every
    remaining card is independent of position.
    """
    ids = sorted({e['id'] for e in game.history if isinstance(e.get('id'), str)
                  and e['id'][1:].isdigit() and int(e['id'][1:]) >= game.next_id})
    # Only relative trigger order matters. Non-triggering bodies contribute no
    # ordered effect; death counts/removal still happen simultaneously.
    ranks = {order: i + 1 for i, order in enumerate(sorted({m.play_order for m in game.friendly + game.enemy if _ordered_trigger(m)}))}
    def ranked(m):
        order = ranks[m.play_order] if _ordered_trigger(m) else 0
        return m if m.play_order == order else replace(m, play_order=order)
    friendly = tuple(ranked(m) for m in game.friendly)
    enemy = tuple(ranked(m) for m in game.enemy)
    return replace(game, history=tuple({'id': id} for id in ids),
                   hand=tuple(sorted(game.hand, key=lambda h: h.id)),
                   friendly=tuple(sorted(friendly, key=lambda m: m.id)) if positions else friendly,
                   enemy=tuple(sorted(enemy, key=lambda m: m.id)) if positions else enemy,
                   next_play_order=len(ranks) + 1)


def _state_key(game):
    return tuple(getattr(game, f.name) for f in fields(Game) if f.name != 'history') + (
        tuple(e['id'] for e in game.history),)


_OPEN_LOOP_CACHE = {}
_RESOURCE_FIELDS = ('mana', 'hero_health', 'hero_armor', 'enemy_health', 'enemy_armor')
_RESOURCE_INDICES = {i for i, f in enumerate(fields(Game)) if f.name in _RESOURCE_FIELDS}


def _resource_shape(keys):
    # history is the final key component; Game.history is later than every
    # resource field, so the indices above also address the reduced key.
    return tuple(tuple(v for i, v in enumerate(key) if i not in _RESOURCE_INDICES) for key in keys)


def _open_loop_exists(worlds, node_limit=100000):
    """Exhaust shared legal sequences, merging transition-equivalent states.

    There is no depth cutoff or heuristic action pruning. Reductions use only
    equivalent insertion gaps, equivalent states and an admissible damage bound.
    Budget exhaustion raises instead of issuing a false impossibility proof.
    """
    require(type(node_limit) is int and 0 < node_limit <= 500000, 'Invalid open-loop node limit.')
    originals = tuple(worlds)
    worlds = originals
    positions = _position_independent(worlds)
    worlds = [_proof_state(g, positions) for g in worlds]
    cache_key = (tuple(_state_key(g) for g in worlds), node_limit)
    if cache_key in _OPEN_LOOP_CACHE:
        cached = _OPEN_LOOP_CACHE[cache_key]
        _open_loop_exists.last_witness = cached[2]
        return cached[:2]
    seen = set()
    transitions = {}
    moves_cache = {}
    bounds_cache = {}
    failed_resources = {}
    path = []
    witness = ()
    nodes = 0
    progress = os.environ.get('CALIBRATION_PROGRESS') == '1'
    def visit(states):
        nonlocal nodes, witness
        if any(g.outcome == 'loss' for g in states):
            return False
        keyed = {_state_key(g): g for g in states if g.outcome == 'ongoing'}
        active = list(keyed.values())
        if not active:
            witness = tuple(path)
            return True
        key = tuple(keyed)
        if key in seen:
            return False
        for k, g in keyed.items():
            if k not in bounds_cache:
                if len(bounds_cache) >= 50000:
                    bounds_cache.clear()
                bounds_cache[k] = _combined_upper_bound(g)
            if bounds_cache[k] < g.enemy_health + g.enemy_armor:
                return False
        shape = _resource_shape(key)
        resources = tuple(v for g in active for v in (g.mana, g.hero_health, g.hero_armor, -g.enemy_health, -g.enemy_armor))
        frontier = failed_resources.get(shape, ())
        # With identical minions, cards, counters and IDs, more mana/own life
        # and less enemy life cannot remove a legal winning continuation.
        # A fully searched, stronger failed state therefore proves this one
        # failed too. Minion Health is deliberately NOT ordered this way:
        # surviving a damage wave can prevent a necessary Deathrattle.
        if any(all(a >= b for a, b in zip(old, resources)) for old in frontier):
            return False
        seen.add(key)
        nodes += 1
        if progress and nodes % 10000 == 0:
            print(f'  {nodes} exhaustive states', file=sys.stderr, flush=True)
        require(nodes <= node_limit, 'Open-loop proof exceeded exhaustive search budget; no certificate issued.')
        common = None
        for g, k in zip(active, key):
            if k not in moves_cache:
                if len(moves_cache) >= 50000:
                    moves_cache.clear()
                moves_cache[k] = frozenset(legal_moves(g))
            if common is None:
                common = set(moves_cache[k])
            else:
                common.intersection_update(moves_cache[k])
        for move in sorted(common - {'end turn'}):
            if positions and ' @ ' in move and move.split(' @ ', 1)[1].split(' -> ', 1)[0] != '0':
                continue
            next_states = []
            for g, k in zip(active, key):
                tk = (k, move)
                if tk not in transitions:
                    if len(transitions) >= 50000:
                        transitions.clear()
                    transitions[tk] = _proof_state(step(g, move), positions)
                next_states.append(transitions[tk])
            path.append(move)
            if visit(next_states):
                return True
            path.pop()
        failed_resources[shape] = [old for old in frontier
                                  if not all(a >= b for a, b in zip(resources, old))] + [resources]
        return False
    result = visit(worlds), nodes
    if result[0]:
        require(_fixed_wins(originals, witness), 'Open-loop abstraction produced a spurious witness.')
    if len(_OPEN_LOOP_CACHE) >= 32:
        _OPEN_LOOP_CACHE.pop(next(iter(_OPEN_LOOP_CACHE)))
    _OPEN_LOOP_CACHE[cache_key] = (*result, witness)
    _open_loop_exists.last_witness = witness
    return result


def _declared_secrets(value):
    if isinstance(value, str):
        return {value}
    if isinstance(value, (tuple, list, set)):
        return set(value)
    return set()


def _timeline_excludes(game, secret):
    """Validate actual trigger evidence after the *current* secret was set.

    A clean spell is not evidence against Spellbender without a minion target
    and board space, nor is a pre-secret probe evidence about a later secret.
    """
    starts = [i for i, e in enumerate(game.history)
              if e['type'] == 'secret_play' and e.get('secret_id') == 'active']
    if not starts:
        return False
    for e in game.history[starts[-1] + 1:]:
        if e.get('side') != 'friendly':
            continue
        if secret == 'Counterspell' and e['type'] == 'play' and e.get('resolved') and _CARDS.get(e.get('card')):
            if _CARDS[e['card']].kind == 'spell':
                return True
        if secret == 'Spellbender' and e['type'] == 'play' and e.get('resolved') and e.get('enemy_space'):
            if 'minion' in e.get('target', '') and _CARDS.get(e.get('card')) and _CARDS[e['card']].kind == 'spell':
                return True
        if secret == 'Null Ward' and e['type'] == 'power' and e.get('resolved'):
            return True
        if secret in ('Freezing Trap', 'Vaporize', 'Ice Barrier', 'Venomstrike Trap', 'Explosive Trap', 'Bear Trap') and e['type'] == 'attack' and e.get('completed'):
            if secret == 'Freezing Trap' or secret == 'Venomstrike Trap' and e.get('target') == 'enemy minion' and e.get('enemy_space'):
                return True
            if secret in ('Vaporize', 'Ice Barrier', 'Explosive Trap', 'Bear Trap') and e.get('target') == 'enemy hero':
                return True
        if secret in ('Snipe', 'Explosive Runes', 'Mirror Entity') and e['type'] == 'play' and e.get('survived'):
            if _CARDS.get(e.get('card')) and _CARDS[e['card']].kind == 'minion' and (secret != 'Mirror Entity' or e.get('enemy_space')):
                return True
    return False


def _history_controls(puzzle, worlds, controls):
    extras = controls.get('history_blind_counterexample', controls.get('no_history_trap_worlds', ()))
    if isinstance(extras, Game):
        extras = (extras,)
    require(bool(extras), 'History-required puzzle lacks a counterexample.')
    stripped = [replace(g, history=tuple(e for e in g.history if e.get('turn', g.turn) >= g.turn)) for g in worlds]
    timeline = _declared_secrets(controls.get('timeline_excluded_secret'))
    require(all(s in _CARDS and _CARDS[s].kind == 'secret' for s in timeline), 'Invalid timeline secret declaration.')
    require(all(_timeline_excludes(g, s) and s not in g.secrets for g in worlds for s in timeline), 'Timeline does not exclude declared secret.')
    swap = controls.get('play_order_swap')
    if swap:
        require(isinstance(swap, (tuple, list)) and len(swap) == 2 and swap[0] != swap[1], 'Invalid play-order swap declaration.')
        for g in worlds:
            minions = {m.id: m for m in g.friendly + g.enemy}
            entries = [e['id'] for e in g.history if e['type'] in ('play', 'summon') and e.get('id') in swap]
            require(len(entries) == 2 and set(entries) == set(swap) and all(id in minions for id in swap), 'Missing chronological play-order evidence.')
            require(minions[entries[0]].play_order < minions[entries[1]].play_order, 'Play order contradicts history.')
    failures, kinds = 0, Counter()
    for extra in extras:
        require(isinstance(extra, Game), 'Invalid history counterexample.')
        extra_stripped = replace(extra, history=tuple(e for e in extra.history if e.get('turn', extra.turn) >= extra.turn))
        matches = [g for g, stripped_game in zip(worlds, stripped)
                   if public_observation(extra_stripped) == public_observation(stripped_game)]
        require(bool(matches), 'History counterexample differs in non-history public information.')
        require(set(extra.secrets) <= set(extra.secret_pool), 'Counterexample secret outside public pool.')
        # Prefer a base with the same secret/deck when testing a different
        # hidden dimension, rather than conflating multiple exclusions.
        base = min(matches, key=lambda g: (g.secrets != extra.secrets) + (g.deck != extra.deck))
        evidence = False
        if extra.secrets != base.secrets:
            excluded = controls.get('history_excluded_secret')
            old_supply = controls.get('one_copy_secret_supply') and excluded in extra.secrets
            if old_supply:
                require(all(any(e.get('type') == 'secret' and e.get('card') == excluded and e.get('turn', g.turn) < g.turn for e in g.history)
                            and excluded not in g.secrets for g in worlds), 'History does not exclude counterexample.')
                kinds['one_copy_secret_supply'] += 1
                evidence = True
            elif timeline and set(extra.secrets) - set(base.secrets) and set(extra.secrets) - set(base.secrets) <= timeline:
                kinds['timeline_excluded_secret'] += 1
                evidence = True
            require(evidence, 'Missing history exclusion evidence.')
        base_orders = {m.id: m.play_order for m in base.friendly + base.enemy}
        extra_orders = {m.id: m.play_order for m in extra.friendly + extra.enemy}
        if extra_orders != base_orders:
            require(bool(swap), 'Undeclared play-order counterexample.')
            expected = dict(base_orders)
            expected[swap[0]], expected[swap[1]] = expected[swap[1]], expected[swap[0]]
            require(extra_orders == expected, 'Counterexample is not the declared play-order swap.')
            kinds['play_order_swap'] += 1
            evidence = True
        if Counter(extra.deck) != Counter(base.deck):
            require(controls.get('deck_accounting_counterexample'), 'Undeclared deck-accounting counterexample.')
            require(extra.starting_deck is not None and not (Counter(extra.deck) - Counter(extra.starting_deck)), 'Counterexample deck is outside starting deck supply.')
            require(Counter(extra.deck) != Counter(base.deck), 'Deck counterexample only permutes the known remainder.')
            kinds['deck_accounting_counterexample'] += 1
            evidence = True
        require(evidence, 'Counterexample has no declared hidden difference.')
        counterfactual = replace(extra, history=base.history)
        final, _, _ = run_policy(puzzle, counterfactual)
        failures += final.outcome != 'win'
    require(failures > 0, 'Reference solves all history-excluded worlds; history necessity unproven.')
    # Silencing the older Hoarder makes a physical order swap harmless. The
    # separate evidence test must still show that swapping the *history* changes
    # the policy's decision and breaks its execution on the genuine board.
    sensitivity = None
    if swap:
        g = worlds[0]
        indices = [i for i, e in enumerate(g.history) if e['type'] in ('play', 'summon') and e.get('id') in swap]
        history = list(g.history)
        a, b = indices
        history[a], history[b] = dict(history[b], turn=history[a]['turn']), dict(history[a], turn=history[b]['turn'])
        final, wrong, _ = run_policy(puzzle, replace(g, history=tuple(history)))
        _, correct, _ = run_policy(puzzle, g)
        sensitivity = final.outcome != 'win' and wrong != correct
        require(sensitivity, 'Policy is insensitive to chronological play-order evidence.')
    require(not timeline or kinds['timeline_excluded_secret'], 'Unused timeline exclusion declaration.')
    require(not swap or kinds['play_order_swap'], 'Unused play-order swap declaration.')
    require(not controls.get('deck_accounting_counterexample') or kinds['deck_accounting_counterexample'], 'Unused deck-accounting declaration.')
    result = {'passed': True, 'counterexamples': len(extras), 'reference_failures': failures,
              'evidence': dict(sorted(kinds.items()))}
    if sensitivity is not None:
        result['play_order_history_sensitive'] = sensitivity
    return result


def _history_groups(worlds):
    """Only prior turns may differ across HX groups. Check each group independently."""
    groups = {}
    public = set()
    for g in worlds:
        turns = [e['turn'] for e in g.history]
        require(turns and turns == sorted(turns) and turns[-1] <= g.turn, 'Invalid history timeline.')
        events = Counter(e['type'] for e in g.history)
        require(events['secret_play'] - events['secret'] == len(g.secrets), 'Invalid active secret count.')
        prior = tuple(e for e in g.history if e['turn'] < g.turn)
        groups.setdefault(canonical(prior), []).append(g)
        masked = replace(g, history=g.history[len(prior):])
        public.add(canonical(public_observation(masked)))
    require(len(public) == 1, 'Observations differ outside previous turns.')
    require(len(groups) > 1, 'Expected multiple public histories.')
    for group in groups.values():
        first = group[0]
        require(all(replace(g, deck=first.deck, secrets=first.secrets) == first for g in group),
                'Unexpected hidden variation within one history.')
        require({(g.deck, g.secrets) for g in group} == compatible_orders(first),
                'Missing or incompatible hidden order.')
    return list(groups.values())


def verify_puzzle(pid):
    p = get_puzzle(pid)
    worlds = [make_game(pid, b) for b in branch_ids(pid)]
    groups = _history_groups(worlds) if pid in HISTORY_IDS else [worlds]
    for group in groups:
        verify_initial(p, group)
    decisions = {}
    traces = []
    forks = {}
    for g in worlds:
        final, trace, observations = run_policy(p, g, decisions)
        require(final.outcome == 'win', f'{pid}: reference policy failed.')
        traces.append(trace)
        prefix = ()
        for obs, move in zip(observations, trace):
            forks.setdefault(prefix, set()).add(obs)
            prefix += (move,)
    controls = p.negative_controls
    results = {}
    if pid in HISTORY_IDS:
        value = blind_value(groups)
        require(value < 1, 'An adaptive strategy wins without previous turns.')
        results['history_required'] = {'passed': True, 'histories': len(groups), 'blind_win': str(value)}
    elif callable(controls):
        results = controls(p, worlds)
        require(isinstance(results, dict) and bool(results) and all(v is True or isinstance(v, dict) and v.get('passed') is True for v in results.values()), 'Negative controls hook failed.')
    else:
        if controls.get('history_required'):
            results['history_required'] = _history_controls(p, worlds, controls)
        if controls.get('adaptive_required') and len(worlds) > 1:
            require(all(not _fixed_wins(worlds, trace) for trace in traces), 'An individual reference trace wins every world.')
            exists, nodes = _open_loop_exists(worlds, controls.get('open_loop_node_limit', 100000))
            require(not exists, f'A fixed open-loop sequence wins every world: {_open_loop_exists.last_witness!r}')
            results['adaptive_required'] = {'passed': True, 'exhaustive_nodes': nodes}
    return {'passed': True, 'world_count': len(worlds), 'public_fork_count': sum(len(v) > 1 for v in forks.values()),
            'min_reference_steps': min(map(len, traces)), 'max_reference_steps': max(map(len, traces)),
            'reference_trace_lengths': dict(zip(branch_ids(pid), map(len, traces))),
            'root_legal_move_count': len(legal_moves(worlds[0])), 'negative_controls': results}


def verify_all(puzzle_ids=None):
    if puzzle_ids is None:
        puzzle_ids = PUZZLE_IDS
    results = {}
    for pid in puzzle_ids:
        if os.environ.get('CALIBRATION_PROGRESS') == '1':
            print(f'Verifying {pid}', file=sys.stderr, flush=True)
        try:
            results[pid] = verify_puzzle(pid)
        except Exception as exc:
            results[pid] = {'passed': False, 'error': str(exc)}
    return {'passed': all(p['passed'] for p in results.values()), 'puzzles': results}


def main(argv=()):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--history', action='store_true', help='Verify just the optional HX suite.')
    args = parser.parse_args(argv)
    certificate = verify_all(HISTORY_IDS if args.history else PUZZLE_IDS)
    print(json.dumps(certificate, indent=2, sort_keys=True))
    return 0 if certificate['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
