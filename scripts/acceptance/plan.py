"""Reviewed, local acceptance catalogue. No commands are read from the target."""
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

DEFINITIONS = "AT1a-2"
MAPPING = "UI1-1"
PREPARATION = "isolated-1"
COMMON = {
    "pytest": "backend 全件",
    "Vitest": "frontend 単体全件",
    "lint": "ESLint",
    "build": "TypeScript・Vite",
    "Playwright-Chromium": "Playwright Chromium 全件",
}
UI1 = (
    "frontend/src/pages/OpeningsPage.tsx",
    "frontend/src/pages/OpeningStudyPage.tsx",
    "frontend/src/components/OpeningLineStudySection.tsx",
    "frontend/src/components/openingListNavigation.ts",
    "frontend/src/components/openingTypeLines*",
    "frontend/src/components/useOpeningCatalog.ts",
    "frontend/src/index.css",
    "frontend/e2e/opening-list.spec.ts",
)
UI1_COMMON_RESULTS = {
    "UI1-A-1": "固定一覧・連続入力と復帰（共通 Chromium 内、AT2d）",
    "UI1-A-2": "隔離DB・実 API の候補とリンク（共通 Chromium 内、AT2d）",
}
UI1_REFERENCE_TESTS = {
    "UI1-W": "W 実通信・4 API と描画（AT3b 未実装・必須条件は未確定）",
    "UI1-A-live": "1280×720・360×800 で実通信の連続操作と復帰（AT4a 未実装）",
}
MANUAL = {
    "review": "個別の受入条件・未確認点",
    "UI1-input": "実 IME、Tab・Enter、戻る／一覧リンク、再読込、拡大",
    "UI1-device": "実機タップ・読み上げ（要件に応じて）",
    "impact": "試験・依存・設定等の変更あり。実行範囲の縮小・導入処理・W への影響を確認",
}
SENSITIVE = {
    "依存": ("package*.json", "*.lock", "*-lock.*", "requirements*.txt", "pyproject.toml",
             "setup.*", "Pipfile", ".npmrc", "pip.conf"),
    "導入処理": ("package.json", "setup.*", "pyproject.toml", "*install*"),
    "起動設定": ("*.cmd", "*.ps1", "*.bat", "*.sh", "start*", "main.py", "main.tsx",
                 "*.config.*", ".env*", "*.ini", "package.json", "Dockerfile*"),
    "試験": ("test_*", "*_test.py", "*.test.*", "*.spec.*", "conftest.py",
           "playwright*", "vitest*", "pytest*"),
}


def paths(row):
    if "previous" in row:
        yield row["previous"]
    yield row["path"]


def labels(path):
    name = PurePosixPath(path).name
    result = {tag for tag, patterns in SENSITIVE.items()
              if any(fnmatchcase(name.lower(), pat.lower()) for pat in patterns)}
    if set(path.split("/")) & {"tests", "test", "e2e", "__tests__"}:
        result.add("試験")
    if path.startswith(("scripts/", "frontend/scripts/", ".github/workflows/")):
        result.add("起動設定")
    if path.startswith("scripts/acceptance/"):
        result.add("管理側定義・対応表を別途レビュー")
    return sorted(result)


def make_plan(files):
    names = sorted({path for row in files or [] for path in paths(row)})
    matched = [path for path in names if any(fnmatchcase(path, pat) for pat in UI1)]
    unknown = sorted(set(names) - set(matched))
    manual = ["review"]
    if matched:
        manual += ["UI1-input", "UI1-device"]
    if any(labels(path) for path in names):
        manual.append("impact")
    additional = UI1_COMMON_RESULTS if matched else {}
    scope = {
        "preparation": PREPARATION, "definitions": DEFINITIONS, "mapping": MAPPING,
        "permissions": ["prepare", "common"],
        "tests": [*COMMON, *additional], "manual": manual, "criteria": ["common-all"],
    }
    if matched:
        scope["criteria"].append("UI1-A")
        scope["permissions"].append("UI1-common-results")
    return {
        "provisional": files is None,
        "scope": scope, "matched": matched, "unregistered": unknown,
        "preparation": "GitHub から独立 clone、専用 venv・pip（PyPI・requirements.txt）、"
                       "npm ci（npm registry・package-lock.json）、Playwright 配布元の対応 Chromium、"
                       "隔離 fixture。ビルド・導入処理を含む予定。AT2b は管理側固定の3ファイル、"
                       "Python 3.12 以上・同梱 pip・下限以上の wheel と推移依存、"
                       "Node 20.19+（20系）/22.13+（22系）/24 以上、npm ci（scripts 無効）、"
                       "lock 固定の Playwright・Chromium まで",
        "criteria": {"common-all": "隔離した共通5工程の全件成功・停止と記録の確認",
                     **({"UI1-A": "一覧の連続入力・候補・直接開始と復帰を確認"} if matched else {})},
        "common": COMMON, "additional": additional,
        "reference_tests": UI1_REFERENCE_TESTS if matched else {},
        "manual": {key: MANUAL[key] for key in manual},
        "w": "準備未確認（W3 未判定・AT3 未実装）",
        "basis": "0904924 PR受入試験自動化計画 §6・8 / 定跡学習UI計画 §4 A",
    }
