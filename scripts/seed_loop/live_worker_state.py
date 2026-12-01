"""Fixed-task, versioned checkpoint and immutable evidence with OS locks."""
from pathlib import Path
import re
import uuid

from . import live_worker_contract as c
from .l2b_inputs import require
from .live_contract import sha
from .live_usage import get, put
from .state import atomic_json, digest, file_lock, now

KIND = c.KIND
MAX_RECORDS = 256


class Ledger:
    def __init__(self, root):
        self.directory = Path(root).resolve() / '.seed-loop/live-worker/test/tasks' / c.TASK
        self.sandbox = self.directory / 'sandbox'
        self.anchor = self.directory / 'anchor.json'
        self.checkpoint = self.directory / 'checkpoint.json'

    def worker_lock(self):
        return file_lock(self.directory / 'worker.lock')

    def publication_lock(self):
        return file_lock(self.directory / 'publication.lock', timeout=5)

    def initialize(self, binding):
        with self.worker_lock(), self.publication_lock():
            require(not self.anchor.exists() and not self.checkpoint.exists() and
                    not (self.directory / 'journal').exists(), 'task_already_initialized')
            task = {'task': c.TASK, 'run': uuid.uuid4().hex, 'origin': 'test',
                    'initial_binding': binding, 'created_at': now()}
            put(self.anchor, KIND + '-anchor', task)
            self.sandbox.mkdir()
            return self.commit({'anchor': sha(self.anchor), 'run': task['run'], 'sequence': 0,
                                'journal_hash': None, 'phase': 'initialized', 'reason': None,
                                'attempts': 0, 'repairs': 0, 'evidence': [], 'owners': [],
                                'invalidated': [], 'approval_id': None, 'thread': None,
                                'turn': None, 'message': None, 'pending': None,
                                'approval_open': False,
                                'interrupt': False, 'remote': None, 'output': None,
                                'no_new_stage': False, 'pause_seen': False,
                                'quarantined': False, 'cleanup': None},
                               'initialized')

    def record(self, name, payload):
        require(re.fullmatch(r'[a-z0-9-]+', name) is not None, 'invalid_evidence_key')
        path = self.directory / 'evidence' / (name + '.json')
        return {'name': name, 'sha256': put(path, KIND + '-evidence', payload)}

    def evidence(self, ref):
        name = ref['name']
        require(re.fullmatch(r'[a-z0-9-]+', name) is not None, 'invalid_evidence_key')
        path = self.directory / 'evidence' / (name + '.json')
        require(sha(path) == ref['sha256'], 'worker_evidence_changed')
        return get(path, KIND + '-evidence')

    def load(self):
        task = get(self.anchor, KIND + '-anchor')
        wrapper = get(self.checkpoint, KIND + '-checkpoint')
        state = wrapper['state']
        require(task['task'] == c.TASK and task['origin'] == 'test' and
                task['run'] == state['run'] and sha(self.anchor) == state['anchor'],
                'worker_anchor_changed')
        entries = sorted((self.directory / 'journal').iterdir())
        require(0 < len(entries) <= MAX_RECORDS and len(entries) == state['sequence'],
                'worker_journal_incomplete')
        prior_hash = None
        attempts = 0
        for index, path in enumerate(entries, 1):
            require(path.name == f'{index:06d}.json', 'worker_journal_gap')
            entry = get(path, KIND + '-journal')
            require(entry['prior'] == prior_hash and entry['run'] == task['run'] and
                    attempts <= entry['attempts'] <= 1, 'worker_journal_inconsistent')
            attempts = entry['attempts']
            prior_hash = sha(path)
        require(attempts == state['attempts'] and state['repairs'] == 0 and
                prior_hash == state['journal_hash'] and
                entry['state_hash'] == digest({**state, 'journal_hash': entry['prior']}),
                'worker_checkpoint_changed')
        for proof in state['evidence']:
            self.evidence(proof)
        return state

    def commit(self, state, event, proof=None):
        # Callers serialize checkpoint changes. After a partial commit, load refuses the gap.
        next_state = {**state, 'sequence': state['sequence'] + 1, 'updated_at': now()}
        if proof is not None:
            next_state['evidence'] = [*state['evidence'], proof]
        require(next_state['sequence'] <= MAX_RECORDS, 'worker_journal_limit')
        path = self.directory / 'journal' / f"{next_state['sequence']:06d}.json"
        next_state['journal_hash'] = put(path, KIND + '-journal', {
            'prior': state['journal_hash'], 'run': state['run'], 'event': event,
            'attempts': next_state['attempts'], 'state_hash': digest(next_state),
            'at': next_state['updated_at']})
        wrapper = {'state': next_state}
        atomic_json(self.checkpoint, {'kind': KIND + '-checkpoint', 'version': 1,
                                    'payload': wrapper, 'sha256': digest(wrapper)})
        return next_state

    def pause_path(self):
        return self.directory / 'pause.json'

    def paused(self):
        path = self.pause_path()
        if not path.exists():
            return False
        request = get(path, KIND + '-pause')
        require(request['task'] == c.TASK, 'invalid_pause_request')
        return True

    def pause(self):
        with self.publication_lock():
            self.load()
            if not self.paused():
                put(self.pause_path(), KIND + '-pause', {'task': c.TASK, 'at': now()})

    def owner_dir(self, token):
        require(re.fullmatch(r'[a-f0-9]{32}', token) is not None, 'invalid_owner_token')
        return self.directory / 'owners' / token

    def owner_result(self, token):
        directory = self.owner_dir(token)
        # Check for an active supervisor before consuming its immutable outcome.
        with file_lock(directory / 'execution.lock'):
            owner = get(directory / 'owner.json', KIND + '-owner')
            result = get(directory / 'result.json', KIND + '-cleanup')
            require(owner['token'] == token == result['token'] and
                    result['cleanup_confirmed'] is True and result['journal_ok'] is True,
                    'local_ownership_unconfirmed')
        return {'token': token, 'owner_sha256': sha(directory / 'owner.json'),
                'result_sha256': sha(directory / 'result.json')}

    def verify_owners(self, state, *, recorded_only=False):
        for owner in state['owners']:
            if recorded_only and 'proof' not in owner:
                continue
            proof = self.owner_result(owner['token'])
            require(owner.get('proof', proof) == proof, 'local_ownership_evidence_changed')
