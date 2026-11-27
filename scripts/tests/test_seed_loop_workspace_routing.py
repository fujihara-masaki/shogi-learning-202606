"""Pinned 0.167.0 routing extension: synthetic data, real stdio adapter and stores."""
from copy import deepcopy
import io
import json
from contextlib import redirect_stdout
import unittest

from scripts.seed_loop import live_contract as c, live_usage as live
from scripts.seed_loop.state import atomic_json, digest
from test_seed_loop_live_usage import case, read, adopt, alter, sample
from scripts.seed_loop.usage import ProtocolError


def routing():
    # Specification-shaped fictional fields, not the user's uncollected Windows values.
    return {'chatgptAccountId': sample()['result']['accountId'],
            'backendOrigin': 'https://secret-routing.example.invalid',
            'accountRoutingOverride': 'NO_CONSTRAINT'}


class WorkspaceRoutingTests(unittest.TestCase):
    def test_object_reaches_raw_usage_audit_with_experimental_api_disabled(self):
        with case() as (root, settings, runtime, store):
            alter(runtime, lambda v: v['account'].update(workspaceRouting=routing()))
            result = read(store, runtime)
            print(json.dumps({'routing_reproduction': True, 'reason': result['stop_reason'],
                              'communication': result['communication'],
                              'diagnostic_complete': result['diagnostic_complete']}))
            self.assertEqual(result['communication'], 'response_received')
            self.assertTrue(result['diagnostic_complete'])
            self.assertFalse(result['monitoring_budget_permit'])
            self.assertFalse(result['worker_start_permitted'])
            self.assertIsNone(live.get(store.op(result['operation_id']) / 'audit.json', live.KIND + '-audit')['reason'])
            methods = [json.loads(row) for row in runtime.trace.read_text(encoding='utf-8').splitlines()]
            self.assertEqual(methods[0]['params']['capabilities'], {
                'experimentalApi': False, 'requestAttestation': False})
            self.assertEqual([m['method'] for m in methods], [
                'initialize', 'initialized', 'account/read', 'account/rateLimits/read', 'account/read'])



    def test_missing_null_and_object_have_distinct_sanitized_identity(self):
        raw = sample()['account']
        missing = c.account_read(raw, b'x' * 32)
        raw['workspaceRouting'] = None
        null = c.account_read(raw, b'x' * 32)
        raw['workspaceRouting'] = routing()
        obj = c.account_read(raw, b'x' * 32)
        self.assertEqual(missing['workspace_routing'], {'state': 'missing'})
        self.assertEqual(null['workspace_routing'], {'state': 'null'})
        self.assertEqual(obj['workspace_routing']['state'], 'object')
        self.assertEqual(obj['workspace_routing']['account_id_hmac'], c.fingerprint(b'x' * 32, raw['workspaceRouting']['chatgptAccountId']))
        self.assertNotEqual(missing, null)
        self.assertNotEqual(null, obj)
        for state in ('missing', 'null'):
            with self.subTest(state=state), case() as (root, settings, runtime, store):
                if state == 'null':
                    alter(runtime, lambda v: v['account'].update(workspaceRouting=None))
                approval = adopt(store, runtime)
                self.assertTrue(read(store, runtime, 'gate', approval)['monitoring_budget_permit'])

    def test_all_official_routing_override_values_are_supported(self):
        for override in ('NO_CONSTRAINT', 'us', 'us_cr'):
            with self.subTest(override=override), case() as (root, settings, runtime, store):
                value = routing()
                value['accountRoutingOverride'] = override
                alter(runtime, lambda v: v['account'].update(workspaceRouting=value))
                approval = adopt(store, runtime)
                result = read(store, runtime, 'gate', approval)
                self.assertTrue(result['monitoring_budget_permit'])
                self.assertFalse(result['worker_start_permitted'])

    def test_invalid_types_keys_and_enum_stop_before_usage_read(self):
        invalid = [True, False, 0, 'SECRET_ROUTING', [], {},
                   {'chatgptAccountId': 'SECRET_ONLY_ID'}]
        for field in c.ROUTING_FIELDS:
            value = routing()
            value.pop(field)
            invalid.append(value)
            for bad in (None, True, 1, [], {}):
                value = routing()
                value[field] = bad
                invalid.append(value)
        for field, bad in (('chatgptAccountId', ''), ('accountRoutingOverride', 'UNKNOWN_SECRET'),
                           ('unexpected', 'SECRET_EXTRA')):
            value = routing()
            value[field] = bad
            invalid.append(value)
        for value in invalid:
            with self.subTest(shape=type(value).__name__), case() as (root, settings, runtime, store):
                alter(runtime, lambda v: v['account'].update(workspaceRouting=value))
                result = read(store, runtime)
                self.assertFalse(result['diagnostic_complete'])
                self.assertFalse(result['monitoring_budget_permit'])
                self.assertFalse(result['worker_start_permitted'])
                self.assertIn(result['stop_reason'], ('unsupported_workspace_routing_schema', 'invalid_workspace_routing_origin'))
                self.assertNotIn('audit.json', result['evidence_hashes'])
                methods = [json.loads(row)['method'] for row in runtime.trace.read_text(encoding='utf-8').splitlines()]
                self.assertNotIn('account/rateLimits/read', methods)

    def test_backend_origin_rejects_credentials_paths_and_non_https(self):
        for origin in ('http://secret.invalid', 'https://secret:password@host.invalid',
                       'https://@host.invalid', 'https://host.invalid/path',
                       'https://host.invalid?secret', 'https://host.invalid#secret',
                       'https://host.invalid?', 'https://host.invalid#',
                       'https://host.invalid:99999', 'https://[invalid',
                       ' https://host.invalid', 'https://host.invalid/ with space',
                       'https://host.invalid\\path', 'https://host%20.invalid',
                       'https://\u0000host.invalid', 'https://例.example.invalid',
                       'NO_CONSTRAINT', ''):
            raw = sample()['account']
            raw['workspaceRouting'] = {**routing(), 'backendOrigin': origin}
            with self.subTest(origin_valid=False), self.assertRaises(ProtocolError) as caught:
                c.account_read(raw, b'x' * 32)
            self.assertEqual(caught.exception.reason, 'invalid_workspace_routing_origin')
        for origin in ('https://route.example.invalid', 'https://route.example.invalid/',
                       'https://route.example.invalid:8443', 'https://[::1]:8443'):
            self.assertTrue(c.routing_origin(origin))

    def test_unknown_top_level_keys_are_still_rejected(self):
        with case() as (root, settings, runtime, store):
            alter(runtime, lambda v: v['account'].update(workspaceRouting=routing(), unknown='SECRET_TOP'))
            result = read(store, runtime)
            self.assertEqual(result['stop_reason'], 'unsupported_account_schema')
            self.assertFalse(result['diagnostic_complete'])
            self.assertFalse(result['monitoring_budget_permit'])

    def test_routing_changes_between_account_reads_are_denied(self):
        for change in ('id', 'backend', 'override', 'null', 'missing'):
            with self.subTest(change=change), case() as (root, settings, runtime, store):
                raw = sample()
                raw['account']['workspaceRouting'] = routing()
                raw['account_after'] = deepcopy(raw['account'])
                after = raw['account_after']
                if change == 'missing':
                    after.pop('workspaceRouting')
                elif change == 'null':
                    after['workspaceRouting'] = None
                else:
                    field, value = {'id': ('chatgptAccountId', 'SECRET_OTHER_ID'),
                                    'backend': ('backendOrigin', 'https://secret-other.example.invalid'),
                                    'override': ('accountRoutingOverride', 'us')}[change]
                    after['workspaceRouting'][field] = value
                atomic_json(runtime.fixture, raw)
                result = read(store, runtime)
                self.assertEqual(result['stop_reason'], 'account_changed_during_read')
                self.assertFalse(result['diagnostic_complete'])
                self.assertNotIn('audit.json', result['evidence_hashes'])

    def test_routing_condition_changes_revoke_old_approval_even_after_revert(self):
        for change in ('id', 'backend', 'override', 'null', 'missing'):
            with self.subTest(change=change), case() as (root, settings, runtime, store):
                baseline = sample()
                baseline['account']['workspaceRouting'] = routing()
                atomic_json(runtime.fixture, baseline)
                approval = adopt(store, runtime)
                changed = deepcopy(baseline)
                if change == 'missing':
                    changed['account'].pop('workspaceRouting')
                elif change == 'null':
                    changed['account']['workspaceRouting'] = None
                else:
                    field, value = {'id': ('chatgptAccountId', 'SECRET_OTHER_ID'),
                                    'backend': ('backendOrigin', 'https://secret-other.example.invalid'),
                                    'override': ('accountRoutingOverride', 'us_cr')}[change]
                    changed['account']['workspaceRouting'][field] = value
                    if change == 'id':
                        changed['result']['accountId'] = value
                atomic_json(runtime.fixture, changed)
                denied = read(store, runtime, 'gate', approval)
                self.assertFalse(denied['monitoring_budget_permit'])
                self.assertTrue(denied['approval_invalidated'])
                atomic_json(runtime.fixture, baseline)
                restored = read(store, runtime, 'resume', approval)
                self.assertEqual(restored['approval_state'], 'approval_previously_invalidated')
                self.assertFalse(restored['monitoring_budget_permit'])
                new_approval = adopt(store, runtime)
                self.assertTrue(read(store, runtime, 'resume', new_approval)['monitoring_budget_permit'])

    def test_routing_account_must_match_usage_account_by_hmac(self):
        with case() as (root, settings, runtime, store):
            alter(runtime, lambda v: v['account'].update(workspaceRouting=routing()))
            good = read(store, runtime)
            audit = live.get(store.op(good['operation_id']) / 'audit.json', live.KIND + '-audit')
            self.assertEqual(audit['account']['workspace_routing']['account_id_hmac'], audit['account']['usage_account_hmac'])
            alter(runtime, lambda v: v['result'].update(accountId='SECRET_WRONG_USAGE_ID'))
            denied = read(store, runtime)
            self.assertEqual(denied['stop_reason'], 'routing_usage_account_mismatch')
            self.assertFalse(denied['monitoring_budget_permit'])
            with self.assertRaises(live.LoopError):
                adopt(store, runtime, denied)

    def test_routing_values_are_absent_from_evidence_and_cli_output(self):
        with case() as (root, settings, runtime, store):
            alter(runtime, lambda v: v['account'].update(workspaceRouting=routing()))
            observation = read(store, runtime)
            candidate = live.candidate_for(store, observation['operation_id'], root / 'work/settings.json',
                root / 'work/grounds.json', root / 'work/conditions.txt', runtime)
            output = io.StringIO()
            with redirect_stdout(output):
                live.confirm(store, candidate['candidate_id'], 'test-human', runtime,
                             input_fn=lambda prompt: 'APPROVE ' + digest(candidate))
                self.assertEqual(live.main(['--root', str(root), '--session', store.session,
                                           'show', '--operation-id', observation['operation_id']]), 0)
            gate = read(store, runtime, 'gate', candidate['candidate_id'])
            self.assertTrue(gate['monitoring_budget_permit'])
            saved = output.getvalue() + json.dumps(gate) + ''.join(
                p.read_text(encoding='utf-8') for p in store.directory.rglob('*.json'))
            for secret in ('SECRET_ACCOUNT_ID', 'SECRET_EMAIL', 'SECRET_WORKSPACE',
                           'secret-routing.example.invalid', '"NO_CONSTRAINT"'):
                self.assertNotIn(secret, saved)


if __name__ == '__main__':
    unittest.main()
