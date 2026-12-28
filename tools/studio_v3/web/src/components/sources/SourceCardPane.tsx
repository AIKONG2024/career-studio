// 내 경험 화면 조각(SourceCardPane). 상태와 처리 함수는 SourcesSpace 가 갖고 있어요
import React, { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, ChevronRight, FileText, RotateCcw, Sparkles, Upload, X } from 'lucide-react';
import { api } from '../../api';
import type { ChatMessage, SourceItem, SourceKind } from '../../types';
import type { NumberCheckReport, PendingProposalItem, SourceSuggestionItem, SplitNoteData } from '../../types_proposals';
import { isImeComposing } from '../../utils/chatInputGuard';
import type { NumberEdit, NumberSaved } from '../../utils/numberRows';
import { formatSaveError, type SaveStatus } from '../../utils/saveGuard';
import { Activity } from '../motion/Activity';
import { LiveBlockEditor } from '../LiveMorphText';
import { SourceNumbersSection } from '../SourceNumbersSection';
import { NumberCheckBadge } from '../NumberCheckBadge';
import { ConflictBanner } from '../ConflictBanner';
import { ProposalUndoBanner } from '../ProposalUndoBanner';
import { SourcePendingProposals } from '../SourcePendingProposals';
import { SourceMetaFields } from '../SourceMetaFields';
import { ALL_BLOCK_LABELS, KIND_TABS, SPLIT_ASK, SPLIT_MIN, TIDY_ASK } from './constants';
import { SplitDrafts } from './SplitDrafts';
import { mergePendingPatch } from './pure';

interface Props {
  saveState: SaveStatus;
  retryPendingSourceSave: (silent?: boolean) => Promise<boolean>;
  showSourceConflict: (sourceId: string, current: SourceItem) => void;
  sourcePendingCards: PendingProposalItem[];
  splitDrafts: PendingProposalItem[];
  splitNotes: SplitNoteData[];
  /** 나누기에 이어 할 일. 이미 부탁한 것은 빠져 있다 */
  splitFollowUps: SourceSuggestionItem[];
  onRunSuggestion: (prompt: string) => void;
  firstMessageId?: string;
  activeSource: SourceItem;
  onNotify: (msg: string, isErr?: boolean | undefined) => void;
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  dropPending: (proposalId?: string) => void;
  refreshPendingProposals: (sid: string) => Promise<unknown>;
  sourceUpdatedAtRef: React.MutableRefObject<Record<string, string>>;
  noteSaved: (record: { id: string; updated_at: string; numbers?: SourceItem['numbers'] }) => void;
  acceptSaved: (saved: SourceItem) => boolean;
  acceptFiles: (saved: SourceItem) => boolean;
  saveNumbers: (edit: NumberEdit) => Promise<NumberSaved>;
  changeTags: (change: (tags: string[]) => string[]) => void;
  setActiveSource: React.Dispatch<React.SetStateAction<SourceItem | null>>;
  activeSourceRef: React.MutableRefObject<SourceItem | null>;
  setConfirmEmptyAlert: React.Dispatch<React.SetStateAction<string>>;
  triggerBlockMorph: (changedKeys: string[]) => void;
  onRefresh: (saved?: SourceItem) => Promise<void>;
  sourceConflict: { sourceId: string; current: SourceItem; } | null;
  resolvingConflict?: boolean;
  formatSourceForCopy: (s: SourceItem | null) => string;
  handleLoadServerSource: () => void;
  handleOverwriteSourceWithMine: () => Promise<void>;
  sourceNumberCheck: NumberCheckReport | null;
  handleKindChange: (nextKind: SourceKind) => Promise<void>;
  handleMetaFocus: (field: "title" | "org" | "period") => void;
  handleMetaDraft: (field: "title" | "org" | "period", val: string) => void;
  handleMetaCommit: (field: "title" | "org" | "period", val: string, keepFocus?: boolean | undefined) => void;
  activeSourceIdRef: React.MutableRefObject<string | null>;
  rawTextValue: string;
  streaming: boolean;
  preparingChat?: boolean;
  approvalWaiting?: boolean;
  /** 이 원문을 지금 카드로 나누는 중 */
  splitting?: boolean;
  setMobilePane: React.Dispatch<React.SetStateAction<"chat" | "card">>;
  sendChatMessage: (overrideMsg?: string | undefined, split?: boolean | undefined) => Promise<void>;
  morphKeys: Record<string, number>;
  flashKeys: Record<string, boolean>;
  dirtyBlockDraftsRef: React.MutableRefObject<Record<string, string>>;
  updateDraftSaveState: () => void;
  bumpFieldSeq: (key: string) => void;
  updateActiveField: (patch: Partial<SourceItem>, opts?: { silent?: boolean | undefined; forceExpectedUpdatedAt?: string | undefined; } | undefined) => Promise<boolean>;
  experienceTopSpecs: { key: string; label: string; hint: string; multiline?: boolean | undefined; }[];
  experienceResultSpec: { key: string; label: string; hint: string; multiline?: boolean | undefined; } | null | undefined;
  combinedResultQual: string;
  candidateNumbers: string[];
  handleQuickAddCandidateNumber: (tok: string) => Promise<void>;
  experienceBottomSpecs: { key: string; label: string; hint: string; multiline?: boolean | undefined; }[];
  preservedEntries: [string, string][];
  showPreservedBlocks: boolean;
  setShowPreservedBlocks: React.Dispatch<React.SetStateAction<boolean>>;
  tagDraft: string;
  setTagDraft: React.Dispatch<React.SetStateAction<string>>;
  attDragActive: boolean;
  attDragDepthRef: React.MutableRefObject<number>;
  setAttDragActive: React.Dispatch<React.SetStateAction<boolean>>;
  handleDetailAttachmentsUpload: (fileList: FileList | File[] | null | undefined) => Promise<void>;
  uploadingAttName: string | null;
  attFileInputRef: React.RefObject<HTMLInputElement>;
  attExtractWarning: string;
  setAttExtractWarning: React.Dispatch<React.SetStateAction<string>>;
  confirmEmptyAlert: string;
  focusedFieldRef: React.MutableRefObject<"title" | "org" | "period" | null>;
  hasAnyContentForConfirm: boolean;
  collectUnsavedPatch: () => Partial<SourceItem> | null;
  dirtyMetaFieldsRef: React.MutableRefObject<Map<"title" | "org" | "period", string>>;
}

export const SourceCardPane: React.FC<Props> = ({
  saveState,
  retryPendingSourceSave,
  showSourceConflict,
  sourcePendingCards,
  splitDrafts,
  splitNotes,
  splitFollowUps,
  onRunSuggestion,
  firstMessageId,
  activeSource,
  onNotify,
  setMessages,
  dropPending,
  refreshPendingProposals,
  sourceUpdatedAtRef,
  noteSaved,
  acceptSaved,
  acceptFiles,
  saveNumbers,
  changeTags,
  setActiveSource,
  activeSourceRef,
  setConfirmEmptyAlert,
  triggerBlockMorph,
  onRefresh,
  sourceConflict,
  resolvingConflict = false,
  formatSourceForCopy,
  handleLoadServerSource,
  handleOverwriteSourceWithMine,
  sourceNumberCheck,
  handleKindChange,
  handleMetaFocus,
  handleMetaDraft,
  handleMetaCommit,
  activeSourceIdRef,
  rawTextValue,
  streaming,
  preparingChat = false,
  approvalWaiting = false,
  splitting,
  setMobilePane,
  sendChatMessage,
  morphKeys,
  flashKeys,
  dirtyBlockDraftsRef,
  updateDraftSaveState,
  bumpFieldSeq,
  updateActiveField,
  experienceTopSpecs,
  experienceResultSpec,
  combinedResultQual,
  candidateNumbers,
  handleQuickAddCandidateNumber,
  experienceBottomSpecs,
  preservedEntries,
  showPreservedBlocks,
  setShowPreservedBlocks,
  tagDraft,
  setTagDraft,
  attDragActive,
  attDragDepthRef,
  setAttDragActive,
  handleDetailAttachmentsUpload,
  uploadingAttName,
  attFileInputRef,
  attExtractWarning,
  setAttExtractWarning,
  confirmEmptyAlert,
  focusedFieldRef,
  hasAnyContentForConfirm,
  collectUnsavedPatch,
  dirtyMetaFieldsRef,
}) => {
  // 이 카드의 AI 가 답하는 중(SourcesSpace 가 범위별 배경 실행까지 합쳐서 전달한다)
  const answering = streaming || preparingChat;
  const [deletingAttId, setDeletingAttId] = useState<string | null>(null);
  const [togglingStatus, setTogglingStatus] = useState(false);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);
  useEffect(() => {
    setDeletingAttId(null);
    setTogglingStatus(false);
  }, [activeSource.id]);
  const canSplit = splitDrafts.length > 0 || Array.from(rawTextValue.trim()).length >= SPLIT_MIN; // 한 줄짜리 원문은 나눌 것이 없다
  const splitBlocked = splitDrafts.length
    ? `나눈 카드 초안 ${splitDrafts.length}장을 아직 정하지 않았어요. 위에서 받거나 버린 뒤에 다시 나눌 수 있어요.`
    : answering
      ? 'AI가 답하는 중이에요. 끝난 뒤에 나눌 수 있어요.'
      : '';

  const undoBanner = (
    <ProposalUndoBanner
      scopeKey={`source:${activeSource.id}`}
      // 대화를 비우면 돌려놓을 초안도 없어진다
      watchKey={[activeSource.updated_at, ...(activeSource.attachments || []).map((a) => a.id), ...splitDrafts.map((d) => d.proposal_id), firstMessageId].join(':')}
      localDraftKey={JSON.stringify({
        t: activeSource.title,
        o: activeSource.org,
        p: activeSource.period,
        b: activeSource.blocks,
        n: activeSource.numbers,
        g: activeSource.tags,
      })}
      onUndone={async (res) => {
        if (res.result) acceptSaved(res.result);
        dropPending();
        await Promise.all([onRefresh(res.result), refreshPendingProposals(activeSource.id)]); // 만든 카드를 되돌리면 그 초안이 다시 기다린다
      }}
      onNotify={onNotify}
      queueKey={`source:${activeSource.id}`}
      onSaved={noteSaved}
    />
  );

  const renderBlockEditor = (sp: { key: string; label: string; hint: string; multiline?: boolean }, overrideValue?: string) => (
    <LiveBlockEditor
      key={`${activeSource.id}:${sp.key}`}
      label={sp.label}
      hint={sp.hint}
      value={overrideValue !== undefined ? overrideValue : activeSource.blocks[sp.key] || ''}
      morphKey={morphKeys[sp.key] || 0}
      highlighted={Boolean(flashKeys[sp.key])}
      multiline={sp.multiline !== false}
      onDraftChange={(dirty, val) => {
        if (activeSourceRef.current?.id !== activeSource.id) return;
        if (dirty) {
          dirtyBlockDraftsRef.current[sp.key] = val;
          if (confirmEmptyAlert) setConfirmEmptyAlert('');
        } else {
          delete dirtyBlockDraftsRef.current[sp.key];
        }
        updateDraftSaveState();
      }}
      onChange={(nextVal) => {
        if (activeSourceRef.current?.id !== activeSource.id) return; // 이 카드의 글을 다른 카드에 넣지 않는다
        bumpFieldSeq(`block:${sp.key}`);
        delete dirtyBlockDraftsRef.current[sp.key];
        setConfirmEmptyAlert('');
        setActiveSource((prev) => {
          if (!prev) return prev;
          const nextBlocks = { ...prev.blocks, [sp.key]: nextVal };
          if (sp.key === 'result_qual') nextBlocks.result_metric = '';
          const next = { ...prev, blocks: nextBlocks };
          activeSourceRef.current = next;
          return next;
        });
        const blockPatch: Record<string, string> = { [sp.key]: nextVal };
        if (sp.key === 'result_qual') blockPatch.result_metric = '';
        void updateActiveField({ blocks: blockPatch });
      }}
    />
  );

  return (
    <>
      {/* RIGHT: 잡지형 소스 카드 + AI 초안 받기 카드 */}
      <section className="split-right source-card-pane scroll-edge">
        <article className="magazine-sheet">
          {/* 기다리는 초안이 여럿이면 아래로 밀려 보이지 않으므로 맨 위에 둔다. 나눈 초안이 있으면 그 묶음의 제목 바로 아래다 */}
          {splitDrafts.length === 0 && undoBanner}

          <SplitDrafts
            undoBanner={undoBanner}
            key={activeSource.id}
            drafts={splitDrafts}
            notes={splitNotes}
            suggestions={splitFollowUps}
            onRunSuggestion={onRunSuggestion}
            suggestionsOff={answering}
            sourceId={activeSource.id}
            sourceKind={activeSource.kind}
            blockLabels={ALL_BLOCK_LABELS}
            dropPending={dropPending}
            reload={() => Promise.all([onRefresh(), refreshPendingProposals(activeSource.id)])}
            onNotify={onNotify}
          />

          <SourcePendingProposals
            proposals={sourcePendingCards}
            currentSource={activeSource}
            blockLabels={ALL_BLOCK_LABELS}
            onError={(msg) => onNotify(msg, true)}
            guard={{
              prepare: () => retryPendingSourceSave(false),
              version: () => sourceUpdatedAtRef.current[activeSource.id] ?? activeSource.updated_at,
              onConflict: (e) => showSourceConflict(activeSource.id, e.current),
              queueKey: `source:${activeSource.id}`,
              onSaved: noteSaved,
            }}
            onDecided={async (proposalId, action, res) => {
              if (res?.chat?.messages && activeSourceIdRef.current === activeSource.id) setMessages(res.chat.messages);
              dropPending(proposalId);
              if (action === 'discard') {
                onNotify('AI 초안을 버렸어요.');
                return;
              }
              if (res?.result) {
                const prevBlocks = activeSource.blocks || {};
                const nextBlocks = res.result.blocks || {};
                const changed = Object.keys(nextBlocks).filter((k) => (nextBlocks[k] || '') !== (prevBlocks[k] || ''));
                if (acceptSaved(res.result)) {
                  setConfirmEmptyAlert('');
                  triggerBlockMorph(changed);
                }
              }
              await onRefresh(res?.result).catch(() => {});
              onNotify(action === 'edit' ? '고친 대로 경험 카드에 저장했어요.' : 'AI 초안을 경험 카드에 저장했어요.');
            }}
          />

          {sourceConflict && sourceConflict.sourceId === activeSource.id && (
            <ConflictBanner
              serverUpdatedAt={sourceConflict.current.updated_at}
              serverPreview={formatSourceForCopy(sourceConflict.current)}
              getMyTextToCopy={() => formatSourceForCopy(activeSourceRef.current)}
              onLoadServer={handleLoadServerSource}
              onOverwriteMine={handleOverwriteSourceWithMine}
              busy={saveState === 'saving' || resolvingConflict}
            />
          )}

        <NumberCheckBadge report={sourceNumberCheck} />

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 10, paddingBottom: 12, borderBottom: '1.5px solid var(--line)' }}>
            <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 6 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <span className={`pill ${activeSource.status === 'confirmed' ? 'pill-ok' : 'pill-accent'}`} style={{ fontSize: 12 }}>
                  {activeSource.status === 'confirmed' ? '확정됨' : '정리 중'}
                </span>
                <div className="fix4a-kind-select-wrap">
                  <select
                    id="fix4a-source-kind"
                    className="fix4a-kind-select"
                    aria-label="경험 종류"
                    value={activeSource.kind}
                    onChange={(e) => void handleKindChange(e.target.value as SourceKind)}
                  >
                    {KIND_TABS.map((k) => (
                      <option key={k.id} value={k.id}>
                        {k.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <SourceMetaFields
                sourceId={activeSource.id}
                updatedAt={activeSource.updated_at || ''}
                title={activeSource.title}
                org={activeSource.org}
                period={activeSource.period}
                onFocusField={handleMetaFocus}
                onDraftField={handleMetaDraft}
                onCommitField={handleMetaCommit}
              />
            </div>

          </div>

          {/* L-141 · L-009: 기존 파일에서 뽑아 둔 원문('내 말') 칸 + 먼저 '전체 분리 · 정리하기', 한 가지 이야기면 '이 카드만 대화로 정리' */}
          {rawTextValue && (
            <section className="fix4a-raw-card" aria-label="가져온 원문">
              <div className="fix4a-raw-head">
                <span className="fix4a-raw-title">가져온 원문 · 내 말</span>
                <span className="split-raw-buttons">
                  {canSplit && (
                    <button
                      type="button"
                      className="btn sm solid fix4a-focus-btn split-go"
                      disabled={Boolean(splitBlocked)}
                      aria-busy={Boolean(splitting && !approvalWaiting)}
                      aria-describedby="split-raw-hint"
                      onClick={() => void sendChatMessage(SPLIT_ASK, true)}
                    >
                      {splitting && !approvalWaiting ? (
                        <Activity variant="button" label="카드로 나누는 중" />
                      ) : splitting && approvalWaiting ? (
                        <>
                          <Sparkles size={14} aria-hidden="true" /> 승인 기다리는 중
                        </>
                      ) : (
                        <>
                          <Sparkles size={14} aria-hidden="true" /> 전체 분리 · 정리하기
                        </>
                      )}
                    </button>
                  )}
                  <button
                    type="button"
                    className={`btn sm fix4a-focus-btn${canSplit ? '' : ' solid'}`}
                    disabled={answering}
                    onClick={() => {
                      setMobilePane('chat');
                      void sendChatMessage(TIDY_ASK);
                    }}
                  >
                    <Sparkles size={14} aria-hidden="true" /> {canSplit ? '이 카드만 대화로 정리' : '대화로 정리하기'}
                  </button>
                </span>
              </div>
              <p id="split-raw-hint" className="fix4a-raw-hint">
                {!canSplit
                  ? 'AI 초안을 받아도 여기에 쓴 원문은 그대로 남아요.'
                  : splitBlocked ||
                    '원문 전체를 경험, 이력, 관점, 증빙 카드 초안으로 나눠요. 받기 전에는 저장되지 않고 원문도 그대로 남아요.'}
              </p>
              <LiveBlockEditor
                key={`${activeSource.id}:raw_text`}
                label="가져온 원문 · 내 말"
                hint="파일에서 뽑은 원문이에요. 직접 다듬어도 돼요."
                value={activeSource.blocks.raw_text || ''}
                morphKey={morphKeys.raw_text || 0}
                highlighted={Boolean(flashKeys.raw_text)}
                multiline
                collapseThreshold={320}
                onDraftChange={(dirty, val) => {
                  if (activeSourceRef.current?.id !== activeSource.id) return;
                  if (dirty) dirtyBlockDraftsRef.current.raw_text = val;
                  else delete dirtyBlockDraftsRef.current.raw_text;
                  updateDraftSaveState();
                }}
                onChange={(nextVal) => {
                  if (activeSourceRef.current?.id !== activeSource.id) return;
                  bumpFieldSeq('block:raw_text');
                  delete dirtyBlockDraftsRef.current.raw_text;
                  setActiveSource((prev) => {
                    if (!prev) return prev;
                    const next = { ...prev, blocks: { ...prev.blocks, raw_text: nextVal } };
                    activeSourceRef.current = next;
                    return next;
                  });
                  void updateActiveField({ blocks: { raw_text: nextVal } });
                }}
              />
            </section>
          )}

          {/* 실시간 점선 → 실선 모핑 블록들 */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {experienceTopSpecs.map((sp) => renderBlockEditor(sp))}
          </div>

          {/* L-160: 경험 카드에서는 '바뀐 모습(글)' + '숫자와 근거' 표를 한 구역으로 통합. 종류를 바꿔도 적던 숫자가 남게 표는 늘 같은 자리에 그린다 */}
          <section
            className={experienceResultSpec ? 'fix4a-result-group' : undefined}
            aria-label={experienceResultSpec ? '바뀐 모습과 숫자' : undefined}
          >
            {experienceResultSpec && renderBlockEditor(experienceResultSpec, combinedResultQual)}
            <SourceNumbersSection
              key={`numbers:${activeSource.id}`}
              numbers={activeSource.numbers || []}
              candidateNumbers={experienceResultSpec ? candidateNumbers : undefined}
              onQuickAddNumber={experienceResultSpec ? handleQuickAddCandidateNumber : undefined}
              onChange={saveNumbers}
            />
          </section>

          {experienceBottomSpecs.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {experienceBottomSpecs.map((sp) => renderBlockEditor(sp))}
            </div>
          )}

          {/* L-142: 종류를 바꿨을 때 이전 종류에서 적어 둔 글 보존 확인 영역 */}
          {preservedEntries.length > 0 && (
            <section className="fix4a-preserved-blocks" aria-label="다른 종류일 때 적어 둔 글">
              <button
                type="button"
                className="fix4a-preserved-toggle"
                aria-expanded={showPreservedBlocks}
                onClick={() => setShowPreservedBlocks((v) => !v)}
              >
                {showPreservedBlocks ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
                다른 종류일 때 적어 둔 글 {preservedEntries.length}칸 (지워지지 않고 남아 있어요)
              </button>
              {showPreservedBlocks &&
                preservedEntries.map(([bk, bv]) => (
                  <div key={bk} className="fix4a-preserved-item">
                    <div className="fix4a-preserved-item-label">{ALL_BLOCK_LABELS[bk] || bk}</div>
                    <div>{String(bv)}</div>
                  </div>
                ))}
            </section>
          )}

          {/* 태그 + 증빙 파일 (끌어 놓기 · 진행 표시 · 추출 경고 · 자판 접근성) */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10, paddingTop: 6, borderTop: '1px solid var(--rule)' }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
              {activeSource.tags.map((tg) => (
                <button
                  key={tg}
                  type="button"
                  className="fix4a-tag-btn"
                  title="누르면 태그를 지워요"
                  aria-label={`${tg} 태그 지우기`}
                  onClick={() => changeTags((tags) => tags.filter((x) => x !== tg))}
                >
                  #{tg} <X size={11} aria-hidden="true" />
                </button>
              ))}
              <label htmlFor="fix4a-source-tag-input" className="fix3b-sr-only">
                태그 입력
              </label>
              <input
                id="fix4a-source-tag-input"
                className="input"
                style={{ width: 185, padding: '4px 9px', fontSize: 12, minHeight: 28 }}
                placeholder="+ 태그 입력 후 Enter"
                value={tagDraft}
                onChange={(e) => setTagDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (isImeComposing(e)) return;
                  if (e.key === 'Enter' && tagDraft.trim()) {
                    e.preventDefault();
                    const trimmed = tagDraft.trim();
                    if (!activeSource.tags.includes(trimmed)) changeTags((tags) => [...tags, trimmed]);
                    setTagDraft('');
                  }
                }}
              />
            </div>

            <div
              className={`fix4a-att-zone ${attDragActive ? 'fix4a-drop-active' : ''}`}
              onDragEnter={(e) => {
                e.preventDefault();
                attDragDepthRef.current += 1;
                setAttDragActive(true);
              }}
              onDragOver={(e) => {
                e.preventDefault();
              }}
              onDragLeave={(e) => {
                e.preventDefault();
                attDragDepthRef.current = Math.max(0, attDragDepthRef.current - 1);
                if (attDragDepthRef.current === 0) setAttDragActive(false);
              }}
              onDrop={(e) => {
                e.preventDefault();
                attDragDepthRef.current = 0;
                setAttDragActive(false);
                void handleDetailAttachmentsUpload(e.dataTransfer?.files);
              }}
            >
              <div className="fix4a-att-row">
                {activeSource.attachments.map((att) => (
                  <div key={att.id} className="fix4a-att-chip">
                    {att.is_image ? (
                      <img
                        src={att.url}
                        alt=""
                        style={{ width: 22, height: 22, objectFit: 'cover', border: '1px solid var(--rule)', flexShrink: 0 }}
                      />
                    ) : (
                      <FileText size={13} style={{ color: 'var(--mute)', flexShrink: 0 }} aria-hidden="true" />
                    )}
                    <a
                      href={att.url}
                      target="_blank"
                      rel="noreferrer"
                      className="fix4a-att-link"
                      title={att.name}
                    >
                      {att.name}
                    </a>
                    <button
                      type="button"
                      className="fix4a-att-del"
                      title="첨부 삭제"
                      aria-label={deletingAttId === att.id ? `${att.name} 삭제하는 중` : `${att.name} 삭제`}
                      disabled={deletingAttId === att.id}
                      aria-busy={deletingAttId === att.id}
                      onClick={async () => {
                        if (deletingAttId) return;
                        if (!window.confirm(`'${att.name}' 첨부 파일을 삭제할까요?`)) return;
                        const reqSourceId = activeSource.id;
                        setDeletingAttId(att.id);
                        try {
                          acceptFiles(await api.deleteSourceAttachment(reqSourceId, att.id));
                          await onRefresh();
                          onNotify('첨부 파일을 삭제했어요.');
                        } catch (e: any) {
                          onNotify(formatSaveError(e, '첨부 파일을 삭제하지 못했어요.'), true);
                        } finally {
                          if (mountedRef.current && activeSourceIdRef.current === reqSourceId) {
                            setDeletingAttId((prev) => (prev === att.id ? null : prev));
                          }
                        }
                      }}
                    >
                      {deletingAttId === att.id ? <Activity variant="icon" label="" /> : <X size={13} aria-hidden="true" />}
                    </button>
                  </div>
                ))}
                <button
                  type="button"
                  className="btn sm fix4a-focus-btn"
                  style={{ minHeight: 28 }}
                  disabled={Boolean(uploadingAttName)}
                  aria-busy={Boolean(uploadingAttName)}
                  onClick={() => attFileInputRef.current?.click()}
                >
                  {uploadingAttName ? (
                    <Activity variant="button" label={`'${uploadingAttName}' 올리는 중`} />
                  ) : (
                    <>
                      <Upload size={12} aria-hidden="true" /> 증빙 이미지·파일 첨부
                    </>
                  )}
                </button>
                <input
                  ref={attFileInputRef}
                  type="file"
                  multiple
                  className="fix3b-sr-only"
                  tabIndex={-1}
                  aria-hidden="true"
                  onChange={(e) => {
                    const fl = e.target.files;
                    if (fl && fl.length > 0) {
                      void handleDetailAttachmentsUpload(Array.from(fl));
                    }
                    e.target.value = '';
                  }}
                />
                {attDragActive && <span role="status">여기에 놓으면 바로 첨부돼요.</span>}
              </div>

              {attExtractWarning && (
                <div className="fix4a-att-warning" role="status">
                  <span>{attExtractWarning}</span>
                  <button
                    type="button"
                    className="fix4a-att-del"
                    aria-label="안내 닫기"
                    onClick={() => setAttExtractWarning('')}
                  >
                    <X size={13} aria-hidden="true" />
                  </button>
                </div>
              )}
            </div>
          </div>

          {/* L-143: 자동 저장과 확정 표시를 분리 */}
          <div className="fix4a-confirm-bar">
            {confirmEmptyAlert && (
              <div className="fix4a-confirm-alert" role="alert">
                {confirmEmptyAlert}
              </div>
            )}
            <div className="fix4a-confirm-row">
              <button
                type="button"
                className={`btn fix4a-focus-btn ${activeSource.status === 'confirmed' ? '' : 'solid'}`}
                style={{ minHeight: 34 }}
                disabled={togglingStatus}
                aria-busy={togglingStatus}
                onClick={async () => {
                  if (togglingStatus) return;
                  (document.activeElement as HTMLElement | null)?.blur?.();
                  focusedFieldRef.current = null;
                  const cur = activeSourceRef.current || activeSource;
                  const reqSourceId = cur.id;
                  const nextSt = cur.status === 'confirmed' ? 'draft' : 'confirmed';
                  if (nextSt === 'confirmed' && !hasAnyContentForConfirm) {
                    const msg = '비어 있는 카드는 아직 확정으로 표시할 수 없어요. 한 칸 이상 내용을 채운 뒤에 다시 눌러 주세요.';
                    setConfirmEmptyAlert(msg);
                    onNotify(msg, true);
                    return;
                  }
                  setConfirmEmptyAlert('');
                  setTogglingStatus(true);
                  try {
                    const unsaved = collectUnsavedPatch();
                    dirtyMetaFieldsRef.current.clear();
                    dirtyBlockDraftsRef.current = {};
                    bumpFieldSeq('status');
                    const combined: Partial<SourceItem> = mergePendingPatch(unsaved, { status: nextSt });
                    const ok = await updateActiveField(combined);
                    if (ok) {
                      onNotify(
                        nextSt === 'confirmed'
                          ? `'${activeSourceRef.current?.title || cur.title}' 카드를 확정으로 표시했어요.`
                          : '정리 중 상태로 되돌렸어요.'
                      );
                    }
                  } finally {
                    if (mountedRef.current && activeSourceIdRef.current === reqSourceId) {
                      setTogglingStatus(false);
                    }
                  }
                }}
              >
                {togglingStatus ? (
                  <Activity variant="button" label={activeSource.status === 'confirmed' ? '되돌리는 중' : '확정 표시 중'} />
                ) : activeSource.status === 'confirmed' ? (
                  <>
                    <RotateCcw size={13} aria-hidden="true" /> 정리 중으로 되돌리기
                  </>
                ) : (
                  <>
                    <Check size={13} aria-hidden="true" /> 확정으로 표시
                  </>
                )}
              </button>
            </div>
          </div>
        </article>
      </section>
    </>
  );
};
