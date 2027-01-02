"""PR inquiry, local review and explicit dispatch to the preparation pipeline."""
import json
import os
import re
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import github_read as github
import locations
import reviews
from plan import labels, make_plan, paths

MODE = "照会のみ・自動試験なし"
REVIEW = "今回は承認保存のみ・自動試験なし"
REVOKE = "承認撤回のみ・自動試験なし"
STATES = {"open": "オープン", "closed": "閉鎖済み", "merged": "マージ済み"}
STATUS = {"added": "追加", "removed": "削除", "renamed": "改名", "copied": "コピー",
          "changed": "種別変更", "modified": "変更"}


def parse(args):
    args = list(args)
    modes = [arg for arg in args if arg in ("-PlanOnly", "-Manual", "-PrepareOnly",
                                            "-PrepareDependencies", "-RunCommon4", "-ReviewAndRun", "-RevokeReview")]
    if len(modes) > 1:
        raise ValueError("動作オプションの併用・重複はできません")
    if modes:
        option = modes[0]
        if option == "-Manual":
            raise ValueError(f"{option} は AT2c では未実装")
        if args[0] != option and args[-1] != option:
            raise ValueError("オプション位置不正")
        args.remove(option)
    if len(args) != 2 or args[0] != "-PR" or not re.fullmatch("[0-9]+", args[1]):
        raise ValueError("引数不正")
    number = args[1].lstrip("0")
    if not number or len(number) > 19:
        raise ValueError("PR 番号不正")
    return int(number), modes[0] if modes else "-PlanOnly"


def initial_result(pr):
    return {
        "pr": pr, "repository": github.REPO, "mode": MODE, "query_ok": False,
        "execution_allowed": False, "automatic_tests": False, "stop": "起動なし",
        "decision": "照会", "review_id": None, "reason": "照会専用・承認変更なし",
        "acceptance": "未判定", "approval": "判定不能", "holds": [],
        "next": "番号・読取権限・通信・利用制限を確認し、-PlanOnly で再照会",
        "files": None, "plan": make_plan(None), "current": False,
    }


def base_recovery(pr, diff):
    cause = diff.get("cause")
    if cause in ("file_limit", "ancestry"):
        check = ("一覧が途中で切れた可能性があります。Git で両版の全ファイルの差分を確認"
                 if cause == "file_limit" else
                 "共通祖先からの差分だけでは不十分です。マージ先や履歴の書換えを確認")
        return (f"履歴を保全し、base 側の固定 URL で新旧の SHA を確認。{check}してください。"
                "撤回や同条件の再試行では解消しません。手動確認だけでは発行不可。"
                f"比較可能な版に変わったら -PR {pr} -PlanOnly で再照会")
    return ("履歴を保全し、通信・読取権限・利用制限・応答を確認。"
            f"復旧後に -PR {pr} -PlanOnly で再取得し、base 側の比較が確定するまで発行保留")


def history_hold(result, reason, approval="再照合が必要"):
    # Keep the verified PR snapshot and plan, never the superseded review,
    # comparisons based on it, or an ID allocated before publication.
    pr = result["pr"]
    held = initial_result(pr)
    for key in ("mode", "current", "snapshot", "tree", "url", "files", "plan"):
        held[key] = result[key]
    held.update(decision="保留", approval=approval, reason=reason,
                holds=["承認履歴の再照合が必要"],
                next=f"保存完了を待ち、-PR {pr} -PlanOnly で再照会。"
                     "続く場合は履歴を保全し、ガイドの復旧手順を確認")
    return held


def inquire(pr, root, captured=None, *, trees=None):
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
        # One immutable Git object only. Never cache PR data, files or reviews.
        head = snapshot["head"]
        if trees is None:
            trees = {}
        if head not in trees:
            trees[head] = github.commit_tree(head)
        result["tree"] = trees[head]
        stage = "PR 全差分取得"
        files = github.all_files(pr, snapshot["changed_files"])
        if snapshot["state"] == "open":
            status, history = reviews.previous(root, pr)
            record = history[0] if history else None
        else:
            status, record = "照合対象外（承認記録を読み取らない）", None
        if record:
            old = record["target"]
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
    if snapshot["state"] == "open":
        # The comparisons above depend on local history. Recheck the complete
        # history, its owner and the writer barrier after the last network call.
        if reviews.previous(root, pr) != (status, history):
            return history_hold(result, "照会中に履歴・本人または保存状態が変化")
        if status == "保存中・未確定":
            return history_hold(result, "承認履歴を保存中、または前回の保存が未確定", status)
        if captured is not None:
            captured.extend(history)
    result["next"] = "全差分・予定を確認。新たな承認は -ReviewAndRun"
    if record:
        result["previous"] = {
            "id": record["review_id"], "target": old, "scope": record["scope"],
            "approved_at": record["approved_at"], "revoked_at": record["revoked_at"],
        }
        status, differences = reviews.match(
            record, {**snapshot, "tree": result["tree"]}, result["plan"]["scope"])
        result.update(review_id=record["review_id"], additional_diff=extra,
                      base_diff=base, differences=differences)
        if status in ("不一致", "失効"):
            result["next"] = "全差分と変更条件を再確認・再承認が必要（-ReviewAndRun）"
        if extra["status"] == "比較不能":
            result["query_ok"] = False
            holds.append("比較不能・全差分の再確認が必要")
        if base["status"] == "比較不能":
            result["query_ok"] = False
            holds.append("base 側の比較不能・発行保留（" + base["reason"] + "）")
            result["next"] = base_recovery(pr, base)
    if snapshot["state"] != "open":
        result["next"] = "試験に進まず終了。対象はオープン PR の head のみ"
    elif status == "未登録":
        holds.append("未承認（記録なし）")
    elif status == "有効":
        result["next"] = "同一条件は再利用可能。撤回する場合は -RevokeReview"
    else:
        holds.append(f"承認記録 {status}")
        if not record:
            result["query_ok"] = False
            result["next"] = "ガイドの復旧手順で履歴・所有者・アクセス権を確認"
    result["approval"] = status
    if result["plan"]["unregistered"]:
        holds.append("個別要件の確認が必要")
    holds.append("この操作では対象アプリの試験を実行しません")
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
    yield f"{r['mode']}  照会{'成功' if r['query_ok'] else '保留'}  承認 {r['approval']}  実行不可"
    yield f"操作 {r['decision']}  レビューID {r['review_id'] or 'なし'}  {r['reason']}"
    if r.get("revoked_at"):
        yield f"撤回日時 {r['revoked_at']}"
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
    elif r["approval"] == "未登録" or r["decision"] == "発行":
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
    yield "共通（全 PR 必須・4工程の開発確認は -RunCommon4）  " + " / ".join(
        f"{key} {description}" for key, description in plan["common"].items())
    proposed = "準備・共通5工程" + ("・UI1 の共通試験結果の確認" if plan["additional"] else "")
    yield f"想定許可範囲  {proposed}（手動起動・W 実通信なし）"
    if plan["additional"]:
        yield "共通内で確認（UI1 一覧に該当）  " + ", ".join(plan["matched"])
        for key, description in plan["additional"].items():
            yield f"  {key}  {description}"
    else:
        yield "共通内で確認  " + ("判定不能" if plan["provisional"] else "UI1 該当なし")
    yield "許可 ID  " + " / ".join(scope["permissions"])
    if plan["reference_tests"]:
        yield "参考予定（承認対象外）"
        for key, description in plan["reference_tests"].items():
            yield f"  {key}  {description}"
    yield "手動確認票（起動許可なし）  " + " / ".join(
        f"{key} {value}" for key, value in plan["manual"].items())
    yield "受入条件  " + " / ".join(
        f"{key} {plan['criteria'].get(key, '')}" for key in scope["criteria"])
    yield "W 系  " + plan["w"]
    if "revoke_target" in r:
        yield f"撤回対象  レビューID {r['review_id']}"
        yield "撤回する版  " + json.dumps(r["revoke_target"], ensure_ascii=False)
        yield "撤回する範囲  " + json.dumps(r["revoke_scope"], ensure_ascii=False)
    if plan["unregistered"]:
        yield "機能別の対応未登録  " + ", ".join(plan["unregistered"])


def hold(result, reason, next_step=None):
    result.update(decision="保留", reason=reason)
    if next_step:
        result["next"] = next_step
    elif result["current"] and result["snapshot"]["state"] == "open":
        result["next"] = "履歴・権限と最新の版を -PlanOnly で確認し、再操作"
    return 2


def interactive():
    return sys.stdin.isatty() and sys.stdout.isatty()


def decide(result, root, history, revoke):
    pr = result["pr"]
    if result["decision"] == "保留":
        return 2
    if not result["current"]:
        return hold(result, "対象版・全差分を確定できません")
    if result["snapshot"]["state"] != "open":
        return hold(result, "閉鎖・マージ済み PR は承認操作の対象外")
    if result["approval"] not in ("未登録", "不一致", "失効", "有効"):
        return hold(result, "履歴照合不能。ガイドの復旧手順を確認")
    base = result.get("base_diff", {})
    base_incomplete = base.get("status") == "比較不能"
    if not revoke and base_incomplete:
        return hold(result, "base 側の比較不能・" + base["reason"], result["next"])
    owner = reviews.current_user()
    if not owner:
        return hold(result, "本人不明。Windows アカウントの取得を確認")
    reviews.unchanged(root, pr, history, owner)
    if not revoke and result["approval"] == "有効":
        result.update(decision="再利用", reason="対象版・提示範囲が一致。新規発行なし")
        return 0

    active = [r for r in history if not r["revoked_at"]]
    current = {**result["snapshot"], "tree": result["tree"]}
    matches = [r for r in active if reviews.match(r, current, result["plan"]["scope"])[0] == "有効"]
    if revoke:
        # Do not silently switch to an older version after revoking the latest.
        candidates = matches or (active if history and not history[0]["revoked_at"] else [])
        if len(candidates) != 1:
            return hold(result, "撤回対象なし" if not candidates else "撤回候補が複数。自動選択不可")
        selected = candidates[0]
        result.update(review_id=selected["review_id"],
                      revoke_target=selected["target"], revoke_scope=selected["scope"])
        action, key = "表示したレビューを撤回", "r"
    elif matches:
        return hold(result, "同じ条件の旧記録あり。再承認の前に -RevokeReview で確認")
    else:
        action, key = "表示した範囲を承認して保存", "y"
    if not interactive():
        return hold(result, "非対話。端末での本人の選択が必要")

    result.update(decision="確認待ち", reason="未確定", next="固定 URL の差分と範囲を確認して選択")
    print("\n".join(report_lines(result)), flush=True)
    try:
        choice = input(f"{result['mode']}  {action} [{key}/Enter 取消] ")
    except EOFError:
        choice = ""
    if choice != key:
        reason = "無回答" if not choice else "取消を選択、または選択不正"
        result.update(decision="取消", reason=reason, next="変更なし。必要なら改めて操作")
        return 2

    fresh_history = []
    fresh = inquire(pr, root, fresh_history)
    if not fresh["current"]:
        result.update(current=False, query_ok=False, approval="判定不能",
                      files=None, plan=make_plan(None))
        result["holds"].extend(fresh["holds"])
        result["next"] = "通信と更新の有無を確認し、-PlanOnly で再照会"
        return hold(result, "保存前の再取得失敗・判断を破棄")
    if (any(fresh[k] != result[k] for k in ("snapshot", "tree", "files", "url"))
            or fresh["plan"]["scope"] != result["plan"]["scope"]):
        result.update(current=False, query_ok=False, files=None, plan=make_plan(None),
                      approval="再照合が必要", observed_update=fresh["snapshot"],
                      next="更新版の全差分と範囲を -PlanOnly で再確認")
        return hold(result, "確認中に版・全差分・範囲が更新。判断を破棄")
    if history != fresh_history or fresh["approval"] != result["approval"]:
        raise reviews.Stale
    if fresh["query_ok"] != result["query_ok"] or any(
            fresh.get(k) != result.get(k) for k in ("additional_diff", "base_diff")):
        result.update(query_ok=False, holds=fresh["holds"], base_diff=fresh["base_diff"],
                      additional_diff=fresh["additional_diff"])
        return hold(result, "追加差分または base 側の比較結果が変化。判断を破棄",
                    fresh["next"] if not fresh["query_ok"] else None)

    if revoke:
        record = dict(selected, revoked_at=reviews.utc_now())
    else:
        record = reviews.make_record(result, owner, history)
    result["review_id"] = record["review_id"]
    reviews.publish(root, pr, history, record)
    result["holds"] = [item for item in result["holds"]
                       if not item.startswith(("承認記録 ", "未承認（"))]
    result.update(approved_at=record["approved_at"],
                  revoked_at=record["revoked_at"], reason="再照合・保存・読戻し完了")
    if revoke:
        result.update(decision="撤回", approval="失効",
                      next=base_recovery(pr, base) if base_incomplete else "再承認する場合は -ReviewAndRun")
    else:
        result.update(decision="発行", approval="有効", next="状態は -PlanOnly、撤回は -RevokeReview")
    return 0


def save(root, result, text):
    # The staging directory itself must stay outside registered protected folders.
    locations.reserve_runs(root)
    runs = root / "runs"
    directory = runs / result["id"]
    # Publish the pair together. Neither file alone is a complete inquiry result.
    with tempfile.TemporaryDirectory(dir=runs, prefix=".tmp-") as staging:
        pending = Path(staging)
        markdown = "".join("    " + line + "\n" for line in text.splitlines())
        (pending / "result.md").write_text(markdown, encoding="utf-8")
        (pending / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        pending.replace(directory)
    return directory


def main(args):
    try:
        pr, option = parse(args)
    except ValueError as exc:
        print(f"{MODE}  {exc}。-PR 正の十進整数 [-PlanOnly | -ReviewAndRun | -RevokeReview | "
              "-PrepareOnly | -PrepareDependencies | -RunCommon4] を指定してください。")
        return 2

    local = Path(os.environ.get("LOCALAPPDATA", ""))
    root = local / "ShogiAT"
    if option in ("-PrepareOnly", "-PrepareDependencies", "-RunCommon4"):
        from prepare import prepare
        return prepare(root, pr, dependencies=option != "-PrepareOnly", common=option == "-RunCommon4")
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
    result = initial_result(pr)
    mode = {"-ReviewAndRun": REVIEW, "-RevokeReview": REVOKE}.get(option, MODE)
    try:
        history = []
        result = inquire(pr, root, history)
        result.update(id=query_id, started=started.isoformat(), mode=mode,
                      elapsed_seconds=round(time.monotonic() - start, 3))
        if mode == MODE:
            code = 0 if result["query_ok"] else 2
        else:
            code = decide(result, root, history, mode == REVOKE)
    except KeyboardInterrupt:
        result.update(mode=mode, decision="中断", reason="照会中断・操作中断", approval="再照合が必要",
                      next="保存状態を -PlanOnly で確認してから再操作")
        code = 5
    except reviews.Stale:
        result = history_hold(result, "確認中に承認履歴・本人が変化、または同時保存中")
        code = 2
    except (OSError, ValueError, TypeError, RecursionError):
        hold(result, "承認保存・読戻し失敗。履歴未確定")
        result.update(approval="判定不能", next="ガイドの復旧手順で所有者・権限・未確定記録を確認")
        code = 7
    result.update(id=query_id, started=started.isoformat(), finished=datetime.now(UTC).isoformat(),
                  elapsed_seconds=round(time.monotonic() - start, 3), exit_code=code)
    text = "\n".join(report_lines(result))
    print(text)
    try:
        directory = save(root, result, text)
    except (OSError, ValueError, RuntimeError, locations.EvidenceConflict) as exc:
        if isinstance(exc, locations.EvidenceConflict):
            print("照会結果の保存失敗  保存先が登録済みの保護対象と重複しています。"
                  "ShogiAT の runs と folders.json の登録先を確認してください。")
        else:
            print(f"照会結果の保存失敗  {root / 'runs' / query_id}  権限・空き容量を確認")
        # These decisions are set only after publication and readback finish.
        if result["decision"] in ("発行", "撤回"):
            print(f"承認は{result['decision']}済み（レビューID {result['review_id']}）。"
                  f"照会結果の保存に失敗。 .\\scripts\\acceptance.cmd -PR {pr} -PlanOnly で確認")
        return 7
    print(f"保存先  {directory}  (result.md / result.json)")
    return code
