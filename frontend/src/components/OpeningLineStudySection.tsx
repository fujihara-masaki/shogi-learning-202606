import { useLayoutEffect, useRef } from "react";
import { Link, useLocation, useNavigationType } from "react-router-dom";
import { lineAnchor, readFilters, rememberLine, useOpeningRestore, type OpeningFilters } from "./openingListNavigation";
import { staticLines, staticLinesForType, type StudyLine, type StudyRow } from "./openingTypeLines";
import { useOpeningCatalog } from "./useOpeningCatalog";

function StudyLink({ line, typeId }: { line: StudyLine; typeId: number | null }) {
  const { key, search } = useLocation();
  const url = "/openings" + search;
  return (
    <div className="opening-line-item" data-testid="opening-type-line-card">
      <Link
        className="primary-link" to={line.href} state={{ listKey: key, listUrl: url }}
        id={lineAnchor(typeId, line.id)}
        onClick={(event) => rememberLine(event, key, url, typeId, line.id)}
      >
        <span data-testid="opening-card-title">{line.name}</span> を学習する
      </Link>
      <span className="muted">{line.mainPly}手{line.description && ` · ${line.description}`}</span>
    </div>
  );
}

interface Props {
  filters: OpeningFilters;
  onChange: (next: OpeningFilters) => void;
}

// BrowserRouter は再描画より先に URL を置換する。連続操作では直前の選択を含む URL に変更を重ねる。
function latestFilters() {
  return readFilters(new URLSearchParams(window.location.search));
}

export default function OpeningLineStudySection({ filters, onChange }: Props) {
  const { category, tag, q } = filters;
  const search = useRef<HTMLInputElement>(null);
  const composing = useRef(false);
  const navigation = useNavigationType();
  // URL の置換は入力より遅れる場合がある。編集中の文字列とカーソルはブラウザに任せる。
  useLayoutEffect(() => {
    if (navigation !== "REPLACE" && search.current) search.current.value = q;
  }, [navigation, q]);
  const { categories, tags, types, openings, rows, rescue, individual, individualRow, retryBoth, ready } = useOpeningCatalog(filters);
  useOpeningRestore(ready);

  const resources = [
    ["カテゴリ", categories], ["タグ", tags], ["戦型一覧", types], ["学習手順", openings],
  ] as const;
  const failures = resources.filter(([, resource]) => resource.error);
  function reset() {
    if (search.current) search.current.value = "";
    onChange({ category: null, tag: "", q: "", type: null });
  }
  function change(patch: Partial<Omit<OpeningFilters, "type">>) {
    onChange({ ...latestFilters(), ...patch, type: null });
  }

  function toggleType(id: number) {
    const latest = latestFilters();
    onChange({ ...latest, type: latest.type === id ? null : id });
  }

  function renderType({ type, lines, problem }: StudyRow) {
    const expandable = rescue || lines.length > 1;
    const expanded = expandable && type.id === filters.type;
    const expandedLines = rescue
      ? individualRow && !individualRow.problem ? individualRow.lines : staticLinesForType(type)
      : lines;
    return (
      <article key={type.id} className={`opening-card opening-type-card${expanded ? " active" : ""}`} data-testid="opening-type-card">
        <div>
          <p className="opening-category">{type.category_name_ja}</p>
          <h4 id={`opening-type-${type.id}`} tabIndex={-1} data-testid="opening-type-card-title">{type.name_ja}</h4>
          <p>{type.description_short}</p>
          {problem ? (
            <div role="alert">
              <p>{problem === "count" ? "戦型と手順の件数が一致しません。" : "手順データに不整合があります。"}</p>
              <button type="button" onClick={retryBoth}>戦型と手順を再試行</button>
            </div>
          ) : !rescue && (
            <p className={`opening-availability ${lines.length ? "available" : "pending"}`}>
              <strong>{lines.length ? `${lines.length}つの手順を学べます` : "定跡手順は準備中"}</strong>
            </p>
          )}
        </div>
        {lines.length === 1 && <StudyLink line={lines[0]} typeId={type.id} />}
        {expandable && (
          <button
            type="button" className="primary-link" aria-expanded={expanded}
            aria-controls={expanded ? `opening-type-lines-${type.id}` : undefined}
            onClick={() => toggleType(type.id)}
          >
            {expanded ? "手順を閉じる" : "手順を見る"}
          </button>
        )}
        {expanded && (
          <div id={`opening-type-lines-${type.id}`} className="opening-type-lines" data-testid="opening-type-line-list">
            <h5>{type.name_ja}の学習手順</h5>
            {individual.pending && <p role="status">手順を読み込み中です。</p>}
            {(individual.error || individualRow?.problem) && (
              <div role="alert">
                <p>{individual.error ? "戦型別の手順の取得に失敗しました。" : "戦型別の手順を確認できません。"}</p>
                <button type="button" onClick={individual.retry}>戦型別の手順を再試行</button>
              </div>
            )}
            {individualRow && !individualRow.problem && !expandedLines.length && <p>個別に確認できる手順はありません。</p>}
            {expandedLines.map((line) => <StudyLink key={line.href} line={line} typeId={type.id} />)}
          </div>
        )}
      </article>
    );
  }

  return (
    <section data-testid="opening-line-study-section">
      <h2>戦型から学ぶ</h2>
      {failures.length > 0 && (
        <div className="banner banner-error" role="alert">
          {failures.map(([label, resource]) => (
            <p key={label}>
              {label}の取得に失敗しました。 <button type="button" onClick={resource.retry}>{label}を再試行</button>
            </p>
          ))}
        </div>
      )}
      <section className="opening-filters" aria-labelledby="opening-filter-heading">
        <h3 id="opening-filter-heading">戦型を探す</h3>
        <div className="opening-category-filter" data-testid="opening-category-list" role="group" aria-label="カテゴリで絞り込む">
          <button type="button" className={category === null ? "active" : ""} aria-pressed={category === null}
            onClick={() => change({ category: null })}>すべて</button>
          {categories.data?.map((item) => (
            <button key={item.id} type="button" className={category === item.id ? "active" : ""}
              aria-pressed={category === item.id} onClick={() => change({ category: item.id })} data-testid="opening-category-card">
              {item.name_ja}
            </button>
          ))}
          {category && !categories.data?.some((item) => item.id === category) && <span>選択中のカテゴリ ID {category}</span>}
        </div>
        <div className="opening-filter-fields">
          <label className="opening-tag-filter">
            タグでさらに絞り込む
            <select value={tag} onChange={(event) => change({ tag: event.target.value })}>
              <option value="">すべてのタグ</option>
              {tag && !tags.data?.some((item) => item.tag === tag) && <option value={tag}>{tag}</option>}
              {tags.data?.map((item) => <option key={item.tag} value={item.tag}>{item.label} ({item.count})</option>)}
            </select>
          </label>
          <label className="opening-name-filter">
            戦型名・手順名で検索
            <input type="search" ref={search} defaultValue={q} placeholder="例　矢倉の出だし、23歩"
              onCompositionStart={() => { composing.current = true; }}
              onCompositionEnd={(event) => { composing.current = false; change({ q: event.currentTarget.value }); }}
              onChange={(event) => { if (!composing.current) change({ q: event.target.value }); }}
            />
          </label>
          <button type="button" onClick={reset}>条件を解除</button>
        </div>
      </section>

      {resources.some(([, resource]) => resource.pending) && <p role="status">一覧を読み込み中です。</p>}
      {types.error ? (
        <section aria-labelledby="opening-types-heading" data-testid="opening-static-fallback">
          <h3 id="opening-types-heading" tabIndex={-1}>基本の学習手順</h3>
          <p>戦型一覧を読み込めないため、絞り込み条件に関係なく基本の手順を表示しています。</p>
          <div className="opening-list">
            {staticLines.map((line) => (
              <article key={line.href} className="opening-card" data-testid="opening-static-fallback-card">
                <div><span className="opening-category">{line.category}</span></div>
                <StudyLink line={line} typeId={null} />
              </article>
            ))}
          </div>
        </section>
      ) : (
        <section aria-labelledby="opening-types-heading">
          <h3 id="opening-types-heading" tabIndex={-1}>戦型一覧</h3>
          {rescue && <p>手順の総数は不明です。戦型別に確認できますが、所属先がない「未分類」の手順は表示できません。</p>}
          <div className="opening-list" data-testid="opening-type-list">
            {rows.map(renderType)}
          </div>
          {types.data && openings.data && !rows.length && (
            <p className="muted" data-testid="opening-types-empty">条件に合う手順はありません。条件を解除してお試しください。</p>
          )}
        </section>
      )}
    </section>
  );
}
