// 내 경험 첫 화면. 기록의 상태와 저장은 SourcesSpace 가 갖고, 여기서는 보이는 것과 고르는 것만 다룬다
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { ChevronDown, FileUp, Plus, SlidersHorizontal } from 'lucide-react';
import type { SourceItem, SourceKind } from '../types';
import { getNumberSchema } from '../api_numbers';
import { isImeComposing, shouldSubmitChatKey } from '../utils/chatInputGuard';
import {
  LIST_KINDS, LIST_SORTS, LIST_STATUSES, filterLabel, kindForNew, splitLead, stepIndex,
  type ListKind, type ListStatus,
} from '../utils/experienceDesk';
import type { SourceSortKey } from '../utils/sourceSearch';
import { MultiFileImportPanel, type BatchImportItem } from './MultiFileImportPanel';
import { SourceCardItem } from './SourceCardItem';
import { SourceKindCreateDialog } from './SourceKindCreateDialog';
import { SourceSearchBar } from './SourceSearchBar';
import { defaultTitleForKind } from './sources/constants';
import { EiBadge, EiHealthRing } from './intelligence/EiKit';
import { Activity } from './motion/Activity';

const VAULT_KINDS = LIST_KINDS.map((option) => {
  if (option.id === 'all') return { ...option, label: '전체' };
  if (option.id === 'experience') return { ...option, label: '경험 · 프로젝트' };
  return option;
});

/* ---------- 자산 요약의 계산 ---------- */

const ASSET_KINDS: { kind: SourceKind; label: string }[] = [
  { kind: 'experience', label: '경험·프로젝트' },
  { kind: 'credential', label: '이력·자격' },
  { kind: 'perspective', label: '내 관점·생각' },
  { kind: 'artifact', label: '증빙·자료' },
];
const HEAT_TAGS = 8;
const VERIFIED = '확인됨';

const writtenNumbers = (source: SourceItem) => (source.numbers || []).filter((n) => n.value?.trim());
const hasPendingNumber = (source: SourceItem, verified: string) => writtenNumbers(source).some((n) => n.checked !== verified);

export interface AssetSummary {
  kinds: { kind: SourceKind; label: string; count: number }[];
  verified: number;
  pending: number;
  /** 확인 필요 숫자가 든 기록 수 */
  pendingSources: number;
  /** 숫자를 하나도 적지 않은 경험 수 */
  bareExperiences: number;
  /** 확인된 비율. 다 확인하기 전에는 100이 되지 않게 내림한다. 숫자가 없으면 null */
  verifiedPct: number | null;
  tags: { tag: string; count: number; level: 1 | 2 | 3 | 4; open: boolean }[];
}

export function summarizeAssets(sources: SourceItem[], verified = VERIFIED): AssetSummary {
  const tags = new Map<string, { count: number; open: boolean }>();
  let ok = 0;
  let pending = 0;
  let pendingSources = 0;
  let bareExperiences = 0;
  for (const source of sources) {
    const numbers = writtenNumbers(source);
    const good = numbers.filter((n) => n.checked === verified).length;
    ok += good;
    pending += numbers.length - good;
    if (numbers.length > good) pendingSources += 1;
    if (source.kind === 'experience' && !numbers.length) bareExperiences += 1;
    for (const tag of new Set((source.tags || []).map((t) => t.normalize('NFC').trim()).filter(Boolean))) {
      const seen = tags.get(tag) || { count: 0, open: true };
      tags.set(tag, { count: seen.count + 1, open: seen.open && good === 0 });
    }
  }
  const top = [...tags].sort((a, b) => b[1].count - a[1].count || a[0].localeCompare(b[0], 'ko')).slice(0, HEAT_TAGS);
  // 기록이 적을 때 한 번 나온 꼬리표가 가장 진하게 보이지 않게, 넷까지는 센 수를 그대로 농도로 쓴다
  const scale = Math.max(4, top[0]?.[1].count || 0);
  const all = ok + pending;
  return {
    kinds: ASSET_KINDS.map((k) => ({ ...k, count: sources.filter((s) => s.kind === k.kind).length })),
    verified: ok,
    pending,
    pendingSources,
    bareExperiences,
    verifiedPct: all ? Math.floor((ok / all) * 100) : null,
    tags: top.map(([tag, t]) => ({ tag, ...t, level: Math.ceil((t.count / scale) * 4) as 1 | 2 | 3 | 4 })),
  };
}

interface OverviewProps {
  sources: SourceItem[];
  /** 가려진 기록이 있어 지금 보이는 것만 셌을 때 */
  partial: boolean;
  verified: string;
  listKind: ListKind;
  setListKind: (next: ListKind) => void;
  searchQuery: string;
  setSearchQuery: (next: string) => void;
  pendingOnly: boolean;
  onPendingOnly: (next: boolean) => void;
}

/** 내 자료의 구성 · 숫자 확인 상태 · 자주 붙인 꼬리표. 누르면 아래 목록이 그 기록으로 좁혀진다. */
export const AssetOverview: React.FC<OverviewProps> = ({
  sources, partial, verified, listKind, setListKind, searchQuery, setSearchQuery, pendingOnly, onPendingOnly,
}) => {
  const sum = useMemo(() => summarizeAssets(sources, verified), [sources, verified]);
  const numbers = sum.verified + sum.pending;
  const okPct = numbers ? (sum.verified / numbers) * 100 : 0;
  const activeTag = searchQuery.normalize('NFC').trim();
  const pickKind = (kind: SourceKind) => setListKind(listKind === kind ? 'all' : kind);
  return (
    <section className="xp-assets ei-scope" aria-label="내 자료 요약">
      <div className="ei-bento">
        <div className="ei-card" style={{ '--c': 4, '--m': 6, '--i': 0 } as React.CSSProperties}>
          <div className="ei-head"><h3>자산 구성</h3><small>{partial ? '지금 보이는' : '전체'} {sources.length}개</small></div>
          <div className="xp-stack" aria-hidden="true">
            {sum.kinds.filter((k) => k.count > 0).map((k) => (
              <button
                key={k.kind}
                type="button"
                tabIndex={-1}
                data-kind={k.kind}
                data-dim={(listKind !== 'all' && listKind !== k.kind) || undefined}
                style={{ flexGrow: k.count }}
                title={`${k.label} ${k.count}개`}
                onClick={() => pickKind(k.kind)}
              />
            ))}
          </div>
          <ul className="xp-legend">
            {sum.kinds.map((k) => (
              <li key={k.kind}>
                <button type="button" data-kind={k.kind} aria-pressed={listKind === k.kind} onClick={() => pickKind(k.kind)}>
                  <i aria-hidden="true" /><span>{k.label}</span><b className="ei-num">{k.count}</b>
                </button>
              </li>
            ))}
          </ul>
        </div>

        <div className="ei-card" style={{ '--c': 4, '--m': 6, '--i': 1 } as React.CSSProperties}>
          <div className="ei-head"><h3>숫자 검증</h3><small>적어 둔 숫자 {numbers}개</small></div>
          <div className="xp-proof">
            <EiHealthRing
              size={112}
              segments={[
                { tone: 'ok', pct: okPct, label: '확인됨' },
                { tone: 'idle', pct: numbers ? 100 - okPct : 0, open: true, label: '확인 필요' },
              ]}
              centerText={sum.verifiedPct === null ? '–' : `${sum.verifiedPct}%`}
              sublabel={sum.verifiedPct === null ? '숫자 없음' : '확인됨'}
              ariaLabel={`확인됨 ${sum.verified}개, 확인 필요 ${sum.pending}개`}
            />
            <ul>
              <li><EiBadge tone={sum.verified ? 'ok' : 'idle'}>확인됨</EiBadge><b className="ei-num">{sum.verified}개</b></li>
              <li>
                <button
                  type="button"
                  className="xp-pending"
                  aria-pressed={pendingOnly}
                  aria-label={`확인 필요 ${sum.pending}개, 확인할 기록 ${sum.pendingSources}개만 보기`}
                  disabled={!sum.pending && !pendingOnly}
                  onClick={() => onPendingOnly(!pendingOnly)}
                >
                  <EiBadge tone={sum.pending ? 'watch' : 'idle'}>확인 필요</EiBadge><b className="ei-num">{sum.pending}개</b>
                </button>
              </li>
              <li><EiBadge tone="idle">숫자 없는 경험</EiBadge><b className="ei-num">{sum.bareExperiences}건</b></li>
            </ul>
          </div>
        </div>

        <div className="ei-card" style={{ '--c': 4, '--m': 12, '--i': 2 } as React.CSSProperties}>
          <div className="ei-head"><h3>핵심 역량 · 태그</h3>{sum.tags.length > 0 && <small>진할수록 많고, 점선은 확인된 숫자 없음</small>}</div>
          {sum.tags.length > 0 ? (
            <div className="ei-heat-grid" role="group" aria-label="태그로 찾기">
              {sum.tags.map((t) => (
                <button
                  key={t.tag}
                  type="button"
                  className="ei-heat-cell"
                  data-l={t.level}
                  data-open={t.open || undefined}
                  aria-pressed={activeTag === t.tag}
                  aria-label={`${t.tag} ${t.count}개${t.open ? ', 확인된 숫자 없음' : ''}`}
                  title={t.tag}
                  onClick={() => setSearchQuery(activeTag === t.tag ? '' : t.tag)}
                >
                  <span>{t.tag}</span><b className="ei-num">{t.count}</b>
                </button>
              ))}
            </div>
          ) : (
            <p className="xp-assets-none">기록에 태그를 붙이면 어떤 역량이 많은지 여기서 보여요.</p>
          )}
        </div>
      </div>
    </section>
  );
};

/** 열린 판을 Esc 나 바깥 누름으로 닫는다. 단추와 판을 함께 감싼 자리를 받는다. */
export function useDismiss(open: boolean, wrap: React.RefObject<HTMLElement>, close: (byKey: boolean) => void) {
  const closeRef = useRef(close);
  closeRef.current = close;
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || e.isComposing || e.defaultPrevented) return;
      e.preventDefault();
      closeRef.current(true);
    };
    const onDown = (e: PointerEvent) => {
      if (!wrap.current?.contains(e.target as Node)) closeRef.current(false);
    };
    window.addEventListener('keydown', onKey);
    window.addEventListener('pointerdown', onDown);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('pointerdown', onDown);
    };
  }, [open, wrap]);
}

interface ChoiceProps<T extends string> {
  label: string;
  value: T;
  options: { id: T; label: string }[];
  onChange: (next: T) => void;
}

function Choice<T extends string>({ label, value, options, onChange }: ChoiceProps<T>) {
  const box = useRef<HTMLDivElement>(null);
  // 칸마다 너비가 달라 고른 칸의 자리를 재서 알약을 옮긴다. 재지 못하면 고른 단추가 제 바탕을 그대로 쓴다
  useLayoutEffect(() => {
    const el = box.current;
    const on = el?.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (!el || !on) return;
    const place = () => {
      if (!on.offsetWidth) return;
      for (const [name, px] of [['x', on.offsetLeft], ['y', on.offsetTop], ['w', on.offsetWidth], ['h', on.offsetHeight]] as const) {
        el.style.setProperty(`--thumb-${name}`, `${px}px`);
      }
      el.dataset.thumb = '';
    };
    place();
    if (typeof ResizeObserver === 'undefined') return;
    const seen = new ResizeObserver(place);
    seen.observe(el);
    seen.observe(on);
    return () => seen.disconnect();
  }, [value]);
  return (
    <div ref={box} className="xp-choice" role="group" aria-label={label}>
      <span aria-hidden="true">{label}</span>
      {options.map((o) => (
        <button key={o.id} type="button" aria-pressed={value === o.id} onClick={() => onChange(o.id)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

interface Props {
  total: number;
  /** 거르기 전의 모든 기록. 요약은 이것으로 센다 */
  sources?: SourceItem[];
  filtered: SourceItem[];
  visibleCount: number;
  loadMoreRef: React.RefObject<HTMLDivElement>;
  onMore: () => void;
  listKind: ListKind;
  setListKind: (next: ListKind) => void;
  statusFilter: ListStatus;
  setStatusFilter: (next: ListStatus) => void;
  sortBy: SourceSortKey;
  setSortBy: (next: SourceSortKey) => void;
  searchQuery: string;
  setSearchQuery: (next: string) => void;
  otherKindMatches: { total: number; byKind: { kind: SourceKind; count: number }[] };
  onOpen: (id: string) => void;
  openingId?: string | null;
  runningSourceIds?: ReadonlySet<string>;
  createButtonRef: React.RefObject<HTMLButtonElement>;
  creating: boolean;
  onCreate: (kind: SourceKind) => void;
  showKinds: boolean;
  setShowKinds: (next: boolean) => void;
  importInputRef: React.RefObject<HTMLInputElement>;
  onImport: (files: FileList | File[] | null | undefined) => Promise<void>;
  importItems: BatchImportItem[];
  onDismissImport: () => void;
  onOpenImported: (id: string) => void;
  onSplitImported: (id: string) => void;
  dragActive: boolean;
  dragDepthRef: React.MutableRefObject<number>;
  setDragActive: (next: boolean) => void;
}

export const ExperienceDesk: React.FC<Props> = ({
  total, sources, filtered: matched, visibleCount, loadMoreRef, onMore, listKind, setListKind, statusFilter, setStatusFilter,
  sortBy, setSortBy, searchQuery, setSearchQuery, otherKindMatches, onOpen, openingId, runningSourceIds, createButtonRef, creating, onCreate,
  showKinds, setShowKinds, importInputRef, onImport, importItems, onDismissImport, onOpenImported, onSplitImported,
  dragActive, dragDepthRef, setDragActive,
}) => {
  const [showFilters, setShowFilters] = useState(false);
  const [verifiedNumberStatus, setVerifiedNumberStatus] = useState('');
  const [pendingOnly, setPendingOnly] = useState(false);
  const verified = verifiedNumberStatus || VERIFIED;
  const filtered = useMemo(
    () => (pendingOnly ? matched.filter((s) => hasPendingNumber(s, verified)) : matched),
    [matched, pendingOnly, verified],
  );
  const listRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const compEndRef = useRef(0);

  const newKind = kindForNew(listKind);
  const newLabel = defaultTitleForKind(newKind);
  const narrowed = filterLabel(listKind, statusFilter, sortBy);
  const optionsLabel = filterLabel('all', statusFilter, sortBy);
  const searching = Boolean(searchQuery.trim());
  const shown = filtered.slice(0, visibleCount);
  const { lead, rest } = splitLead(shown, !searching && !narrowed && !pendingOnly);
  const hasNumbers = shown.some(record => record.numbers?.length);
  useEffect(() => {
    if (!hasNumbers || verifiedNumberStatus) return;
    let active = true;
    void getNumberSchema().then(schema => {
      if (active) setVerifiedNumberStatus(schema.checks?.[0] || '');
    }).catch(() => {});
    return () => { active = false; };
  }, [hasNumbers, verifiedNumberStatus]);

  const resetFilters = () => {
    setListKind('all');
    setStatusFilter('all');
    setSortBy('updated');
  };

  // 요약에 적힌 수와 목록이 맞도록, 다른 거르기를 풀고 확인할 숫자가 있는 기록만 남긴다
  const showPending = (next: boolean) => {
    setPendingOnly(next);
    if (!next) return;
    if (searchQuery) setSearchQuery('');
    if (listKind !== 'all') setListKind('all');
    if (statusFilter !== 'all') setStatusFilter('all');
  };

  const closeKinds = useCallback(() => setShowKinds(false), [setShowKinds]); // 다시 그릴 때마다 창의 초점이 처음으로 돌아가지 않게

  const rows = () => Array.from(listRef.current?.querySelectorAll<HTMLButtonElement>('[data-source-card-id]') || []);

  const pickFiles = () => importInputRef.current?.click();

  const empty = total === 0;

  return (
    <div
      className="xp-desk"
      onDragEnter={(e) => {
        if (!e.dataTransfer.types.includes('Files')) return;
        e.preventDefault();
        dragDepthRef.current += 1;
        setDragActive(true);
      }}
      onDragOver={(e) => {
        if (!e.dataTransfer.types.includes('Files')) return;
        e.preventDefault();
        e.dataTransfer.dropEffect = 'copy';
      }}
      onDragLeave={(e) => {
        if (dragDepthRef.current === 0) return;
        dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
        if (dragDepthRef.current === 0) setDragActive(false);
      }}
      onDrop={(e) => {
        if (!dragActive && !e.dataTransfer.files.length) return;
        e.preventDefault();
        dragDepthRef.current = 0;
        setDragActive(false);
        if (e.dataTransfer.files.length) void onImport(e.dataTransfer.files);
      }}
    >
      <input
        ref={importInputRef}
        type="file"
        multiple
        accept=".pdf,.pptx,.docx,.txt,.md,.markdown,.hwp,.hwpx,.doc,.ppt"
        className="fix3b-sr-only"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(e) => {
          const files = e.target.files;
          if (files?.length) void onImport(Array.from(files));
          e.target.value = '';
        }}
      />

      <div className={`xp-page${empty ? ' is-empty' : ''}`}>
        <header className="xp-head">
          <h1>{empty ? '첫 경험을 적어 볼까요?' : '내 경험'}</h1>
          {empty && <p>기억나는 한 장면이면 충분해요.</p>}
          <div className="xp-actions">
            <button type="button" className="xp-soft" onClick={pickFiles}>
              <FileUp size={18} aria-hidden="true" /> 파일 가져오기
            </button>
            <span className="xp-new">
              <button ref={createButtonRef} type="button" className="xp-main" disabled={creating} aria-busy={creating} onClick={() => onCreate(newKind)}>
                {creating ? (
                  <Activity variant="button" label="만드는 중" />
                ) : (
                  <>
                    <Plus size={19} aria-hidden="true" /> {newLabel}
                  </>
                )}
              </button>
              <button
                type="button"
                className="xp-main xp-new-kind"
                aria-label="다른 종류로 만들기"
                title="다른 종류로 만들기"
                aria-haspopup="dialog"
                disabled={creating}
                onClick={() => setShowKinds(true)}
              >
                <ChevronDown size={18} aria-hidden="true" />
              </button>
            </span>
          </div>
        </header>

        <MultiFileImportPanel
          items={importItems}
          onOpenSource={onOpenImported}
          onSplitSource={onSplitImported}
          onDismiss={onDismissImport}
        />

        {!empty && (
          <>
            <AssetOverview
              sources={sources || matched}
              partial={!sources && matched.length < total}
              {...{ verified, listKind, setListKind, searchQuery, setSearchQuery, pendingOnly }}
              onPendingOnly={showPending}
            />

            <div className="xp-find" onCompositionEnd={() => { compEndRef.current = Date.now(); }}>
              <SourceSearchBar
                id="sources-list-search"
                className="xp-search"
                label="경험 찾기"
                placeholder="제목이나 내용으로 찾기"
                iconSize={18}
                inputRef={searchRef}
                value={searchQuery}
                onChange={setSearchQuery}
                onKeyDown={(e) => {
                  if (e.key === 'ArrowDown') {
                    e.preventDefault();
                    rows()[0]?.focus();
                  } else if (e.key === 'Escape' && searchQuery && !isImeComposing(e)) {
                    e.preventDefault();
                    setSearchQuery('');
                  } else if (searching && shown[0] && shouldSubmitChatKey(e, 'enter', compEndRef.current)) {
                    e.preventDefault();
                    onOpen(shown[0].id);
                  }
                }}
              />
              <button
                type="button"
                className={`xp-tool${optionsLabel ? ' is-on' : ''}`}
                aria-expanded={showFilters}
                aria-controls="xp-filters"
                aria-label={optionsLabel ? `상태와 순서 · ${optionsLabel}` : '상태와 순서'}
                onClick={() => setShowFilters((v) => !v)}
              >
                <SlidersHorizontal size={18} aria-hidden="true" /> <span>{optionsLabel || '상태와 순서'}</span>
              </button>
            </div>

            <div className="xp-kinds">
              <Choice label="종류" value={listKind} options={VAULT_KINDS} onChange={setListKind} />
            </div>
            <div id="xp-filters" className="xp-filters" hidden={!showFilters}>
              <Choice label="상태" value={statusFilter} options={LIST_STATUSES} onChange={setStatusFilter} />
              <Choice label="순서" value={sortBy} options={LIST_SORTS} onChange={setSortBy} />
              {optionsLabel && <button type="button" className="xp-quiet" onClick={() => {
                setStatusFilter('all');
                setSortBy('updated');
              }}>처음대로</button>}
            </div>

            {otherKindMatches.total > 0 && (
              <p className="xp-elsewhere" role="status">
                다른 종류에도 {otherKindMatches.total}개 있어요.
                <button type="button" className="xp-quiet" onClick={() => { setListKind('all'); setStatusFilter('all'); }}>모두 보기</button>
              </p>
            )}

            {pendingOnly && (
              <p className="xp-elsewhere" role="status">
                확인할 숫자가 있는 기록 {filtered.length}개만 보고 있어요.
                <button type="button" className="xp-quiet" onClick={() => setPendingOnly(false)}>거르기 풀기</button>
              </p>
            )}

            <div
              ref={listRef}
              className="xp-list"
              onKeyDown={(e) => {
                const all = rows();
                const now = all.indexOf(e.target as HTMLButtonElement);
                if (now < 0) return;
                if (e.key === 'ArrowUp' && now === 0) {
                  e.preventDefault();
                  searchRef.current?.focus();
                  return;
                }
                const next = stepIndex(e.key, now, all.length);
                if (next < 0) return;
                e.preventDefault();
                all[next].focus();
              }}
            >
              {lead && (
                <SourceCardItem
                  source={lead}
                  onOpen={onOpen}
                  verifiedNumberStatus={verifiedNumberStatus}
                  opening={openingId === lead.id}
                  running={Boolean(runningSourceIds?.has(lead.id))}
                  lead
                />
              )}
              {rest.length > 0 && (
                <ul className="xp-rows" aria-label={lead ? '지난 기록' : '찾은 기록'}>
                  {rest.map((s) => (
                    <li key={s.id}>
                      <SourceCardItem
                        source={s}
                        onOpen={onOpen}
                        verifiedNumberStatus={verifiedNumberStatus}
                        opening={openingId === s.id}
                        running={Boolean(runningSourceIds?.has(s.id))}
                      />
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {filtered.length === 0 && (
              <div className="xp-none" role="status">
                <strong>{searching ? '찾는 기록이 없어요' : '여기는 아직 비어 있어요'}</strong>
                <button type="button" className="xp-soft" onClick={() => { setSearchQuery(''); setPendingOnly(false); resetFilters(); }}>
                  모든 기록 보기
                </button>
              </div>
            )}

            {visibleCount < filtered.length && (
              <div ref={loadMoreRef} className="xp-more">
                <button type="button" className="xp-soft" onClick={onMore}>더 보기</button>
              </div>
            )}
          </>
        )}

      </div>

      {dragActive && (
        <div className="xp-drop" role="status">
          <FileUp size={34} aria-hidden="true" />
          <strong>여기에 놓아 주세요</strong>
          <span>파일마다 기록 하나로 가져와요</span>
        </div>
      )}

      <SourceKindCreateDialog
        open={showKinds}
        defaultKind={newKind}
        busy={creating}
        onSelect={onCreate}
        onClose={closeKinds}
      />
    </div>
  );
};
