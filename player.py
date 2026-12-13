"""Public tools and a small interactive JSON tool console."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
import json

from engine import Game, IllegalMove, RULES, _CARDS, board, step


def _schema(name, description, properties=None, required=()):
    return {'type': 'function', 'function': {'name': name, 'description': description,
            'parameters': {'type': 'object', 'properties': properties or {},
                           'required': list(required), 'additionalProperties': False}}}


TOOLS = [
    _schema('view_board', 'Inspect the public board, hand, resources and exact legal_moves.'),
    _schema('view_history', 'Inspect public match history, including pre-game evidence and public draws.',
            {'turn': {'type': 'integer'}, 'query': {'type': 'string'}, 'offset': {'type': 'integer', 'minimum': 0}, 'limit': {'type': 'integer', 'minimum': 0}}),
    _schema('card_info', 'Read exact rules and stats for ONE named card.', {'name': {'type': 'string'}}, ('name',)),
    _schema('search_cards', 'Find up to 25 compact catalog entries; use card_info for exact rules.',
            {'query': {'type': 'string'}, 'kind': {'type': 'string', 'enum': ['minion', 'spell', 'secret', 'hero_power']},
             'secret_class': {'type': 'string'}, 'custom_only': {'type': 'boolean'}}),
    _schema('view_decklist', 'Inspect starting deck counts and possible enemy secrets. Deduce remaining cards using history.'),
    _schema('view_rules', 'List rule topics, or read one exact rule topic.', {'topic': {'type': 'string'}}),
    _schema('act', 'Execute exactly ONE final move, copied exactly from legal_moves.', {'move': {'type': 'string'}}, ('move',)),
]
TOOL_SCHEMAS = TOOLS
READ_ONLY_TOOLS = tuple(t['function']['name'] for t in TOOLS if t['function']['name'] != 'act')


_MISSING = object()


class ToolError(ValueError):
    pass


def _validate(name, args):
    schema = next((t['function']['parameters'] for t in TOOLS if t['function']['name'] == name), None)
    if schema is None:
        raise ToolError('Unknown tool.')
    if not isinstance(args, dict):
        raise ToolError('Arguments must be a JSON object.')
    if set(args) - set(schema['properties']):
        raise ToolError('Unexpected argument.')
    if any(k not in args for k in schema['required']):
        raise ToolError('Missing required argument.')
    for key, value in args.items():
        spec = schema['properties'][key]
        expected = {'string': str, 'integer': int, 'boolean': bool}[spec['type']]
        if type(value) is not expected:
            raise ToolError(f'{key} has the wrong type.')
        if 'minimum' in spec and value < spec['minimum']:
            raise ToolError(f'{key} must be nonnegative.')
        if 'enum' in spec and value not in spec['enum']:
            raise ToolError(f'Invalid {key}.')


def execute_tool(game: Game, name: str, arguments=_MISSING) -> tuple[Game, object]:
    args = {} if arguments is _MISSING else arguments
    _validate(name, args)
    if name == 'view_board':
        result = board(game)
    elif name == 'view_history':
        events = list(game.history)
        if 'turn' in args:
            events = [e for e in events if e.get('turn') == args['turn']]
        if args.get('query'):
            events = [e for e in events if args['query'].casefold() in json.dumps(e, ensure_ascii=False).casefold()]
        total = len(events)
        offset = args.get('offset', 0)
        events = events[offset:offset + args.get('limit', 100)]
        result = {'total': total, 'returned': len(events), 'events': events}
    elif name == 'card_info':
        if args['name'] not in _CARDS:
            raise ToolError('Unknown card name.')
        result = {'name': args['name'], **asdict(_CARDS[args['name']])}
    elif name == 'search_cards':
        result = []
        for name_, c in sorted(_CARDS.items()):
            if args.get('query', '').casefold() not in (name_ + ' ' + c.text).casefold():
                continue
            if args.get('kind') and c.kind != args['kind']:
                continue
            if args.get('secret_class') and c.secret_class != args['secret_class']:
                continue
            if args.get('custom_only') and not c.custom:
                continue
            result.append({'name': name_, 'cost': c.cost, 'kind': c.kind, 'custom': c.custom})
        result = result[:25]
    elif name == 'view_decklist':
        result = {'starting_deck': dict(Counter(game.starting_deck)) if game.starting_deck is not None else None,
                  'enemy_secret_pool': list(game.secret_pool),
                  'note': 'Deduce remaining cards from starting_deck minus public friendly deck draws (including burns) in view_history. Deck order and active secret identities are hidden.'}
    elif name == 'view_rules':
        topic = args.get('topic')
        if topic:
            if topic not in RULES:
                raise ToolError('Unknown rules topic.')
            result = {'topic': topic, 'text': RULES[topic]}
        else:
            result = {k: v.split('. ', 1)[0] + '.' for k, v in RULES.items()}
    else:
        try:
            next_game = step(game, args['move'])
        except IllegalMove as exc:
            raise ToolError(str(exc)) from None
        return next_game, {'events': list(next_game.history[len(game.history):]), 'board': board(next_game)}
    return game, result


def safe_execute_tool(game, name, arguments=_MISSING):
    try:
        return execute_tool(game, name, arguments)
    except ToolError as exc:
        return game, {'error': str(exc)}


class ToolExecutor:
    def __init__(self, game):
        self.game = game

    def call(self, name, arguments=_MISSING):
        self.game, reply = execute_tool(self.game, name, arguments)
        return reply


def main(argv=None):
    from puzzles import PUZZLES, briefing, make_game
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('puzzle_id', choices=tuple(PUZZLES))
    args = parser.parse_args(argv)
    executor = ToolExecutor(make_game(args.puzzle_id))
    print(briefing(args.puzzle_id))
    print('Enter JSON: {"name":"view_board","arguments":{}}. EOF exits.')
    while True:
        try:
            line = input('> ')
        except EOFError:
            return
        try:
            call = json.loads(line)
            reply = executor.call(call['name'], call.get('arguments', {}))
            print(json.dumps(reply, ensure_ascii=False, indent=2))
        except (ValueError, KeyError, TypeError) as exc:
            print(json.dumps({'error': str(exc)}))
        if executor.game.outcome != 'ongoing':
            return


if __name__ == '__main__':
    main()
