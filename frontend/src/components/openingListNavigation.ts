import { useLayoutEffect, useRef, type MouseEvent } from "react";
import { useLocation } from "react-router-dom";
import { positiveId } from "./openingTypeLines";

export interface OpeningFilters {
  category: number | null;
  tag: string;
  q: string;
  type: number | null;
}

export function readFilters(params: URLSearchParams): OpeningFilters {
  return {
    category: positiveId(params.get("category")),
    tag: params.get("tag") ?? "",
    q: params.get("q") ?? "",
    type: positiveId(params.get("type")),
  };
}

export function filterParams(filters: OpeningFilters) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value) params.set(key, String(value));
  }
  return params;
}

interface ListPosition {
  url: string;
  index: number;
  typeId: number | null;
  lineId: string | number;
  top: number;
  scrollY: number;
}

// タブ内の履歴エントリ単位。ストレージを禁止した環境でも URL と位置を保持する。
const positions = new Map<string, ListPosition>();

export function plainClick(event: MouseEvent) {
  return event.button === 0 && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey;
}

export function rememberLine(
  event: MouseEvent<HTMLAnchorElement>, key: string, url: string, typeId: number | null, lineId: string | number,
) {
  if (!plainClick(event)) return;
  positions.set(key, {
    url, index: window.history.state?.idx, typeId, lineId,
    top: event.currentTarget.getBoundingClientRect().top, scrollY: window.scrollY,
  });
}

export function listReturn(state: { listKey?: string; listUrl?: string } | null, id: string | undefined, index: number) {
  const url = state?.listUrl;
  if (!url || !/^\/openings(?:\?[^#]*)?$/.test(url) || !state?.listKey) {
    return { url: "/openings", back: false };
  }
  const saved = positions.get(state.listKey);
  // 詳細の再読み込みなどで直前の一覧を確認できないときは条件付き URL を使う。
  return { url, back: saved?.url === url && String(saved.lineId) === id && saved.index + 1 === index };
}

export function lineAnchor(typeId: number | null, lineId: string | number) {
  return `opening-line-${typeId ?? "basic"}-${lineId}`;
}

export function restorationTarget<T>(line: T | null, type: T | null, heading: T | null) {
  return line ?? type ?? heading;
}

export function useOpeningRestore(ready: boolean) {
  const { key, search } = useLocation();
  const finished = useRef(false);
  useLayoutEffect(() => {
    const saved = positions.get(key);
    if (!saved || saved.url !== "/openings" + search || finished.current) return;

    if (!ready) {
      // 履歴復元やカテゴリ描画時の自動スクロールと区別するため、利用者の入力を監視する。
      const cancel = () => { finished.current = true; };
      const events = ["wheel", "touchstart", "pointerdown", "keydown"];
      events.forEach((event) => window.addEventListener(event, cancel, { passive: true }));
      return () => events.forEach((event) => window.removeEventListener(event, cancel));
    }

    finished.current = true;
    const line = document.getElementById(lineAnchor(saved.typeId, saved.lineId));
    const target = restorationTarget(
      line, document.getElementById(`opening-type-${saved.typeId}`), document.getElementById("opening-types-heading"),
    );
    if (!target) return;
    target.focus({ preventScroll: true });
    const top = line ? saved.top : Math.min(window.innerHeight / 3, 160);
    window.scrollTo(0, window.scrollY + target.getBoundingClientRect().top - top);
  }, [key, ready, search]);
}
