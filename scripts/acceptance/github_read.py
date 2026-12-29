"""Only GitHub metadata is retained. Never follow URLs supplied by a PR."""
import json
import re
from datetime import datetime
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPO = "fujihara-masaki/shogi-learning-202606"
REPO_ID = 1267248811
WEB = "https://github.com/" + REPO
API = "https://api.github.com/repos/" + REPO
SHA = re.compile("[0-9a-f]{40}")
PAGE_SIZE = 100


class Unavailable(Exception):
    """Only fixed messages and HTTP status codes may be reported."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def get(path):
    request = Request(API + path, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "ShogiAT-AT1b",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with build_opener(NoRedirect).open(request, timeout=20) as response:
            if response.status != 200:
                raise Unavailable(f"HTTP {response.status}")
            return json.load(response), response.headers.get("Link", "")
    except HTTPError as exc:
        exc.close()
        hint = "（未検出または読取権限不足）" if exc.code == 404 else ""
        raise Unavailable(f"HTTP {exc.code}{hint}") from None
    except (OSError, HTTPException) as exc:
        raise Unavailable("通信障害") from exc
    except (ValueError, RecursionError) as exc:
        raise Unavailable("応答形式不正") from exc


def require(condition, reason="情報欠落・形式不正"):
    if not condition:
        raise Unavailable(reason)


def field(obj, key, kind=str):
    require(isinstance(obj, dict) and type(obj.get(key)) is kind)
    value = obj[key]
    if kind is str:
        require(value and value.isprintable())
    return value


def filename(item, key):
    # Preserve GitHub's spelling, including U+3000 (not printable in Python).
    require(isinstance(item, dict) and isinstance(item.get(key), str))
    name = item[key]
    require(name and all(char.isprintable() or char == "\u3000" for char in name))
    return name


def sha(obj, key="sha"):
    value = field(obj, key)
    require(SHA.fullmatch(value) and value != "0" * 40, "SHA 欠落・形式不正")
    return value


def pull(pr):
    data, _ = get(f"/pulls/{pr}")
    require(field(data, "number", int) == pr, "PR 番号不一致")
    base = field(data, "base", dict)
    head = field(data, "head", dict)
    repo = field(base, "repo", dict)
    source = field(head, "repo", dict)
    require(field(repo, "id", int) == REPO_ID and field(repo, "full_name") == REPO,
            "base の所属不一致")
    source_id = field(source, "id", int)
    require(source_id > 0 and (field(source, "full_name") == REPO) == (source_id == REPO_ID),
            "head の所属不一致")
    state = field(data, "state")
    merged = field(data, "merged", bool)
    require(state in ("open", "closed") and not (merged and state == "open"))
    count = field(data, "changed_files", int)
    require(count >= 0)
    updated = field(data, "updated_at")
    try:
        datetime.strptime(updated, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise Unavailable("更新日時不正") from None
    return {
        "pr": pr, "repo_id": REPO_ID, "kind": "pr-head",
        "state": "merged" if merged else state,
        "merge_sha": sha(data, "merge_commit_sha") if merged else None,
        "source_id": source_id, "default_branch": field(repo, "default_branch"),
        "head": sha(head), "base": sha(base), "base_ref": field(base, "ref"),
        "changed_files": count, "updated_at": updated,
    }


def commit_tree(head):
    data, _ = get(f"/git/commits/{head}")
    require(sha(data) == head, "コミット SHA 不一致")
    return sha(field(data, "tree", dict))


def changes(items, seen=None):
    require(isinstance(items, list))
    files = []
    if seen is None:
        seen = set()
    for item in items:
        path = filename(item, "filename")
        status = field(item, "status")
        require(path not in seen, "重複ファイル")
        seen.add(path)
        require(status in ("added", "modified", "removed", "renamed", "copied", "changed"))
        row = {"status": status, "path": path}
        if status in ("renamed", "copied"):
            row["previous"] = filename(item, "previous_filename")
            require(row["previous"] != path)
        files.append(row)
    return files


def all_files(pr, count):
    require(count <= 3000, "files API 上限超過（3000件）")
    rows = []
    seen = set()
    # Fetch even for reported zero so a missing response cannot become an empty diff.
    pages = max(1, (count + PAGE_SIZE - 1) // PAGE_SIZE)
    for page in range(1, pages + 1):
        try:
            batch, link = get(f"/pulls/{pr}/files?per_page={PAGE_SIZE}&page={page}")
            remaining = count - len(rows)
            require(isinstance(batch, list) and len(batch) == min(remaining, PAGE_SIZE),
                    "変更件数不一致")
            require(('rel="next"' in link) == (remaining > PAGE_SIZE), "ページ情報不一致")
            rows.extend(changes(batch, seen))
        except Unavailable as exc:
            raise Unavailable(f"{page}ページ目 {exc}") from exc
    return rows


def reference(base, head):
    return f"{WEB}/compare/{base}...{head}"


def compare(old, new):
    if old == new:
        return {"status": "変更なし", "files": []}
    url = reference(old, new)
    cause = "fetch"
    try:
        data, _ = get(f"/compare/{old}...{new}")
        cause = "response"
        require(sha(field(data, "base_commit", dict)) == old, "比較元不一致")
        status = field(data, "status")
        require(status in ("ahead", "behind", "diverged"))
        if status != "ahead" or sha(field(data, "merge_base_commit", dict)) != old:
            return {"status": "比較不能", "cause": "ancestry", "url": url,
                    "reason": "履歴書換え等で祖先関係なし"}
        commits = field(data, "commits", list)
        total = field(data, "total_commits", int)
        # Without pagination GitHub returns at most 250 commits, ending at new.
        require(total == field(data, "ahead_by", int) > 0
                and len(commits) == min(total, 250) and sha(commits[-1]) == new,
                "比較先またはコミット件数不一致")
        files = changes(field(data, "files", list))
        if len(files) >= 300:
            return {"status": "比較不能", "cause": "file_limit", "url": url,
                    "reason": "compare API 上限（300件）で完全性不明"}
        return {"status": "確定", "url": url, "files": files}
    except Unavailable as exc:
        return {"status": "比較不能", "cause": cause, "reason": str(exc), "url": url}
