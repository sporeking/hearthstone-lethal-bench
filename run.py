"""Branching LLM runner: share a request until public observations diverge."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
import uuid

from engine import Game, board
from player import TOOLS, safe_execute_tool
import provider
from puzzles import PUZZLES, PUZZLE_IDS, branch_ids, briefing, make_game

MAX_CALLS = 48
SYSTEM = '''Win this single turn before ending your turn in EVERY hidden world consistent with the briefing and public match history.
You MUST actively inspect the environment using your free information tools (view_board, view_history, card_info, search_cards, view_decklist, view_rules) before acting. Never guess unfamiliar or sandbox-custom card rules or the match timeline.
Do not overthink before inspecting the board, history, and relevant card/rule details — gather the needed facts with information tools first.
Send at most ONE act call per response. You may batch multiple read-only information tool calls in a single response. Moves are final and must match an exact string from legal_moves.
Secret identities and deck order are hidden; adapt only to public tool replies. A solution must win every consistent world.'''
OUTCOMES = ('win', 'loss', 'stopped', 'limit', 'truncated', 'provider_error')


def initial_messages(pid):
    return [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': briefing(pid)}]


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def call_name(call):
    name = call.get('function', {}).get('name') if isinstance(call, dict) and isinstance(call.get('function'), dict) else None
    return name if isinstance(name, str) else '<invalid>'


def apply_call(game, call, multiple_acts=False):
    name = call_name(call)
    if name == 'act' and multiple_acts:
        return game, {'error': 'At most one act call is allowed per response.'}
    try:
        raw = call['function'].get('arguments', '{}')
        if not isinstance(raw, str):
            raise ValueError
        args = json.loads(raw)
        if not isinstance(args, dict):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return game, {'error': 'Tool arguments must be valid JSON text.'}
    return safe_execute_tool(game, name, args)


def tool_message(call, reply, index):
    id = call.get('id', f'invalid-{index}') if isinstance(call, dict) else f'invalid-{index}'
    return {'role': 'tool', 'tool_call_id': id, 'content': dumps(reply)}


def add_usage(target, usage):
    for key, value in usage.items():
        if isinstance(value, dict):
            existing = target.setdefault(key, {})
            if isinstance(existing, dict):
                add_usage(existing, value)
        elif type(value) in (int, float):
            target[key] = target.get(key, 0) + value


def path_stats(events):
    calls = 0
    usage = {}
    tools = Counter()
    for e in events:
        if e['type'] == 'request':
            calls += 1
        elif e['type'] == 'response' and 'result' in e:
            add_usage(usage, e['result'].get('usage') or {})
        elif e['type'] == 'tool':
            tools[call_name(e['call'])] += 1
    return {'calls': calls, 'tool_calls': dict(sorted(tools.items())), 'usage': usage}


def summarize(traces):
    """Derive summaries from verified/generated traces, deduplicating shared calls."""
    puzzles = {}
    all_requests = {}
    for filename, events in sorted(traces.items()):
        meta, final = events[0], events[-1]
        pid = meta['puzzle']
        p = puzzles.setdefault(pid, {'world_count': 0, 'outcome_counts': {}, 'all_won': True,
                                     'request_count': 0, 'tool_calls': {}, 'usage': {}, 'branches': {}})
        stats = path_stats(events)
        p['branches'][meta['branch']] = {'trace': filename, 'outcome': final['outcome'], **stats}
        p['world_count'] += 1
        p['outcome_counts'][final['outcome']] = p['outcome_counts'].get(final['outcome'], 0) + 1
        p['all_won'] = p['all_won'] and final['outcome'] == 'win'
        for e in events:
            if e['type'] == 'response':
                rid = e['request_id']
                if rid in all_requests:
                    if all_requests[rid] != (pid, e):
                        raise ValueError('Shared response mismatch.')
                else:
                    all_requests[rid] = (pid, e)
    overall = {'world_count': sum(p['world_count'] for p in puzzles.values()), 'outcome_counts': {},
               'all_won': all(p['all_won'] for p in puzzles.values()), 'request_count': len(all_requests), 'tool_calls': {}, 'usage': {}}
    for pid, response in all_requests.values():
        p = puzzles[pid]
        p['request_count'] += 1
        if 'result' in response:
            result = response['result']
            add_usage(p['usage'], result.get('usage') or {})
            add_usage(overall['usage'], result.get('usage') or {})
            for call in result['message'].get('tool_calls') or []:
                name = call_name(call)
                p['tool_calls'][name] = p['tool_calls'].get(name, 0) + 1
                overall['tool_calls'][name] = overall['tool_calls'].get(name, 0) + 1
    for p in puzzles.values():
        for outcome, count in p['outcome_counts'].items():
            overall['outcome_counts'][outcome] = overall['outcome_counts'].get(outcome, 0) + count
    return {'version': 1, 'puzzles': puzzles, 'overall': overall}


@dataclass
class _World:
    branch: str
    game: Game
    events: list


def run_puzzle(pid, max_tokens=None, complete_fn=None):
    complete_fn = provider.complete if complete_fn is None else complete_fn
    session_id = 'hearthstone-v2-' + uuid.uuid4().hex
    worlds = [_World(b, make_game(pid, b), [{'type': 'meta', 'version': 1, 'puzzle': pid, 'branch': b}]) for b in branch_ids(pid)]
    finished = {}

    def emit(group, event):
        for w in group:
            w.events.append(deepcopy(event))

    def end(group, outcome=None):
        for w in group:
            stats = path_stats(w.events)
            w.events.append({'type': 'final', 'outcome': outcome or w.game.outcome, **stats,
                             'board': board(w.game), 'history': list(w.game.history)})
            finished[f'{pid}-{w.branch}.jsonl'] = w.events

    def visit(group, messages, calls):
        terminal = [w for w in group if w.game.outcome != 'ongoing']
        if terminal:
            end(terminal)
            group = [w for w in group if w.game.outcome == 'ongoing']
        if not group:
            return
        if calls >= MAX_CALLS:
            end(group, 'limit')
            return
        rid = uuid.uuid4().hex
        emit(group, {'type': 'request', 'request_id': rid, 'call_index': calls + 1, 'messages': messages,
                     'session_id': session_id, 'model': provider.MODEL, 'tools': TOOLS,
                     'max_tokens': max_tokens, 'timeout': 240, 'reasoning_effort': 'high'})
        try:
            result = complete_fn(deepcopy(messages), tools=deepcopy(TOOLS), session_id=session_id,
                                 max_tokens=max_tokens, timeout=240, reasoning_effort='high')
        except provider.ProviderError as exc:
            emit(group, {'type': 'response', 'request_id': rid, 'error': str(exc)})
            end(group, 'provider_error')
            return
        emit(group, {'type': 'response', 'request_id': rid, 'result': result})
        message = result['message']
        tool_calls = message.get('tool_calls') or []
        messages = messages + [message]
        if not tool_calls:
            end(group, 'truncated' if result.get('finish_reason') == 'length' else 'stopped')
            return
        multiple = sum(call_name(c) == 'act' for c in tool_calls) > 1
        # A response's entire tool batch is processed before another model call.
        paths = [(group, messages)]
        for index, call in enumerate(tool_calls):
            next_paths = []
            for members, msgs in paths:
                buckets = {}
                for w in members:
                    w.game, reply = apply_call(w.game, call, multiple)
                    w.events.append({'type': 'tool', 'request_id': rid, 'index': index, 'call': deepcopy(call), 'reply': reply})
                    key = dumps(reply)
                    if key not in buckets:
                        buckets[key] = ([], reply)
                    buckets[key][0].append(w)
                for split, reply in buckets.values():
                    next_paths.append((split, msgs + [tool_message(call, reply, index)]))
            paths = next_paths
        for members, msgs in paths:
            visit(members, msgs, calls + 1)

    visit(worlds, initial_messages(pid), 0)
    return finished


def run(out, puzzles=PUZZLE_IDS, workers=1, max_tokens=None, complete_fn=None):
    if workers < 1 or (max_tokens is not None and max_tokens < 1):
        raise ValueError('workers must be positive and max_tokens must be None or positive.')
    puzzles = tuple(puzzles)
    if not puzzles or len(set(puzzles)) != len(puzzles) or any(pid not in PUZZLES for pid in puzzles):
        raise ValueError('Select distinct known puzzles.')
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    traces = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run_puzzle, pid, max_tokens, complete_fn) for pid in puzzles]
        for future in futures:
            traces.update(future.result())
    for filename, events in sorted(traces.items()):
        (out / filename).write_text(''.join(dumps(e) + '\n' for e in events), encoding='utf-8')
    summary = summarize(traces)
    (out / 'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, help='New output directory (must not exist).')
    parser.add_argument('--puzzles', nargs='+', choices=tuple(PUZZLES), default=list(PUZZLE_IDS))
    parser.add_argument('--workers', type=int, default=1)
    parser.add_argument('--max-tokens', type=int, default=None, help='Optional output token cap; omit to use native model limit.')
    args = parser.parse_args(argv)
    print(json.dumps(run(args.out, args.puzzles, args.workers, args.max_tokens), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
