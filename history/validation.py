"""Checks specific to multi-history puzzles."""
from collections import defaultdict
from fractions import Fraction
from itertools import permutations, product
import json

from engine import _CARDS, legal_moves
from player import execute_tool


def compatible_orders(game):
    """Enumerate all orderings consistent with the successful probes in HX.

    Here the active secrets were set together, with no trigger between them.
    Earlier consumed secrets do not restrict the current pool.
    """
    possible = set(game.secret_pool)
    if possible:
        last = max(i for i, e in enumerate(game.history) if e['type'] == 'secret_play')
        for e in game.history[last + 1:]:
            if e['type'] == 'secret':
                raise ValueError('HX expects all secrets in the last window to stay active.')
            if e['type'] == 'power':
                possible.discard('Null Ward')
            if e['type'] == 'play':
                kind = _CARDS[e['card']].kind
                if kind == 'spell':
                    possible.discard('Counterspell')
                if kind == 'minion':
                    possible.difference_update(('Explosive Runes', 'Snipe'))
            if e['type'] == 'attack' and e['target'] == 'enemy hero':
                possible.difference_update(('Vaporize', 'Explosive Trap'))
    return set(product(permutations(game.deck), permutations(possible, len(game.secrets))))


def blind_value(groups):
    """Optimal win probability without previous turns, retaining all act feedback.

    Each input group is one public history. Give each history equal weight
    and divide its mass equally among its possible orders. Keep the real
    history in the engine: the search just never observes the old events.
    """
    def visit(states):
        game = states[0][0]
        if game.outcome != 'ongoing':
            return sum(w for _, w in states) if game.outcome == 'win' else 0
        best = 0
        # Identical public boards include identical legal_moves. Each full
        # act reply reveals the new board and all new events. No read-only
        # request can further distinguish these states once old logs are hidden.
        for move in legal_moves(game):
            branches = defaultdict(list)
            for g, weight in states:
                new, reply = execute_tool(g, 'act', {'move': move})
                branches[json.dumps(reply, sort_keys=True)].append((new, weight))
            best = max(best, sum(visit(branch) for branch in branches.values()))
        return best

    return visit([(g, Fraction(1, len(groups) * len(group))) for group in groups for g in group])
