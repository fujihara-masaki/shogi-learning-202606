"""AT1a. The only write is a new local inquiry report."""
import json
import os
import re
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import github_read as github
import reviews
from plan import labels, make_plan, paths

MODE = "照会のみ・自動試験なし"
STATES = {"open": "オープン", "closed": "閉鎖済み", "merged": "マージ済み"}
STATUS = {"added": "追加", "removed": "削除", "renamed": "改名", "copied": "コピー",
          "changed": "種別変更", "modified": "変更"}


def parse(args):
    args = list(args)
    modes = [arg for arg in args if arg in ("-PlanOnly", "-Manual", "-ReviewAndRun")]
    if len(modes) > 1:
        raise ValueError("動作オプションの併用・重複はできません")
    if modes:
        option = modes[0]
        if option != "-PlanOnly":
            raise ValueError(f"{option} は AT1a では未実装")
        if args[0] != option and args[-1] != option:
            raise ValueError("オプション位置不正")
        args.remove(option)
    if len(args) != 2 or args[0] != "-PR" or not re.fullmatch("[0-9]+", args[1]):
        raise ValueError("引数不正")
    number = args[1].lstrip("0")
    if not number or len(number) > 19:
        raise ValueError("PR 番号不正")
    return int(number)


def initial_result(pr):
    return {
        "pr": pr, "repository": github.REPO, "mode": MODE, "query_ok": False,
        "execution_allowed": False, "automatic_tests": False, "stop": "起動なし",
        "acceptance": "未判定", "approval": "判定不能", "holds": [],
        "next": "番号・読取権限・通信・利用制限を確認し、-PlanOnly で再照会",
        "files": None, "plan": make_plan(None), "current": False,
    }


def inquire(pr, root):
    result = initial_result(pr)
    holds = result["holds"]
    stage = "PR 取得"
    try:
        snapshot = github.pull(pr)
        result["snapshot"] = snapshot
        if snapshot["state"] != "open":
            holds.append(STATES[snapshot["state"]])
        if snapshot["source_id"] != github.REPO_ID:
            holds.append("外部 fork は対象外")
            result["next"] = "同一リポジトリ内のオープン PR を指定"
            return result
        stage = "head コミット取得"
        result["tree"] = github.commit_tree(snapshot["head"])
        stage = "PR 全差分取得"
        files = github.all_files(pr, snapshot["changed_files"])
        if snapshot["state"] == "open":
            status, record = reviews.previous(root, pr)
        else:
            status, record = "照合対象外（承認記録を読み取らない）", None
        if record:
            old = record["target"]
            result["previous"] = {
                "id": record["review_id"], "target": old, "scope": record["scope"],
                "approved_at": record["approved_at"], "revoked_at": record["revoked_at"],
            }
            extra = github.compare(old["head"], snapshot["head"])
            base = github.compare(old["base"], snapshot["base"])
        stage = "PR 再照会"
        final = github.pull(pr)
        if final != snapshot:
            result["observed_update"] = final
            raise github.Unavailable("照会中に更新・取得一覧を破棄")
    except github.Unavailable as exc:
        holds.append(f"{stage} {exc}")
        return result

    result.update(current=True, query_ok=True, files=files, plan=make_plan(files),
                  url=github.reference(snapshot["base"], snapshot["head"]))
    result["next"] = "全差分・予定を確認（承認発行は AT1b から）"
    if record:
        status, differences = reviews.match(
            record, {**snapshot, "tree": result["tree"]}, result["plan"]["scope"])
        result.update(additional_diff=extra, base_diff=base, differences=differences)
        if "比較不能" in (extra["status"], base["status"]):
            result["query_ok"] = False
            holds.append("比較不能・全差分の再確認が必要")
        if status in ("不一致", "失効"):
            result["next"] = "全差分と変更条件を再確認・再承認が必要（AT1b 以降）"
    if snapshot["state"] != "open":
        result["next"] = "試験に進まず終了。対象はオープン PR の head のみ"
    elif status == "未登録":
        holds.append("未承認（記録なし）")
    elif status != "有効":
        holds.append(f"承認記録 {status}")
        if not record:
            result["query_ok"] = False
            result["next"] = "管理側の記録と作成者を確認し、全差分を再確認"
    result["approval"] = status
    if result["plan"]["unregistered"]:
        holds.append("個別要件の確認が必要")
    holds.append("AT1a は実行未実装")
    return result


def file_lines(title, diff):
    files = diff.get("files")
    count = f" {len(files)}件" if files is not None else ""
    yield f"{title}  {diff['status']}{count} {diff.get('reason', '')}".rstrip()
    if "url" in diff:
        yield diff["url"]
    for row in files or []:
        names = list(paths(row))
        tags = sorted({tag for name in names for tag in labels(name)})
        suffix = "  " + "・".join(tags) if tags else ""
        yield f"  {STATUS[row['status']]}  {' → '.join(names)}{suffix}"


def report_lines(r):
    yield f"#{r['pr']}  {github.REPO} ({github.REPO_ID})  pr-head  照会ID {r['id']}"
    yield f"{MODE}  照会{'成功' if r['query_ok'] else '保留'}  承認 {r['approval']}  実行不可"
    yield "共通・追加・W・手動 未実施  起動なし  受入未判定"
    yield f"照会日時 {r['started']}  所要 {r['elapsed_seconds']} 秒"
    yield "保留理由  " + " / ".join(r["holds"])
    yield "次の操作  " + r["next"]
    if "snapshot" in r:
        s = r["snapshot"]
        yield f"{STATES[s['state']]}  既定 {s['default_branch']}  head 所属 {s['source_id']}"
        yield f"head {s['head']}  tree {r.get('tree', '取得不能')}"
        yield f"base {s['base_ref']} {s['base']}  更新 {s['updated_at']}"
        if s["merge_sha"]:
            yield f"マージコミット（別版） {s['merge_sha']}"
    if "observed_update" in r:
        s = r["observed_update"]
        yield f"再照会 {STATES[s['state']]}  head {s['head']}  base {s['base_ref']} {s['base']}"
    if "additional_diff" in r:
        prior = r["previous"]
        yield f"前回承認 {prior['id']}  {prior['approved_at']}"
        if prior["revoked_at"]:
            yield f"失効日時 {prior['revoked_at']}"
        yield from file_lines("前回からの追加差分", r["additional_diff"])
        yield from file_lines("base 側", r["base_diff"])
        yield "版・条件差  " + (" / ".join(r["differences"]) or "なし")
        if not any(item.startswith("試験 ") for item in r["differences"]):
            yield "試験 ID の増減なし"
    elif r["approval"] == "未登録":
        yield "初回（前回承認なし）・全差分を確認"
    else:
        yield "前回からの追加差分  照合対象外または判定不能"
    if r["current"]:
        yield from file_lines("PR 全差分", {"files": r["files"], "status": "確定", "url": r["url"]})
    else:
        yield "PR 全差分  未確定・最新性判定不能"
    plan = r["plan"]
    scope = plan["scope"]
    yield "予定表" + ("（暫定・全差分未確定）" if plan["provisional"] else "（照会時点）")
    yield f"根拠  {plan['basis']}  試験定義 {scope['definitions']}  対応表 {scope['mapping']}"
    yield f"準備  {plan['preparation']}  {scope['preparation']}"
    yield "共通（全 PR 必須・AT2 未実装）  " + " / ".join(
        f"{key} {description}" for key, description in plan["common"].items())
    proposed = "準備・共通5工程" + ("・UI1 の共通試験結果の確認" if plan["additional"] else "")
    yield f"想定許可範囲  {proposed}（手動起動・W 実通信なし）"
    if plan["additional"]:
        yield "共通内で確認（UI1 一覧に該当）  " + ", ".join(plan["matched"])
        for key, description in plan["additional"].items():
            yield f"  {key}  {description}"
    else:
        yield "共通内で確認  " + ("判定不能" if plan["provisional"] else "UI1 該当なし")
    if plan["reference_tests"]:
        yield "参考予定（承認対象外）"
        for key, description in plan["reference_tests"].items():
            yield f"  {key}  {description}"
    yield "手動確認票  " + " / ".join(plan["manual"].values())
    yield "W 系  " + plan["w"]
    if plan["unregistered"]:
        yield "機能別の対応未登録  " + ", ".join(plan["unregistered"])


def save(root, result, text):
    runs = root / "runs"
    if runs.is_symlink() or runs.is_junction():
        raise OSError("unsafe runs directory")
    directory = runs / result["id"]
    directory.mkdir(parents=True, exist_ok=False)
    for name, content in (
        ("result.md", "".join("    " + line + "\n" for line in text.splitlines())),
        ("result.json", json.dumps(result, ensure_ascii=False, indent=2) + "\n"),
    ):
        temp = directory / (name + ".tmp")
        temp.write_text(content, encoding="utf-8")
        temp.replace(directory / name)
    return directory


def main(args):
    try:
        pr = parse(args)
    except ValueError as exc:
        print(f"{MODE}  {exc}。-PR 正の十進整数 [-PlanOnly] を指定してください。")
        return 2

    local = Path(os.environ.get("LOCALAPPDATA", ""))
    root = local / "ShogiAT"
    try:
        usable = local.is_absolute() and not root.is_symlink() and not root.is_junction()
    except OSError:
        usable = False
    if not usable:
        print(f"{MODE}  管理用保存先を確認できません。LOCALAPPDATA を確認してください。")
        return 7
    started = datetime.now(UTC)
    query_id = started.strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex
    start = time.monotonic()
    try:
        result = inquire(pr, root)
        code = 0 if result["query_ok"] else 2
    except KeyboardInterrupt:
        result = initial_result(pr)
        result["holds"].append("照会中断")
        code = 5
    result.update(id=query_id, started=started.isoformat(), finished=datetime.now(UTC).isoformat(),
                  elapsed_seconds=round(time.monotonic() - start, 3), exit_code=code)
    text = "\n".join(report_lines(result))
    print(text)
    try:
        directory = save(root, result, text)
    except OSError:
        print(f"保存失敗・記録未確定  {root / 'runs' / query_id}  権限・空き容量を確認")
        return 7
    print(f"保存先  {directory}  (result.md / result.json)")
    return code
