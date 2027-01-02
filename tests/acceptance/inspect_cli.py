"""Read only the selected drill's controller records and control events, never application DBs."""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/acceptance"))
import python_process
import storage
from copy_check import Failure

FIELDS = ("pid role created_filetime observed_filetime had_job in_pytest_job in_job in_launcher_job "
          "in_cli_launcher_job verified resumed authorized handle_closed same_pid same_creation signaled stopped "
          "phase api winerror errno open_target")
MARKERS = ("pending", "start", "launcher", "ready", "go", "error")


def show(label, item, fields):
    print(label, json.dumps({k: item[k] for k in fields.split() if k in item}, ensure_ascii=True))


def notifications(folder, entry):
    storage.validate(folder)
    roles = set(range(entry.get("expected_interpreters", 0)))
    for path in folder.iterdir():
        match = re.fullmatch(r"([0-9]+)(?:\.(pending|start|launcher|go|error))?", path.name)
        if match:
            roles.add(int(match[1]))
    valid = True
    for role in sorted(roles):
        for suffix in MARKERS:
            path = folder / (str(role) if suffix == "ready" else f"{role}.{suffix}")
            if not os.path.lexists(path):
                print(role, suffix, "absent")
                continue
            try:
                storage.validate(path, directory=False)
                if suffix in ("launcher", "ready", "error"):
                    item = python_process.read_event(path, role)
                    show(suffix, item, FIELDS + " " + " ".join(python_process.CHILD_TIMES))
                    if suffix == "error":
                        errors = entry.get("startup_errors", []) + [entry.get("startup_error") or {}]
                        matched = any(all(e.get(k) == v for k, v in item.items()) for e in errors)
                    else:
                        key = "cli_launchers" if suffix == "launcher" else "interpreters"
                        matched = any(all(e.get(k) == v for k, v in item.items()) for e in entry.get(key, []))
                    print(role, suffix, "controller_match", matched)
                    valid &= matched
                else:
                    print(role, suffix, "present")
            except (OSError, Failure, ValueError, TypeError):
                print(role, suffix, "unreadable")
                valid = False
    return valid


def inspect(mode, root):
    if not root.is_absolute() or ".." in root.parts:
        raise ValueError
    storage.validate(root)
    records, hashes = [], []
    good = True
    files = ["controller.json"] if mode == "J" else ["result.json", "ledger.json"]
    for name in files:
        try:
            path = root / name
            storage.validate(path, directory=False)
            raw = path.read_bytes()
            data = json.loads(raw)
            digest = hashlib.sha256(raw).hexdigest()
            print(name, "SHA-256", digest)
            if digest not in hashes:
                records.append(data)
            hashes.append(digest)
        except (OSError, ValueError):
            print(name, "unavailable")
            good = False
    if mode == "C":
        good &= len(hashes) == 2 and hashes[0] == hashes[1]
        print("SHA-256 match", good)
        folder = root.parent.parent / "work" / root.name / "dependencies/pytest"
    else:
        folder = root / "control"
    for data in records or [{}]:
        if mode == "C":
            show("final", data, "exit_code recording stop")
            show("first", data.get("first_failure") or {}, "stage code exit_code")
            entry = next((x for x in data.get("children", []) if x.get("command") == "pytest"), {})
        else:
            entry = data
        show("controller", entry, "role pid phase exit_code in_job job_active launcher_stopped runtime_jobs_empty "
             "launcher_jobs_empty stopped runtime_problem primary_control_failure missing_notification "
             "runtime_stop_limit runtime_stop_seconds runtime_timeout runtime_timeout_phase "
             "api_error stop_error startup_error drill_failure cache_error")
        show("counts", entry, "pending_count expected_interpreters observed_interpreters verified_interpreters "
             "released_interpreters stopped_interpreters observed_launchers verified_launchers "
             "resumed_launchers stopped_launchers")
        for key in ("cli_launchers", "interpreters", "startup_errors"):
            for item in entry.get(key, []):
                show(key, item, FIELDS + " " + " ".join(python_process.CHILD_TIMES))
        for key in ("runtime_jobs", "launcher_jobs"):
            for item in entry.get(key, []):
                show(key, item, "role before active error")
        for event in entry.get("timeline", []):
            show("timeline", event, "role step ns")
        rows = entry.get("cache_checks") or data.get("dependencies", {}).get("cache_checks", [])
        if rows and not any("normal" in row for row in rows):
            print("通常領域は工程別には未測定。練習前後の cache-comparison.json は別記録です")
        for row in rows:
            show("cache", row, "stage ns condition launcher launcher_created runtimes created stopped "
                 "findings normal_scope normal")
        if not rows:
            print("cache checks unavailable")
        if not folder.is_dir():
            print("pytest control unavailable")
            good = False
        else:
            good &= notifications(folder, entry)
    return 0 if good else 7


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("J", "C"):
        sys.exit("J or C and absolute evidence directory required")
    try:
        sys.exit(inspect(sys.argv[1], Path(sys.argv[2])))
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        print("Inspection incomplete. Preserve local evidence.")
        sys.exit(7)
