"""Public winning strategies. Inputs are board() and read-only tool replies."""
from collections import Counter


def play(obs, card, suffix=''):
    return next(m for m in obs['legal_moves']
                if m.startswith('play ') and m.endswith(' ' + card + suffix))


def entity(obs, name):
    return next(m['id'] for m in obs['friendly'] if m['name'] == name)


def attack(obs, name):
    return f'attack {entity(obs, name)} -> enemy hero'


def hand(obs):
    return Counter(h['name'] for h in obs['hand'])


def events(helper):
    return helper('view_history', {})['events']


def probes(helper):
    history = events(helper)
    last = max(i for i, e in enumerate(history) if e['type'] == 'secret_play')
    return history[last + 1:]


def remaining(helper):
    start = Counter(helper('view_decklist', {})['starting_deck'])
    return start - Counter(e['card'] for e in events(helper) if e['type'] == 'draw'
                           and e['side'] == 'friendly' and e['from_deck'])


def earliest(helper, *names):
    return next(e['id'] for e in events(helper) if e['type'] == 'summon' and e['card'] in names)


def hx01(obs, helper):
    if not obs['mana']:
        return attack(obs, 'Bluegill Warrior')
    # Reuse the last channel that succeeded after the secret was placed.
    last = next(e for e in reversed(probes(helper)) if e['type'] in ('play', 'power'))
    if last['type'] == 'power':
        return 'power -> enemy hero'
    if last['card'] == 'Circle of Healing':
        return play(obs, 'Frostbolt', ' -> enemy hero')
    return play(obs, 'Bluegill Warrior', ' @ 0')


def hx02(obs, helper):
    cards = hand(obs)
    if obs['deck_size'] == 2:
        if any(e['type'] == 'power' for e in probes(helper)):
            return 'power'
        return play(obs, 'Defile')
    for charger in ('Bluegill Warrior', 'Stonetusk Boar'):
        if cards[charger]:
            return play(obs, charger, ' @ 0')
    if any(m['name'] == 'Bluegill Warrior' for m in obs['friendly']):
        return attack(obs, 'Bluegill Warrior')
    if cards['Abusive Sergeant']:
        return play(obs, 'Abusive Sergeant', ' @ 0 -> ' + entity(obs, 'Stonetusk Boar'))
    return attack(obs, 'Stonetusk Boar')


def hx03(obs, helper):
    if obs['deck_size'] == 2:
        if not remaining(helper)['Frostbolt']:
            return 'power'
        return play(obs, 'Debt Collector', ' @ 0')
    return play(obs, 'Frostbolt' if obs['power_available'] else 'Fireball', ' -> enemy hero')


def hx04(obs, helper):
    if not obs['friendly']:
        support = 'Kobold Geomancer' if remaining(helper)['Arcane Shot'] else 'Flametongue Totem'
        return play(obs, support, ' @ 0')
    if obs['power_available']:
        return 'power'
    if hand(obs)['Arcane Shot']:
        return play(obs, 'Arcane Shot', ' -> enemy hero')
    if hand(obs)['Stonetusk Boar']:
        return play(obs, 'Stonetusk Boar', ' @ 0')
    return attack(obs, 'Stonetusk Boar')


def hx05(obs, helper):
    if obs['deck_size']:
        if remaining(helper)['Stonetusk Boar']:
            return 'power -> ' + entity(obs, 'Acolyte of Pain')
        return play(obs, 'Whirlwind')
    charger = 'Bluegill Warrior' if obs['power_available'] else 'Stonetusk Boar'
    if hand(obs)[charger]:
        return play(obs, charger, ' @ 0' if obs['power_available'] else ' @ 1')
    return attack(obs, charger)


def hx06(obs, helper):
    if hand(obs)['Shadowstep']:
        first = earliest(helper, 'Explosive Sheep', 'Abomination')
        return play(obs, 'Shadowstep', ' -> ' + first)
    return play(obs, 'Whirlwind')


def hx07(obs, helper):
    if obs['power_available']:
        return 'power'
    cards = hand(obs)
    if cards['Fireball']:
        return play(obs, 'Fireball', ' -> enemy hero')
    if cards['Echo Rune']:
        return play(obs, 'Echo Rune')
    if cards['Silence']:
        return play(obs, 'Silence', ' -> ' + earliest(helper, 'Explosive Sheep'))
    return play(obs, 'Whirlwind')


def hx08(obs, helper):
    if any(e['type'] == 'attack' and e['target'] == 'enemy hero' for e in probes(helper)):
        if hand(obs)['Windfury']:
            return play(obs, 'Windfury', ' -> ' + entity(obs, 'Chillwind Yeti'))
        return attack(obs, 'Chillwind Yeti')
    if hand(obs)['Phase Anchor']:
        return play(obs, 'Phase Anchor', ' @ 1')
    return play(obs, 'Arcane Shot', ' -> enemy hero')


def hx09(obs, helper):
    evidence = probes(helper)
    if obs['mana'] == 3 and any(e.get('card') == 'Ironfur Grizzly' for e in evidence):
        return play(obs, 'Stonetusk Boar', ' @ 0')
    if any(m['name'] == 'Stonetusk Boar' for m in obs['friendly']):
        return attack(obs, 'Stonetusk Boar')
    bear = attack(obs, 'Ironfur Grizzly')
    if bear in obs['legal_moves']:
        return bear
    if any(e['type'] == 'power' for e in evidence):
        return 'power -> enemy hero'
    return play(obs, 'Soul Ledger')


def hx10(obs, helper):
    cards = hand(obs)
    if cards['Echo Rune']:
        return play(obs, 'Echo Rune')
    if cards['Whirlwind']:
        rest = remaining(helper)
        # Either draw all three for four damage, or double the Gnome and draw one.
        combo = rest['Arcane Shot'] == 2 or (rest['Shadowstep'] and rest['Bluegill Warrior'])
        if not combo and cards['Silence']:
            return play(obs, 'Silence', ' -> ' + earliest(helper, 'Loot Hoarder'))
        return play(obs, 'Whirlwind')
    if obs['mana'] and cards['Arcane Shot'] and (obs['enemy_health'] <= 2 or cards['Arcane Shot'] == 2):
        return play(obs, 'Arcane Shot', ' -> enemy hero')
    if cards['Bluegill Warrior']:
        return play(obs, 'Bluegill Warrior', ' @ 0')
    if obs['friendly']:
        move = attack(obs, 'Bluegill Warrior')
        if move in obs['legal_moves']:
            return move
        return play(obs, 'Shadowstep', ' -> ' + entity(obs, 'Bluegill Warrior'))
    return play(obs, 'Frostbolt', ' -> enemy hero')
