"""Read AT1b review metadata. A match is never permission to run in AT1a."""
import json
import os
import re
from datetime import UTC, datetime

from github_read import REPO_ID, SHA, reference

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
    check(path.is_file() and path.stat().st_size <= 65536)
    obj = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    check(isinstance(obj, dict) and set(obj) == {
        "schema", "review_id", "user_id", "approved_at", "revoked_at", "target", "scope", "url",
    })
    check(obj["schema"] == "local-review-v1" and ID.fullmatch(path.stem)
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
    check(all(SHA.fullmatch(target[k]) for k in ("head", "tree", "base")))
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


def records(root, pr):
    directory = root
    for part in ("reviews", str(REPO_ID), str(pr)):
        directory /= part
        check(not directory.is_symlink() and not directory.is_junction())
        try:
            directory.stat()
        except FileNotFoundError:
            return
    for head in directory.iterdir():
        check(SHA.fullmatch(head.name) and not head.is_symlink() and not head.is_junction())
        for path in head.iterdir():
            check(not path.is_symlink() and not path.is_junction())
            yield read_record(path, pr)


def previous(root, pr):
    try:
        history = sorted(records(root, pr), key=lambda r: r["approved_at"], reverse=True)
    except (ValueError, TypeError, RecursionError):
        return "形式不正", None
    except OSError:
        return "読取不能", None
    if not history:
        return "未登録", None
    owner = current_user()
    if not owner or any(r["user_id"] != owner for r in history):
        return "作成者不明・不一致", None
    if len({r["review_id"] for r in history}) != len(history):
        return "重複", None
    if len(history) > 1 and history[0]["approved_at"] == history[1]["approved_at"]:
        return "重複（前回不明）", None
    active = [json.dumps([r["target"], r["scope"]], sort_keys=True)
              for r in history if r["revoked_at"] is None]
    if len(set(active)) != len(active):
        return "重複", None
    return "", history[0]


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
