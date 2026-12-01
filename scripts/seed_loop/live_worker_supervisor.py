"""Own the fixed fixture in a separate process and clean it on controller EOF."""
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

from . import live_worker_contract as c
from .live_usage import put
from .process_tree import OwnershipUnavailable, owned_tree
from .state import file_lock, now

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / 'scripts/tests/fixtures/live_worker_app_server.py'
FRAME_LIMIT = 65536


def safe_environment():
    return {key: os.environ[key] for key in ('SYSTEMROOT', 'COMSPEC', 'PATH', 'TEMP', 'TMP')
            if key in os.environ}


def supervise(directory, token):
    box = directory.parent.parent / 'sandbox'
    stopped = threading.Event()
    requests = queue.Queue(maxsize=16)
    source = sys.stdin.buffer

    def read_controller():
        try:
            while line := source.readline(FRAME_LIMIT + 1):
                if len(line) > FRAME_LIMIT or not line.endswith(b'\n'):
                    return
                requests.put_nowait(line)
        except (OSError, queue.Full):
            pass
        finally:
            stopped.set()

    def write_fixture():
        try:
            while not stopped.is_set():
                try:
                    line = requests.get(timeout=0.1)
                except queue.Empty:
                    continue
                child.stdin.write(line)
                child.stdin.flush()
        except OSError:
            stopped.set()

    tree = None
    child = None
    journal_ok = False
    confirmed = False
    reason = 'controller_eof_or_guard_deadline'
    with file_lock(directory / 'execution.lock'):
        threading.Thread(target=read_controller, daemon=True).start()
        try:
            tree = owned_tree()
            if stopped.is_set():
                reason = 'controller_lost_before_child'
            else:
                command = [sys.executable, '-I', str(FIXTURE)]
                if os.name == 'nt':
                    # Exercise the absolute .cmd boundary with fixed Python/fixture
                    # paths. Neither a prompt nor a settings value becomes a command.
                    shim = directory / '固定 日本語 fixture.cmd'
                    shim.write_bytes(('@echo off\r\nchcp 65001 >nul\r\n"' + sys.executable +
                                      '" -I "' + str(FIXTURE) + '"\r\n').encode('utf-8'))
                    command = [str(shim)]
                child = tree.start(command, cwd=box, env=safe_environment(), stdin=subprocess.PIPE,
                                   stdout=sys.stdout.fileno(), stderr=subprocess.DEVNULL)
            put(directory / 'owner.json', c.KIND + '-owner', {
                'token': token, 'at': now(), 'processes': tree.identities()})
            journal_ok = True
            if child is not None:
                threading.Thread(target=write_fixture, daemon=True).start()
                deadline = time.monotonic() + 8 * 60
                while child.poll() is None and time.monotonic() < deadline and not stopped.wait(0.02):
                    pass
                if child.poll() is not None:
                    reason = 'fixture_exit'
        except OwnershipUnavailable as exc:
            reason = exc.reason
        except (OSError, ValueError):
            reason = 'supervisor_io_error'
        finally:
            stopped.set()
            try:
                confirmed = tree is None or tree.cleanup()
            except (OSError, subprocess.TimeoutExpired):
                reason = 'cleanup_unconfirmed'
            finally:
                if tree is not None:
                    tree.close()
            put(directory / 'result.json', c.KIND + '-cleanup', {
                'token': token, 'at': now(), 'reason': reason, 'journal_ok': journal_ok,
                'cleanup_confirmed': confirmed})
    # os._exit in main avoids interpreter shutdown waiting on a daemon's stdin buffer.
    return 0 if journal_ok and confirmed else 2


if __name__ == '__main__':
    os._exit(supervise(Path(sys.argv[1]), sys.argv[2]))
