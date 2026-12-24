"""One scripted checkpoint per public history, expanded over the unseen orders.

The sandbox has no turn loop. Script mana resets, opponent actions and grants
here. Friendly plays, attacks, draws and burns all use engine resolution.
"""
from collections import Counter
from dataclasses import replace
from itertools import permutations, product

from engine import Game, HandCard, _Resolution, step

BOAR = 'Stonetusk Boar'
FISH = 'Bluegill Warrior'
SHOT = 'Arcane Shot'
YETI = 'Chillwind Yeti'
BEAR = 'Ironfur Grizzly'
CIRCLE = 'Circle of Healing'


class Setup:
    def __init__(self, deck, power, hp, target, pool=()):
        self.game = Game(mana=1, hero_power=power, hero_health=hp, enemy_health=target,
                         enemy_deck_size=8, next_id=20, deck=deck,
                         starting_deck=tuple(sorted(deck)), secret_pool=pool)

    def turn(self, turn, mana=None):
        g = self.game
        if turn <= g.turn or g.outcome != 'ongoing':
            raise ValueError('Invalid turn checkpoint.')
        ready = tuple(replace(m, attacks_used=0, summoned_this_turn=False) for m in g.friendly)
        self.game = replace(g, turn=turn, mana=min(10, turn) if mana is None else mana,
                            power_available=True, minions_died_this_turn=0,
                            echo_rune_active=False, friendly=ready)

    def draw(self, count=1):
        r = _Resolution(self.game)
        r.draw('friendly', count)
        self.game = r.finish()

    def deal(self, count):
        """Start with four cards, then take one draw at each checkpoint."""
        self.draw(4)
        for turn in range(2, count - 2):
            self.turn(turn)
            self.draw()

    def grant(self, card):
        r = _Resolution(self.game)
        r.hand.append(HandCard(r.fresh_id('h'), card))
        r.event('generate', f'friendly generates {card}.', side='friendly',
                from_deck=False, card=card)
        self.game = r.finish()

    def arm(self, *secrets):
        r = _Resolution(self.game)
        for secret in secrets:
            if secret in r.secrets or secret not in r.secret_pool:
                raise ValueError('Invalid secret placement.')
            r.secrets.append(secret)
            r.event('secret_play', 'Enemy sets one secret.', side='enemy')
        self.game = r.finish()

    def act(self, move):
        self.game = step(self.game, move)

    def play(self, name, suffix=''):
        card = next(c for c in self.game.hand if c.name == name)
        self.act(f'play {card.id} {name}{suffix}')

    def find(self, name):
        return next(m.id for m in self.game.friendly if m.name == name)

    def attack_face(self):
        for m in self.game.friendly:
            if not m.frozen:
                self.act(f'attack {m.id} -> enemy hero')

    def exhaust_yeti(self, turn):
        r = _Resolution(self.game)
        enemy = r.summon('Sheep', 'enemy')
        self.game = r.finish()
        self.turn(turn, 3)
        self.act(f'attack {self.find(YETI)} -> {enemy}')

    def label_positions(self, *ids):
        # Remap summons before any of them are targeted. IDs must not encode
        # which of two identical-looking boards was built in reverse order.
        names = {m.id: label for m, label in zip(self.game.friendly, ids, strict=True)}
        history = tuple(dict(e, id=names[e['id']]) if e.get('id') in names else e
                        for e in self.game.history)
        friendly = tuple(replace(m, id=names[m.id]) for m in self.game.friendly)
        self.game = replace(self.game, history=history, friendly=friendly)

    def trio(self, outside, left_first):
        self.play(outside, ' @ 0')
        self.play('Leper Gnome', ' @ 1' if left_first else ' @ 0')
        self.play(outside, ' @ 2' if left_first else ' @ 0')
        self.label_positions('f1', 'f2', 'f3')


def hx01():
    pool = ('Counterspell', 'Null Ward', 'Explosive Runes')
    # Only the first probe comes before the secret. The other two succeed.
    for secret, sequence in zip(pool, ('SPM', 'PMS', 'MSP')):
        s = Setup((CIRCLE, BOAR, FISH, 'Frostbolt'), 'Fireblast', 12, 3, pool)
        s.draw(4)
        for turn, probe in zip((3, 5, 7), sequence):
            if turn == 5:
                s.turn(4)
                s.arm(secret)
            s.turn(turn)
            if probe == 'P':
                s.act('power -> enemy hero')
            elif probe == 'S':
                s.play(CIRCLE)
            else:
                s.play(BOAR, ' @ 0')
        s.turn(8, 2)
        s.attack_face()
        yield s.game


def hx02():
    pool = ('Counterspell', 'Null Ward')
    deck = (CIRCLE, 'Abusive Sergeant', 'Loot Hoarder', 'Arcane Explosion', 'Defile', BOAR, FISH)
    for secret in pool:
        s = Setup(deck, 'Life Tap', 12, 2, pool)
        s.draw(4)
        s.turn(2)
        s.arm('Counterspell')
        s.turn(3)
        s.play('Arcane Explosion')
        for turn in (4, 5, 6):
            s.turn(turn)
            if turn == 5:
                s.arm(secret)
            elif (turn == 4) == (secret == 'Null Ward'):
                s.act('power')
            else:
                s.play(CIRCLE)
        s.turn(8, 6)
        s.play('Loot Hoarder', ' @ 0')
        yield s.game


def hx03():
    spells = ('Fireball', 'Frostbolt')
    for early, late in product(spells, repeat=2):
        rest = Counter(spells * 2) - Counter((early, late))
        s = Setup(('Debt Collector', early, late, *rest.elements()), 'Life Tap', 3, 23)
        s.draw()
        for turn, drawn in ((6, early), (9, late)):
            s.turn(turn)
            for card in spells:
                if card == drawn:
                    s.draw()
                else:
                    s.grant(card)
            for card in spells:
                s.play(card, ' -> enemy hero')
        s.turn(10, 6)
        yield s.game


def hx04():
    hand = ('Kobold Geomancer', 'Flametongue Totem', 'Polymorph', YETI, 'Frost Nova',
            'Bone Wraith', 'Frost Nova', 'Polymorph', YETI, 'Bone Wraith')
    for burned, last in ((SHOT, BOAR), (BOAR, SHOT)):
        s = Setup((*hand, burned, last), 'Life Tap', 4, 3)
        s.deal(10)
        s.turn(8)
        s.draw()
        s.turn(9, 5)
        yield s.game


def hx05():
    for bounced, extra in ((BOAR, FISH), (FISH, BOAR)):
        deck = (BOAR, FISH, 'Shadowstep', 'Whirlwind', extra, 'Acolyte of Pain',
                'Dire Wolf Alpha', 'Whirlwind', bounced)
        s = Setup(deck, 'Fireblast', 8, 6)
        s.deal(5)
        s.turn(7)
        for card in (FISH, BOAR):
            s.play(card, ' @ 0')
            if card == bounced:
                s.play('Shadowstep', ' -> ' + s.find(card))
            s.play(card, ' @ 0')
        s.play('Whirlwind')
        s.turn(8)
        s.draw(3)
        s.play('Acolyte of Pain', ' @ 0')
        s.play('Dire Wolf Alpha', ' @ 1')
        s.act('power -> ' + s.find('Dire Wolf Alpha'))
        s.turn(9, 3)
        s.attack_face()
        yield s.game


def hx06():
    sheep, abom, chow, priest = 'Explosive Sheep', 'Abomination', 'Zombie Chow', 'Auchenai Soulpriest'
    deck = (priest, sheep, chow, abom, SHOT, SHOT, 'Frostbolt', 'Shadowstep', 'Whirlwind')
    for first, last in ((sheep, abom), (abom, sheep)):
        s = Setup(deck, 'Fireblast', 7, 11)
        s.deal(len(deck))
        s.turn(7)
        s.play(priest, ' @ 0')
        s.turn(8)
        s.play(first, ' @ 0')
        s.play(chow, ' @ 1' if first == sheep else ' @ 0')
        s.play(last, ' @ 2' if first == sheep else ' @ 0')
        s.label_positions('f8', 'f3', 'f1', 'f6')
        s.turn(9)
        for target in (chow, priest):
            s.play(SHOT, ' -> ' + s.find(target))
        s.play('Frostbolt', ' -> ' + s.find(abom))
        s.turn(10, 1)
        s.attack_face()
        yield s.game


def hx07():
    deck = ('Echo Rune', 'Whirlwind', 'Explosive Sheep', 'Leper Gnome',
            'Explosive Sheep', 'Silence', 'Fireball')
    for left_first in (True, False):
        s = Setup(deck, 'Life Tap', 10, 8)
        s.draw(4)
        s.turn(3)
        s.draw()
        s.turn(5)
        s.trio('Explosive Sheep', left_first)
        s.turn(6)
        s.attack_face()
        yield s.game


def hx08():
    pool = ('Explosive Trap', 'Snipe')
    for secret in pool:
        s = Setup((YETI, BOAR, 'Phase Anchor', 'Windfury', SHOT), 'Lesser Heal', 2, 8, pool)
        s.deal(5)
        s.turn(4)
        s.play(YETI, ' @ 0')
        for turn in (5, 6, 7):
            s.turn(turn)
            if turn == 6:
                s.arm(secret)
            elif (turn == 5) == (secret == 'Snipe'):
                s.play(BOAR, ' @ 1')
            else:
                s.act(f'attack {s.find(YETI)} -> enemy hero')
        s.exhaust_yeti(8)
        yield s.game


def hx09():
    pool = ('Counterspell', 'Null Ward', 'Vaporize', 'Explosive Runes')
    for ability, unit in product(pool[:2], pool[2:]):
        s = Setup((YETI, BEAR, CIRCLE, BOAR, 'Soul Ledger'), 'Fireblast', 4, 9, pool)
        s.deal(5)
        s.turn(4)
        s.play(YETI, ' @ 0')
        for turn in (5, 6, 7, 8, 9):
            s.turn(turn)
            if turn == 7:
                s.arm(ability, unit)
            elif turn in (5, 8):
                if (turn == 5) == (ability == 'Counterspell'):
                    s.play(CIRCLE)
                else:
                    s.act('power -> enemy hero')
            elif (turn == 6) == (unit == 'Vaporize'):
                s.act(f'attack {s.find(YETI)} -> enemy hero')
            else:
                s.play(BEAR, ' @ 1')
        s.exhaust_yeti(10)
        yield s.game


def hx10():
    starter = ('Echo Rune', 'Whirlwind', 'Silence', 'Loot Hoarder', 'Leper Gnome',
               'Loot Hoarder', 'Frost Nova', 'Frost Nova', 'Arcane Explosion', 'Arcane Explosion')
    cards = {'A': SHOT, 'B': 'Frostbolt', 'F': 'Fireball', 'G': FISH, 'S': 'Shadowstep'}
    burns = ('AFS', 'ASF', 'SAF', 'AFB', 'BAF', 'AAF', 'BGS', 'GFS')
    for code, left_first in product(burns, (True, False)):
        burned = tuple(cards[c] for c in code)
        rest = Counter((SHOT, *cards.values())) - Counter(burned)
        s = Setup((*starter, *burned, *rest.elements()), 'Lesser Heal', 10, 12)
        s.deal(13)  # The hand fills on turn 7. Draws on turns 8–10 burn.
        for name in ('Frost Nova', 'Arcane Explosion') * 2:
            s.play(name)
        s.turn(11)
        s.trio('Loot Hoarder', left_first)
        s.turn(12, 4)
        s.attack_face()
        yield s.game


def worlds(checkpoints):
    """Keep handout order, then enumerate distinct hidden orders deterministically."""
    for game in checkpoints:
        for deck in sorted(set(permutations(game.deck))):
            for secrets in sorted(set(permutations(game.secrets))):
                yield replace(game, deck=deck, secrets=secrets)
