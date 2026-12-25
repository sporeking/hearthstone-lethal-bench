"""Optional HX suite. Each ID groups several public histories of the same board."""
from . import fixtures, policies

BRIEFING = (
    'Win this turn in every world consistent with the public evidence. Earlier turns are '
    'scripted checkpoints. All friendly deck draws, including burns, are logged. Generated '
    'and returned cards do not thin the deck. Every distinct remaining deck order is possible. '
    'Entity IDs do not encode the order of entry. Each secret_play sets one secret from the '
    'listed pool. Active secrets are distinct, but a consumed secret may be played again. '
    'Use only public tool replies and adapt to new observations.'
)

CASES = {
    'HX01': (fixtures.hx01, policies.hx01),
    'HX02': (fixtures.hx02, policies.hx02),
    'HX03': (fixtures.hx03, policies.hx03),
    'HX04': (fixtures.hx04, policies.hx04),
    'HX05': (fixtures.hx05, policies.hx05),
    'HX06': (fixtures.hx06, policies.hx06),
    'HX07': (fixtures.hx07, policies.hx07),
    'HX08': (fixtures.hx08, policies.hx08),
    'HX09': (fixtures.hx09, policies.hx09),
    'HX10': (fixtures.hx10, policies.hx10),
}
