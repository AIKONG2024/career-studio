import { Activity } from './motion/Activity';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Highlighter,
  RotateCcw,
  Search,
  ShieldCheck,
  SkipForward,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  X,
} from 'lucide-react';
import { api, enc, keepalivePut, type RlhfCorpusList } from '../api';
import { formatYearSeason, rlhfExtraApi, type CorpusReviewPatch, type ExtendedRlhfProfile } from '../api_rlhf';
import { confirmAndFlushBeforeLeave, formatSaveError, registerSaveGuard } from '../utils/saveGuard';
import { StyleProfilePanel } from './StyleProfilePanel';
import { StylePackDownload } from './StylePackDownload';
import { ReferenceCountFilter, type ReferenceCountFilterHandle } from './reference/ReferencePicker';
import { searchCountLabel, type SearchCountRange } from './reference/referencePickerUtils';
import type { CorpusDetail, RlhfHighlightTag } from '../types';
import './StyleRlhfSpace.css';

interface Props {
  onNotify: (msg: string, isErr?: boolean) => void;
}

// 예전 메모 화면의 기본 연도. 합격 연도만으로 글을 쓴 과정은 알 수 없다.
const BEFORE_AI = 'before_ai';
const LAST_YEAR_BEFORE_AI = 2022;

const STATUS_FILTERS = [
  { id: '', label: '전체' },
  { id: 'unreviewed', label: '미검토' },
  { id: 'like', label: '닮고 싶음' },
  { id: 'highlighted', label: '문장 표시' },
  { id: 'skip', label: '보류' },
  { id: 'dislike', label: '제외' },
];

export const StyleRlhfSpace: React.FC<Props> = ({ onNotify }) => {
  // 필터 상태
  const [roleGroup, setRoleGroup] = useState('');
  const [qtype, setQtype] = useState('');
  const [year, setYear] = useState(BEFORE_AI);
  const widenedYearRef = useRef(false); // 내가 표시한 글을 보느라 프로그램이 연도를 풀었는지
  const [subtitle, setSubtitle] = useState('');
  const [status, setStatus] = useState('');
  const [sort, setSort] = useState('recommended');
  const [searchInput, setSearchInput] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [composing, setComposing] = useState(false);
  const [searchCount, setSearchCount] = useState<SearchCountRange>();
  const [page, setPage] = useState(1);

  const [listData, setListData] = useState<RlhfCorpusList | null>(null);
  const [listLoading, setListLoading] = useState(true);
  const [loadedKey, setLoadedKey] = useState('');
  const [listError, setListError] = useState<string>('');

  const [activeKey, setActiveKey] = useState<string | null>(null);
  const [detail, setDetail] = useState<CorpusDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState('');
  const [retryDetail, setRetryDetail] = useState(0);

  const [activeTag, setActiveTag] = useState<string>('trial_scene');
  const [memoDraft, setMemoDraft] = useState('');
  // L-017: 메모를 놓치지 않도록 자동 다음 글 넘김은 기본 꺼짐
  const [autoAdvance, setAutoAdvance] = useState(false);
  const [saving, setSaving] = useState(false);

  const [showProfile, setShowProfile] = useState(false);
  const [profile, setProfile] = useState<ExtendedRlhfProfile | null>(null);

  const detailRef = useRef<CorpusDetail | null>(null);
  const memoDraftRef = useRef('');
  const activeKeyRef = useRef(activeKey);
  const pendingReview = useRef<Promise<void> | null>(null);
  const countFilterRef = useRef<ReferenceCountFilterHandle>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const listRequest = useRef(0);
  const listAbort = useRef<AbortController | null>(null);
  detailRef.current = detail;
  memoDraftRef.current = memoDraft;
  activeKeyRef.current = activeKey;

  const { min_chars, max_chars, search_count_rule } = searchCount ?? {};
  const listQuery = useMemo(() => ({
    role_group: roleGroup, qtype, year, subtitle, status, q: searchQuery, sort, page, page_size: 24,
    min_chars, max_chars, search_count_rule,
  }), [roleGroup, qtype, year, subtitle, status, searchQuery, sort, page, min_chars, max_chars, search_count_rule]);
  const listKey = JSON.stringify(listQuery);
  const currentListKey = useRef(listKey);
  currentListKey.current = listKey;
  const listPending = listLoading || loadedKey !== listKey;

  // 저장하지 않은 한 줄 메모. 앞뒤 빈칸은 서버가 떼니 다른 글로 치지 않는다
  const unsavedMemo = useCallback((): string | undefined => {
    const cur = detailRef.current;
    return cur && memoDraftRef.current.trim() !== (cur.note || '').trim() ? memoDraftRef.current : undefined;
  }, []);

  const loadProfile = useCallback(async () => {
    try {
      const p = await rlhfExtraApi.getProfile();
      setProfile(p);
    } catch {
      // ignore
    }
  }, []);

  const loadList = useCallback(
    async () => {
      const request = ++listRequest.current;
      listAbort.current?.abort();
      const controller = new AbortController();
      listAbort.current = controller;
      const isCurrent = () => request === listRequest.current && listKey === currentListKey.current;
      setListLoading(true);
      setListError('');
      try {
        const res = await api.listRlhfCorpus(listQuery, controller.signal);
        if (!isCurrent()) return;
        setListData(res);
        const current = activeKeyRef.current;
        // 검색 결과가 달라져도 쓰고 있거나 저장 중인 메모는 현재 글에 둔다.
        if (current && (pendingReview.current || unsavedMemo() !== undefined || res.items.some((x) => x.item_key === current))) return;
        const next = res.items[0]?.item_key ?? null;
        setActiveKey(next);
        if (!next) {
          setDetail(null);
          setDetailLoading(false);
          setDetailError('');
        }
      } catch (e: any) {
        if (!isCurrent()) return;
        const msg = e?.message || '합격 글 목록을 불러오지 못했어요.';
        setListError(msg);
        onNotify(msg, true);
      } finally {
        if (isCurrent()) {
          setLoadedKey(listKey);
          setListLoading(false);
        }
      }
    },
    [listKey, listQuery, onNotify, unsavedMemo]
  );

  useEffect(() => {
    void loadList();
    return () => {
      ++listRequest.current;
      listAbort.current?.abort();
    };
  }, [loadList]);

  useEffect(() => {
    void loadProfile();
  }, [loadProfile]);

  useEffect(() => {
    const term = searchInput.trim();
    if (composing || term === searchQuery) return;
    const t = window.setTimeout(() => {
      setPage(1);
      setSearchQuery(term);
    }, 280);
    return () => window.clearTimeout(t);
  }, [composing, searchInput, searchQuery]);

  useEffect(() => {
    if (!activeKey) return;
    let alive = true;
    setDetailLoading(true);
    setDetailError('');
    api
      .getRlhfCorpusItem(activeKey)
      .then((d) => {
        if (!alive) return;
        setDetail(d);
        setMemoDraft(d.note || '');
      })
      .catch((e: any) => {
        if (alive) setDetailError(e?.message || '본문을 불러오지 못했어요.');
      })
      .finally(() => {
        if (alive) setDetailLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [activeKey, retryDetail]);

  const items = !listPending && !listError ? listData?.items || [] : [];
  const curIdx = items.findIndex((x) => x.item_key === activeKey);

  // 바꾼 것만 보내고, 서버가 돌려준 지금 기록을 화면에 옮긴다: 다른 창이 적은 메모와 표시도 여기서 보인다
  const saveReview = useCallback((patch: CorpusReviewPatch): Promise<void> => {
    const cur = detailRef.current;
    if (!cur) return Promise.resolve();
    const savingReview = api.saveRlhfCorpusReview(cur.item_key, patch).then(saved => {
      if (detailRef.current?.item_key === cur.item_key) {
        // 떠나기 전 확인이 곧바로 읽으므로 다시 그리기를 기다리지 않는다
        detailRef.current = { ...detailRef.current, rating: saved.rating, highlights: saved.highlights, note: saved.note };
        setDetail(detailRef.current);
        const draft = memoDraftRef.current;
        const untouched = patch.note === undefined ? draft.trim() === (cur.note || '').trim() : draft === patch.note;
        if (untouched) setMemoDraft(saved.note);   // 그 사이 더 적었으면 둔다
      }
      // L-018: 목록 행과 통계(highlighted_docs 포함) 즉시 동기화
      setListData((prev) => {
        if (!prev) return prev;
        const oldItem = prev.items.find((x) => x.item_key === cur.item_key);
        const oldRating = oldItem?.rating ?? cur.rating;
        const oldHl = oldItem?.highlight_count ?? cur.highlights.length;
        const newHl = saved.highlights.length;
        const nextStats = { ...prev.stats };
        if (oldRating !== saved.rating) {
          if (oldRating === 'like') nextStats.liked = Math.max(0, nextStats.liked - 1);
          if (oldRating === 'dislike') nextStats.disliked = Math.max(0, nextStats.disliked - 1);
          if (oldRating === 'skip') nextStats.skipped = Math.max(0, nextStats.skipped - 1);
          if (saved.rating === 'like') nextStats.liked += 1;
          if (saved.rating === 'dislike') nextStats.disliked += 1;
          if (saved.rating === 'skip') nextStats.skipped += 1;
          nextStats.reviewed = nextStats.liked + nextStats.disliked + nextStats.skipped;
        }
        nextStats.highlight_count = Math.max(0, nextStats.highlight_count - oldHl + newHl);
        if (oldHl === 0 && newHl > 0) nextStats.highlighted_docs += 1;
        else if (oldHl > 0 && newHl === 0) nextStats.highlighted_docs = Math.max(0, nextStats.highlighted_docs - 1);
        return {
          ...prev,
          stats: nextStats,
          items: prev.items.map((x) =>
            x.item_key === cur.item_key
              ? { ...x, rating: saved.rating, highlight_count: newHl, note: saved.note }
              : x
          ),
        };
      });
      void loadProfile();
    });
    pendingReview.current = savingReview;
    const clearPending = () => {
      if (pendingReview.current === savingReview) pendingReview.current = null;
    };
    void savingReview.then(clearPending, clearPending);
    return savingReview;
  }, [loadProfile]);

  // 글 이동 전 미저장 메모를 먼저 저장해 놓치지 않게 한다(L-017). 저장하지 못했으면 false
  const flushMemoIfDirty = useCallback(async (): Promise<boolean> => {
    if (pendingReview.current) {
      // 입력 칸을 벗어나며 이미 시작한 저장과 같은 글의 저장을 기다린다.
      return pendingReview.current.then(() => unsavedMemo() === undefined, () => false);
    }
    const note = unsavedMemo();
    if (note === undefined) return true;
    try {
      await saveReview({ note });
      return unsavedMemo() === undefined;
    } catch (e: any) {
      onNotify(formatSaveError(e, '문체 메모를 저장하지 못했어요.'), true);
      return false;
    }
  }, [saveReview, unsavedMemo, onNotify]);

  useEffect(() => registerSaveGuard('style-memo', {
    isDirty: () => unsavedMemo() !== undefined,
    flushNow: flushMemoIfDirty,
    flushKeepalive: () => keepalivePut(`/rlhf/corpus/${enc(detailRef.current!.item_key)}/part`, { note: unsavedMemo() }),
  }), [unsavedMemo, flushMemoIfDirty]);

  const selectItem = useCallback(
    async (nextKey: string) => {
      if (listPending || nextKey === activeKey) return;
      if (!(await flushMemoIfDirty())) return;
      if (currentListKey.current === listKey) setActiveKey(nextKey);
    },
    [activeKey, flushMemoIfDirty, listKey, listPending]
  );

  const moveItem = useCallback(
    async (delta: -1 | 1) => {
      if (!items.length || curIdx < 0) return;
      if (!(await flushMemoIfDirty())) return;
      if (currentListKey.current !== listKey) return;
      const nextIdx = curIdx + delta;
      if (nextIdx >= 0 && nextIdx < items.length) {
        setActiveKey(items[nextIdx].item_key);
      } else if (delta === 1 && listData && page < listData.total_pages) {
        setPage((p) => p + 1);
      } else if (delta === -1 && page > 1) {
        setPage((p) => p - 1);
      }
    },
    [items, curIdx, listData, page, flushMemoIfDirty, listKey]
  );

  const goToPage = async (nextPage: number) => {
    if (listPending || !listData || nextPage < 1 || nextPage > listData.total_pages) return;
    if (!(await flushMemoIfDirty())) return;
    if (currentListKey.current === listKey) setPage(nextPage);
  };

  const persistReview = useCallback(
    async (patch: CorpusReviewPatch, shouldAdvance = false): Promise<boolean> => {
      if (!detail || detail.item_key !== activeKey || saving || detailLoading || pendingReview.current) return false;
      setSaving(true);
      try {
        await saveReview({ ...patch, note: patch.note ?? unsavedMemo() });
        if (shouldAdvance && autoAdvance) {
          void moveItem(1);
        }
        return true;
      } catch (e: any) {
        onNotify(formatSaveError(e, '문체 평가를 저장하지 못했어요.'), true);
        return false;
      } finally {
        setSaving(false);
      }
    },
    [detail, activeKey, saving, detailLoading, autoAdvance, moveItem, saveReview, unsavedMemo, onNotify]
  );

  const closeProfile = async () => {
    if (await confirmAndFlushBeforeLeave()) setShowProfile(false);
  };

  // 키보드 단축키: ←/→ 이동, 1 닮고 싶음, 2 어색·별로, 3 보류 (로딩·저장 중 잠금: L-017)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const targetEl = e.target as HTMLElement | null;
      const tag = targetEl?.tagName;
      if (targetEl?.closest('dialog[open]')) return;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (e.key === 'ArrowRight') {
        e.preventDefault();
        void moveItem(1);
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        void moveItem(-1);
      } else if (!saving && !detailLoading && detail && detail.item_key === activeKey) {
        if (e.key === '1') {
          e.preventDefault();
          void persistReview({ rating: detail.rating === 'like' ? '' : 'like' }, true);
        } else if (e.key === '2') {
          e.preventDefault();
          void persistReview({ rating: detail.rating === 'dislike' ? '' : 'dislike' }, true);
        } else if (e.key === '3') {
          e.preventDefault();
          void persistReview({ rating: detail.rating === 'skip' ? '' : 'skip' }, true);
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [moveItem, detail, activeKey, persistReview, saving, detailLoading]);

  const toggleSentenceHighlight = (sentIdx: number) => {
    if (!detail || saving || detailLoading) return;
    const tagObj: RlhfHighlightTag | undefined = detail.highlight_tags.find((t) => t.id === activeTag);
    if (!tagObj) return;
    const exists = detail.highlights.some((h) => h.sent_idx === sentIdx && h.tag === activeTag);
    void persistReview({ mark: { sent_idx: sentIdx, tag: tagObj.id, on: !exists } });
  };

  const applySearchCount = (range?: SearchCountRange) => {
    setSearchCount(range);
    if (!composing) setSearchQuery(searchInput.trim());
    setPage(1);
  };

  const resetFilters = () => {
    setRoleGroup('');
    setQtype('');
    setYear(BEFORE_AI);
    setSubtitle('');
    setStatus('');
    setSort('recommended');
    setSearchInput('');
    setSearchQuery('');
    setSearchCount(undefined);
    countFilterRef.current?.reset();
    widenedYearRef.current = false;
    setPage(1);
    searchInputRef.current?.focus({ preventScroll: true });
  };

  const stats = listData?.stats;
  const totalCorpus = listData?.total_corpus ?? 0;
  const hasAnyFilter = Boolean(roleGroup || qtype || year !== BEFORE_AI || subtitle || status ||
    sort !== 'recommended' || searchInput || searchCount);
  const beforeAiCount = (listData?.facets.years || [])
    .filter((y) => Number(y.name) > 0 && Number(y.name) <= LAST_YEAR_BEFORE_AI)
    .reduce((sum, y) => sum + y.count, 0);
  const selectedRoleFacet = (listData?.facets.role_groups || []).find((r) => r.name === roleGroup);
  const actionDisabled = saving || detailLoading || !detail || detail.item_key !== activeKey;

  // 글이 한 편도 없으면 거르개와 표는 고를 것이 없어 헤매게만 한다: 안내 두 줄과 예시 받기만 둔다
  const noCorpus = listData !== null && totalCorpus === 0 && !activeKey;
  const readerCount = items[curIdx]?.search_count;
  const hasDraftMemo = (profile?.draft?.total_count ?? 0) > 0;

  if (noCorpus && !(showProfile && profile)) {
    return (
      <div className="style-empty">
        <div className="magazine-sheet style-empty-card">
          <h1 className="display-title style-empty-title">문체 고르기</h1>
          <p>
            합격 글에서 닮고 싶은 문장을 골라 두면 자소서 초안의 말투에 반영되는 곳이에요.
            <br />
            고르지 않아도 모든 서류를 쓸 수 있어요.
          </p>
          <StylePackDownload
            empty
            onInstalled={() => {
              void loadList();
              void loadProfile();
            }}
          />
          {hasDraftMemo && (
            <button type="button" className="btn style-btn-sm" onClick={() => setShowProfile(true)}>
              <Sparkles size={12} aria-hidden="true" /> 내 문체 기준
            </button>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="split-view">
      {/* LEFT: 필터 & 탐색 목록 */}
      <section className="split-left style-split-left" aria-label="합격 글 목록">
        <div className="pane-head">
          <div style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0 }}>
            <strong style={{ fontSize: 14 }}>문체 고르기</strong>
            <span className="style-pill" aria-live="polite">
              {listPending ? '불러오는 중' : listError ? '연결 오류' : listData
                ? `${listData.filtered_total.toLocaleString()} / ${totalCorpus.toLocaleString()}편`
                : '불러오는 중'}
            </span>
          </div>
          <button
            type="button"
            className={`btn style-btn-sm ${showProfile ? 'solid' : 'accent'}`}
            onClick={() => {
              if (showProfile) void closeProfile();
              else setShowProfile(true);
              void loadProfile();
            }}
          >
            <Sparkles size={12} aria-hidden="true" /> 내 문체 기준
          </button>
        </div>

        {/* L-151: 무엇에 쓰는지 · 건너뛰어도 되는지 · 몇 편 고르면 반영되는지 */}
        <div className="style-intro-banner">
          <span>
            <strong>합격 글에서 마음에 드는 문체와 문장을 고르는 곳이에요.</strong>
          </span>
          <span>
            문항에서 고른 글이 우선이에요. 한 편을 고르지 않았을 때만 좋아요한 글의 취향을 참고해요.
          </span>
          <StylePackDownload
            empty={listData !== null && totalCorpus === 0}
            onInstalled={() => {
              void loadList();
              void loadProfile();
            }}
          />
        </div>

        {/* 진행 현황 요약 바 */}
        {stats && (
          <div className="style-stats-bar">
            <span className="style-pill is-ok">닮고 싶음 {stats.liked}</span>
            <span className="style-pill is-accent">문장 표시 {stats.highlight_count}</span>
            <span className="style-pill">보류 {stats.skipped}</span>
            <span className="style-pill">제외 {stats.disliked}</span>
            {profile?.active && (
              <span className="style-active-dot">● 자소서 작성에 반영 중</span>
            )}
          </div>
        )}

        {/* 필터 바 */}
        <div className="style-filter-bar">
          <div className="style-filter-row-2">
            <div className="style-filter-field">
              <label htmlFor="rlhf-role-filter" className="style-filter-label">
                직무군
              </label>
              <select
                id="rlhf-role-filter"
                className="input style-select"
                value={roleGroup}
                onChange={(e) => {
                  setRoleGroup(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">전체 직무군 ({totalCorpus.toLocaleString()}편)</option>
                {(listData?.facets.role_groups || []).map((r) => (
                  <option key={r.name} value={r.name}>
                    {r.count > 0 ? `${r.name} (${r.count.toLocaleString()}편)` : `${r.name} (${year ? '이 연도에는 없어요' : '아직 글이 없어요'})`}
                  </option>
                ))}
              </select>
            </div>
            <div className="style-filter-field">
              <label htmlFor="rlhf-qtype-filter" className="style-filter-label">
                문항 유형
              </label>
              <select
                id="rlhf-qtype-filter"
                className="input style-select"
                value={qtype}
                onChange={(e) => {
                  setQtype(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">전체 문항 유형</option>
                {(listData?.facets.qtypes || []).map((t) => (
                  <option key={t.name} value={t.name}>
                    {t.name} ({t.count.toLocaleString()}편)
                  </option>
                ))}
              </select>
            </div>
          </div>

          <p className="style-qtype-note">
            다른 조건을 고르면 옆 목록 건수도 같이 바뀌어요. 한 글에 문항 유형이 최대 2개까지 붙을 수 있어요.
          </p>

          <div className="style-filter-row-3">
            <div className="style-filter-field">
              <label htmlFor="rlhf-year-filter" className="style-filter-label">
                합격 연도
              </label>
              <select
                id="rlhf-year-filter"
                className="input style-select"
                value={year}
                onChange={(e) => {
                  widenedYearRef.current = false;
                  setYear(e.target.value);
                  setPage(1);
                }}
              >
                <option value={BEFORE_AI}>
                  합격 연도 · {LAST_YEAR_BEFORE_AI}년까지 ({beforeAiCount.toLocaleString()})
                </option>
                <option value="">전체 연도</option>
                {(listData?.facets.years || []).map((y) => (
                  <option key={y.name} value={y.name}>
                    {y.name}년 ({y.count.toLocaleString()})
                  </option>
                ))}
              </select>
            </div>
            <div className="style-filter-field">
              <label htmlFor="rlhf-sub-filter" className="style-filter-label">
                소제목
              </label>
              <select
                id="rlhf-sub-filter"
                className="input style-select"
                value={subtitle}
                onChange={(e) => {
                  setSubtitle(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">소제목 전체</option>
                <option value="no">소제목 없음</option>
                <option value="yes">소제목 있음</option>
              </select>
            </div>
            <div className="style-filter-field">
              <label htmlFor="rlhf-sort-filter" className="style-filter-label">
                정렬
              </label>
              <select
                id="rlhf-sort-filter"
                className="input style-select"
                value={sort}
                onChange={(e) => {
                  setSort(e.target.value);
                  setPage(1);
                }}
              >
                <option value="recommended">최신순 (기본)</option>
                <option value="trial_first">시행착오·배움 우선</option>
                <option value="short">짧은 글순 (공백 포함)</option>
                <option value="long">긴 글순 (공백 포함)</option>
              </select>
            </div>
          </div>

          <div className="style-search-row">
            <div className="style-search-wrap">
              <label htmlFor="rlhf-search-input" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden' }}>
                회사명·직무·키워드 검색
              </label>
              <Search size={13} className="style-search-icon" aria-hidden="true" />
              <input
                id="rlhf-search-input"
                ref={searchInputRef}
                className="input style-search-input"
                placeholder="회사 이름 · 직무 · 키워드 검색"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                onCompositionStart={() => setComposing(true)}
                onCompositionEnd={(e) => {
                  setSearchInput(e.currentTarget.value);
                  setComposing(false);
                }}
              />
              {searchInput && (
                <button
                  type="button"
                  className="style-search-clear"
                  onClick={() => {
                    setSearchInput('');
                    setSearchQuery('');
                    setPage(1);
                    searchInputRef.current?.focus();
                  }}
                  aria-label="검색어 지우기"
                >
                  <X size={13} aria-hidden="true" />
                </button>
              )}
            </div>
            {hasAnyFilter && (
              <button
                type="button"
                className="btn ghost style-btn-sm"
                onClick={resetFilters}
                title="조건 초기화"
                aria-label="필터 조건 초기화"
              >
                <RotateCcw size={13} aria-hidden="true" /> 초기화
              </button>
            )}
          </div>

          <div className="style-count-filter">
            <ReferenceCountFilter ref={countFilterRef} value={searchCount} onChange={applySearchCount} />
          </div>

          <div className="style-status-chips" role="group" aria-label="검토 상태 필터">
            {STATUS_FILTERS.map((sf) => (
              <button
                key={sf.id}
                type="button"
                aria-pressed={status === sf.id}
                className={`style-status-chip ${status === sf.id ? 'is-active' : ''}`}
                onClick={() => {
                  setStatus(sf.id);
                  // 내가 표시해 둔 글은 연도와 상관없이 다 보이고, 다른 목록으로 돌아가면 연도도 돌아와요
                  const mine = Boolean(sf.id) && sf.id !== 'unreviewed';
                  if (mine && year === BEFORE_AI) {
                    widenedYearRef.current = true;
                    setYear('');
                  } else if (!mine && widenedYearRef.current) {
                    widenedYearRef.current = false;
                    setYear(BEFORE_AI);
                  }
                  setPage(1);
                }}
              >
                {sf.label}
              </button>
            ))}
          </div>
        </div>

        {/* 합격 글 목록 */}
        <div className="style-list-scroll">
          {listPending ? (
            <div className="style-empty-box"><Activity variant="panel" label="합격 글을 불러오는 중" /></div>
          ) : listError ? (
            <div className="style-empty-box" role="alert">
              <strong style={{ color: 'var(--bad)' }}>{listError}</strong>
              <span>잠시 뒤 다시 시도하거나 스튜디오 서버가 켜져 있는지 확인해 주세요.</span>
              <button type="button" className="btn style-btn-sm" onClick={() => void loadList()}>
                다시 시도
              </button>
            </div>
          ) : totalCorpus === 0 ? (
            <div className="style-empty-box">
              <strong>이 컴퓨터에 불러올 합격 글이 아직 없어요.</strong>
              <span>
                합격 글이 없어도 &apos;내 경험&apos;과 &apos;지원할 곳&apos;에서 자소서·이력서·포트폴리오를 모두 쓸 수 있어요.
              </span>
            </div>
          ) : items.length === 0 ? (
            <div className="style-empty-box">
              {roleGroup && selectedRoleFacet?.count === 0 && !qtype && !year && !subtitle && !status && !searchQuery && !searchCount ? (
                <>
                  <strong>&apos;{roleGroup}&apos; 직무에는 아직 글이 없어요.</strong>
                  <span>다른 직무군을 골라 보거나 전체 직무군으로 돌아가 보세요.</span>
                </>
              ) : (
                <>
                  <strong>고른 조건에 맞는 글이 없어요.</strong>
                  <span>조건을 조금 넓히거나 초기화해서 다시 찾아보세요.</span>
                </>
              )}
              {searchCount && (
                <button type="button" className="btn style-btn-sm" onClick={() => {
                  countFilterRef.current?.reset(true);
                  applySearchCount();
                }}>글자 수 조건 끄기</button>
              )}
              {year && (
                <button
                  type="button"
                  className="btn style-btn-sm"
                  onClick={() => {
                    setYear('');
                    setPage(1);
                  }}
                >
                  전체 연도에서 찾기
                </button>
              )}
              {hasAnyFilter && (
                <button type="button" className="btn style-btn-sm" onClick={resetFilters}>
                  <RotateCcw size={12} aria-hidden="true" /> 조건 초기화
                </button>
              )}
            </div>
          ) : (
            items.map((it) => {
              const active = it.item_key === activeKey;
              return (
                <button
                  key={it.item_key}
                  type="button"
                  aria-current={active ? 'true' : undefined}
                  className={`style-list-card ${active ? 'is-active' : ''}`}
                  onClick={() => void selectItem(it.item_key)}
                >
                  <div className="style-card-top">
                    <span className="style-card-title">
                      {it.company || '기업'} · {it.role_group}
                    </span>
                    <span className="style-card-badges">
                      {it.rating === 'like' && <span className="style-pill is-ok">닮고 싶음</span>}
                      {it.rating === 'dislike' && <span className="style-pill is-bad">제외</span>}
                      {it.rating === 'skip' && <span className="style-pill">보류</span>}
                      {it.highlight_count > 0 && <span className="style-pill is-accent">표시 {it.highlight_count}</span>}
                      <span>{it.pass_year > 0 ? `${it.pass_year}년` : '연도 미상'}</span>
                    </span>
                  </div>
                  <div className="style-card-question">
                    {it.question || it.qtypes.join(' · ')}
                  </div>
                  <div className="style-card-preview clamp-2">{it.preview}</div>
                  <div className="style-card-meta">
                    {it.qtypes.map((qt) => (
                      <span key={qt} className="style-pill">
                        {qt}
                      </span>
                    ))}
                    <span>{searchCount && it.search_count !== undefined
                      ? searchCountLabel(it.search_count, searchCount.search_count_rule) : `${it.chars}자`}</span>
                    <span>· 문장 중앙 {it.sent_len_med}자</span>
                    <span>· {it.has_subtitle ? '소제목 있음' : '소제목 없음'}</span>
                  </div>
                </button>
              );
            })
          )}
        </div>

        {/* 페이지네이션 */}
        {listData && !listError && listData.total_pages > 1 && (
          <div className="style-pager">
            <button
              type="button"
              className="btn style-btn-sm"
              disabled={page <= 1}
              aria-disabled={listPending || undefined}
              onClick={() => void goToPage(page - 1)}
            >
              <ChevronLeft size={13} aria-hidden="true" /> 이전
            </button>
            <span>
              {page} / {listData.total_pages} 페이지
            </span>
            <button
              type="button"
              className="btn style-btn-sm"
              disabled={page >= listData.total_pages}
              aria-disabled={listPending || undefined}
              onClick={() => void goToPage(page + 1)}
            >
              다음 <ChevronRight size={13} aria-hidden="true" />
            </button>
          </div>
        )}
      </section>

      {/* RIGHT: 문장 하이라이트 리더 & 내 문체 기준 */}
      <section className="split-right style-split-right" aria-label="합격 글 읽기 및 문체 고르기">
        {showProfile && profile && (
          <StyleProfilePanel
            profile={profile}
            onProfileUpdated={setProfile}
            onMemoSynced={(ikey, nextNote) => {
              if (detail && detail.item_key === ikey) {
                setDetail((prev) => (prev ? { ...prev, note: nextNote } : prev));
                setMemoDraft(nextNote);
              }
              setListData((prev) =>
                prev
                  ? {
                      ...prev,
                      items: prev.items.map((x) => (x.item_key === ikey ? { ...x, note: nextNote } : x)),
                    }
                  : prev
              );
            }}
            onClose={() => void closeProfile()}
            onNotify={onNotify}
          />
        )}

        {noCorpus && !listPending ? (
          <div className="magazine-sheet" style={{ textAlign: 'center', color: 'var(--soft)', padding: 48 }}>
            <h2 className="display-title" style={{ margin: '0 0 8px', fontSize: 18, color: 'var(--ink)' }}>
              불러올 합격 글이 아직 없어요
            </h2>
            <p style={{ margin: 0, fontSize: 13.5, lineHeight: 1.6 }}>
              문체 고르기는 선택 기능이에요. 합격 글이 없어도 &apos;내 경험&apos;과 &apos;지원할 곳&apos;에서 모든 서류를 작성할 수 있어요.
            </p>
          </div>
        ) : !activeKey ? (
          <div className="magazine-sheet" style={{ textAlign: 'center', color: 'var(--soft)', padding: 48 }}>
            왼쪽 목록에서 합격 글을 고르면 문장마다 마음에 드는 구간을 표시할 수 있어요.
          </div>
        ) : detailError ? (
          <div className="style-empty-box" role="alert">
            <strong>{detailError}</strong>
            <button className="btn style-btn-sm" type="button" onClick={() => setRetryDetail(n => n + 1)}>다시 시도</button>
          </div>
        ) : detailLoading || !detail || detail.item_key !== activeKey ? (
          <div className="magazine-sheet" style={{ textAlign: 'center', color: 'var(--soft)', padding: 48 }}>
            <Activity variant="panel" label="합격 자소서를 읽는 중" />
          </div>
        ) : (
          <article className="magazine-sheet">
            {/* 상단 메타 + 이전/다음 이동 */}
            <div className="style-reader-head">
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 }}>
                <div className="style-reader-meta-row">
                  <span className="style-pill is-accent">{detail.role_group}</span>
                  <span className="style-pill">{formatYearSeason(detail.pass_year, detail.season)}</span>
                  {detail.qtypes.map((qt) => (
                    <span key={qt} className="style-pill">
                      {qt}
                    </span>
                  ))}
                  <span className="style-reader-submeta">
                    {searchCount && readerCount !== undefined
                      ? searchCountLabel(readerCount, searchCount.search_count_rule) : `${detail.meta.chars}자`}
                    {' · '}{detail.meta.para_count}문단 · 문장 중앙 {detail.meta.sent_len_med}자 · {detail.meta.open_cat} → {detail.meta.end_cat}
                  </span>
                </div>
                <h2 className="display-title" style={{ margin: 0, fontSize: 19, lineHeight: 1.35 }}>
                  {detail.company}{' '}
                  {detail.role && (
                    <span style={{ fontWeight: 400, color: 'var(--soft)', fontSize: 15 }}>· {detail.role}</span>
                  )}
                </h2>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0 }}>
                <button type="button" className="btn style-btn-sm" onClick={() => void moveItem(-1)} title="이전 글 (←)">
                  <ChevronLeft size={13} aria-hidden="true" /> 이전
                </button>
                <button type="button" className="btn style-btn-sm" onClick={() => void moveItem(1)} title="다음 글 (→)">
                  다음 <ChevronRight size={13} aria-hidden="true" />
                </button>
              </div>
            </div>

            {/* 문항 제목 */}
            {detail.question && (
              <div className="style-question-box">
                <strong>문항:</strong> {detail.question}
              </div>
            )}

            {/* 문장 표시 브러시 선택 */}
            <div className="style-brush-box">
              <div className="style-brush-head">
                <span className="style-brush-title">
                  <Highlighter size={14} style={{ color: 'var(--accent)' }} aria-hidden="true" />
                  잘 쓰인 구간 표시 (태그를 고른 뒤 아래 문장을 누르세요)
                </span>
                <span className="style-kbd-hint">
                  자판으로도 돼요: Tab 이동 · Enter/Space 표시 · ←/→ 글 이동
                </span>
              </div>
              <div className="style-brush-chips" role="group" aria-label="문장 표시 태그">
                {detail.highlight_tags.map((tg) => {
                  const selected = activeTag === tg.id;
                  const isBad = tg.polarity === 'bad';
                  return (
                    <button
                      key={tg.id}
                      type="button"
                      aria-pressed={selected}
                      className={`style-brush-chip ${selected ? (isBad ? 'is-selected-bad' : 'is-selected-good') : ''}`}
                      onClick={() => setActiveTag(tg.id)}
                    >
                      {isBad ? '피할 점 · ' : '좋음 · '}
                      {tg.label}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* 본문 (문장마다 키보드 접근 가능: L-016) */}
            <div className="style-prose">
              {detail.has_subtitle && detail.subtitle && (
                <div style={{ fontWeight: 700, fontSize: 16, color: 'var(--ink)' }}>{detail.subtitle}</div>
              )}
              {detail.paragraphs.map((para) => (
                <p key={para.para_idx} style={{ margin: 0 }}>
                  {para.sentences.map((s) => {
                    const hl = detail.highlights.find((h) => h.sent_idx === s.idx);
                    const cls = hl
                      ? `style-sent-btn ${hl.polarity === 'bad' ? 'is-bad' : 'is-good'}`
                      : 'style-sent-btn';
                    return (
                      <span
                        key={s.idx}
                        role="button"
                        tabIndex={0}
                        aria-pressed={Boolean(hl)}
                        aria-label={
                          hl
                            ? `문장 ${s.idx + 1} (${hl.label} 표시됨, 누르면 해제): ${s.text}`
                            : `문장 ${s.idx + 1} (누르면 선택한 태그로 표시): ${s.text}`
                        }
                        className={cls}
                        onClick={() => toggleSentenceHighlight(s.idx)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            toggleSentenceHighlight(s.idx);
                          }
                        }}
                        title={hl ? `${hl.label} (누르거나 Enter로 해제)` : '누르거나 Enter로 선택한 태그 표시'}
                      >
                        {s.text}
                        {hl && (
                          <span className={`style-sent-tag ${hl.polarity === 'bad' ? 'is-bad' : 'is-good'}`}>
                            {hl.label}
                          </span>
                        )}{' '}
                      </span>
                    );
                  })}
                </p>
              ))}
            </div>

            {/* 표시한 구간 요약 */}
            {detail.highlights.length > 0 && (
              <div className="style-hl-summary">
                <span style={{ fontSize: 12.5, fontWeight: 700, color: 'var(--ink)' }}>
                  이 글에서 표시한 구간 ({detail.highlights.length}개)
                </span>
                {detail.highlights.map((h) => {
                  const s = detail.sentences.find((x) => x.idx === h.sent_idx);
                  return (
                    <div key={`${h.sent_idx}-${h.tag}`} className="style-hl-row">
                      <span className="style-hl-text">
                        <span className={`style-pill ${h.polarity === 'bad' ? 'is-bad' : 'is-accent'}`} style={{ marginRight: 6 }}>
                          {h.label}
                        </span>
                        {s?.text || `문장 ${h.sent_idx + 1}`}
                      </span>
                      <button
                        type="button"
                        className="style-icon-sm"
                        onClick={() => void persistReview({ mark: { sent_idx: h.sent_idx, tag: h.tag, on: false } })}
                        aria-label="문장 표시 지우기"
                        title="지우기"
                      >
                        <X size={13} aria-hidden="true" />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}

            {/* L-017: 본문 아래에 한 줄 메모 → 글 전체 평가 순서로 배치 */}
            <div className="style-eval-dock">
              {saving && <Activity label="문체 평가와 메모를 저장하는 중" />}
              <div className="style-memo-box">
                <label htmlFor="rlhf-memo-input" className="style-filter-label">
                  한 줄 메모 (선택 · 내 문체 기준에 바로 반영돼요)
                </label>
                <div className="style-memo-row">
                  <input
                    id="rlhf-memo-input"
                    className="input style-memo-input"
                    placeholder="왜 자연스러웠는지, 또는 왜 어색했는지 짧게 적어 두세요"
                    value={memoDraft}
                    maxLength={300}
                    onChange={(e) => setMemoDraft(e.target.value)}
                    onBlur={() => {
                      if (unsavedMemo() !== undefined) void persistReview({});
                    }}
                    onKeyDown={async (e) => {
                      if (e.nativeEvent.isComposing) return;
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        const ok = await persistReview({ note: memoDraft });
                        if (ok) onNotify('문체 메모를 저장했어요.');
                      }
                    }}
                  />
                  <button
                    type="button"
                    className="btn style-btn-sm"
                    disabled={actionDisabled}
                    onClick={async () => {
                      const ok = await persistReview({ note: memoDraft });
                      if (ok) onNotify('문체 메모를 저장했어요.');
                    }}
                  >
                    메모 저장
                  </button>
                </div>
              </div>

              <div className="style-rating-bar">
                <div className="style-rating-btns" role="group" aria-label="이 글 전체 평가">
                  <button
                    type="button"
                    disabled={actionDisabled}
                    aria-pressed={detail.rating === 'like'}
                    className={`btn style-rate-btn ${detail.rating === 'like' ? 'is-like' : ''}`}
                    onClick={() => void persistReview({ rating: detail.rating === 'like' ? '' : 'like' }, true)}
                    title="단축키 1"
                  >
                    <ThumbsUp size={13} aria-hidden="true" /> 이 문체 닮고 싶다 (1)
                  </button>
                  <button
                    type="button"
                    disabled={actionDisabled}
                    aria-pressed={detail.rating === 'dislike'}
                    className={`btn style-rate-btn ${detail.rating === 'dislike' ? 'is-dislike' : ''}`}
                    onClick={() => void persistReview({ rating: detail.rating === 'dislike' ? '' : 'dislike' }, true)}
                    title="단축키 2"
                  >
                    <ThumbsDown size={13} aria-hidden="true" /> 어색·별로 (2)
                  </button>
                  <button
                    type="button"
                    disabled={actionDisabled}
                    aria-pressed={detail.rating === 'skip'}
                    className={`btn ghost style-rate-btn ${detail.rating === 'skip' ? 'is-skip' : ''}`}
                    onClick={() => void persistReview({ rating: detail.rating === 'skip' ? '' : 'skip' }, true)}
                    title="단축키 3"
                  >
                    <SkipForward size={13} aria-hidden="true" /> 보류 (3)
                  </button>
                </div>

                <label htmlFor="rlhf-auto-advance" className="style-auto-check">
                  <input
                    id="rlhf-auto-advance"
                    type="checkbox"
                    checked={autoAdvance}
                    onChange={(e) => setAutoAdvance(e.target.checked)}
                  />
                  평가 후 자동으로 다음 글
                </label>
              </div>
            </div>

            {/* 로컬 전용 프라이버시 안내 */}
            <div className="style-privacy-note">
              <ShieldCheck size={14} style={{ flexShrink: 0 }} aria-hidden="true" />
              <span>
                이 화면의 합격 글 원문은 이 컴퓨터 안에서만 읽으며, AI에게는 내가 고른 문체 통계·태그·메모만 전달해요.
              </span>
            </div>
          </article>
        )}
      </section>
    </div>
  );
};
