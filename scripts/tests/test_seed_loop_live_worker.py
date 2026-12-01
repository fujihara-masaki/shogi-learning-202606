"""L2b-1b fixed stdio, real persistence, ownership, and separate process recovery."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from scripts.seed_loop import live_worker as worker
from scripts.seed_loop import live_worker_contract as c
from scripts.seed_loop.live_worker_state import Ledger
from scripts.seed_loop.state import LoopError, atomic_json
from scripts.seed_loop.usage import ProtocolError, decision

ROOT = Path(__file__).resolve().parents[2]
TIMING = worker.Timing(poll=0.12, usage=4, turn=0.7, interrupt=0.28)
TEST_ARGS = ['--test-origin', '--task', c.TASK]


class Case:
    def __init__(self, root, *, approval_timing=None):
        self.root = root
        self.ledger = Ledger(root)
        worker.initialize(root)
        w = worker.Worker(root, approval_timing)
        candidate = w.observe()
        self.id = candidate['candidate_id']
        w.approve(self.id, 'APPROVE-TEST ' + candidate['candidate_hash'])

    def scenario(self, mode='normal', **settings):
        atomic_json(self.ledger.sandbox / 'scenario.json', {'mode': mode, **settings})

    def run(self, *, resume=False, timing=TIMING):
        return worker.Worker(self.root, timing).run(self.id, resume=resume)

    def trace(self):
        data = (self.ledger.sandbox / 'mock-methods.jsonl').read_text(encoding='utf-8')
        return [json.loads(line) for line in data.splitlines() if line.endswith('}')]

    def count(self, method):
        return sum(req['method'] == method for req in self.trace())

    def records(self, prefix):
        return [self.ledger.evidence(ref) for ref in self.ledger.load()['evidence']
                if ref['name'].startswith(prefix + '-')]

    def cli(self, action, *, with_approval=True):
        command = [sys.executable, '-m', 'scripts.seed_loop.live_worker', action, *TEST_ARGS]
        if with_approval:
            command += ['--approval-id', self.id]
        return command


@contextmanager
def case(*, approval_timing=None):
    with tempfile.TemporaryDirectory(prefix='L2b worker 日本語 空白 ') as directory:
        yield Case(Path(directory), approval_timing=approval_timing)


def eventually(predicate):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if predicate():
            return
        threading.Event().wait(0.01)
    raise AssertionError('fixture synchronization timed out')


@contextmanager
def separate(args, root):
    env = dict(os.environ)
    env['PYTHONPATH'] = str(ROOT)
    child = subprocess.Popen(args, cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        yield child
    finally:
        if child.poll() is None:
            child.kill()
        child.communicate(timeout=12)


def settle(child):
    try:
        stdout, stderr = child.communicate(timeout=15)
    finally:
        if child.poll() is None:
            child.kill()
            child.communicate(timeout=12)
    if stderr:
        raise AssertionError(stderr.decode(errors='replace'))
    return child.returncode, json.loads(stdout)


class WorkerTests(unittest.TestCase):
    def test_live_cli_held_before_path_or_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            with separate([sys.executable, '-m', 'scripts.seed_loop.live_worker', 'start',
                           '--live-worker', '--task', c.TASK], directory) as process:
                code, state = settle(process)
            self.assertEqual((code, state['reason']), (3, c.LIVE_BLOCKER))
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_completed_status_and_start_resume_leave_history_unchanged(self):
        with case() as f:
            controller = worker.Worker(f.root)
            other = controller.observe()
            controller.approve(other['candidate_id'], 'APPROVE-TEST ' + other['candidate_hash'])
            completed = f.run()
            self.assertEqual(completed['phase'], 'completed')
            checkpoint = f.ledger.checkpoint.read_bytes()
            trace = f.trace()
            self.assertEqual(f.count('turn/start'), 1)
            f.scenario(used=30)

            for paused in (False, True):
                if paused:
                    with separate(f.cli('pause', with_approval=False), f.root) as child:
                        self.assertEqual(settle(child)[0], 0)
                marker = f.ledger.pause_path().read_bytes() if paused else None
                with separate(f.cli('status', with_approval=False), f.root) as child:
                    code, status = settle(child)
                self.assertEqual((code, status['phase'], status['attempts'], status['repairs']),
                                 (0, 'completed', 1, 0))
                self.assertEqual(status['pause_requested'], paused)
                for action in ('start', 'resume'):
                    for approval, ident in (('original', f.id), ('missing', None),
                                            ('different', other['candidate_id'])):
                        with self.subTest(action=action, approval=approval, paused=paused):
                            args = f.cli(action, with_approval=False)
                            if ident is not None:
                                args += ['--approval-id', ident]
                            with separate(args, f.root) as child:
                                code, result = settle(child)
                            self.assertEqual((code, result['reason']), (3, 'already_completed'))
                            self.assertFalse(result['worker_connected'])
                            self.assertFalse(result['worker_start_permitted'])
                            self.assertEqual(f.trace(), trace)
                self.assertEqual(f.ledger.paused(), paused)
                if paused:
                    self.assertEqual(f.ledger.pause_path().read_bytes(), marker)
                self.assertEqual(f.ledger.checkpoint.read_bytes(), checkpoint)
                self.assertEqual(f.ledger.load(), completed)

    def test_completed_start_resume_with_expired_approval(self):
        past = datetime.now(timezone.utc) - timedelta(hours=25)
        timing = worker.Timing(wall=lambda: past)
        with case(approval_timing=timing) as f:
            completed = f.run(timing=timing)
            self.assertEqual((completed['phase'], completed['attempts'], completed['repairs']),
                             ('completed', 1, 0))
            self.assertEqual(f.count('turn/start'), 1)
            trace = f.trace()
            for action in ('start', 'resume'):
                with self.subTest(action=action), separate(f.cli(action), f.root) as child:
                    code, result = settle(child)
                    self.assertEqual((code, result['reason']), (3, 'already_completed'))
                    self.assertEqual(f.trace(), trace)
                    self.assertEqual(f.ledger.load(), completed)

    def test_completed_status_start_resume_reject_missing_evidence(self):
        for missing in ('terminal', 'ownership'):
            with self.subTest(missing=missing), case() as f:
                completed = f.run()
                self.assertEqual((completed['phase'], completed['attempts'], completed['repairs']),
                                 ('completed', 1, 0))
                self.assertEqual(f.count('turn/start'), 1)
                checkpoint = f.ledger.checkpoint.read_bytes()
                trace = f.trace()
                if missing == 'terminal':
                    proof = next(p for p in completed['evidence'] if p['name'].startswith('terminal-'))
                    path = f.ledger.directory / 'evidence' / (proof['name'] + '.json')
                else:
                    path = f.ledger.owner_dir(completed['owners'][-1]['token']) / 'result.json'
                path.unlink()
                for action in ('status', 'start', 'resume'):
                    with self.subTest(action=action), separate(f.cli(action), f.root) as child:
                        code, result = settle(child)
                        self.assertEqual((code, result['reason']),
                                         (2, 'operation_input_lock_or_evidence_error'))
                        self.assertEqual(f.trace(), trace)
                        self.assertEqual(f.ledger.checkpoint.read_bytes(), checkpoint)

    def test_unapproved_old_and_other_run_ids_cannot_start(self):
        with case() as f:
            before = f.count('initialize')
            for ident in (None, '0' * 32, 'seed-loop-live-approval'):
                with self.subTest(ident=ident), self.assertRaises((LoopError, ProtocolError)):
                    worker.Worker(f.root).run(ident)
            self.assertEqual(f.count('initialize'), before)
            self.assertEqual(f.ledger.load()['attempts'], 0)

    def test_stale_or_changed_approval_rejected_without_stdio(self):
        with case() as f:
            before = f.count('initialize')
            future = worker.Timing(wall=lambda: datetime.now(timezone.utc) + timedelta(days=2))
            with self.assertRaisesRegex(ProtocolError, 'test_approval_stale'):
                f.run(timing=future)
            with self.assertRaisesRegex(ProtocolError, 'test_approval_invalidated'):
                f.run()
            self.assertEqual(f.count('initialize'), before)
        with case() as f:
            before = f.count('initialize')
            with patch.object(worker, 'binding', return_value={}):
                with self.assertRaisesRegex(ProtocolError, 'test_approval_binding_changed'):
                    f.run()
            with self.assertRaisesRegex(ProtocolError, 'test_approval_invalidated'):
                f.run()
            self.assertEqual(f.count('initialize'), before)

    def test_next_candidate_cannot_reuse_test_confirmation(self):
        with case() as f:
            w = worker.Worker(f.root)
            nxt = w.observe()
            with self.assertRaisesRegex(LoopError, 'test_confirmation_mismatch'):
                w.approve(nxt['candidate_id'], 'APPROVE-TEST ' + '0' * 64)
            with self.assertRaisesRegex(LoopError, 'test_approval_required'):
                w.run(nxt['candidate_id'])
            self.assertEqual(f.count('thread/start'), 0)

    def test_fixture_version_is_checked_before_thread_creation(self):
        with case() as f:
            f.scenario('version')
            state = f.run()
            self.assertEqual((state['reason'], state['attempts']), ('cli_version_changed', 0))
            self.assertEqual(f.count('thread/start'), 0)

    def test_normal_and_early_terminal_and_history_only(self):
        for mode in ('normal', 'early-terminal', 'foreign-early', 'no-notify'):
            with self.subTest(mode=mode), case() as f:
                f.scenario(mode)
                state = f.run()
                self.assertEqual((state['phase'], state['remote'], state['cleanup'], state['repairs']),
                                 ('completed', 'completed', True, 0))
                self.assertEqual(f.count('thread/start'), 1)
                self.assertEqual(f.count('turn/start'), 1)
                self.assertEqual(f.count('turn/interrupt'), 0)
                self.assertEqual(f.records('usage')[-1]['stage'], 'completion')
                f.ledger.verify_owners(state)
                if os.name == 'nt':
                    shims = sorted(f.ledger.directory.glob('owners/*/*.cmd'))
                    self.assertEqual(len(shims), 2)
                    self.assertIn(b'\r\n', shims[-1].read_bytes())
                    self.assertIn('日本語', str(shims[-1].resolve()))

    def test_preflight_integer_thresholds(self):
        for used in (24, 25, 29, 30):
            with self.subTest(used=used), case() as f:
                f.scenario(used=used)
                s = f.run()
                self.assertEqual(s['attempts'], int(used < 25))
                self.assertEqual(f.count('thread/start'), int(used < 25))
                self.assertEqual(s['reason'], None if used < 25 else
                                 'no_new_task' if used < 30 else 'budget_stop')

    def test_shared_decision_fraction_and_all_windows(self):
        wall = datetime.now(timezone.utc)
        def evaluate(primary, secondary, age=0, reset=None):
            sample = {'status': 'known', 'bucket': 'codex',
                      'observed_at': (wall - timedelta(seconds=age)).isoformat(),
                      'windows': {'primary': {'used_percent': primary, 'resets_at': reset},
                                  'secondary': {'used_percent': secondary}}}
            return decision(sample, {**c.CONFIG, 'windows': ['primary', 'secondary']}, wall)
        self.assertIsNone(evaluate(24.99, 0, age=120))
        self.assertEqual(evaluate(4, 29.99), 'no_new_task')
        self.assertEqual(evaluate(4, 30), 'budget_stop')
        self.assertEqual(evaluate(4, 0, age=-1), 'usage_stale')
        self.assertEqual(evaluate(4, 0, age=121), 'usage_stale')
        self.assertEqual(evaluate(4, 0, age=2, reset=int(wall.timestamp())), 'usage_stale')

    def test_active_drain_latched_until_explicit_fresh_resume(self):
        for used in (25, 29):
            with self.subTest(used=used), case() as f:
                f.scenario('drain', active_used=used)
                s = f.run()
                self.assertEqual((s['phase'], s['reason'], s['remote'], s['no_new_stage']),
                                 ('stopped', 'no_new_task', 'completed', True))
                self.assertEqual(f.count('turn/interrupt'), 0)
                reads = f.count('account/rateLimits/read')
                f.scenario(used=25)
                self.assertEqual(f.run(resume=True)['reason'], 'no_new_task')
                self.assertEqual(f.count('account/rateLimits/read'), reads + 1)
                self.assertEqual(f.count('turn/start'), 1)
                f.scenario(used=1)
                terminal = next(p for p in s['evidence'] if p['name'].startswith('terminal-'))
                evidence = f.ledger.directory / 'evidence' / (terminal['name'] + '.json')
                saved = evidence.read_bytes()
                trace = f.trace()
                evidence.unlink()
                try:
                    with separate(f.cli('resume'), f.root) as child:
                        self.assertEqual(settle(child)[0], 2)
                    self.assertEqual(f.trace(), trace)
                finally:
                    evidence.write_bytes(saved)
                with separate(f.cli('resume'), f.root) as child:
                    code, resumed = settle(child)
                self.assertEqual((code, resumed['phase'], f.count('turn/start')), (0, 'completed', 1))
                self.assertEqual((resumed['attempts'], resumed['repairs']), (1, 0))
                self.assertEqual(f.count('account/rateLimits/read'), reads + 2)

    def test_active_faults_interrupt_same_turn_once(self):
        cases = {'hold': 'budget_stop', 'unknown': 'window_invalid_or_missing',
                 'route': 'account_changed_during_read', 'window': 'window_duration_changed',
                 'identity': 'routing_usage_account_mismatch', 'permission': 'server_usage_denied',
                 'usage-rpc-error': 'usage_rpc_error'}
        for mode, reason in cases.items():
            with self.subTest(mode=mode), case() as f:
                f.scenario(mode, active_used=30 if mode == 'hold' else 1)
                s = f.run()
                self.assertEqual((s['reason'], s['remote'], s['quarantined']), (reason, 'interrupted', True))
                self.assertEqual(f.count('turn/interrupt'), 1)
                requests = [r for r in f.trace() if r['method'] == 'turn/interrupt']
                self.assertEqual(requests[0]['params'], {'threadId': s['thread'], 'turnId': s['turn']})
                with self.assertRaisesRegex(ProtocolError, 'attempt_limit_reached'):
                    f.run(resume=True)

    def test_active_eof_is_distinct_from_owned_cleanup(self):
        with case() as f:
            f.scenario('usage-eof')
            s = f.run()
            self.assertEqual((s['phase'], s['reason'], s['remote'], s['cleanup']),
                             ('result_unknown', 'eof', None, True))
            self.assertEqual(f.count('turn/start'), 1)

    def test_terminal_use_requires_new_gate_and_budget_stop_quarantines(self):
        with case() as f:
            f.scenario(completion_used=30)
            s = f.run()
            self.assertEqual((s['phase'], s['reason'], s['remote'], s['quarantined']),
                             ('stopped', 'budget_stop', 'completed', True))
            f.scenario()
            with self.assertRaisesRegex(ProtocolError, 'attempt_limit_reached'):
                f.run(resume=True)
            self.assertEqual(f.count('turn/start'), 1)

    def test_pause_during_read_publishes_from_another_process(self):
        with case() as f:
            f.scenario('pause-before')
            before = f.count('account/rateLimits/read')
            with separate(f.cli('start'), f.root) as running:
                try:
                    eventually(lambda: f.count('account/rateLimits/read') > before)
                    with separate(f.cli('pause'), f.root) as pausing:
                        self.assertEqual(settle(pausing)[0], 0)
                finally:
                    (f.ledger.sandbox / 'release-read').touch()
                code, s = settle(running)
            self.assertEqual((code, s['reason'], s['attempts']), (3, 'manual_pause', 0))
            self.assertEqual(f.count('thread/start'), 0)
            f.scenario()
            self.assertEqual(f.run(resume=True)['phase'], 'completed')

    def test_pause_active_drains_and_resume_does_not_start_again(self):
        with case() as f:
            f.scenario('pause-active')
            clock = [0.0]
            result = []
            timing = worker.Timing(clock=lambda: clock[0])
            task = threading.Thread(target=lambda: result.append(f.run(timing=timing)), daemon=True)
            task.start()
            try:
                eventually(lambda: f.count('turn/start') == 1)
                with separate(f.cli('pause'), f.root) as pausing:
                    self.assertEqual(settle(pausing)[0], 0)
                def active():
                    try:
                        return f.ledger.load()['phase'] == 'in_progress'
                    except (LoopError, OSError):
                        return False
                eventually(active)
            finally:
                clock[0] = 15
                task.join(8)
            self.assertFalse(task.is_alive())
            self.assertEqual((result[0]['reason'], result[0]['remote']), ('manual_pause', 'completed'))
            self.assertEqual(f.count('turn/interrupt'), 0)
            with separate(f.cli('resume'), f.root) as child:
                self.assertEqual(settle(child)[0], 0)
            self.assertEqual(f.count('turn/start'), 1)

    def test_turn_deadline_is_independent_of_pending_usage(self):
        with case() as f:
            f.scenario('stalled-read', stall_after=2)
            clock = [0.0]
            result = []
            audited = threading.Event()
            acknowledged = threading.Event()
            original = worker.Worker.audit_record
            original_save = worker.Worker.save
            def track(w, stage, *args, **kwargs):
                record = original(w, stage, *args, **kwargs)
                if stage == 'active':
                    audited.set()
                return record
            def track_save(w, event, *args, **kwargs):
                original_save(w, event, *args, **kwargs)
                if event == 'turn_acknowledged':
                    acknowledged.set()
            timing = worker.Timing(clock=lambda: clock[0])
            with (patch.object(worker.Worker, 'audit_record', new=track),
                  patch.object(worker.Worker, 'save', new=track_save)):
                task = threading.Thread(target=lambda: result.append(f.run(timing=timing)), daemon=True)
                task.start()
                try:
                    eventually(lambda: f.count('turn/start') == 1)
                    self.assertTrue(acknowledged.wait(8))
                    before = f.count('account/rateLimits/read')
                    clock[0] = 15
                    self.assertTrue(audited.wait(8))
                    clock[0] = 119
                    eventually(lambda: f.count('account/rateLimits/read') == before + 2)
                finally:
                    clock[0] = 120
                    task.join(8)
            self.assertFalse(task.is_alive())
            self.assertEqual((result[0]['reason'], f.count('turn/interrupt')), ('turn_timeout', 1))

    def test_interrupt_ack_without_terminal_is_not_success(self):
        with case() as f:
            f.scenario('interrupt-only', active_used=30)
            s = f.run()
            self.assertEqual((s['phase'], s['remote'], s['cleanup']), ('result_unknown', None, True))
            self.assertEqual(f.records('interrupt-response')[0]['acknowledged'], True)
            s = f.run(resume=True)
            self.assertIsNone(s['remote'])
            self.assertEqual(f.count('turn/start'), 1)

    def test_interrupt_wait_uses_separate_30_second_clock(self):
        with case() as f:
            f.scenario('interrupt-only', active_used=30)
            clock = [0.0]
            acknowledged = threading.Event()
            result = []
            original = worker.Worker.save
            def observe_save(w, event, *args, **kwargs):
                original(w, event, *args, **kwargs)
                if event == 'turn_acknowledged':
                    acknowledged.set()
            timing = worker.Timing(clock=lambda: clock[0])
            with patch.object(worker.Worker, 'save', new=observe_save):
                task = threading.Thread(target=lambda: result.append(f.run(timing=timing)), daemon=True)
                task.start()
                try:
                    self.assertTrue(acknowledged.wait(8))
                    clock[0] = 15
                    eventually(lambda: f.count('turn/interrupt') == 1)
                    clock[0] = 44
                    self.assertFalse(result)
                finally:
                    clock[0] = 45
                    task.join(8)
            self.assertFalse(task.is_alive())
            self.assertEqual((result[0]['phase'], result[0]['remote'], result[0]['cleanup']),
                             ('result_unknown', None, True))

    def test_wrong_id_and_terminal_contradiction_never_adopt(self):
        for mode in ('wrong-id', 'contradiction', 'read-error'):
            with self.subTest(mode=mode), case() as f:
                f.scenario(mode)
                s = f.run()
                self.assertTrue(s['quarantined'])
                self.assertNotEqual(s['phase'], 'completed')
                self.assertEqual(f.count('turn/start'), 1)

    def test_thread_start_unknown_blocks_resume(self):
        with case() as f:
            f.scenario('thread-lost')
            s = f.run()
            self.assertEqual((s['attempts'], s['pending']['method']), (0, 'thread/start'))
            with self.assertRaisesRegex(ProtocolError, 'thread_start_result_unknown'):
                f.run(resume=True)
            self.assertEqual((f.count('thread/start'), f.count('turn/start')), (1, 0))

    def test_start_response_lost_uses_unique_history_for_interrupt(self):
        with case() as f:
            f.scenario('lost-start-response')
            s = f.run()
            self.assertEqual((s['attempts'], s['remote'], s['quarantined']), (1, 'interrupted', True))
            self.assertEqual(f.count('turn/start'), 1)
            self.assertEqual(f.count('turn/interrupt'), 1)
            self.assertEqual(f.records('turn-identity')[0]['turn'], s['turn'])

    def test_crashed_controller_and_concurrent_second_process(self):
        with case() as f:
            f.scenario('hold')
            with separate(f.cli('start'), f.root) as child:
                try:
                    eventually(lambda: f.count('turn/start') == 1)
                    with separate(f.cli('resume'), f.root) as duplicate:
                        self.assertEqual(settle(duplicate)[0], 2)
                finally:
                    child.kill()
                    child.communicate(timeout=12)
            state = f.ledger.load()
            token = state['owners'][-1]['token']
            eventually(lambda: (f.ledger.owner_dir(token) / 'result.json').exists())
            proof = f.ledger.owner_result(token)
            self.assertEqual(proof['token'], token)
            with separate(f.cli('resume'), f.root) as recovery:
                code, result = settle(recovery)
            self.assertEqual((code, result['attempts'], result['remote']), (3, 1, None))
            self.assertEqual(f.count('turn/start'), 1)

    def test_evidence_mutation_is_detected_before_contact(self):
        with case() as f:
            r = next(r for r in f.ledger.load()['evidence'] if r['name'].startswith('candidate-'))
            (f.ledger.directory / 'evidence' / (r['name'] + '.json')).unlink()
            before = f.count('initialize')
            with self.assertRaises(OSError):
                f.run()
            self.assertEqual(f.count('initialize'), before)

    def test_active_audit_write_fault_prioritizes_interrupt(self):
        with case() as f:
            original = Ledger.record
            def fail_active(ledger, key, payload):
                if payload.get('stage') == 'active':
                    raise OSError('injected')
                return original(ledger, key, payload)
            f.scenario('hold', active_used=30)
            with patch.object(Ledger, 'record', new=fail_active):
                s = f.run()
            self.assertTrue(s['quarantined'])
            self.assertEqual(f.count('turn/interrupt'), 1)

    def test_intent_persistence_failure_sends_no_turn(self):
        with case() as f:
            original = Ledger.record
            def fail_intent(ledger, key, payload):
                if payload.get('method') == 'turn/start':
                    raise OSError('injected')
                return original(ledger, key, payload)
            with patch.object(Ledger, 'record', new=fail_intent), self.assertRaises(OSError):
                f.run()
            self.assertEqual(f.count('turn/start'), 0)
            self.assertEqual(f.ledger.load()['attempts'], 0)
            with self.assertRaisesRegex(ProtocolError, 'test_approval_invalidated'):
                f.run(resume=True)

    def test_stale_snapshot_after_intent_write_denies_reservation(self):
        with case() as f:
            reference = datetime.now(timezone.utc)
            wall = [reference]
            original = Ledger.record
            def stale(ledger, key, payload):
                result = original(ledger, key, payload)
                if payload.get('method') == 'turn/start':
                    wall[0] += timedelta(seconds=121)
                return result
            with patch.object(Ledger, 'record', new=stale):
                s = f.run(timing=worker.Timing(wall=lambda: wall[0]))
            self.assertEqual((s['attempts'], s['reason'], f.count('turn/start')), (0, 'usage_stale', 0))

    def test_expired_snapshot_at_completion_cannot_be_reused(self):
        with case() as f:
            wall = [datetime.now(timezone.utc)]
            original = worker.Worker.completion
            def late(w, *args, **kwargs):
                wall[0] += timedelta(seconds=121)
                return original(w, *args, **kwargs)
            with patch.object(worker.Worker, 'completion', new=late):
                state = f.run(timing=worker.Timing(wall=lambda: wall[0]))
            self.assertEqual((state['reason'], state['remote'], state['quarantined']),
                             ('usage_stale', 'completed', True))
            self.assertEqual(f.count('turn/start'), 1)

    def test_missing_local_cleanup_proof_blocks_adoption(self):
        with case() as f:
            original = Ledger.owner_result
            def unloadable(ledger, token):
                if f.count('turn/start') and token != ledger.load()['owners'][0]['token']:
                    raise LoopError('local_ownership_unconfirmed')
                return original(ledger, token)
            with (patch.object(Ledger, 'owner_result', new=unloadable),
                  self.assertRaisesRegex(LoopError, 'local_ownership_unconfirmed')):
                f.run()
            state = f.ledger.load()
            self.assertNotEqual(state['phase'], 'completed')
            self.assertIsNone(state['cleanup'])
            self.assertEqual(f.count('turn/start'), 1)

    def test_unexpected_messages_never_adopt_or_leak_text(self):
        for mode in ('tool', 'server-request', 'unknown-event', 'flood', 'oversize', 'wrong-output'):
            with self.subTest(mode=mode), case() as f:
                f.scenario(mode)
                self.assertTrue(f.run()['quarantined'])
                public_evidence = ''.join(p.read_text(encoding='utf-8') for p in
                                          (f.ledger.directory / 'evidence').glob('*.json'))
                for raw in ('SECRET_TEST_EMAIL', 'SECRET_TEST_ACCOUNT', 'SECRET_WRONG_OUTPUT',
                            'SECRET_RPC_PAYLOAD', 'SECRET_FAKE_HISTORY_PATH'):
                    self.assertNotIn(raw, public_evidence)


if __name__ == '__main__':
    unittest.main()
