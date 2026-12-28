// 내 경험 화면 조각(SourceGallery). 상태와 처리 함수는 SourcesSpace 가 갖고 있어요
import React from 'react';
import { Plus, Upload } from 'lucide-react';
import type { SourceItem, SourceKind } from '../../types';
import { type SourceSortKey } from '../../utils/sourceSearch';
import { SourceSearchBar } from '../SourceSearchBar';
import { SourceKindCreateDialog } from '../SourceKindCreateDialog';
import { MultiFileImportPanel, type BatchImportItem } from '../MultiFileImportPanel';
import { SourceCardItem } from '../SourceCardItem';
import { Activity } from '../motion/Activity';
import { GALLERY_PAGE_SIZE, KIND_TABS } from './constants';

interface Props {
  listDragActive: boolean;
  listDragDepthRef: React.MutableRefObject<number>;
  setListDragActive: React.Dispatch<React.SetStateAction<boolean>>;
  handleBatchFileImport: (fileList: FileList | File[] | null | undefined) => Promise<void>;
  importFileInputRef: React.RefObject<HTMLInputElement>;
  createButtonRef: React.RefObject<HTMLButtonElement>;
  setShowCreateKindDialog: React.Dispatch<React.SetStateAction<boolean>>;
  batchImportItems: BatchImportItem[];
  openSource: (id: string, focusDetail?: boolean) => Promise<void>;
  openAndSplit: (id: string) => Promise<void>;
  setBatchImportItems: React.Dispatch<React.SetStateAction<BatchImportItem[]>>;
  kindCounts: Record<SourceKind, number>;
  filterKind: SourceKind;
  setFilterKind: React.Dispatch<React.SetStateAction<SourceKind>>;
  setSearchQuery: React.Dispatch<React.SetStateAction<string>>;
  setStatusFilter: React.Dispatch<React.SetStateAction<"all" | "confirmed" | "draft">>;
  searchQuery: string;
  sortBy: SourceSortKey;
  setSortBy: React.Dispatch<React.SetStateAction<SourceSortKey>>;
  statusFilter: "all" | "confirmed" | "draft";
  kindSearched: SourceItem[];
  confirmedCount: number;
  draftCount: number;
  otherKindMatches: { total: number; byKind: { kind: SourceKind; count: number; }[]; };
  filtered: SourceItem[];
  visibleCards: SourceItem[];
  handleOpenCard: (id: string) => void;
  visibleCount: number;
  loadMoreRef: React.RefObject<HTMLDivElement>;
  setVisibleCount: React.Dispatch<React.SetStateAction<number>>;
  showCreateKindDialog: boolean;
  creatingSource: boolean;
  handleCreateNew: (kind: SourceKind) => Promise<void>;
  closeCreateKindDialog: () => void;
}

export const SourceGallery: React.FC<Props> = ({
  listDragActive,
  listDragDepthRef,
  setListDragActive,
  handleBatchFileImport,
  importFileInputRef,
  createButtonRef,
  setShowCreateKindDialog,
  batchImportItems,
  openSource,
  openAndSplit,
  setBatchImportItems,
  kindCounts,
  filterKind,
  setFilterKind,
  setSearchQuery,
  setStatusFilter,
  searchQuery,
  sortBy,
  setSortBy,
  statusFilter,
  kindSearched,
  confirmedCount,
  draftCount,
  otherKindMatches,
  filtered,
  visibleCards,
  handleOpenCard,
  visibleCount,
  loadMoreRef,
  setVisibleCount,
  showCreateKindDialog,
  creatingSource,
  handleCreateNew,
  closeCreateKindDialog,
}) => (
  <>
    <div
      className={`container ${listDragActive ? 'fix4a-drop-active' : ''}`}
      onDragEnter={(e) => {
        e.preventDefault();
        listDragDepthRef.current += 1;
        setListDragActive(true);
      }}
      onDragOver={(e) => {
        e.preventDefault();
      }}
      onDragLeave={(e) => {
        e.preventDefault();
        listDragDepthRef.current = Math.max(0, listDragDepthRef.current - 1);
        if (listDragDepthRef.current === 0) setListDragActive(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        listDragDepthRef.current = 0;
        setListDragActive(false);
        void handleBatchFileImport(e.dataTransfer?.files);
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', flexWrap: 'wrap', gap: 14, paddingBottom: 16, borderBottom: '1.5px solid var(--line)' }}>
        <div>
          <h1 className="display-title" style={{ margin: 0, fontSize: 28 }}>내 경험</h1>
          <p style={{ margin: '5px 0 0', fontSize: 13.5, color: 'var(--mute)' }}>
            직접 해 본 일과 선택한 이유를 기록하세요. 여러 지원서에서 다시 꺼내 쓸 수 있어요.
          </p>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn fix4a-focus-btn"
            onClick={() => importFileInputRef.current?.click()}
          >
            <Upload size={13} aria-hidden="true" /> 기존 파일로 추가
          </button>
          <input
            ref={importFileInputRef}
            type="file"
            multiple
            accept=".pdf,.pptx,.docx,.txt,.md,.markdown,.hwp,.hwpx,.doc,.ppt"
            className="fix3b-sr-only"
            tabIndex={-1}
            aria-hidden="true"
            onChange={(e) => {
              const fl = e.target.files;
              if (fl && fl.length > 0) {
                void handleBatchFileImport(Array.from(fl));
              }
              e.target.value = '';
            }}
          />
          <button
            ref={createButtonRef}
            type="button"
            className="btn solid fix4a-focus-btn"
            disabled={creatingSource}
            aria-busy={creatingSource}
            onClick={() => setShowCreateKindDialog(true)}
          >
            {creatingSource ? (
              <Activity variant="button" label="만드는 중" />
            ) : (
              <>
                <Plus size={13} aria-hidden="true" /> 새 경험 만들기
              </>
            )}
          </button>
        </div>
      </div>

      {listDragActive && (
        <div className="fix4a-drop-banner" role="status">
          <Upload size={15} aria-hidden="true" />
          여기에 파일을 놓으면 파일마다 경험 카드로 추가해요 (AI로 바로 보내지 않아요).
        </div>
      )}

      <MultiFileImportPanel
        items={batchImportItems}
        onOpenSource={(sid) => void openSource(sid)}
        onSplitSource={(sid) => void openAndSplit(sid)}
        onDismiss={() => setBatchImportItems([])}
      />

      {/* 4종 필터 탭 + 가벼운 검색/상태 필터 */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
        <div
          className="seg gallery-kinds"
          role="tablist"
          aria-label="경험 종류"
          onKeyDown={(e) => {
            if (!['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(e.key)) return;
            const buttons = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
            if (!buttons.length) return;
            e.preventDefault();
            const current = buttons.indexOf(e.target as HTMLButtonElement);
            const next =
              e.key === 'Home'
                ? 0
                : e.key === 'End'
                  ? buttons.length - 1
                  : ((current < 0 ? 0 : current) + (e.key === 'ArrowLeft' ? -1 : 1) + buttons.length) % buttons.length;
            buttons[next]?.focus();
          }}
        >
          {KIND_TABS.map((t) => {
            const cnt = kindCounts[t.id] || 0;
            return (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-label={t.label + ' (' + cnt + ')'}
                aria-selected={filterKind === t.id}
                tabIndex={filterKind === t.id ? 0 : -1}
                className={`fix3b-focusable ${filterKind === t.id ? 'active' : ''}`}
                onClick={() => {
                  setFilterKind(t.id);
                  setSearchQuery('');
                  setStatusFilter('all');
                }}
              >
                <span className="gallery-long-label">{t.label} ({cnt})</span>
                <span className="gallery-short-label" aria-hidden="true">
                  {t.id === 'experience' ? '경험' : t.id === 'credential' ? '이력·자격' : t.id === 'perspective' ? '내 생각' : '증빙'} <small>{cnt}</small>
                </span>
              </button>
            );
          })}
        </div>

        <div className="gallery-search-tools" style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <SourceSearchBar
            id="sources-list-search"
            label="경험 찾기"
            value={searchQuery}
            onChange={setSearchQuery}
            placeholder="제목 · 소속 · 내용 · 태그로 찾기"
            style={{ width: 220 }}
          />
          <div className="fix3b-sort-wrap">
            <label htmlFor="sources-sort-select" className="fix3b-sort-label">
              차례
            </label>
            <select
              id="sources-sort-select"
              className="fix3b-sort-select"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SourceSortKey)}
            >
              <option value="updated">최근에 고친 것</option>
              <option value="title">이름순</option>
              <option value="period">기간순</option>
            </select>
          </div>
          <div className="seg" role="group" aria-label="상태 필터">
            <button type="button" className={`fix3b-focusable ${statusFilter === 'all' ? 'active' : ''}`} onClick={() => setStatusFilter('all')}>
              전체 ({kindSearched.length})
            </button>
            <button type="button" className={`fix3b-focusable ${statusFilter === 'confirmed' ? 'active' : ''}`} onClick={() => setStatusFilter('confirmed')}>
              확정됨 ({confirmedCount})
            </button>
            <button type="button" className={`fix3b-focusable ${statusFilter === 'draft' ? 'active' : ''}`} onClick={() => setStatusFilter('draft')}>
              정리 중 ({draftCount})
            </button>
          </div>
        </div>
      </div>

      {otherKindMatches.total > 0 && (
        <div className="fix3b-other-kind-banner" role="status" aria-live="polite">
          <span>
            다른 종류에서 <strong>{otherKindMatches.total}개</strong> 찾았어요. 누르면 그 갈래로 바로 이동해요.
          </span>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {otherKindMatches.byKind.map((m) => {
              const tab = KIND_TABS.find((t) => t.id === m.kind);
              return (
                <button
                  key={m.kind}
                  type="button"
                  className="fix3b-other-kind-btn"
                  onClick={() => {
                    setFilterKind(m.kind);
                    setStatusFilter('all');
                  }}
                >
                  {tab?.label || m.kind} ({m.count}) 보기 →
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* 잡지형 경험 카드 갤러리 (L-048 + L-081 점진 렌더링) */}
      {filtered.length === 0 ? (
        <div className="fix4a-empty-dropzone">
          <div style={{ fontSize: 14, fontWeight: 600, color: 'var(--ink)' }}>
            {searchQuery || statusFilter !== 'all'
              ? '조건에 맞는 경험이 없어요. 검색어나 상태 필터를 초기화해 보세요.'
              : KIND_TABS.find((t) => t.id === filterKind)?.emptyHint}
          </div>
          {searchQuery || statusFilter !== 'all' ? (
            <button type="button" className="btn fix4a-focus-btn" onClick={() => { setSearchQuery(''); setStatusFilter('all'); }}>
              필터 초기화
            </button>
          ) : (
            <p className="fix4a-empty-dropzone-sub">
              오른쪽 위 <strong>‘새 경험 만들기’</strong>를 눌러 종류를 골라 시작하거나, 예전 자소서·문서 파일 여러 개를 이 화면에 바로 끌어 놓아 한 번에 가져올 수 있어요.
            </p>
          )}
        </div>
      ) : (
        <>
          <div className="source-grid">
            {visibleCards.map((s) => (
              <SourceCardItem key={s.id} source={s} onOpen={handleOpenCard} />
            ))}
          </div>
          {visibleCount < filtered.length && (
            <div
              ref={loadMoreRef}
              style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 10, paddingTop: 6 }}
            >
              <button
                type="button"
                className="btn fix4a-focus-btn"
                onClick={() => setVisibleCount((n) => Math.min(filtered.length, n + GALLERY_PAGE_SIZE))}
              >
                경험 더 보기 ({visibleCards.length}/{filtered.length}개 표시 중)
              </button>
            </div>
          )}
        </>
      )}

      <SourceKindCreateDialog
        open={showCreateKindDialog}
        defaultKind={filterKind}
        busy={creatingSource}
        onSelect={(k) => void handleCreateNew(k)}
        onClose={closeCreateKindDialog}
      />
    </div>
  </>
);
