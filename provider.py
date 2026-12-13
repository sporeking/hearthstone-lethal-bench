"""Minimal OpenCode Go chat client. Error messages never contain request data."""
from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import shlex
import time

MODEL = 'deepseek-v4.1-flash'
HOST = 'opencode.ai'
CHAT_PATH = '/zen/go/v1/chat/completions'
KEY_NAME = 'OPENCODE_GO_API_KEY'
RETRY_STATUSES = {429, 500, 502, 503, 504, 524}
MAX_ATTEMPTS = 3


class ProviderError(RuntimeError):
    """A safe diagnostic containing no request or response data."""


def _key():
    value = os.environ.get(KEY_NAME)
    if value:
        return value
    try:
        for line in (Path.home() / '.llmenv').read_text(encoding='utf-8').splitlines():
            try:
                parts = shlex.split(line, comments=True)
            except ValueError:
                continue
            if parts and parts[0] == 'export':
                parts = parts[1:]
            if len(parts) == 1 and parts[0].startswith(KEY_NAME + '='):
                value = parts[0].split('=', 1)[1]
                if value:
                    return value
    except (OSError, UnicodeError):
        pass
    raise ProviderError('Provider API key is not configured.')


def _result(data):
    choice = data['choices'][0]
    message = choice['message']
    if not isinstance(message, dict) or not isinstance(data['model'], str):
        raise ValueError('invalid response')
    if message.get('tool_calls') is not None and not isinstance(message['tool_calls'], list):
        raise ValueError('invalid tool calls')
    usage = data.get('usage')
    if usage is None:
        usage = {}
    if not isinstance(usage, dict):
        raise ValueError('invalid usage')
    return {'message': message, 'model': data['model'], 'usage': usage, 'finish_reason': choice.get('finish_reason')}


def _sse_events(response, first):
    """Read complete SSE events, allowing comments, metadata and multiline data."""
    data = []
    line = first
    while line:
        line = line.decode('utf-8').rstrip('\r\n')
        if not line:
            if data:
                yield '\n'.join(data)
                data = []
        elif line.startswith('data:'):
            value = line[5:]
            data.append(value[1:] if value.startswith(' ') else value)
        line = response.readline()
    if data:
        yield '\n'.join(data)


def _stream_result(response, first):
    message = {'role': 'assistant', 'content': None}
    text = {'content': [], 'reasoning_content': []}
    tool_calls = {}
    model, usage, finish_reason = None, {}, None
    for event in _sse_events(response, first):
        if event.strip() == '[DONE]':
            break
        chunk = json.loads(event)
        if not isinstance(chunk, dict) or 'error' in chunk:
            raise ValueError('invalid stream response')
        if chunk.get('model') is not None:
            model = chunk['model']
        if chunk.get('usage') is not None:
            if not isinstance(chunk['usage'], dict):
                raise ValueError('invalid usage')
            usage = chunk['usage']
        choices = chunk.get('choices', [])
        if not isinstance(choices, list):
            raise ValueError('invalid choices')
        for choice in choices:
            if choice.get('index', 0) != 0:
                continue
            if choice.get('finish_reason') is not None:
                finish_reason = choice['finish_reason']
            delta = choice.get('delta') or {}
            if delta.get('role') is not None:
                message['role'] = delta['role']
            for field in text:
                value = delta.get(field)
                if value is not None:
                    if not isinstance(value, str):
                        raise ValueError('invalid text delta')
                    text[field].append(value)
            for part in delta.get('tool_calls') or []:
                index = part['index']
                if type(index) is not int or index < 0:
                    raise ValueError('invalid tool index')
                call = tool_calls.setdefault(index, {'id': '', 'type': 'function', 'function': {'name': '', 'arguments': ''}})
                if part.get('id') is not None:
                    call['id'] += part['id']
                if part.get('type') is not None:
                    call['type'] = part['type']
                for field in ('name', 'arguments'):
                    value = (part.get('function') or {}).get(field)
                    if value is not None:
                        call['function'][field] += value
    # An EOF during generation must never be returned as a successful partial reply.
    # Some compatible servers close after the finish chunk without a [DONE] event.
    if finish_reason is None:
        raise http.client.IncompleteRead(b'')
    for field, pieces in text.items():
        if pieces:
            message[field] = ''.join(pieces)
    if tool_calls:
        message['tool_calls'] = [tool_calls[index] for index in sorted(tool_calls)]
    return _result({'model': model, 'usage': usage, 'choices': [{'message': message, 'finish_reason': finish_reason}]})


def _read_result(response):
    # Sniff the body because compatible servers may ignore stream=True or omit
    # the SSE content type. JSON replies retain their original message fields.
    first = response.readline()
    while first and not first.strip():
        first = response.readline()
    if not first:
        raise http.client.IncompleteRead(b'')
    first = first.removeprefix(b'\xef\xbb\xbf')
    if first.startswith((b':', b'data:', b'event:', b'id:', b'retry:')):
        return _stream_result(response, first)
    return _result(json.loads((first + response.read()).decode('utf-8')))


def complete(messages, tools=None, *, session_id: str, max_tokens=None, timeout=240, reasoning_effort='high'):
    key = _key()
    payload = {'model': MODEL, 'messages': messages, 'reasoning_effort': reasoning_effort,
               'stream': True, 'stream_options': {'include_usage': True}}
    if max_tokens is not None:
        payload['max_tokens'] = max_tokens
    if tools is not None:
        payload['tools'] = tools
    for attempt in range(MAX_ATTEMPTS):
        conn = None
        try:
            conn = http.client.HTTPSConnection(HOST, timeout=timeout)
            conn.request('POST', CHAT_PATH, body=json.dumps(payload).encode('utf-8'), headers={
                'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json',
                'x-opencode-session': session_id, 'User-Agent': 'llm-homework-hearthstone-v2/1.0'})
            response = conn.getresponse()
            if response.status == 200:
                return _read_result(response)
            if response.status not in RETRY_STATUSES or attempt == MAX_ATTEMPTS - 1:
                raise ProviderError(f'Provider returned HTTP {response.status}.')
        except ProviderError:
            raise
        except Exception as exc:
            if not isinstance(exc, (OSError, http.client.HTTPException)) or attempt == MAX_ATTEMPTS - 1:
                raise ProviderError(f'Provider network or response error ({type(exc).__name__}).') from None
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        time.sleep(0.5 * (attempt + 1))
