"""L2b-1b one-turn controller for fixed stdio tests. Live requests fail closed."""
import argparse
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
import uuid

from . import live_contract as usage
from . import live_worker_contract as c
from . import live_usage
from .l2b_inputs import require
from .live_turn import (Connection, UsageRead, check, history, new_thread_id, terminal_status,
                        thread_params, thread_shape, turn_params, wire_id)
from .live_worker_state import Ledger
from .live_worker_supervisor import FIXTURE, ROOT
from .state import LoopError, digest, now
from .usage import ProtocolError, decision, unknown

DOC = ROOT / 'docs/opening-seed-loop-l2b1b.md'
IO_ERRORS = (OSError, ValueError, KeyError, TypeError, LoopError)
USAGE_TAGS = ('account-before', 'rate-limits', 'account-after')
BENIGN_EVENTS = ('thread/started', 'thread/status/changed', 'turn/started',
                 'thread/tokenUsage/updated', 'account/rateLimits/updated')
TURN_EVENTS = ('turn/completed', 'item/started', 'item/completed', 'item/agentMessage/delta',
               'item/reasoning/textDelta', 'item/reasoning/summaryTextDelta',
               'item/reasoning/summaryPartAdded')
RECOVERABLE = ('manual_pause', 'no_new_task')


def utc():
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class Timing:
    clock: Callable[[], float] = time.monotonic
    wall: Callable[[], datetime] = utc
    poll: float = c.CONTRACT['poll_seconds']
    usage: float = c.CONTRACT['usage_timeout_seconds']
    turn: float = c.CONTRACT['turn_seconds']
    interrupt: float = c.CONTRACT['interrupt_seconds']


def binding():
    files = [*sorted(Path(__file__).parent.glob('*.py')), FIXTURE, DOC, DOC.with_suffix('.example.json')]
    return {'contract_hash': c.CONTRACT_HASH,
            'code_and_doc_sha256': digest({p.name: usage.sha(p) for p in files}),
            'usage_conditions_hash': digest(c.SETTINGS),
            'parent_ref_checks': 'fixed-pins-only-test-origin'}


def initialize(root):
    return Ledger(root).initialize(binding())


class Worker:
    def __init__(self, root, timing=None):
        self.ledger = Ledger(root)
        self.timing = timing or Timing()
        self.connection = None
        self.state = None
        self.interrupt_sent = False
        self.monitor = None
        self.stop_at = None
        self.notes = {}
        self.output_chars = 0
        self.start_confirmed = False
        self.active_turn = None
        self.candidate = None
        self.approval = None
        self.approval_proofs = None

    def save(self, event, proof=None, **values):
        with self.ledger.publication_lock():
            self.commit(event, proof, **values)

    def commit(self, event, proof=None, **values):
        self.state = self.ledger.commit({**self.state, **values}, event, proof)

    def record(self, name, data):
        payload = {'kind': c.KIND, 'origin': 'test', 'task': c.TASK, 'run': self.state['run'],
                   'approval_id': self.state['approval_id'], 'attempt': self.state['attempts'],
                   'contract_hash': c.CONTRACT_HASH, 'at': self.timing.wall().isoformat(),
                   **data}
        return self.ledger.record(f'{name}-{uuid.uuid4().hex}', payload)

    def validate_history(self):
        require(self.ledger.load() == self.state, 'worker_history_changed')

    def connect(self):
        token = uuid.uuid4().hex
        self.save('supervisor_intent', owners=[*self.state['owners'], {'token': token}], cleanup=None)
        directory = self.ledger.owner_dir(token)
        directory.mkdir(parents=True, exist_ok=False)
        self.connection = Connection(directory, token)
        self.connection.send('initialize', {
            'clientInfo': {'name': 'shogi_seed_loop_worker_test', 'title': 'Seed loop test', 'version': '1'},
            'capabilities': {'experimentalApi': False, 'requestAttestation': False}}, 'initialize')
        result = self.connection.response('initialize', self.timing.clock() + self.timing.usage,
                                          self.timing.clock)
        # Fixture marker only. Production initialize.userAgent would not prove the CLI version.
        check(result.get('userAgent') == 'test-stdio/' + usage.CLI, 'cli_version_changed')
        self.connection.send('initialized', None, None)

    def cleanup(self):
        if self.connection is None:
            return
        connection, self.connection = self.connection, None
        if not connection.close():
            self.save('cleanup_unconfirmed', cleanup=False, phase='result_unknown',
                      reason='local_ownership_unconfirmed', quarantined=True)
            return
        token = self.state['owners'][-1]['token']
        proof = self.ledger.owner_result(token)
        self.save('cleanup_confirmed', cleanup=True,
                  owners=[*self.state['owners'][:-1], {'token': token, 'proof': proof}])

    def identity_key(self):
        # Synthetic account only. Fixed test identity must never share the live key.
        return bytes.fromhex(digest(['worker-test-identity', self.state['run']]))

    def new_monitor(self):
        self.monitor = UsageRead(self.connection, self.identity_key(), self.timing.clock,
                                 self.timing.wall, self.timing.usage)

    def audit_record(self, stage, audit, snapshot, fault=None):
        if snapshot is None:
            snapshot = unknown(fault or 'usage_unknown', c.CONFIG['bucket'], usage.CLI,
                               'test-stdio-app-server')
        self.validate_history()
        raw_reason = fault or (audit['reason'] if audit else 'raw_response_unavailable')
        approval_reason = self.approval_reason(audit) if self.approval else None
        checked_at = self.timing.wall()
        reason = raw_reason or approval_reason or decision(snapshot, c.CONFIG, checked_at)
        proof = self.record('usage', {'stage': stage, 'audit': audit, 'usage': snapshot,
                                      'decision': reason, 'boundary_checked_at': checked_at.isoformat(),
                                      'approval_proofs': self.approval_proofs})
        self.save('usage_audited', proof)
        require(self.ledger.evidence(proof)['usage'] == snapshot, 'usage_evidence_changed')
        return reason, snapshot, proof

    def read(self, stage):
        self.new_monitor()
        try:
            while self.timing.clock() < self.monitor.deadline:
                message = self.connection.receive(0.02)
                if message is None:
                    continue
                kind, request_id, result = message
                if kind == 'event':
                    self.preflight_event(request_id, result)
                    continue
                value = self.monitor.accept(kind, request_id, result)
                if value is not None:
                    return self.audit_record(stage, *value)
            raise ProtocolError('usage_timeout')
        except ProtocolError as exc:
            return self.audit_record(stage, *self.monitor.evidence(), fault=exc.reason)
        finally:
            self.monitor = None

    def preflight_event(self, method, params):
        check(method in ('thread/started', 'thread/status/changed', 'account/rateLimits/updated'),
              'unexpected_preflight_notification')

    def preflight_rpc(self, method, params, tag):
        self.connection.send(method, params, tag)
        deadline = self.timing.clock() + self.timing.usage
        while self.timing.clock() < deadline:
            message = self.connection.receive(0.02)
            if message is None:
                continue
            kind, request_id, result = message
            if kind == 'event':
                self.preflight_event(request_id, result)
                continue
            check(kind == tag and result is not None, 'preflight_rpc_error')
            return result
        raise ProtocolError('preflight_rpc_timeout')

    def approve(self, ident, phrase):
        with self.ledger.worker_lock():
            self.state = self.ledger.load()
            ref, candidate = self.find(ident, 'candidate')
            proof = self.ledger.evidence(candidate['observation'])
            require(candidate['binding'] == binding() and proof['origin'] == 'test',
                    'test_candidate_changed')
            require(phrase == 'APPROVE-TEST ' + digest(candidate), 'test_confirmation_mismatch')
            require(not any(item['name'] == 'approval-' + ident for item in self.state['evidence']),
                    'test_approval_already_exists')
            confirmation = self.ledger.record('approval-' + ident, {
                'kind': c.KIND + '-approval', 'version': 1, 'origin': 'test',
                'scope': c.CONTRACT['approval_scope'], 'candidate': ref,
                'binding': candidate['binding'], 'actor': 'test_operator',
                'approved_at': self.timing.wall().isoformat(),
                'confirmation_hash': digest(phrase)})
            self.save('test_approval_recorded', confirmation)

    def find(self, ident, stage):
        require(isinstance(ident, str) and len(ident) == 32 and all(x in '0123456789abcdef' for x in ident),
                'test_approval_required')
        refs = [item for item in self.state['evidence'] if item['name'] == stage + '-' + ident]
        require(len(refs) == 1, 'test_approval_required')
        return refs[0], self.ledger.evidence(refs[0])

    def observe(self):
        with self.ledger.worker_lock():
            self.state = self.ledger.load()
            self.ledger.verify_owners(self.state)
            require(self.state['attempts'] == 0 and self.state['pending'] is None,
                    'prior_attempt_or_intent_requires_recovery')
            current_binding = binding()
            try:
                self.connect()
                reason, _, proof = self.read('observation')
            finally:
                self.cleanup()
            require(self.state['cleanup'] is True and reason is None, reason or 'local_ownership_unconfirmed')
            audit = self.ledger.evidence(proof)['audit']
            ident = uuid.uuid4().hex
            candidate = {'kind': c.KIND + '-candidate', 'version': 1, 'origin': 'test',
                         'scope': c.CONTRACT['approval_scope'], 'run': self.state['run'],
                         'status': 'pending-test-confirmation', 'created_at': self.timing.wall().isoformat(),
                         'candidate_id': ident, 'binding': current_binding, 'account': audit['account'],
                         'metadata': audit['metadata'], 'observation': proof,
                         'observation_owner': self.state['owners'][-1]['proof']}
            # Candidate evidence can include synthetic HMACs, kept on disk.
            ref = self.ledger.record('candidate-' + ident, candidate)
            self.save('test_candidate_created', ref)
            return {'candidate_id': ident, 'candidate_hash': digest(candidate),
                    'scope': c.CONTRACT['approval_scope']}

    def load_approval(self, ident):
        a_ref, self.approval = self.find(ident, 'approval')
        c_ref, self.candidate = self.find(ident, 'candidate')
        require(self.approval['candidate'] == c_ref, 'test_approval_evidence_changed')
        self.approval_proofs = {'approval': a_ref, 'candidate': c_ref}

    def approval_reason(self, audit=None):
        a, candidate = self.approval, self.candidate
        try:
            require(a['kind'] == c.KIND + '-approval' and a['version'] == 1 and
                    candidate['kind'] == c.KIND + '-candidate' and candidate['version'] == 1 and
                    a['origin'] == candidate['origin'] == 'test' and
                    a['scope'] == candidate['scope'] == c.CONTRACT['approval_scope'] and
                    a['binding'] == candidate['binding'] == binding() and
                    candidate['run'] == self.state['run'] and a['actor'] == 'test_operator' and
                    a['confirmation_hash'] == digest('APPROVE-TEST ' + digest(candidate)),
                    'test_approval_binding_changed')
            require(candidate['candidate_id'] not in self.state['invalidated'], 'test_approval_invalidated')
            observation = self.ledger.evidence(candidate['observation'])
            require(observation['stage'] == 'observation' and observation['decision'] is None and
                    observation['run'] == candidate['run'] and
                    self.ledger.owner_result(candidate['observation_owner']['token']) ==
                    candidate['observation_owner'], 'test_observation_evidence_changed')
            if audit is not None:
                require(audit['account'] == candidate['account'], 'account_conditions_changed')
                meta = {k: v for k, v in audit['metadata'].items() if k != 'individual_limit'}
                expected = {k: v for k, v in candidate['metadata'].items() if k != 'individual_limit'}
                require(meta == expected and
                        ((audit['metadata'].get('individual_limit') is None) ==
                         (candidate['metadata'].get('individual_limit') is None)),
                        'permission_conditions_changed')
            approved = datetime.fromisoformat(a['approved_at'])
            created = datetime.fromisoformat(candidate['created_at'])
            require(approved >= created and 0 <= (self.timing.wall() - approved).total_seconds()
                    <= live_usage.APPROVAL_MAX_AGE, 'test_approval_stale')
        except IO_ERRORS as exc:
            return str(exc) if isinstance(exc, LoopError) else 'test_approval_evidence_unavailable'
        return None

    def invalidate(self, reason):
        if reason in (*RECOVERABLE, 'budget_stop', 'turn_timeout', 'turn_failed', 'output_rejected'):
            return self.state['invalidated']
        ident = self.state['approval_id']
        return sorted(set(self.state['invalidated']) | ({ident} if ident else set()))

    def hold(self, reason):
        self.save('stopped', phase='stopped', reason=reason, invalidated=self.invalidate(reason))

    def boundary(self, gate, *, drain_reserved=False):
        # Called inside publication lock, after any wait. No stdio is awaited here.
        self.validate_history()
        reason, snapshot, proof = gate
        saved = self.ledger.evidence(proof)
        if reason is None or reason == 'no_new_task':
            reason = (self.approval_reason(saved['audit']) or
                      decision(snapshot, c.CONFIG, self.timing.wall()) or reason)
        if reason is not None:
            return reason
        if self.ledger.paused() and not drain_reserved:
            return 'manual_pause'
        return None

    def reserve(self, stage, gate):
        with self.ledger.publication_lock():
            reason = self.boundary(gate)
            if reason:
                self.commit('boundary_rejected', phase='stopped', reason=reason,
                            invalidated=self.invalidate(reason))
                return None
            req_id = self.connection.next_id + 1
            intent = {'method': stage, 'request_id': req_id, 'created_at': now(),
                      'gate': gate[2]}
            values = {'pending': intent, 'phase': 'thread_reserved'}
            if stage == 'turn/start':
                require(self.state['attempts'] == 0, 'attempt_limit_reached')
                values.update(attempts=1, message=uuid.uuid4().hex, phase='turn_reserved')
                intent.update(thread=self.state['thread'], client_message=values['message'],
                              timeout_seconds=self.timing.turn,
                              params_hash=digest(turn_params(self.state['thread'], values['message'])))
            else:
                intent['params_hash'] = digest(thread_params(self.ledger.sandbox))
            proof = self.record('intent', intent)
            # Recheck time and current inputs after persisting intent, before charging the attempt.
            reason = self.boundary(gate)
            if reason:
                self.commit('intent_unsent', proof, phase='stopped', reason=reason,
                            invalidated=self.invalidate(reason))
                return None
            self.commit('request_reserved', proof, **values)
            reason = self.boundary(gate, drain_reserved=stage == 'turn/start')
            if reason:
                self.commit('reserved_request_unsent', phase='stopped', reason=reason,
                            pending=None, invalidated=self.invalidate(reason), quarantined=stage == 'turn/start')
                return None
            return req_id

    def start_thread(self, gate):
        req_id = self.reserve('thread/start', gate)
        if req_id is None:
            return False
        result = self.preflight_rpc('thread/start', thread_params(self.ledger.sandbox), 'thread-start')
        thread_id = new_thread_id(result, self.ledger.sandbox)
        proof = self.record('effective-thread', {key: result[key] for key in
                            ('model', 'modelProvider', 'serviceTier', 'approvalPolicy', 'sandbox',
                             'reasoningEffort')})
        self.save('thread_confirmed', proof, thread=thread_id, pending=None, phase='thread_created')
        return True

    def read_thread(self, tag):
        self.connection.send('thread/read', {'threadId': self.state['thread'], 'includeTurns': True}, tag)

    def empty_thread(self):
        result = self.preflight_rpc('thread/read', {'threadId': self.state['thread'], 'includeTurns': True},
                                    'pre-turn-history')
        thread = thread_shape(result, self.ledger.sandbox, expected=self.state['thread'])
        check(thread['turns'] == [] and thread.get('status') == {'type': 'idle'}, 'dedicated_thread_not_empty')

    def active_event(self, method, params):
        check(method in (*BENIGN_EVENTS, *TURN_EVENTS), 'unexpected_active_notification')
        if method == 'account/rateLimits/updated':
            return  # A notification is never a usage snapshot.
        if method == 'thread/started':
            raise ProtocolError('unexpected_thread_started')
        if params.get('threadId') != self.state['thread']:
            check(isinstance(params.get('threadId'), str), 'unattributed_notification')
            return
        event_turn = params.get('turn', {})
        check(isinstance(event_turn, dict), 'malformed_notification')
        event_id = params.get('turnId') or event_turn.get('id')
        if event_id is not None and self.active_turn not in (None, event_id):
            return
        if method == 'turn/completed':
            status = terminal_status(event_turn)
            check(status != 'inProgress', 'nonterminal_completion_notification')
            note = (event_turn['id'], status)
            check(self.notes.get(note[0], status) == status, 'conflicting_terminal_notifications')
            self.notes[note[0]] = status
        elif method == 'item/started' or method == 'item/completed':
            check(isinstance(params.get('item'), dict) and
                  params['item'].get('type') in ('userMessage', 'agentMessage', 'reasoning'),
                  'unexpected_tool_or_item')
        elif method == 'item/agentMessage/delta':
            delta = params.get('delta')
            check(isinstance(delta, str), 'malformed_output_delta')
            self.output_chars += len(delta)
            check(self.output_chars <= len(c.OUTPUT), 'output_limit')

    def stop_active(self, reason):
        if self.stop_at is not None:
            return
        self.stop_at = self.timing.clock() + self.timing.interrupt
        try:
            self.save('active_stop', phase='stopping', reason=reason, quarantined=True,
                      invalidated=self.invalidate(reason))
        except IO_ERRORS:
            # Existing turn intent still prevents another start. Attempt interrupt first.
            self.state.update(reason=reason, quarantined=True, invalidated=self.invalidate(reason))

    def interrupt(self):
        if self.interrupt_sent or self.active_turn is None:
            return
        self.interrupt_sent = True
        request_id = self.connection.next_id + 1
        try:
            proof = self.record('interrupt', {'thread': self.state['thread'], 'turn': self.active_turn,
                                               'request_id': request_id, 'reason': self.state['reason']})
            self.save('interrupt_intent', proof, interrupt=True)
        except IO_ERRORS:
            pass
        self.connection.send('turn/interrupt', {'threadId': self.state['thread'],
                                                'turnId': self.active_turn}, 'interrupt')

    def terminal(self, result):
        proof = history(result, self.ledger.sandbox, self.state['thread'],
                        self.state['message'], self.active_turn)
        if self.active_turn is None:
            self.active_turn = proof['turn']
            record = self.record('turn-identity', proof)
            self.save('turn_reconciled', record, turn=self.active_turn, pending=None)
        note = self.notes.get(self.active_turn)
        if proof['status'] == 'inProgress':
            check(note is None, 'terminal_history_contradiction')
            return False
        check(note in (None, proof['status']), 'terminal_history_contradiction')
        candidate = (self.start_confirmed and proof['no_tools'] and proof['exact'] and
                     proof['status'] == 'completed' and not self.state['quarantined'] and
                     self.stop_at is None)
        record = self.record('terminal', proof)
        self.save('terminal_observed', record, remote=proof['status'], phase='terminal_observed',
                  reason=self.state['reason'] or (None if candidate else
                         ('output_rejected' if proof['status'] == 'completed' else 'turn_failed')),
                  quarantined=not candidate, output=proof['output_hash'])
        return True

    def active(self, gate):
        request_id = self.reserve('turn/start', gate)
        if request_id is None:
            return
        started = self.timing.clock()
        turn_deadline = started + self.timing.turn
        ack_deadline = started + min(self.timing.turn, self.timing.usage)
        poll_deadline = started + self.timing.poll
        self.connection.send('turn/start', turn_params(self.state['thread'], self.state['message']), 'turn-start')
        latest = gate[1]
        recovery_requested = False
        history_requested = False
        transport_failed = False
        while True:
            tick = self.timing.clock()
            if self.stop_at is not None and tick >= self.stop_at:
                break
            try:
                if self.stop_at is None:
                    reason = decision(latest, c.CONFIG, self.timing.wall())
                    if self.ledger.paused() and not self.state['pause_seen']:
                        self.save('pause_drain', pause_seen=True)
                    if tick >= turn_deadline:
                        self.stop_active('turn_timeout')
                    elif not self.start_confirmed and tick >= ack_deadline:
                        self.stop_active('turn_start_response_unknown')
                    elif (self.timing.wall() - datetime.fromisoformat(
                            self.approval['approved_at'])).total_seconds() > live_usage.APPROVAL_MAX_AGE:
                        self.stop_active('test_approval_stale')
                    elif reason not in (None, 'no_new_task'):
                        self.stop_active(reason)
                    elif tick >= poll_deadline and self.monitor is None:
                        poll_deadline = tick + self.timing.poll
                        self.new_monitor()
                    if self.monitor is not None and tick >= self.monitor.deadline:
                        self.stop_active('usage_timeout')
                        self.audit_record('active', *self.monitor.evidence(), fault='usage_timeout')
                        self.monitor = None
                if self.stop_at is not None:
                    if self.active_turn is not None:
                        self.interrupt()
                    elif not recovery_requested:
                        recovery_requested = True
                        self.read_thread('terminal-read')
                if self.active_turn in self.notes and not history_requested:
                    history_requested = True
                    self.read_thread('terminal-read')
                if transport_failed:
                    time.sleep(0.01)
                    continue
                response = self.connection.receive(0.01)
                if response is None:
                    continue
                kind, rid, payload = response
                if kind == 'event':
                    self.active_event(rid, payload)
                elif kind == 'turn-start':
                    check(payload is not None and rid == request_id, 'turn_start_response_unknown')
                    turn = payload.get('turn')
                    check(terminal_status(turn) == 'inProgress' and
                          self.active_turn in (None, turn['id']), 'turn_start_response_mismatch')
                    self.active_turn = turn['id']
                    self.start_confirmed = True
                    proof = self.record('turn-response', {'request_id': rid, 'turn': self.active_turn,
                                                         'status': 'inProgress'})
                    self.save('turn_acknowledged', proof,
                              phase='in_progress' if self.stop_at is None else 'stopping',
                              turn=self.active_turn, pending=None)
                elif kind in USAGE_TAGS:
                    if self.monitor is None:
                        continue  # A timed-out response cannot revive the observation.
                    value = self.monitor.accept(kind, rid, payload)
                    if value is not None:
                        reason, latest, _ = self.audit_record('active', *value)
                        self.monitor = None
                        if reason == 'no_new_task':
                            self.save('drain_only', no_new_stage=True)
                        elif reason is not None:
                            self.stop_active(reason)
                        if self.active_turn and not history_requested:
                            history_requested = True
                            self.read_thread('terminal-read')
                elif kind == 'interrupt':
                    proof = self.record('interrupt-response', {'request_id': rid, 'acknowledged': payload == {}})
                    self.save('interrupt_response', proof)
                    if not history_requested:
                        history_requested = True
                        self.read_thread('terminal-read')
                elif kind == 'terminal-read':
                    check(payload is not None, 'terminal_read_failed')
                    if self.terminal(payload):
                        if self.monitor is not None:
                            self.finish_pending_monitor()
                        return
                    history_requested = False
                else:
                    raise ProtocolError('unexpected_active_response')
            except ProtocolError as exc:
                self.stop_active(exc.reason)
                if self.monitor is not None and exc.reason != 'usage_timeout':
                    try:
                        self.audit_record('active', *self.monitor.evidence(), fault=exc.reason)
                    except IO_ERRORS:
                        pass
                    self.monitor = None
                if self.connection.fault:
                    transport_failed = True
            except IO_ERRORS:
                self.stop_active('active_evidence_or_local_io_failed')
            except KeyboardInterrupt:
                self.stop_active('controller_interrupted')
        self.save('remote_terminal_unknown', phase='result_unknown', quarantined=True,
                  reason=self.state['reason'] or 'remote_terminal_unknown')

    def finish_pending_monitor(self):
        monitor = self.monitor
        self.monitor = None
        if self.stop_at is not None:
            self.audit_record('active', *monitor.evidence(), fault='usage_read_cancelled_after_stop')
            return
        try:
            while self.timing.clock() < monitor.deadline:
                message = self.connection.receive(0.01)
                if message is None:
                    continue
                kind, rid, payload = message
                if kind == 'event':
                    self.active_event(rid, payload)
                    continue
                check(kind in USAGE_TAGS, 'unexpected_final_poll_message')
                value = monitor.accept(kind, rid, payload)
                if value is not None:
                    reason, _, _ = self.audit_record('active', *value)
                    if reason == 'no_new_task':
                        self.save('drain_only', no_new_stage=True)
                    elif reason:
                        self.save('terminal_output_quarantined', reason=reason, quarantined=True,
                                  invalidated=self.invalidate(reason))
                    return
            raise ProtocolError('usage_timeout')
        except ProtocolError as exc:
            self.audit_record('active', *monitor.evidence(), fault=exc.reason)
            self.save('terminal_output_quarantined', reason=exc.reason, quarantined=True,
                      invalidated=self.invalidate(exc.reason))

    def completion(self, gate, *, adopting=False):
        with self.ledger.publication_lock():
            self.ledger.verify_owners(self.state)
            reason = self.boundary(gate)
            reason = reason or ('no_new_task' if self.state['no_new_stage'] and not adopting else None)
            quarantined = self.state['quarantined'] or (reason is not None and reason not in RECOVERABLE)
            self.commit('completion_gate', phase='stopped' if reason else 'completed', reason=reason,
                        quarantined=quarantined, invalidated=self.invalidate(reason) if reason else
                        self.state['invalidated'], approval_open=False)

    def recover_unknown(self):
        result = self.preflight_rpc('thread/read', {'threadId': self.state['thread'], 'includeTurns': True},
                                    'recovery-history')
        self.active_turn = self.state['turn']
        proof = history(result, self.ledger.sandbox, self.state['thread'],
                        self.state['message'], self.active_turn)
        record = self.record('recovery', proof)
        terminal = proof['status'] if proof['status'] != 'inProgress' else None
        self.save('remote_status_reconciled', record, phase='result_unknown', quarantined=True,
                  turn=proof['turn'], remote=terminal, reason='recovered_quarantined' if terminal else
                  'remote_terminal_unknown')

    def execute(self, used):
        self.connect()
        if not used:
            gate = self.read('before-thread')
            if gate[0]:
                self.hold(gate[0])
                return None
            if self.state['thread'] is None and not self.start_thread(gate):
                return None
            self.empty_thread()
            self.active(self.read('before-turn'))
        if self.state['remote'] == 'completed' and not self.state['quarantined']:
            return self.read('completion')
        return None

    def run(self, ident, *, resume=False):
        with self.ledger.worker_lock():
            self.state = self.ledger.load()
            self.ledger.verify_owners(self.state)
            if self.state['phase'] == 'completed':
                raise ProtocolError('already_completed')
            used = self.state['attempts'] == 1
            if used or self.state['pending'] is not None:
                check(resume and ident == self.state['approval_id'], 'prior_intent_or_attempt_requires_recovery')
            if self.state['pending'] and self.state['pending']['method'] == 'thread/start':
                raise ProtocolError('thread_start_result_unknown')
            if (used and self.state['remote'] is None and
                    (not self.state['quarantined'] or self.state['phase'] == 'result_unknown')):
                try:
                    self.connect()
                    self.recover_unknown()
                finally:
                    self.cleanup()
                return self.state
            if used:
                check(self.state['remote'] == 'completed' and not self.state['quarantined'] and
                      self.state['output'] == digest(c.OUTPUT), 'attempt_limit_reached')
            if self.state['approval_open']:
                # An interrupted preflight cannot silently resurrect its approval.
                self.save('approval_history_unknown',
                          invalidated=self.invalidate('approval_history_unknown'), approval_open=False)
            if ident is None:
                raise ProtocolError('test_approval_required')
            self.load_approval(ident)
            reason = self.approval_reason()
            if reason:
                self.save('test_approval_rejected', invalidated=sorted(set(self.state['invalidated']) | {ident}))
                raise ProtocolError(reason)
            with self.ledger.publication_lock():
                if self.ledger.paused():
                    if not resume:
                        self.commit('paused_before_start', phase='stopped', reason='manual_pause')
                        return self.state
                    self.commit('pause_acknowledged', reason=None)
                    self.ledger.pause_path().unlink()
                self.commit('preflight', phase='preflight', reason=None,
                            approval_id=ident, approval_open=True)
            try:
                gate = self.execute(used)
            except ProtocolError as exc:
                self.hold(exc.reason)
                if self.state['attempts'] and self.state['remote'] is None:
                    self.save('result_unknown', phase='result_unknown', quarantined=True)
                gate = None
            finally:
                self.cleanup()
            if gate is not None and self.state['cleanup'] is True:
                self.completion(gate, adopting=used and resume)
            else:
                phase = 'stopped' if self.state['phase'] == 'terminal_observed' else self.state['phase']
                self.save('operation_closed', approval_open=False, phase=phase)
            return self.state


def summary(state):
    return {key: state[key] for key in ('phase', 'reason', 'attempts', 'repairs', 'remote',
                                       'cleanup', 'quarantined', 'no_new_stage')}


def main(argv=None):
    p = argparse.ArgumentParser(description='Fixed one-turn stdio preparation')
    p.add_argument('action', choices=('contract', 'init', 'observe', 'approve', 'start', 'status', 'pause', 'resume'))
    modes = p.add_mutually_exclusive_group()
    modes.add_argument('--test-origin', action='store_true')
    modes.add_argument('--live-worker', action='store_true')
    p.add_argument('--task', choices=(c.TASK,))
    p.add_argument('--approval-id')
    p.add_argument('--confirm-test')
    args = p.parse_args(argv)

    def emit(value, code=0):
        print(json.dumps({'worker_connected': False, 'worker_start_permitted': False, **value},
                         ensure_ascii=True))
        return code

    if args.action == 'contract':
        return emit({'contract': c.CONTRACT, 'contract_hash': c.CONTRACT_HASH})
    if args.live_worker:
        return emit({'phase': 'held', 'reason': c.LIVE_BLOCKER}, 3)
    if not args.test_origin or args.task != c.TASK:
        return emit({'reason': 'explicit_origin_and_fixed_task_required'}, 2)
    root = Path.cwd()
    worker = Worker(root)
    try:
        if args.action == 'init':
            return emit(summary(initialize(root)))
        if args.action == 'observe':
            return emit(worker.observe())
        if args.action == 'approve':
            worker.approve(args.approval_id, args.confirm_test)
            return emit({'origin': 'test', 'approval_id': args.approval_id})
        if args.action == 'pause':
            worker.ledger.pause()
            return emit({'pause_requested': True})
        if args.action == 'status':
            with worker.ledger.publication_lock():
                state = worker.ledger.load()
                paused = worker.ledger.paused()
                worker.ledger.verify_owners(state, recorded_only=True)
            return emit({**summary(state), 'pause_requested': paused})
        state = worker.run(args.approval_id, resume=args.action == 'resume')
        return emit(summary(state), 0 if state['phase'] == 'completed' else 3)
    except ProtocolError as exc:
        return emit({'reason': exc.reason}, 3)
    except KeyboardInterrupt:
        return emit({'reason': 'controller_interrupted'}, 3)
    except IO_ERRORS:
        return emit({'reason': 'operation_input_lock_or_evidence_error'}, 2)


if __name__ == '__main__':
    raise SystemExit(main())
