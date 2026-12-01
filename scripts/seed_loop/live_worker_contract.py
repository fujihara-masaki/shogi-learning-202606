"""Fixed L2b-1b test contract. No real App Server launcher is registered."""
from . import live_contract as usage
from .l2b_inputs import FOUNDATION, PLAN, PLAN_SHA256
from .state import DEFAULT_CONFIG, digest

KIND = 'seed-loop-worker-test'
TASK = 'seed-loop-smoke'
U = '7e9d505b1b410e8512a96fd4d7738012308c5ba3'
U_DOC_HASH = '3c9d31b83ece854f5d77f2c2489fd9cbb08818ea5b8a99c16366271b3f53569f'
PARENTS = {
    'claude/clever-hopper-bphezm': '49e45f45bd03bb958cfef1088f1fa44b67c15cdd',
    'codex/wikipedia-seed-loop-foundation': FOUNDATION,
    'codex/opening-seed-loop-poc-plan': PLAN,
    'codex/opening-seed-loop-l2b0': usage.BASE,
    'codex/opening-seed-loop-live-usage': U,
}
PROMPT = '次の文字列だけを出力してください：SEED_LOOP_SMOKE_OK。ツールを使わないでください。'
OUTPUT = 'SEED_LOOP_SMOKE_OK'
MODEL = 'gpt-5.6-luna'
EFFORT = 'low'
SANDBOX = {'type': 'readOnly', 'networkAccess': False}
LIVE_BLOCKER = 'live_windows_tool_isolation_unverified'
METHODS = ('initialize', 'initialized', 'account/read', 'account/rateLimits/read',
           'thread/start', 'thread/read', 'turn/start', 'turn/interrupt')
SETTINGS = {'bucket': 'codex', 'expected': {
    'primary': {'state': 'object', 'duration_mins': 10080},
    'secondary': {'state': 'null', 'duration_mins': None}}}
CONFIG = {**DEFAULT_CONFIG, 'windows': ['primary']}
CONTRACT = {
    'kind': KIND, 'version': 1, 'origin': 'test', 'task': TASK, 'parents': PARENTS,
    'plan_blob_sha256': PLAN_SHA256, 'usage_doc_blob_sha256': U_DOC_HASH,
    'usage_contract_hash': usage.CONTRACT_HASH, 'cli_version': usage.CLI,
    'source_commit': usage.SOURCE, 'methods': METHODS, 'prompt': PROMPT, 'output': OUTPUT,
    'model': MODEL, 'provider': 'openai', 'effort': EFFORT, 'service_tier_for_turn': 'default',
    'sandbox': SANDBOX, 'approval_policy': 'never', 'ephemeral': False,
    'poll_seconds': 15, 'usage_timeout_seconds': CONFIG['usage_timeout_seconds'],
    'turn_seconds': 120, 'interrupt_seconds': 30, 'max_age_seconds': CONFIG['max_usage_age_seconds'],
    'new_task_percent': CONFIG['new_task_percent'], 'stop_percent': CONFIG['stop_percent'],
    'attempt_limit': 1, 'repair_limit_future': 2, 'repair_turns': 0,
    'approval_scope': 'fixed-stdio-one-turn-test-only', 'live_blocker': LIVE_BLOCKER,
}
CONTRACT_HASH = digest(CONTRACT)
INPUT = [{'type': 'text', 'text': PROMPT, 'text_elements': []}]
