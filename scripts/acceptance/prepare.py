"""AT2a/AT2b: prepare only. Never issue a review or execute the checked-out application."""
import json
import os
import secrets
import shutil
import time
from contextlib import contextmanager
from datetime import UTC, datetime

import github_read as github
import dependencies as deps
import resolution
import inquiry
import locations
import reviews
import storage
from copy_check import Copy, Failure, inspect_folder, require

COMPLETE = "独立コピー・初期検査完了"
UNTESTED = "対象アプリの試験未実施・受入未判定"
STAGES = ("承認・全差分", "領域確認", "独立 clone", "両先端取得・差分照合", "承認版展開", "初期検査", "最終照合")


class RecordingError(Exception):
    pass


def encode(data):
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def report(data):
    lines = [
        f"#{data['pr']}  pr-head  {data['mode']}  実行ID {data['id']}  終了{data['exit_code']}",
        f"{data['decision']}  {UNTESTED}",
        f"承認 {data['approval']}  レビューID {data['review_id'] or 'なし'}  追加承認0回",
        f"停止 {data['stop']}  記録 {data['recording']}  所要 {data['elapsed_seconds']} 秒",
        f"工程 {data['stage']}  理由  {data['reason']}", f"次の操作  {data['next']}",
    ]
    for key, label in (("expected", "承認版"), ("local", "取得版")):
        version = data.get(key)
        if version:
            lines.append(f"{label}  head {version.get('head', '不明')}  tree {version.get('tree', '不明')}"
                         f"  base {version.get('base_ref', '')} {version.get('base', '不明')}")
    for obs in data["observations"]:
        if obs.get("snapshot"):
            s = obs["snapshot"]
            lines.append(f"{obs['at']} {obs['stage']}  {s['state']}  既定 {s['default_branch']}"
                         f"  head {s['head']}  base {s['base_ref']} {s['base']}  承認 {obs['approval']}")
    if data.get("work"):
        lines.append(f"コピー領域  {data['work']}  容量 {data['local'].get('bytes', '不明')} bytes")
    if "dependencies" in data:
        for stage, detail in data["stages"].items():
            lines.append(f"{stage}  {detail['state']}  終了{detail.get('exit_code', '―')}  "
                         f"{detail.get('seconds', '―')} 秒  ディスク使用増減 {detail.get('used_delta', '―')} bytes  "
                         f"{detail.get('reason', '')}")
        for child in data["children"]:
            if "log" in child:
                lines.append(f"  {child['command']}  終了{child.get('exit_code', '―')}  "
                             f"{child.get('seconds', '―')} 秒  停止確認 {child.get('stopped', '―')}  "
                             f"{child['log']}")
            if "diagnostic" in child:
                lines.append(child["diagnostic"])
        tools = data["dependencies"].get("actual", {}).get("tools", {})
        if tools:
            lines.append("実測版  " + "  ".join(f"{key} {v}" for key, v in tools.items()))
        diff = data["dependencies"].get("comparison")
        if diff:
            if diff["previous_id"]:
                lines.append(f"比較元 {diff['previous_id']}  {diff['planned_status']}")
            elif diff["status"] != diff["planned_status"]:
                lines.append(diff["planned_status"])
            lines.append(diff["status"])
            if diff["changes"]:
                lines.extend("実体差  " + change for change in diff["changes"])
            else:
                lines.extend("導入予定  " + change for change in diff["planned_changes"])
        else:
            lines.append("依存差 判定不能")
    lines.append(f"証拠  runs/{data['id']}/  自動削除なし")
    return "\n".join(lines)


class Run:
    def __init__(self, root, pr, *, dependencies=False):
        self.start = time.monotonic()
        self.root = root
        self.pr = pr
        run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(8)
        self.directory = root / "runs" / run_id
        self.marker = root / ".preparing"
        self.data = {
            "id": run_id, "pr": pr, "repository": github.REPO, "repo_id": github.REPO_ID,
            "mode": "準備のみ", "started": reviews.utc_now(), "stage": "台帳作成",
            "stages": {name: {"state": "未実施"} for name in STAGES},
            "recording": "未確定", "automatic_tests": False, "execution_allowed": False,
            "acceptance": "未判定", "approval": "判定不能", "review_id": None,
            "stop": "起動なし", "children": [], "objects": {}, "local": {}, "observations": [],
        }
        if dependencies:
            self.data.update(mode=resolution.MODE, started_ns=time.time_ns(), dependencies={})
            self.data["stages"] = {name: {"state": "未実施"} for name in
                                   (*STAGES[:-1], *deps.STAGES, STAGES[-1])}
        self.history = []
        self.owner_key = None
        self.owner = None
        self.folders = None
        self.objects = {}
        self.ready = False
        self.runs_id = None
        self.marker_id = None

    def remember(self, path):
        storage.validate(path)
        file_id = locations.local_directory(path)
        require(file_id not in self.objects.values(), "作成先の実体が重複")
        self.objects[path] = file_id
        relative = path.relative_to(self.root).as_posix()
        self.data["objects"][relative] = {"file_id": file_id, "owner": "本人確認済み",
                                          "owner_key": self.owner_key}

    def check_objects(self):
        for path, expected in self.objects.items():
            storage.validate(path)
            require(locations.identity(path) == expected, "作成先の実体が変化")
        require(not os.path.lexists(self.root / "work" / self.data["id"] / "no-hooks"),
                "想定外のフック領域")

    def check_folders(self):
        try:
            current = locations.load(self.root)
            if self.folders is None:
                self.folders = current
            require(current == self.folders, "登録済みの保護対象が変化")
            self.check_objects()
        except (OSError, ValueError, RuntimeError):
            raise Failure("領域の未設定・実体変更・重複・権限またはリンク異常") from None

    def evidence(self):
        directory = storage.area(self.root, "runs", self.data["id"])
        if (not self.ready or directory is None
                or locations.identity(directory.parent) != self.runs_id
                or locations.identity(directory) != self.objects[self.directory]):
            raise RecordingError

    def checkpoint(self):
        try:
            self.evidence()
            locations.write(self.directory / "ledger.json", encode(self.data))
        except (OSError, ValueError):
            raise RecordingError from None

    def pending_ids(self):
        # Old .preparing directories carry no ID. Report candidates only,
        # excluding retries that stopped at the same barrier.
        ids = []
        try:
            for path in self.directory.parent.iterdir():
                if path == self.directory or not resolution.RUN_ID.fullmatch(path.name):
                    continue
                storage.validate(path)
                data = resolution.read(path / "ledger.json")
                if data["id"] == path.name and (data["recording"] == "未確定" or
                        (data["stop"] == "停止未完了" and data["stage"] != "台帳作成")):
                    ids.append(path.name)
        except (OSError, ValueError, KeyError, TypeError):
            return "特定不能"
        return "、".join(ids) or "特定不能"

    def reserve(self):
        try:
            self.runs_id = locations.reserve_runs(self.root)
            self.directory.mkdir(mode=0o700)
            self.remember(self.directory)
            self.ready = True
            self.checkpoint()
            self.data["free_initial"] = shutil.disk_usage(self.directory).free
            try:
                self.marker.mkdir(mode=0o700)
            except FileExistsError:
                raise Failure(f"前回の準備の停止・記録が未確認。実行ID候補 {self.pending_ids()}。"
                              f"{resolution.RECOVER}", 6) from None
            storage.validate(self.marker)
            self.marker_id = locations.identity(self.marker)
        except (OSError, ValueError, RuntimeError):
            raise RecordingError from None

    @contextmanager
    def stage(self, name):
        started = time.monotonic()
        self.data["stage"] = name
        detail = self.data["stages"][name]
        detail.update(started=reviews.utc_now(), state="進行中")
        try:
            if "dependencies" in self.data:
                detail["free_before"] = shutil.disk_usage(self.directory).free
            self.checkpoint()
            yield
            detail.update(state="完了", exit_code=0)
        except BaseException as exc:
            detail["exit_code"] = (exc.code if isinstance(exc, Failure) else
                                   5 if isinstance(exc, KeyboardInterrupt) else
                                   7 if isinstance(exc, RecordingError) else
                                   2 if isinstance(exc, reviews.Stale) else 3)
            raise
        finally:
            if detail["state"] != "完了":
                detail["state"] = "中止"
            detail.update(finished=reviews.utc_now(), seconds=round(time.monotonic() - started, 3))
            if "free_before" in detail:
                try:
                    detail["free_after"] = shutil.disk_usage(self.directory).free
                    detail["used_delta"] = detail["free_before"] - detail["free_after"]
                except OSError:
                    detail["used_delta"] = None
                    if detail["state"] == "完了":
                        detail.update(state="中止", exit_code=7)
                        raise RecordingError from None
        self.checkpoint()

    def check_history(self):
        reviews.unchanged(self.root, self.pr, self.history, self.owner)

    def observe(self, *, first=False, after_failure=False):
        history = []
        result = inquiry.inquire(self.pr, self.root, history)
        obs = {k: result[k] for k in ("snapshot", "observed_update", "tree", "review_id",
                                     "approval", "query_ok", "differences") if k in result}
        obs.update(at=reviews.utc_now(), stage="停止時" if after_failure else self.data["stage"])
        self.data["observations"].append(obs)
        self.data["approval"] = result["approval"]
        if first:
            self.data.update(review_id=result["review_id"], files=result["files"],
                             scope=result["plan"]["scope"])
            if history:
                self.data["expected"] = history[0]["target"]
        if not result["query_ok"] or result["approval"] != "有効":
            obs["reason"] = result["holds"][0] if result["holds"] else result["reason"]
            self.data["hint"] = result["next"]
            raise Failure(obs["reason"], 2)
        snapshot = result["snapshot"]
        require(snapshot["state"] == "open" and snapshot["source_id"] == github.REPO_ID
                and snapshot["kind"] == "pr-head" and result["files"] is not None
                and history and reviews.ISSUED.fullmatch(history[0]["review_id"])
                and "prepare" in history[0]["scope"]["permissions"], "準備許可を確認できません", 2)
        if first:
            self.owner = reviews.current_user()
            self.history = history
            self.data["local"]["base_ref"] = snapshot["base_ref"]
        if (history != self.history or result["review_id"] != self.data["review_id"]
                or result["files"] != self.data["files"]
                or result["plan"]["scope"] != self.data["scope"]
                or snapshot != self.data["observations"][0]["snapshot"]):
            self.data["approval"] = "再照合が必要"
            raise Failure("照合中に版・差分・承認履歴が変化", 2)
        self.check_history()

    def execute(self):
        with self.stage(STAGES[0]):
            self.observe(first=True)
        target = self.data["expected"]
        with self.stage(STAGES[1]):
            copy = Copy(self)
            copy.create()
        with self.stage(STAGES[2]):
            self.observe()
            copy.clone(target)
        with self.stage(STAGES[3]):
            self.observe()
            copy.fetch(target)
        with self.stage(STAGES[4]):
            self.observe()
            copy.checkout(target)
        with self.stage(STAGES[5]):
            copy.verify(target)
        installer = None
        if "dependencies" in self.data:
            installer = deps.Install(copy)
            installer.execute()
        with self.stage(STAGES[6]):
            self.observe()
            if not installer:
                copy.verify(target)
            # Close the window occupied by the local Git checks. The tree is
            # already bound to the immutable head checked in observe().
            try:
                current = github.pull(self.pr)
            except github.Unavailable as exc:
                raise Failure(f"確定前の PR 再取得失敗 {exc}", 2) from None
            self.data["final_snapshot"] = current
            require(current == self.data["observations"][0]["snapshot"], "確定前に PR が更新", 2)
            self.check_history()
            # The copy could have changed during the last request. End with
            # one local verification; later consumers must recheck before use.
            if installer:
                installer.verify()
            else:
                copy.verify(target)
            self.check_history()
            self.data["latest"] = "最終照合時点で一致"

    def finish(self, code, reason):
        data = self.data
        work = self.root / "work" / data["id"]
        if work in self.objects:
            data["work"] = work.relative_to(self.root).as_posix()
            try:
                self.check_objects()
                data["local"]["bytes"] = inspect_folder(work)
            except (OSError, ValueError, Failure):
                data["local"]["bytes"] = None
                if not code:
                    code, reason = 3, "作成先の最終確認失敗"
        launched = [entry for entry in data["children"] if "pid" in entry]
        if code == 6 or any(not entry.get("stopped") for entry in launched):
            code = 6
            data["stop"] = "停止未完了"
        elif launched:
            data["stop"] = "終了確認済み"
        if code and self.history:
            try:
                self.observe(after_failure=True)
                data["latest"] = "停止時に版・承認一致"
            except (Failure, reviews.Stale, OSError, ValueError, KeyboardInterrupt):
                data["latest"] = "版・承認の最新性判定不能"
        if self.marker_id and code != 6:
            try:
                storage.area(self.root)
                if locations.identity(self.marker) != self.marker_id:
                    raise OSError
                self.marker.rmdir()
                self.marker_id = None
            except (OSError, ValueError):
                code, reason = 7, reason or "排他記録の解除失敗"
        if not code:
            try:
                self.check_folders()
                self.check_history()
            except (Failure, reviews.Stale, OSError, ValueError):
                code, reason = 2, "確定前に本人・履歴・領域が変化"
                data.update(approval="再照合が必要", latest="判定不能")
        if self.ready:
            try:
                data["free_final"] = shutil.disk_usage(self.directory).free
            except OSError:
                code, reason = code or 7, reason or "空き容量確認失敗"
        for detail in data["stages"].values():
            if detail["state"] in ("中止", "未実施"):
                detail["reason"] = reason
        return self.publish(code, reason)

    def publish(self, code, reason):
        data = self.data
        for attempt in range(2):
            next_step = {
                0: "証拠を確認し、コピーを保管。後続の依存導入・試験は未実施",
                2: data.get("hint", "履歴・版・全差分を -PlanOnly で再確認"),
                3: "Git・容量・作業先を確認。領域の登録は -SetupFolders。再準備は新規 ID",
                5: "停止状態と履歴を確認してから新規 ID で再準備",
                6: "整理・再実行を保留。残存と台帳を照合し他のプロセスには触れない",
                7: "権限・空き容量・台帳を確認。未確定の結果は使用しない",
            }[code]
            complete = COMPLETE
            if "dependencies" in data:
                complete = resolution.FINISHED
                resolution.finalize_comparison(data["dependencies"], code == 0)
                if not code:
                    next_step = "コピー・依存と証拠を保管。試験・受入判定は未実施"
                elif code in (2, 3, 6):
                    next_step += "。依存ファイル・配布元・容量・Python の Job 所属と停止を確認"
            data.update(exit_code=code, decision={0: complete, 2: "保留", 5: "中断"}.get(code, "準備失敗"),
                        reason=reason or "承認・取得版・全差分・作業先が一致", next=next_step,
                        finished=reviews.utc_now(), elapsed_seconds=round(time.monotonic() - self.start, 3),
                        recording="未確定・保存失敗" if attempt or code == 7 else "確定")
            text = report(data)
            try:
                self.evidence()
                locations.write(self.directory / "result.md",
                                "".join("    " + line + "\n" for line in text.splitlines()))
                locations.write(self.directory / "result.json", encode(data))
                if not code:
                    try:
                        self.check_history()
                    except reviews.Stale:
                        data.update(approval="再照合が必要", latest="判定不能")
                        return self.publish(2, "結果保存中に本人・承認履歴・保存状態が変化")
                self.checkpoint()  # commit marker: the pair alone never proves completion
                break
            except (OSError, ValueError, RecordingError):
                code = 6 if code == 6 else 7
                reason = reason or "台帳・結果保存失敗"
        else:
            # Both result writes may have failed. Preserve the stop evidence
            # in the ledger if possible, without ever committing a success.
            try:
                self.checkpoint()
            except RecordingError:
                pass
        print(text)
        print(f"記録先  {self.directory}  (ledger.json / result.md / result.json)")
        return code


def prepare(root, pr, *, dependencies=False):
    run = Run(root, pr, dependencies=dependencies)
    try:
        with locations.exclusive() as key:
            run.owner_key = key
            code, reason = 0, ""
            try:
                run.reserve()
                run.execute()
            except Failure as exc:
                code, reason = exc.code, str(exc)
            except reviews.Stale:
                code, reason = 2, "本人・承認履歴・保存状態が変化"
                run.data["approval"] = "再照合が必要"
            except (RecordingError, locations.EvidenceConflict) as exc:
                if not run.ready:
                    reason = ("証拠保存先と登録済みの保護対象が重複しています。"
                              if isinstance(exc, locations.EvidenceConflict) else
                              "証拠保存先の実体・権限または領域設定を確認できません。")
                    print(f"準備失敗  終了7  起動なし  {UNTESTED}")
                    print(reason + "台帳・結果を保存できません。"
                          "ShogiAT の runs と folders.json の登録先を確認してください。")
                    return 7
                code, reason = 7, "台帳の保存・読戻し失敗"
            except KeyboardInterrupt:
                code, reason = 5, "Ctrl+C による中断"
            except (OSError, ValueError, RuntimeError):
                code, reason = 3, "作業領域・Git・子プロセスの検査失敗"
            try:
                return run.finish(code, reason)
            except KeyboardInterrupt:
                return run.finish(code or 5, reason or "結果確定前の中断")
    except locations.UnknownUser:
        print(f"準備保留  本人を確認できません。Windows アカウントを確認してください。{UNTESTED}")
        return 2
    except locations.Busy:
        print(f"準備保留  別の準備・設定の終了を待ってください。起動なし  {UNTESTED}")
        return 2
    except KeyboardInterrupt:
        print(f"準備中断  記録と停止を確認してください。{UNTESTED}")
        return 5
    except (OSError, ValueError):
        print(f"準備未確定  本人・管理領域・台帳を確認してください。{UNTESTED}")
        return 7
