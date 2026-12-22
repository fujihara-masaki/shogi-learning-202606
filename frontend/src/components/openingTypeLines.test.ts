import { describe, expect, it } from "vitest";
import type { OpeningSummary, OpeningType } from "../api/client";
import { importedLinesForType, resolveStudyLines, searchKey } from "./openingTypeLines";
import { currentListState } from "./useOpeningCatalog";
import { filterParams, listReturn, readFilters, restorationTarget } from "./openingListNavigation";

function openingType(overrides: Partial<OpeningType> = {}): OpeningType {
  return {
    id: 10, category_id: 1, category_name_ja: "相居飛車", parent_id: null,
    name_ja: "棒銀", name_kana: "ぼうぎん", name_en: "Climbing Silver", aliases: [],
    description_short: "説明", source_name: "test", source_url: "", license: "", sort_order: 1,
    is_active: true, opening_line_count: 3, ...overrides,
  };
}

function line(id: number, openingTypeId: number | null, tags: string[]): OpeningSummary {
  return {
    id, name: `line-${id}`, opening_type: "test", opening_type_id: openingTypeId,
    initial_sfen: "startpos", move_count: 1, tags,
    source: { id: null, name: "test", license_name: "", license_url: "" },
  };
}

describe("opening type line grouping", () => {
  it("groups legacy null lines under the unclassified opening type", () => {
    const unclassified = openingType({ id: 99, category_name_ja: "未分類", name_ja: "未分類", opening_line_count: 1 });
    const lines = [line(1, null, ["legacy"]), line(2, 99, []), line(3, 10, ["legacy"])];

    expect(importedLinesForType(unclassified, lines).map((item) => item.id)).toEqual([1, 2]);
    expect(resolveStudyLines([unclassified], lines, "", "")[0].lines).toHaveLength(2);
    expect(resolveStudyLines([unclassified], [lines[0]], "legacy", "")[0].lines).toHaveLength(1);
  });

  it("uses matching imported lines for the count while a tag is selected", () => {
    const type = openingType();
    const taggedLines = [line(1, 10, ["attack"]), line(2, 10, ["attack"]), line(3, null, ["attack"])];

    expect(resolveStudyLines([type], taggedLines, "attack", "")[0].lines).toHaveLength(2);
    expect(importedLinesForType(type, taggedLines)).toHaveLength(2);
  });

  it("filters expanded lines by API-matched IDs rather than legacy JSON tags", () => {
    const type = openingType();
    const fetchedTypeLines = [
      line(1, 10, []), // opening_tagsでは一致するがlegacy JSONにはタグがないケース
      line(2, 10, ["attack"]),
      line(3, 10, ["attack"]),
    ];
    const apiMatchingLines = [line(1, 10, [])];

    const tagged = resolveStudyLines([type], apiMatchingLines, "attack", "")[0].lines;
    expect(tagged.map((item) => item.id)).toEqual([1]);
    expect(tagged).toHaveLength(1);
    expect(resolveStudyLines([type], fetchedTypeLines, "", "")[0].lines.map((item) => item.id))
      .toEqual([1, 2, 3]);
  });

  it("keeps an API-matched null line under the unclassified type", () => {
    const unclassified = openingType({ id: 99, category_name_ja: "未分類", name_ja: "未分類", opening_line_count: 0 });
    const apiMatchingLines = [line(4, null, [])];

    const result = resolveStudyLines([unclassified], apiMatchingLines, "attack", "");
    expect(result[0].lines.map((item) => item.id)).toEqual([4]);
    expect(result[0].lines).toHaveLength(1);
    for (const other of [{ name_ja: "別名" }, { category_name_ja: "別名" }]) {
      expect(resolveStudyLines([{ ...unclassified, ...other }], apiMatchingLines, "attack", "")).toEqual([]);
    }
  });
});

describe("UI1 一覧の固定応答", () => {
  const yagura = openingType({ name_ja: "矢倉", opening_line_count: 1 });
  const db = { ...line(45, yagura.id, []), name: "矢倉" };
  const resolve = (q: string, tag = "") => resolveStudyLines([yagura], [db], tag, q);

  it("タグ A を解除後に再要求した場合、以前の成功を待機中や失敗時に戻さない", () => {
    const first = { tag: "A" };
    const second = { tag: "A" };
    const success = { request: first, data: [db] };
    expect(currentListState(first, success).data).toEqual([db]);
    expect(currentListState({ tag: "" }, success).pending).toBe(true);
    expect(currentListState(second, success)).toMatchObject({ pending: true, data: undefined });
    expect(currentListState(second, { request: second, error: "503" }))
      .toEqual({ pending: false, data: undefined, error: "503" });
  });

  it("戦型名なら全件、手順名なら該当する1件、該当なしなら戦型も隠す", () => {
    expect(resolve("矢倉")[0].lines).toMatchObject([
      { kind: "db", id: 45, mainPly: 1, href: "/openings/45" },
      { kind: "static", id: "yagura-foundation", mainPly: 3, href: "/openings/yagura-foundation" },
    ]);
    expect(resolve("矢倉の出だし")[0].lines.map((item) => item.id)).toEqual(["yagura-foundation"]);
    expect(resolve("矢倉", "attack")[0].lines.map((item) => item.id)).toEqual([45]);
    expect(resolve("矢倉の出だし", "attack")).toEqual([]);
    expect(resolve("説明")).toEqual([]);
  });

  it("固定のみと準備中を区別し、タグ一致0件は隠す", () => {
    const types = ["相掛かり", "四間飛車", "棒銀"].map((name_ja, id) =>
      openingType({ name_ja, id: id + 1, opening_line_count: 0 }));
    expect(resolveStudyLines(types, [], "", "").map(({ lines }) => lines.map((l) => l.id)))
      .toEqual([["static-rook-rapid-attack"], ["fourth-file-rook"], []]);
    expect(resolveStudyLines(types, [], "", "棒銀")).toEqual([{ type: types[2], lines: [] }]);
    expect(resolveStudyLines(types, [], "attack", "")).toEqual([]);
  });

  it("同一IDの重複をまとめ、同名の別IDと固定を残す", () => {
    const type = { ...yagura, opening_line_count: 2 };
    const same = { ...db, name: "矢倉の出だし" };
    expect(resolveStudyLines([type], [same, { ...same, source: { ...same.source } }, { ...same, id: 46 }], "", "")[0].lines.map((l) => l.id))
      .toEqual([45, 46, "yagura-foundation"]);
  });

  it.each([{ id: 0 }, { id: -1 }, { id: 1.5 }, { id: 2 ** 53 }, { move_count: 0 }, { name: " " }])(
    "検索で不正な行が隠れても固定1件と断定しない %o", (change) => {
      expect(resolveStudyLines([yagura], [{ ...db, ...change }], "", "出だし")[0])
        .toMatchObject({ problem: "invalid", lines: [] });
    },
  );

  it("同一IDの内容矛盾は所属違いでも両方を保留する", () => {
    const types = [yagura, openingType({ id: 20, opening_line_count: 1 })];
    const result = resolveStudyLines(types, [db, { ...db, opening_type_id: 20 }], "attack", "");
    expect(result.map((row) => row.problem)).toEqual(["invalid", "invalid"]);
    expect(resolveStudyLines([yagura], [db, { ...db, move_count: 2 }], "", "")[0].problem).toBe("invalid");
  });

  it("検索前の直接所属件数のみをタグなしで照合する", () => {
    const type = { ...yagura, opening_line_count: 2 };
    expect(resolveStudyLines([type], [db], "", "出だし")[0]).toMatchObject({ problem: "count", lines: [] });
    expect(resolveStudyLines([type], [db], "attack", "")[0].problem).toBeUndefined();
  });

  it.each(["2三歩", "２三歩", "23歩", "横歩取り２３歩", " 横歩取り　▲２ 三歩 "])("正式名称を保って %s に一致", (q) => {
    const name_ja = "横歩取り△2三歩";
    const result = resolveStudyLines([{ ...yagura, name_ja }], [db], "", q);
    expect(result[0].type.name_ja).toBe(name_ja);
    expect(result[0].lines[0].href).toBe("/openings/45");
    expect(searchKey("☗Ａ bＣ　☖")).toBe("abc");
    expect(searchKey("四間飛車")).toBe("四間飛車");
  });

  it.each([
    ["三歩", "横歩取り△2三歩"],
    ["五角", "横歩取り△4五角"],
    ["三桂", "横歩取り△3三桂"],
  ])("筋を省いた「%s」でも戦型名なら全手順、手順名なら該当分だけを残す", (q, name) => {
    const type = openingType({ name_ja: name, opening_line_count: 2 });
    const lines = [line(45, type.id, []), line(46, type.id, [])];
    const byType = resolveStudyLines([type], lines, "", q);
    expect(byType).toMatchObject([{ type, lines: [{ id: 45 }, { id: 46 }] }]);

    const byLine = resolveStudyLines(
      [{ ...type, name_ja: "横歩取り" }], [lines[0], { ...lines[1], name }], "attack", q,
    );
    expect(byLine).toMatchObject([{ lines: [{ name, href: "/openings/46" }] }]);
  });

  it("固有名の漢数字を数字に置き換えず、両方のキーで一致しても重複させない", () => {
    const type = openingType({ name_ja: "四間飛車", opening_line_count: 0 });
    expect(resolveStudyLines([type], [], "", "四間飛車")).toMatchObject([
      { lines: [{ id: "fourth-file-rook" }] },
    ]);
    expect(resolveStudyLines([type], [], "", "4間飛車")).toEqual([]);
  });
});

describe("UI1 URL と一覧復帰", () => {
  it("条件と展開IDを往復し、不正な数値を使わない", () => {
    const filters = { category: 2, tag: "a&b", q: "△２ 三歩", type: 10 };
    expect(readFilters(filterParams(filters))).toEqual(filters);
    expect(readFilters(new URLSearchParams("category=1e3&type=-4"))).toEqual({ category: null, tag: "", q: "", type: null });
  });

  it("手順、戦型、見出しの順で復元する", () => {
    expect(restorationTarget("line", "type", "list")).toBe("line");
    expect(restorationTarget(null, "type", "list")).toBe("type");
    expect(restorationTarget(null, null, "list")).toBe("list");
  });

  it("履歴を確認できないときは安全な一覧URLに限定する", () => {
    for (const listUrl of ["//example.com", "/openings/44", "/openings-other"]) {
      expect(listReturn({ listUrl, listKey: "key" }, "44", 1)).toEqual({ url: "/openings", back: false });
    }
    expect(listReturn({ listUrl: "/openings?type=8", listKey: "key" }, "44", 1))
      .toEqual({ url: "/openings?type=8", back: false });
  });
});
