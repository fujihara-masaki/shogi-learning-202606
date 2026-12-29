"""Local Windows review history. Only the latest record can confer approval."""
import json
import os
import re
import uuid
from datetime import UTC, datetime

import storage
from github_read import REPO_ID, SHA, reference

SCHEMA = "local-review-v1"
ISSUED = re.compile(r"at1b-([0-9]{10})-[0-9a-f]{32}")
TARGET = ("repo_id", "pr", "kind", "head", "tree", "base_ref", "base")
SCOPE = {
    "preparation": "準備条件", "definitions": "試験定義", "mapping": "対応表",
    "permissions": "許可範囲", "tests": "試験", "manual": "手動項目", "criteria": "受入条件",
}
ID = re.compile("[A-Za-z0-9][A-Za-z0-9._-]{0,79}")


def current_user():
    if os.name != "nt":
        return None
    import ctypes
    # NameSamCompatible is the current Windows account (domain\user), not USERNAME.
    buf = ctypes.create_unicode_buffer(256)
    size = ctypes.c_ulong(len(buf))
    get_name = ctypes.windll.secur32.GetUserNameExW
    get_name.restype = ctypes.c_ubyte
    if get_name(2, buf, ctypes.byref(size)):
        return buf.value
    return None


def check(ok):
    if not ok:
        raise ValueError("invalid review")


def unique_keys(pairs):
    check(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def timestamp(value):
    check(isinstance(value, str))
    date = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    check(date <= datetime.now(UTC) and date.strftime("%Y-%m-%dT%H:%M:%SZ") == value)
    return date


def read_record(path, pr):
    storage.validate(path, directory=False)
    check(path.is_file() and path.stat().st_size <= 65536)
    obj = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    check(isinstance(obj, dict) and set(obj) == {
        "schema", "review_id", "user_id", "approved_at", "revoked_at", "target", "scope", "url",
    })
    check(obj["schema"] == SCHEMA and ID.fullmatch(path.stem)
          and path.name == obj["review_id"] + ".json")
    check(isinstance(obj["user_id"], str) and obj["user_id"].strip())
    approved = timestamp(obj["approved_at"])
    if obj["revoked_at"] is not None:
        check(timestamp(obj["revoked_at"]) >= approved)
    target = obj["target"]
    check(isinstance(target, dict) and set(target) == set(TARGET))
    check(type(target["repo_id"]) is int and target["repo_id"] == REPO_ID
          and type(target["pr"]) is int and target["pr"] == pr
          and target["kind"] == "pr-head" and target["head"] == path.parent.name)
    check(all(SHA.fullmatch(target[k]) and target[k] != "0" * 40 for k in ("head", "tree", "base")))
    check(isinstance(target["base_ref"], str) and target["base_ref"]
          and target["base_ref"].isprintable())
    check(obj["url"] == reference(target["base"], target["head"]))
    scope = obj["scope"]
    check(isinstance(scope, dict) and set(scope) == set(SCOPE))
    for key, value in scope.items():
        if key in ("preparation", "definitions", "mapping"):
            check(ID.fullmatch(value))
        else:
            check(isinstance(value, list) and all(ID.fullmatch(item) for item in value)
                  and len(set(value)) == len(value))
            value.sort()
    return obj


def records(root, pr, *, writing=False):
    directory = storage.area(root, "reviews", str(REPO_ID), str(pr))
    if directory is None:
        return
    for head in directory.iterdir():
        if head.name == ".pending":
            if writing:
                continue
            raise BlockingIOError
        check(SHA.fullmatch(head.name))
        storage.validate(head)
        for path in head.iterdir():
            yield read_record(path, pr)
    # A writer may have started after the directory listing was captured.
    if not writing:
        try:
            (directory / ".pending").lstat()
        except FileNotFoundError:
            return
        raise BlockingIOError


def order(record):
    issued = ISSUED.fullmatch(record["review_id"])
    return record["approved_at"], int(issued[1]) if issued else 0


def previous(root, pr, *, writing=False):
    try:
        history = sorted(records(root, pr, writing=writing), key=order, reverse=True)
        owner = current_user() if history else None
    except (ValueError, TypeError, RecursionError):
        return "形式不正", []
    except BlockingIOError:
        return "保存中・未確定", []
    except OSError:
        return "読取不能", []
    if not history:
        return "未登録", []
    if not owner or any(r["user_id"] != owner for r in history):
        return "作成者不明・不一致", []
    if len({r["review_id"] for r in history}) != len(history):
        return "重複", []
    if len({order(r) for r in history}) != len(history):
        return "重複（前回不明）", []
    active = [json.dumps([r["target"], r["scope"]], sort_keys=True)
              for r in history if r["revoked_at"] is None]
    if len(set(active)) != len(active):
        return "重複", []
    return "", history


def utc_now():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_record(result, owner, history):
    target = {key: result["snapshot"][key] for key in TARGET if key != "tree"}
    target["tree"] = result["tree"]
    scope = {key: sorted(value) if isinstance(value, list) else value
             for key, value in result["plan"]["scope"].items()}
    sequence = max((order(r)[1] for r in history), default=0) + 1
    return {
        "schema": SCHEMA, "review_id": f"at1b-{sequence:010d}-{uuid.uuid4().hex}",
        "user_id": owner, "approved_at": utc_now(), "revoked_at": None,
        "target": target, "scope": scope, "url": result["url"],
    }


class Stale(Exception):
    """The displayed history is no longer authoritative."""


def unchanged(root, pr, history, owner, *, writing=False):
    status, actual = previous(root, pr, writing=writing)
    if status not in ("", "未登録") or actual != history or not owner or current_user() != owner:
        raise Stale


def publish(root, pr, history, record):
    """Serialize per PR. A pending marker blocks readers even after a process crash."""
    directory = storage.area(root, "reviews", str(REPO_ID), str(pr), create=True)
    marker = directory / ".pending"
    try:
        marker.mkdir(mode=0o700)
    except FileExistsError:
        raise Stale from None
    # Only a clean abort before staging or a verified commit clears the barrier.
    try:
        unchanged(root, pr, history, record["user_id"], writing=True)
    except Stale:
        marker.rmdir()
        raise

    head = record["target"]["head"]
    dest = storage.area(root, "reviews", str(REPO_ID), str(pr), head, create=True)
    stage = marker / head
    storage.validate(marker)
    stage.mkdir(mode=0o700)
    storage.validate(stage)
    name = record["review_id"] + ".json"
    temp = stage / name
    final = dest / name
    with temp.open("x", encoding="utf-8") as fp:
        json.dump(record, fp, ensure_ascii=False, indent=2)
        fp.flush()
        os.fsync(fp.fileno())
    check(read_record(temp, pr) == record)
    unchanged(root, pr, history, record["user_id"], writing=True)
    if record["revoked_at"]:
        expected = [record if r["review_id"] == record["review_id"] else r for r in history]
        check(expected != history)
    else:
        check(not final.exists() and (not history or order(record) > order(history[0])))
        expected = [record, *history]
    temp.replace(final)
    check(read_record(final, pr) == record)
    status, observed = previous(root, pr, writing=True)
    check(not status and observed == expected and current_user() == record["user_id"])
    stage.rmdir()
    marker.rmdir()


def match(record, snapshot, scope):
    changes = []
    for key in TARGET:
        if record["target"][key] != snapshot[key]:
            changes.append(f"{key} {record['target'][key]} → {snapshot[key]}")
    for key, label in SCOPE.items():
        old, new = record["scope"][key], scope[key]
        if isinstance(new, list):
            for sign, diff in (("追加", set(new) - set(old)), ("除外", set(old) - set(new))):
                if diff:
                    changes.append(f"{label} {sign} {', '.join(sorted(diff))}")
        elif old != new:
            changes.append(f"{label} {old} → {new}")
    if record["revoked_at"] is not None:
        return "失効", changes
    return ("不一致" if changes else "有効"), changes
