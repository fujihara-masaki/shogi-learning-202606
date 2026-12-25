import { useEffect, useMemo, useState } from "react";
import {
  fetchOpeningCategories, fetchOpeningTags, fetchOpeningTypeLines, fetchOpeningTypes, fetchOpenings,
} from "../api/client";
import { resolveStudyLines, searchKey } from "./openingTypeLines";
import type { OpeningFilters } from "./openingListNavigation";

type ListResponse<T> = { request: object; data?: T[]; error?: string };

export function currentListState<T>(request: object, response?: ListResponse<T>) {
  const current = response?.request === request ? response : undefined;
  return { data: current?.data, error: current?.error, pending: !current };
}

// 同じ引数に戻ってもリクエストは別世代。effect の開始前にも前世代の成功値・エラーを表示しない。
function useList<T, K>(fetchList: (arg: K) => Promise<T[]>, arg: K, generation = 0, enabled = true) {
  const [retry, setRetry] = useState(0);
  const request = useMemo(() => ({ arg, generation, retry, enabled }), [arg, generation, retry, enabled]);
  const [response, setResponse] = useState<ListResponse<T>>();

  useEffect(() => {
    if (!request.enabled) return;
    let cancelled = false;
    // StrictMode の初回の破棄も、通信を始める前に反映する。
    queueMicrotask(async () => {
      if (cancelled) return;
      try {
        const data = await fetchList(request.arg);
        if (!Array.isArray(data)) throw new Error("一覧の形式が不正です");
        if (!cancelled) setResponse({ request, data });
      } catch (error) {
        if (!cancelled) setResponse({ request, error: String(error) });
      }
    });
    return () => { cancelled = true; };
  }, [fetchList, request]);

  const current = currentListState(request, response);
  return {
    ...current,
    pending: enabled && current.pending,
    retry: () => setRetry((n) => n + 1),
  };
}

export function useOpeningCatalog({ category, tag, q, type }: OpeningFilters) {
  const categories = useList(fetchOpeningCategories, undefined);
  const tags = useList(fetchOpeningTags, undefined);
  const [generation, setGeneration] = useState(0);
  const [checked, setChecked] = useState<Set<number | null>>(() => new Set());
  const types = useList(fetchOpeningTypes, category ?? undefined, generation);
  const openings = useList(fetchOpenings, tag || undefined, generation);
  const rows = useMemo(() => types.data && openings.data
    ? resolveStudyLines(types.data, openings.data, tag, q) : [],
  [types.data, openings.data, tag, q]);

  // 件数の比較対象はタグなしの直接所属分。検索語や開閉が変わっても再取得枠を増やさない。
  if (!checked.has(category) && rows.some((row) => row.problem === "count")) {
    setChecked(new Set(checked).add(category));
    setGeneration(generation + 1);
  }

  const rescue = Boolean(openings.error && !tag && !searchKey(q) && types.data);
  const expanded = rescue ? types.data?.find((item) => item.id === type) : undefined;
  const individual = useList(fetchOpeningTypeLines, expanded?.id ?? 0, generation, Boolean(expanded));
  const individualRow = expanded && individual.data
    ? resolveStudyLines([expanded], individual.data, "", "")[0] : undefined;

  return {
    categories, tags, types, openings, individual,
    rows: rescue ? (types.data ?? []).map((item) => ({ type: item, lines: [] })) : rows,
    rescue, individualRow,
    retryBoth: () => setGeneration((n) => n + 1),
    ready: ![categories, tags, types, openings, individual].some((list) => list.pending),
  };
}
