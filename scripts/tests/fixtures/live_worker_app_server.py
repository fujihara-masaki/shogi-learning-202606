"""Fixed, synthetic L2b-1b App Server. Never imports auth or contacts a service."""
from copy import deepcopy
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path.cwd()
SCENARIO = ROOT / 'scenario.json'
HISTORY = ROOT / 'mock-history.json'
TRACE = ROOT / 'mock-methods.jsonl'
MODEL = 'gpt-5.6-luna'
SANDBOX = {'type': 'readOnly', 'networkAccess': False}
PROMPT = [{'type': 'text',
           'text': '次の文字列だけを出力してください：SEED_LOOP_SMOKE_OK。ツールを使わないでください。',
           'text_elements': []}]
THREAD = 'fixed-test-thread'
TURN = 'fixed-test-turn'


def write(message):
    sys.stdout.buffer.write(json.dumps(message, ensure_ascii=False).encode('utf-8') + b'\r\n')
    sys.stdout.buffer.flush()


def event(method, **fields):
    write({'method': method, 'params': fields})


def response(ident, result):
    write({'id': ident, 'result': result})


def error(ident):
    write({'id': ident, 'error': {'code': -32603, 'message': 'SECRET_RPC_PAYLOAD'}})


def thread(turns=None):
    return {'id': THREAD, 'ephemeral': False, 'forkedFromId': None, 'parentThreadId': None,
            'modelProvider': 'openai', 'cliVersion': '0.167.0', 'cwd': str(ROOT),
            'path': 'SECRET_FAKE_HISTORY_PATH', 'turns': turns or [],
            'status': {'type': 'idle' if not turns or turns[-1]['status'] != 'inProgress' else 'active'}}


def save_turn(turn):
    swap = HISTORY.with_suffix('.tmp')
    swap.write_text(json.dumps(turn, ensure_ascii=False), encoding='utf-8')
    os.replace(swap, HISTORY)


def done(turn, mode, status='completed', notify=True):
    turn['status'] = status
    if status == 'completed':
        turn['items'].append({'type': 'agentMessage', 'id': 'output-test-id', 'phase': 'final_answer',
                              'text': 'SECRET_WRONG_OUTPUT' if mode == 'wrong-output' else
                                      'SEED_LOOP_SMOKE_OK'})
    save_turn(turn)
    smaller = {**turn, 'itemsView': 'notLoaded', 'items': []}
    if notify:
        event('turn/completed', threadId=THREAD, turn=smaller)


def run():
    settings = json.loads(SCENARIO.read_text(encoding='utf-8')) if SCENARIO.exists() else {}
    mode = settings.get('mode', 'normal')
    reads = 0
    active_reads = 0
    after = False
    turn = json.loads(HISTORY.read_text(encoding='utf-8')) if HISTORY.exists() else None
    locally_started = False
    for line in sys.stdin.buffer:
        request = json.loads(line)
        method = request['method']
        ident = request.get('id')
        params = request.get('params')
        with TRACE.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(request, ensure_ascii=False) + '\n')
        if method == 'initialize':
            assert params['capabilities'] == {'experimentalApi': False, 'requestAttestation': False}
            assert params['clientInfo']['name'] == 'shogi_seed_loop_worker_test'
            response(ident, {'userAgent': 'test-stdio/codex-cli ' +
                             ('0.166.0' if mode == 'version' else '0.167.0')})
        elif method == 'initialized':
            assert params is None and ident is None
        elif method == 'account/read':
            assert params == {'refreshToken': False}
            routing = 'SECRET_TEST_ACCOUNT_ALTERNATE' if after and mode == 'route' and locally_started else 'SECRET_TEST_ACCOUNT'
            response(ident, {'account': {'type': 'chatgpt', 'email': 'SECRET_TEST_EMAIL',
                                         'planType': 'prolite'}, 'requiresOpenaiAuth': True,
                             'workspaceRouting': {'chatgptAccountId': routing,
                                                  'backendOrigin': 'https://fixture.invalid',
                                                  'accountRoutingOverride': 'NO_CONSTRAINT'}})
            if after and locally_started and mode in ('drain', 'pause-active') and active_reads:
                done(turn, mode)
            after = False
        elif method == 'account/rateLimits/read':
            assert params == {'supportsLunaReserve': False, 'excludeResetCreditDetails': True}
            reads += 1
            if locally_started and turn['status'] == 'inProgress':
                active_reads += 1
                if mode == 'usage-eof':
                    return
                if mode == 'usage-rpc-error':
                    error(ident)
                    continue
                if mode == 'stalled-read' and active_reads >= settings.get('stall_after', 1):
                    continue  # Ignore only the usage RPC. Keep servicing interrupts.
            if mode == 'pause-before' and reads == 1:
                marker = ROOT / 'release-read'
                deadline = time.monotonic() + 5
                while not marker.exists() and time.monotonic() < deadline:
                    time.sleep(0.01)
            used = settings.get('active_used', 1) if locally_started and turn['status'] == 'inProgress' else settings.get('used', 1)
            if locally_started and turn['status'] == 'completed':
                used = settings.get('completion_used', used)
            bucket = {'limitId': 'codex', 'primary': {'usedPercent': used, 'windowDurationMins': 10080,
                      'resetsAt': settings.get('reset', 4102444800)}, 'secondary': None,
                      'planType': 'prolite', 'spendControlReached': False, 'individualLimit': None}
            if locally_started and mode == 'window' and active_reads:
                bucket['primary']['windowDurationMins'] = 300
            if locally_started and mode == 'unknown' and active_reads:
                del bucket['secondary']
            raw = {'rateLimits': deepcopy(bucket), 'rateLimitsByLimitId': {'codex': bucket},
                   'accountId': 'SECRET_TEST_ACCOUNT', 'ordinaryUsageAllowed': True}
            if locally_started and mode == 'permission' and active_reads:
                raw['ordinaryUsageAllowed'] = False
            if locally_started and mode == 'identity' and active_reads:
                raw['accountId'] = 'SECRET_TEST_ACCOUNT_ALTERNATE'
            response(ident, raw)
            after = True
        elif method == 'thread/start':
            assert params == {'model': MODEL, 'modelProvider': 'openai', 'serviceTier': None,
                              'cwd': str(ROOT), 'approvalPolicy': 'never', 'sandbox': 'read-only',
                              'ephemeral': False, 'config': {'model_reasoning_effort': 'low'}}
            assert turn is None
            if mode == 'thread-lost':
                return
            response(ident, {'thread': thread(), 'model': MODEL, 'modelProvider': 'openai',
                             'serviceTier': None, 'cwd': str(ROOT), 'instructionSources': [],
                             'approvalPolicy': 'never', 'reasoningEffort': 'low', 'sandbox': SANDBOX})
        elif method == 'thread/read':
            assert params == {'threadId': THREAD, 'includeTurns': True}
            if turn and mode == 'read-error':
                error(ident)
            else:
                response(ident, {'thread': thread([turn] if turn else [])})
        elif method == 'turn/start':
            assert params == {'threadId': THREAD, 'clientUserMessageId': params['clientUserMessageId'],
                              'input': PROMPT, 'approvalPolicy': 'never', 'sandboxPolicy': SANDBOX,
                              'model': MODEL, 'effort': 'low', 'serviceTierForTurn': 'default'}
            assert turn is None
            locally_started = True
            user = {'type': 'userMessage', 'id': 'input-test-id',
                    'clientId': params['clientUserMessageId'], 'content': PROMPT}
            turn = {'id': TURN, 'status': 'inProgress', 'error': None, 'itemsView': 'full', 'items': [user]}
            save_turn(turn)
            ack = {**turn, 'itemsView': 'notLoaded', 'items': []}
            if mode == 'early-terminal':
                done(turn, mode)
            if mode == 'foreign-early':
                event('turn/completed', threadId=THREAD,
                      turn={'id': 'wrong-turn', 'status': 'completed', 'error': None})
            if mode not in ('lost-start-response', 'lost-id'):
                response(ident, {'turn': ack})
            if mode == 'lost-id':
                return
            if mode in ('normal', 'wrong-output', 'read-error', 'foreign-early'):
                done(turn, mode)
            if mode == 'no-notify':
                done(turn, mode, notify=False)
            if mode == 'wrong-id':
                event('turn/completed', threadId='another-thread',
                      turn={'id': 'other-turn', 'status': 'completed', 'error': None})
            if mode == 'tool':
                event('item/started', threadId=THREAD, turnId=TURN, item={'type': 'commandExecution'})
            if mode == 'server-request':
                write({'id': 9000, 'method': 'item/commandExecution/requestApproval', 'params': {}})
            if mode == 'unknown-event':
                event('unexpected/event', threadId=THREAD, turnId=TURN)
            if mode == 'oversize':
                event('item/agentMessage/delta', threadId=THREAD, turnId=TURN, delta='x' * 66000)
            if mode == 'flood':
                for _ in range(300):
                    event('item/agentMessage/delta', threadId=THREAD, turnId=TURN, delta='x')
            if mode == 'contradiction':
                event('turn/completed', threadId=THREAD,
                      turn={'id': TURN, 'status': 'completed', 'error': None})
        elif method == 'turn/interrupt':
            assert params == {'threadId': THREAD, 'turnId': TURN}
            response(ident, {})
            if mode != 'interrupt-only':
                done(turn, mode, 'interrupted')
        else:
            raise ValueError('unexpected fixture request')


if __name__ == '__main__':
    run()
