import type { OpeningSummary, OpeningType } from "../api/client";
import { OPENING_LINES, countMainLineMoves } from "../shogi/openings";

const STATIC_OPENING_TYPE_NAMES: Record<string, string> = {
  "static-rook-rapid-attack": "相掛かり",
  "yagura-foundation": "矢倉",
  "fourth-file-rook": "四間飛車",
};

export type StudyLine = {
  name: string;
  mainPly: number;
  href: string;
  description?: string;
  category?: string;
} & ({ kind: "db"; id: number } | { kind: "static"; id: string });

export const staticLines: StudyLine[] = OPENING_LINES.map((line) => ({
  kind: "static",
  id: line.id,
  name: line.name,
  mainPly: countMainLineMoves(line),
  description: line.description,
  category: line.category,
  href: `/openings/${line.id}`,
}));

export function staticLinesForType(type: OpeningType) {
  return staticLines.filter((line) => STATIC_OPENING_TYPE_NAMES[line.id] === type.name_ja);
}

// 現行APIにはfallback戦型を表す機械可読キーがないため、seedで保証される分類名を一箇所で扱う。
export function isUnclassifiedOpeningType(type: OpeningType): boolean {
  return type.name_ja === "未分類" && type.category_name_ja === "未分類";
}

export function importedLinesForType(type: OpeningType, lines: OpeningSummary[]): OpeningSummary[] {
  return lines.filter((line) => (
    line.opening_type_id === type.id
    || (line.opening_type_id === null && isUnclassifiedOpeningType(type))
  ));
}

export function searchKey(text: string) {
  return text.normalize("NFKC").toLowerCase().replace(/[\s▲△☗☖▼▽]/gu, "");
}

// 筋に続く段だけを変換する。「四間飛車」などの固有名はそのまま。
function numericRanks(key: string) {
  return key.replace(/([1-9])([一二三四五六七八九])/gu, (_, file, rank) => file + "〇一二三四五六七八九".indexOf(rank));
}

export interface StudyRow {
  type: OpeningType;
  lines: StudyLine[];
  problem?: "count" | "invalid";
}

export function positiveId(value: string | null | undefined) {
  return value && /^\d+$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) > 0
    ? Number(value) : null;
}

// API のオブジェクトのキー順だけが違う場合は同一内容として扱う。
function summaryContent(line: OpeningSummary) {
  return JSON.stringify([
    line.name, line.opening_type, line.opening_type_id, line.initial_sfen, line.move_count,
    line.tags, Object.entries(line.source ?? {}).sort(([a], [b]) => a.localeCompare(b)),
  ]);
}

// タグ指定時の summaries はタグ付き API の一致集合。旧 JSON の tags で再判定しない。
export function resolveStudyLines(
  types: OpeningType[], summaries: OpeningSummary[], tag: string, query: string,
): StudyRow[] {
  const key = searchKey(query);
  const numericKey = numericRanks(key);
  function matchesName(name: string) {
    const nameKey = searchKey(name);
    // 「2三歩」に「三歩」と「23歩」のどちらでも部分一致できるようにする。
    return nameKey.includes(key) || numericRanks(nameKey).includes(numericKey);
  }

  const byId = new Map<number, OpeningSummary>();
  const conflicts = new Set<number>();
  for (const line of summaries) {
    const previous = byId.get(line.id);
    // 別の戦型に同じ ID がある場合も両方で開始を保留する。
    if (previous && summaryContent(previous) !== summaryContent(line)) conflicts.add(line.id);
    byId.set(line.id, line);
  }

  const rows: StudyRow[] = [];
  for (const type of types) {
    const imported = importedLinesForType(type, summaries);
    const unique = new Map<string, StudyLine>();
    let invalid = !Number.isSafeInteger(type.id) || type.id <= 0;
    for (const line of imported) {
      if (conflicts.has(line.id) || !Number.isSafeInteger(line.id) || line.id <= 0) invalid = true;
      unique.set(`db:${line.id}`, {
        kind: "db", id: line.id, name: line.name, mainPly: line.move_count, href: `/openings/${line.id}`,
      });
    }
    const directCount = new Set(imported
      .filter((line) => line.opening_type_id === type.id)
      .map((line) => line.id)).size;
    if (!tag) {
      for (const line of staticLinesForType(type)) {
        const id = `static:${line.id}`;
        if (unique.has(id) && JSON.stringify(unique.get(id)) !== JSON.stringify(line)) invalid = true;
        unique.set(id, line);
      }
    }
    const all = [...unique.values()];
    if (invalid || all.some((line) => typeof line.name !== "string" || !line.name.trim()
        || !Number.isSafeInteger(line.mainPly) || line.mainPly <= 0)) {
      rows.push({ type, lines: [], problem: "invalid" });
    } else if (!tag && directCount !== type.opening_line_count) {
      rows.push({ type, lines: [], problem: "count" });
    } else {
      const matchesType = matchesName(type.name_ja);
      const lines = matchesType ? all : all.filter((line) => matchesName(line.name));
      if (lines.length || (matchesType && !tag)) rows.push({ type, lines });
    }
  }
  return rows;
}
