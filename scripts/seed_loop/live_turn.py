"""Bounded test stdio, correlated App Server events and full-history checks."""
from datetime import datetime, timezone
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time

from . import live_contract as usage
from . import live_worker_contract as c
from .live_worker_supervisor import FRAME_LIMIT, ROOT, safe_environment
from .process import spawn
from .state import digest
from .usage import ProtocolError, normalize

TERMINAL = ('completed', 'failed', 'interrupted')
MAX_NOTIFICATIONS = 256


def check(condition, reason):
    if not condition:
        raise ProtocolError(reason)


def wire_id(value):
    check(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value),
          'invalid_wire_id')
    return value


def unique_pairs(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('duplicate JSON keys')
    return value


def invalid_number(value):
    raise ValueError('invalid JSON constant')


class Connection:
    def __init__(self, directory, token):
        self.inbox = queue.Queue(maxsize=64)
        self.outbox = queue.Queue(maxsize=16)
        self.fault = None
        self.pending = {}
        self.next_id = 0
        self.notifications = 0
        self.closed = threading.Event()
        self.child = spawn([sys.executable, '-m', 'scripts.seed_loop.live_worker_supervisor',
                            str(directory), token], cwd=ROOT, env=safe_environment(),
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL)
        self.writer = threading.Thread(target=self.write, daemon=True)
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.writer.start()
        self.reader.start()

    def read(self):
        try:
            while not self.closed.is_set():
                line = self.child.stdout.readline(FRAME_LIMIT + 1)
                check(bool(line), 'eof')
                check(len(line) <= FRAME_LIMIT and line.endswith(b'\n'), 'oversized_frame')
                message = json.loads(line.decode('utf-8'), object_pairs_hook=unique_pairs,
                                     parse_constant=invalid_number)
                check(isinstance(message, dict), 'malformed_frame')
                self.inbox.put_nowait(message)
        except queue.Full:
            self.fault = 'notification_queue_limit'
        except ProtocolError as exc:
            self.fault = exc.reason
        except (OSError, ValueError, RecursionError):
            self.fault = 'malformed_frame'

    def write(self):
        try:
            while not self.closed.is_set():
                try:
                    payload = self.outbox.get(timeout=0.05)
                except queue.Empty:
                    continue
                self.child.stdin.write(payload)
                self.child.stdin.flush()
        except (OSError, ValueError):
            self.fault = self.fault or 'closed_stdin'

    def send(self, method, params, tag):
        check(method in c.METHODS, 'rpc_not_allowed')
        check(len(self.pending) < 8, 'rpc_pending_limit')
        message = {'method': method}
        if params is not None:
            message['params'] = params
        request_id = None
        if method != 'initialized':
            self.next_id += 1
            request_id = self.next_id
            message['id'] = request_id
            self.pending[request_id] = tag
        try:
            payload = json.dumps(message, ensure_ascii=False, allow_nan=False).encode('utf-8') + b'\n'
            check(len(payload) <= FRAME_LIMIT, 'oversized_request')
            self.outbox.put_nowait(payload)
        except queue.Full:
            raise ProtocolError('request_queue_limit') from None
        return request_id

    def receive(self, timeout):
        try:
            m = self.inbox.get(timeout=max(0, timeout))
        except queue.Empty:
            if self.fault:
                raise ProtocolError(self.fault)
            return None
        if 'method' in m:
            check('id' not in m, 'server_request_received')
            self.notifications += 1
            check(self.notifications <= MAX_NOTIFICATIONS, 'notification_count_limit')
            check(isinstance(m['method'], str) and isinstance(m.get('params'), dict),
                  'malformed_notification')
            return ('event', m['method'], m['params'])
        request_id = m.get('id')
        check(type(request_id) is int and request_id in self.pending, 'uncorrelated_response')
        tag = self.pending.pop(request_id)
        if 'error' in m:
            check('result' not in m, 'malformed_response')
            return (tag, request_id, None)
        check(isinstance(m.get('result'), dict), 'malformed_response')
        return (tag, request_id, m['result'])

    def response(self, tag, deadline, clock):
        while clock() < deadline:
            message = self.receive(min(0.05, deadline - clock()))
            if message is not None:
                kind, _, result = message
                check(kind == tag and result is not None, 'unexpected_preflight_message')
                return result
        raise ProtocolError('rpc_timeout')

    def close(self):
        self.closed.set()
        # Drain no queued work after cleanup starts. The supervisor also sees EOF
        # if the controller is killed before this point.
        self.writer.join(timeout=0.1)
        if not self.writer.is_alive():
            try:
                self.child.stdin.close()
            except OSError:
                pass
        if self.writer.is_alive():
            # The supervisor's relay is bounded. If the writer remains stuck,
            # retain ownership as unknown and let its independent watchdog run.
            return False
        try:
            self.child.wait(timeout=12)
        except subprocess.TimeoutExpired:
            return False
        self.reader.join(timeout=1)
        if not self.reader.is_alive():
            self.child.stdout.close()
        return self.child.returncode == 0 and not self.reader.is_alive()


class UsageRead:
    """One async account/usage/account sequence. Accept only matched responses."""
    def __init__(self, connection, key, clock, wall, timeout):
        self.connection = connection
        self.key = key
        self.wall = wall
        self.deadline = clock() + timeout
        self.raw = None
        self.context = None
        connection.send('account/read', usage.CONTRACT['account_params'], 'account-before')

    def accept(self, kind, request_id, result):
        check(result is not None, 'usage_rpc_error')
        if kind == 'account-before':
            self.account = usage.account_read(result, self.key)
            self.raw_id = self.connection.send('account/rateLimits/read',
                                               usage.CONTRACT['usage_params'], 'rate-limits')
        elif kind == 'rate-limits':
            self.raw = result
            self.context = {'request_id': request_id, 'method': 'account/rateLimits/read',
                            'cli_version': usage.CLI, 'observed_at': self.wall().isoformat(),
                            'account': self.account, 'provider': 'test-stdio-app-server'}
            self.connection.send('account/read', usage.CONTRACT['account_params'], 'account-after')
        else:
            check(kind == 'account-after', 'unexpected_usage_message')
            audit, snapshot = self.evidence()
            check(usage.account_read(result, self.key) == self.account, 'account_changed_during_read')
            return audit, snapshot

    def evidence(self):
        if self.context is None:
            return None, None
        audit = usage.audit(self.raw, c.SETTINGS, self.context, self.key, 'test',
                            expected_request_id=self.raw_id)
        snapshot = normalize(self.raw, c.CONFIG, usage.CLI, 'test-stdio-app-server',
                             self.context['observed_at'])
        return audit, snapshot


def thread_params(cwd):
    return {'model': c.MODEL, 'modelProvider': 'openai', 'serviceTier': None, 'cwd': str(cwd),
            'approvalPolicy': 'never', 'sandbox': 'read-only', 'ephemeral': False,
            'config': {'model_reasoning_effort': c.EFFORT}}


def thread_shape(result, cwd, *, expected=None):
    thread = result.get('thread')
    check(isinstance(thread, dict), 'invalid_thread')
    thread_id = wire_id(thread.get('id'))
    check((expected is None or thread_id == expected) and thread.get('ephemeral') is False and
          thread.get('forkedFromId', False) is None and thread.get('parentThreadId', False) is None and
          thread.get('modelProvider') == 'openai' and thread.get('cliVersion') == '0.167.0' and
          thread.get('cwd') == str(cwd) and isinstance(thread.get('path'), str) and bool(thread['path']) and
          isinstance(thread.get('turns'), list), 'thread_identity_or_history_invalid')
    return thread


def new_thread_id(result, cwd):
    thread = thread_shape(result, cwd)
    check(result.get('model') == c.MODEL and result.get('modelProvider') == 'openai' and
          'serviceTier' in result and result['serviceTier'] is None and
          result.get('cwd') == str(cwd) and result.get('instructionSources') == [] and
          result.get('approvalPolicy') == 'never' and result.get('sandbox') == c.SANDBOX and
          result.get('reasoningEffort') == c.EFFORT and not thread['turns'] and
          thread.get('status') == {'type': 'idle'}, 'effective_thread_settings_changed')
    return thread['id']


def turn_params(thread, message):
    return {'threadId': thread, 'clientUserMessageId': message, 'input': c.INPUT,
            'approvalPolicy': 'never', 'sandboxPolicy': c.SANDBOX, 'model': c.MODEL,
            'effort': c.EFFORT, 'serviceTierForTurn': 'default'}


def terminal_status(turn):
    check(isinstance(turn, dict), 'invalid_turn')
    wire_id(turn.get('id'))
    status = turn.get('status')
    check(status in (*TERMINAL, 'inProgress') and 'error' in turn, 'invalid_turn_status')
    check(status != 'completed' or turn['error'] is None, 'completed_with_error')
    return status


def history(result, cwd, thread_id, message_id, known_turn):
    thread = thread_shape(result, cwd, expected=thread_id)
    check(len(thread['turns']) == 1, 'turn_history_not_unique')
    turn = thread['turns'][0]
    status = terminal_status(turn)
    check(known_turn in (None, turn['id']) and turn.get('itemsView') == 'full' and
          isinstance(turn.get('items'), list), 'turn_history_incomplete')
    items = turn['items']
    check(all(isinstance(item, dict) for item in items), 'invalid_turn_items')
    users = [item for item in items if item.get('type') == 'userMessage']
    check(len(users) == 1 and users[0].get('clientId') == message_id and
          users[0].get('content') == c.INPUT, 'client_message_unconfirmed')
    output = [item for item in items if item.get('type') == 'agentMessage']
    no_tools = all(item.get('type') in ('userMessage', 'agentMessage', 'reasoning') for item in items)
    text = output[0].get('text') if len(output) == 1 else None
    exact = len(output) == 1 and output[0].get('phase') == 'final_answer' and text == c.OUTPUT
    return {'turn': turn['id'], 'status': status, 'no_tools': no_tools, 'exact': exact,
            'output_hash': digest(text) if isinstance(text, str) else None}
