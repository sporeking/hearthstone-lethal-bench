"""Offline verification of every recorded request, reply, outcome and summary."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from engine import board
from puzzles import branch_ids, make_game
import run as runner


class ReplayError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ReplayError(message)


def equal(left, right):
    return runner.dumps(left) == runner.dumps(right)


def verify_trace(events, requests=None):
    require(len(events) >= 2 and events[0].get('type') == 'meta' and events[-1].get('type') == 'final', 'Missing trace envelope.')
    meta = events[0]
    require(meta.get('version') == 1, 'Unknown trace version.')
    game = make_game(meta['puzzle'], meta['branch'])
    messages = runner.initial_messages(meta['puzzle'])
    calls = 0
    i = 1
    stop = None
    session_id = None
    while i < len(events) - 1:
        require(stop is None and game.outcome == 'ongoing' and calls < runner.MAX_CALLS, 'Request after termination.')
        request = events[i]
        require(request.get('type') == 'request', 'Expected request.')
        calls += 1
        require(request.get('model') == runner.provider.MODEL and equal(request.get('tools'), runner.TOOLS), 'Request model/tools mismatch.')
        require(request.get('call_index') == calls and equal(request.get('messages'), messages), 'Request conversation mismatch.')
        mt = request.get('max_tokens')
        require((mt is None or (type(mt) is int and mt > 0)) and request.get('timeout') == 240 and request.get('reasoning_effort') == 'high', 'Request settings mismatch.')
        require(isinstance(request.get('request_id'), str) and bool(request['request_id']), 'Invalid request id.')
        require(isinstance(request.get('session_id'), str) and bool(request['session_id']), 'Invalid session id.')
        if session_id is None:
            session_id = request['session_id']
        require(request['session_id'] == session_id, 'Session changed within path.')
        i += 1
        require(i < len(events) - 1, 'Missing response.')
        response = events[i]
        require(response.get('type') == 'response' and response.get('request_id') == request['request_id'], 'Response mismatch.')
        if requests is not None:
            rid = request['request_id']
            pair = (request, response)
            require(rid not in requests or equal(requests[rid], pair), 'Shared request/response mismatch.')
            requests[rid] = pair
        i += 1
        if 'error' in response:
            require(isinstance(response['error'], str) and 'result' not in response, 'Invalid provider error.')
            stop = 'provider_error'
            continue
        result = response.get('result')
        require(isinstance(result, dict) and isinstance(result.get('message'), dict) and isinstance(result.get('usage'), dict) and isinstance(result.get('model'), str), 'Malformed response.')
        message = result['message']
        messages.append(message)
        tool_calls = message.get('tool_calls') or []
        require(isinstance(tool_calls, list), 'Malformed tool calls.')
        if not tool_calls:
            stop = 'truncated' if result.get('finish_reason') == 'length' else 'stopped'
            continue
        multiple = sum(runner.call_name(c) == 'act' for c in tool_calls) > 1
        for index, call in enumerate(tool_calls):
            require(i < len(events) - 1, 'Missing tool reply.')
            logged = events[i]
            game, reply = runner.apply_call(game, call, multiple)
            require(equal(logged, {'type': 'tool', 'request_id': request['request_id'], 'index': index, 'call': call, 'reply': reply}), 'Tool call/reply mismatch.')
            messages.append(runner.tool_message(call, reply, index))
            i += 1
    expected_outcome = game.outcome if game.outcome != 'ongoing' else stop or ('limit' if calls == runner.MAX_CALLS else None)
    require(expected_outcome is not None, 'Unfinished trace.')
    final = {'type': 'final', 'outcome': expected_outcome, **runner.path_stats(events[:-1]), 'board': board(game), 'history': list(game.history)}
    require(equal(events[-1], final), 'Final outcome, state or statistics mismatch.')
    return final


def verify_run(directory):
    directory = Path(directory)
    traces = {}
    requests = {}
    seen = set()
    public_requests = {}
    for path in sorted(directory.glob('*.jsonl')):
        try:
            events = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
            verify_trace(events, requests)
            meta = events[0]
            for event in events:
                if event.get('type') == 'request':
                    public_key = (meta['puzzle'], runner.dumps(event['messages']))
                    require(public_key not in public_requests or public_requests[public_key] == event['request_id'], 'Identical public paths did not share a request.')
                    public_requests[public_key] = event['request_id']
            key = (meta['puzzle'], meta['branch'])
            require(key not in seen, 'Duplicate branch trace.')
            require(path.name == f'{key[0]}-{key[1]}.jsonl', 'Trace filename mismatch.')
            seen.add(key)
            traces[path.name] = events
        except (ValueError, KeyError, TypeError, IndexError, OSError) as exc:
            raise ReplayError(f'{path.name}: {exc}') from None
    require(bool(traces), 'No traces found.')
    for pid in {pid for pid, _ in seen}:
        require({b for p, b in seen if p == pid} == set(branch_ids(pid)), 'Missing puzzle branch.')
    summary = runner.summarize(traces)
    try:
        recorded = json.loads((directory / 'summary.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise ReplayError('Missing or malformed summary.') from None
    require(equal(summary, recorded), 'summary.json mismatch.')
    return {'passed': True, 'trace_count': len(traces), 'request_count': len(requests), 'summary': summary}


replay = verify_run


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory')
    args = parser.parse_args(argv)
    try:
        print(json.dumps(verify_run(args.directory), indent=2, sort_keys=True))
        return 0
    except (ReplayError, KeyError, TypeError, ValueError) as exc:
        print(json.dumps({'passed': False, 'error': str(exc)}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
