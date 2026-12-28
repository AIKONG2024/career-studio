// 서류 쓰는 방의 화면 조각(ResumePane). 상태와 처리 함수는 TargetWriteView 가 갖고 있어요
import { ReaderCheck } from '../../focus/ReaderCheck';
import React, { useRef } from 'react';
import { ProposalArrivalDock } from '../../ProposalArrivalDock';
import { ProposalCard, type AcceptGuard } from '../../ProposalCard';
import { NumberCheckBadge } from '../../NumberCheckBadge';
import { MissingNameBanner } from '../../MissingNameBanner';
import { ExportProgressBanner } from '../../ExportProgressBanner';
import { DocResetUndoBanner } from '../../DocResetUndoBanner';
import { ProposalUndoBanner } from '../../ProposalUndoBanner';
import * as Icon from 'lucide-react';
import { OverlapChecker } from '../../OverlapChecker';
import { KoreanReview } from '../../desk/KoreanReview';
import type { ChatMessage, OutputItem, SourceItem, TargetItem } from '../../../types';
import type { NumberCheckReport, PendingProposalItem } from '../../../types_proposals';
import { type ResetDocScope } from '../../../api_docs';
import { type DocTab } from '../../write/constants';
import type { UndoInfo } from '../types';
import type { ExportBannerState } from '../../ExportProgressBanner';
import { isImeComposing } from '../../../utils/chatInputGuard';
import {
  type ResolvedResumeRows,
  type ResumeExcludedRow,
  type ResumeExperienceRow,
  cleanBulletsForBlur,
  getHiddenAutoSkills,
  prepareRestoreResumeSource,
  reorderResumeSourceOrder,
} from '../../../utils/resumeRows';
import './ResumePaper.css';

const RESUME_SKILL_DRAFT_KEY = 'jaso_v3_resume_skill_drafts';
const MAX_SKILL_DRAFT_SCOPES = 32;
const memSkillDrafts = new Map<string, { text: string; updatedAt: number }>();

function readSkillDraftSession(): Record<string, { text: string; updatedAt: number }> {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return {};
    const raw = window.sessionStorage.getItem(RESUME_SKILL_DRAFT_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object') return {};
    const out: Record<string, { text: string; updatedAt: number }> = {};
    for (const [k, v] of Object.entries(parsed)) {
      if (v && typeof v === 'object' && typeof (v as any).text === 'string') {
        out[k] = { text: (v as any).text, updatedAt: Number((v as any).updatedAt) || 0 };
      }
    }
    return out;
  } catch {
    return {};
  }
}

function writeSkillDraftSession(mapObj: Record<string, { text: string; updatedAt: number }>): void {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return;
    const entries = Object.entries(mapObj).sort((a, b) => b[1].updatedAt - a[1].updatedAt).slice(0, MAX_SKILL_DRAFT_SCOPES);
    if (entries.length === 0) {
      window.sessionStorage.removeItem(RESUME_SKILL_DRAFT_KEY);
    } else {
      window.sessionStorage.setItem(RESUME_SKILL_DRAFT_KEY, JSON.stringify(Object.fromEntries(entries)));
    }
  } catch {
    // 저장소 한도·차단 오류 시 메모리 보관분을 유지한다
  }
}

/** 이력서 문서(target:id:outputId)별 미확정 역량 입력을 읽어 다른 문서와 섞이지 않게 한다. */
export function getResumeSkillDraft(scopeKey: string): string {
  if (!scopeKey) return '';
  const inMem = memSkillDrafts.get(scopeKey);
  if (inMem !== undefined) return inMem.text;
  const all = readSkillDraftSession();
  const found = all[scopeKey];
  if (found) {
    memSkillDrafts.set(scopeKey, found);
    return found.text;
  }
  return '';
}

/** 직접 추가 전까지 역량 초안을 해당 이력서 범위로만 보관한다. */
export function saveResumeSkillDraft(scopeKey: string, text: string): void {
  if (!scopeKey) return;
  if (!text) {
    clearResumeSkillDraft(scopeKey);
    return;
  }
  const entry = { text, updatedAt: Date.now() };
  memSkillDrafts.set(scopeKey, entry);
  const all = readSkillDraftSession();
  all[scopeKey] = entry;
  writeSkillDraftSession(all);
}

export function clearResumeSkillDraft(scopeKey: string): void {
  if (!scopeKey) return;
  memSkillDrafts.delete(scopeKey);
  const all = readSkillDraftSession();
  if (scopeKey in all) {
    delete all[scopeKey];
    writeSkillDraftSession(all);
  }
}

export function clearAllResumeSkillDrafts(): void {
  memSkillDrafts.clear();
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      window.sessionStorage.removeItem(RESUME_SKILL_DRAFT_KEY);
    }
  } catch {
    // ignore
  }
}

/** 사용자가 직접 추가를 눌렀을 때만 역량 목록에 새 항목을 더한다(중복 제외). */
export function mergeResumeSkill(existing: readonly string[], rawInput: string): { next: string[]; added: boolean; value: string } {
  const value = rawInput.trim();
  if (!value) return { next: [...existing], added: false, value: '' };
  if (existing.includes(value)) return { next: [...existing], added: false, value };
  return { next: [...existing, value], added: true, value };
}

interface Props {
  focusPanel: React.ReactNode;
  onPickExperience: () => void;
  docTab: DocTab;
  resumeOut: OutputItem | null;
  pendingProposals: PendingProposalItem[];
  splitRightRef: React.RefObject<HTMLElement>;
  resumeProposalAnchorRef: React.RefObject<HTMLDivElement>;
  target: TargetItem;
  sources: SourceItem[];
  onNotify: (msg: string, isErr?: boolean | undefined) => void;
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
  setPendingProposals: React.Dispatch<React.SetStateAction<PendingProposalItem[]>>;
  setResetUndo: React.Dispatch<React.SetStateAction<Record<ResetDocScope, UndoInfo | null>>>;
  onReload: () => Promise<void>;
  docNumberCheck: NumberCheckReport | null;
  profile: { name: string; role: string; contact: string; link: string; };
  exportBanner: ExportBannerState;
  dismissExportBanner: () => void;
  resetUndo: Record<ResetDocScope, UndoInfo | null>;
  resetBusy: boolean;
  handleUndoDocReset: (scope: ResetDocScope) => Promise<void>;
  resHeadline: string;
  resSummary: string;
  resSkills: string[];
  resBullets: Record<string, string[]>;
  resumeDirtyRef: React.MutableRefObject<boolean>;
  resumeDirtyFieldsRef: React.MutableRefObject<Set<"headline" | "summary" | "skills" | "bullets">>;
  outputUpdatedAtRef: React.MutableRefObject<Record<string, string>>;
  resumeFocusedFieldRef: React.MutableRefObject<"headline" | "summary" | "bullets" | null>;
  setResHeadline: React.Dispatch<React.SetStateAction<string>>;
  resHeadlineRef: React.MutableRefObject<string>;
  scheduleResumeSave: () => void;
  saveResumeContent: (patch?: Record<string, any>, opts?: { silent?: boolean | undefined; } | undefined) => Promise<boolean>;
  setResSummary: React.Dispatch<React.SetStateAction<string>>;
  resSummaryRef: React.MutableRefObject<string>;
  setResSkills: React.Dispatch<React.SetStateAction<string[]>>;
  resSkillsRef: React.MutableRefObject<string[]>;
  newSkillDraft: string;
  setNewSkillDraft: React.Dispatch<React.SetStateAction<string>>;
  resolvedResumeSources: ResolvedResumeRows;
  openDocumentImport: (scope: ResetDocScope) => Promise<void>;
  setResSourceOrder: React.Dispatch<React.SetStateAction<string[]>>;
  resSourceOrderRef: React.MutableRefObject<string[]>;
  resExcludedIdsRef: React.MutableRefObject<string[]>;
  setResExcludedIds: React.Dispatch<React.SetStateAction<string[]>>;
  resBulletsRef: React.MutableRefObject<Record<string, string[]>>;
  setResBullets: React.Dispatch<React.SetStateAction<Record<string, string[]>>>;
  handleScopedDocReset: (scope: ResetDocScope) => Promise<void>;
  credentials: SourceItem[];
  setShowCreds: React.Dispatch<React.SetStateAction<boolean>>;
  showCreds: boolean;
  resumeOverlapText: string;
  resumeSavedOverlapText: string;
  cardGuard: (out: OutputItem | null) => AcceptGuard | undefined;
}

const SKILLS_AT_ONCE = 18;
const ROWS_ALL_OPEN = 6;
const ROWS_OPEN_WHEN_LONG = 3;

interface PaperFieldProps extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  value: string;
  /** 줄마다 글머리 점을 찍는다. 점은 화면에만 있고 저장하는 글에는 들어가지 않는다 */
  dots?: boolean;
}

/** 종이에 바로 쓰는 칸. 뒤에 깐 같은 글이 높이를 정해, 폭이 바뀌어도 글이 잘리지 않는다. */
function PaperField({ value, dots = false, className = '', placeholder, ...rest }: PaperFieldProps) {
  const shown = value || placeholder || '';
  const lines = dots && value ? value.split('\n') : [shown];
  return (
    <div className={`rp-field ${className}${dots ? ' has-dots' : ''}`}>
      <div className="rp-mirror" aria-hidden="true">
        {lines.map((line, i) => (
          <div key={i} className={line.trim() ? 'rp-line' : 'rp-line is-blank'}>{line}{'\u200b'}</div>
        ))}
      </div>
      <textarea rows={1} value={value} placeholder={placeholder} {...rest} />
    </div>
  );
}

/** 글의 방향과 예시. 빈 이력서에서는 펼쳐 두고, 쓴 글이 있으면 찾을 때만 연다. */
function PaperPrep({ startOpen, boxRef, open, setOpen, children }: {
  startOpen: boolean;
  boxRef: React.RefObject<HTMLDivElement>;
  open: boolean | null;
  setOpen: (next: boolean) => void;
  children: React.ReactNode;
}) {
  // 첫 글자를 치는 순간 접히면 종이가 밀린다. 처음 연 상태를 사용자가 바꿀 때까지 지킨다.
  const [initial] = React.useState(startOpen);
  const shown = open ?? initial;
  return (
    <section className={`rp-prep${shown ? ' is-open' : ''}`} aria-label="글의 방향과 예시">
      <button type="button" className="rp-prep-toggle" aria-expanded={shown} aria-controls="rp-prep-body"
        onClick={() => setOpen(!shown)}>
        <Icon.Compass size={18} aria-hidden="true" />
        <span>경험 고르기 · 예시</span>
        <Icon.ChevronDown size={18} className="rp-chevron" aria-hidden="true" />
      </button>
      <div id="rp-prep-body" ref={boxRef} className="rp-prep-body" hidden={!shown}>{children}</div>
    </section>
  );
}

function rowNotice(row: ResumeExperienceRow): string {
  if (row.bulletOrigin === 'legacy_unavailable') {
    return '예전 방식으로 저장된 경험이에요. 공개할 수 있는 문장만 PDF·Word에 실리며, 여기에 직접 적으면 적은 내용이 저장돼요.';
  }
  if (!row.willPrint) {
    return row.hasExportFilteredBullets
      ? '비공개·확인 전 수치나 메모만 남아 있어 지금 상태로는 PDF·Word에 실리지 않아요.'
      : '비어 있는 동안은 PDF에 실리지 않아요.';
  }
  return row.hasExportFilteredBullets ? '비공개·확인 전 수치나 메모가 든 줄은 PDF·Word 출력에서 빠져요.' : '';
}

interface PaperExperiencesProps {
  rows: ResumeExperienceRow[];
  excluded: ResumeExcludedRow[];
  hasRecords: boolean;
  busy: boolean;
  onPick: () => void;
  onImport: () => void;
  onMove: (sourceId: string, steps: number) => void;
  onExclude: (sourceId: string) => void;
  onRestore: (sourceId: string) => void;
  onBulletsFocus: () => void;
  onBulletsChange: (sourceId: string, lines: string[]) => void;
  onBulletsBlur: (sourceId: string) => void;
}

type FocusNext = { id: string; act: 'top' | 'up' | 'down' } | { index: number } | 'heading';

/** 평소에는 글만 보이고, 순서와 넣고 빼기는 ‘순서 · 빼기’를 눌렀을 때 한 줄 목록에서 한다. */
function PaperExperiences({
  rows, excluded, hasRecords, busy, onPick, onImport, onMove, onExclude, onRestore,
  onBulletsFocus, onBulletsChange, onBulletsBlur,
}: PaperExperiencesProps) {
  const [arranging, setArranging] = React.useState(false);
  const [showExcluded, setShowExcluded] = React.useState(false);
  const [toggled, setToggled] = React.useState<Record<string, boolean>>({});
  const [said, setSaid] = React.useState('');
  const headingRef = useRef<HTMLHeadingElement>(null);
  const listRef = useRef<HTMLOListElement>(null);
  const focusNext = useRef<FocusNext | null>(null);
  const start = useRef<{ long: boolean; ids: Set<string> } | null>(null);
  if (!start.current && rows.length > 0) {
    const long = rows.length > ROWS_ALL_OPEN;
    start.current = { long, ids: new Set(rows.slice(0, long ? ROWS_OPEN_WHEN_LONG : rows.length).map((r) => r.source.id)) };
  }
  const isOpen = (id: string) => toggled[id] ?? (!start.current?.long || start.current.ids.has(id));
  const allOpen = rows.every((r) => isOpen(r.source.id));

  // 순서를 바꾸거나 빼면 누르던 단추가 옮겨지거나 사라진다. 키보드 초점을 이어 준다.
  React.useEffect(() => {
    const next = focusNext.current;
    if (!next) return;
    focusNext.current = null;
    if (next === 'heading') {
      headingRef.current?.focus({ preventScroll: true });
      return;
    }
    const items = Array.from(listRef.current?.children || []) as HTMLElement[];
    if ('index' in next) {
      const item = items[Math.min(next.index, items.length - 1)];
      (item?.querySelector<HTMLElement>('[data-act="out"]') || headingRef.current)?.focus({ preventScroll: true });
      return;
    }
    const item = items.find((el) => el.dataset.row === next.id);
    const button = item?.querySelector<HTMLButtonElement>(`[data-act="${next.act}"]:not(:disabled)`)
      || item?.querySelector<HTMLButtonElement>('button:not(:disabled)');
    button?.focus();
  });

  const move = (row: ResumeExperienceRow, at: number, steps: number, act: 'top' | 'up' | 'down') => {
    focusNext.current = { id: row.source.id, act };
    setSaid(`${row.displayTitle}, ${at + steps + 1}번째로 옮겼어요.`);
    onMove(row.source.id, steps);
  };
  const excludedOpen = showExcluded || rows.length === 0;

  return (
    <section className="rp-section rp-experiences" aria-labelledby="rp-experience-title">
      <div className="rp-rail">
        <h3 id="rp-experience-title" ref={headingRef} tabIndex={-1}>경험</h3>
        {rows.length > 0 && (
          <div className="rp-rail-actions">
            <button type="button" className={`rp-text-btn${arranging ? ' is-on' : ''}`} aria-pressed={arranging}
              onClick={() => setArranging((v) => !v)}>
              {arranging ? <Icon.Check size={16} aria-hidden="true" /> : <Icon.ArrowUpDown size={16} aria-hidden="true" />}
              {arranging ? '정리 마치기' : '순서 · 빼기'}
            </button>
            {!arranging && rows.length > ROWS_OPEN_WHEN_LONG && (
              <button type="button" className="rp-text-btn"
                onClick={() => setToggled(Object.fromEntries(rows.map((r) => [r.source.id, !allOpen])))}>
                {allOpen ? <Icon.ChevronsDownUp size={16} aria-hidden="true" /> : <Icon.ChevronsUpDown size={16} aria-hidden="true" />}
                {allOpen ? '모두 접기' : '모두 펼치기'}
              </button>
            )}
          </div>
        )}
      </div>

      <div className="rp-main">
        <p className="rp-sr" aria-live="polite">{said}</p>

        {rows.length === 0 && excluded.length === 0 && (
          <div className="rp-empty">
            <strong>{hasRecords ? '어떤 경험부터 보여 줄까요?' : '첫 경험을 남겨 볼까요?'}</strong>
            <p>{hasRecords ? '고른 경험이 이 자리에 펼쳐지고, 바로 고쳐 쓸 수 있어요.' : '수업, 아르바이트, 프로젝트 무엇이든 좋아요. 기록한 경험을 골라 이력서에 담아요.'}</p>
            <div className="rp-empty-actions">
              <button type="button" className="rp-btn is-primary" onClick={onPick}>
                {hasRecords ? '경험 고르기' : '경험 남기기'} <Icon.ArrowRight size={17} aria-hidden="true" />
              </button>
              <button type="button" className="rp-btn" disabled={busy} onClick={onImport}>다른 지원할 곳에서 가져오기</button>
            </div>
          </div>
        )}
        {rows.length === 0 && excluded.length > 0 && (
          <div className="rp-empty" role="status">
            <strong>모든 경험을 이력서에서 뺐어요.</strong>
            <p>아래에서 ‘다시 넣기’를 누르면 바로 다시 실려요.</p>
          </div>
        )}

        {rows.length > 0 && arranging && (
          <ol className="rp-order" ref={listRef}>
            {rows.map((row, i) => {
              const id = row.source.id;
              return (
                <li key={id} data-row={id}>
                  <span className="rp-order-no" aria-hidden="true">{i + 1}</span>
                  <span className="rp-order-name"><strong>{row.displayTitle}</strong>{row.displayMeta && <span>{row.displayMeta}</span>}</span>
                  <span className="rp-order-acts">
                    <button type="button" data-act="top" disabled={i === 0} title="맨 위로"
                      aria-label={`${row.displayTitle} 경험을 맨 위로 옮기기`} onClick={() => move(row, i, -i, 'top')}>
                      <Icon.ArrowUpToLine size={18} aria-hidden="true" />
                    </button>
                    <button type="button" data-act="up" disabled={i === 0} title="위로"
                      aria-label={`${row.displayTitle} 경험을 위로 옮기기`} onClick={() => move(row, i, -1, 'up')}>
                      <Icon.ArrowUp size={18} aria-hidden="true" />
                    </button>
                    <button type="button" data-act="down" disabled={i === rows.length - 1} title="아래로"
                      aria-label={`${row.displayTitle} 경험을 아래로 옮기기`} onClick={() => move(row, i, 1, 'down')}>
                      <Icon.ArrowDown size={18} aria-hidden="true" />
                    </button>
                    <button type="button" data-act="out" className="rp-out"
                      aria-label={`${row.displayTitle} 경험을 이력서에서 빼기`}
                      onClick={() => { focusNext.current = { index: i }; onExclude(id); }}>빼기</button>
                  </span>
                </li>
              );
            })}
          </ol>
        )}

        {rows.length > 0 && !arranging && (
          <ol className="rp-jobs">
            {rows.map((row) => {
              const id = row.source.id;
              const open = isOpen(id);
              const notice = rowNotice(row);
              const firstLine = row.bullets.find((b) => b.trim());
              return (
                <li key={id} className={open ? 'rp-job is-open' : 'rp-job'}>
                  <h4>
                    <button type="button" aria-expanded={open} aria-controls={`rp-job-${id}`}
                      onClick={() => setToggled((prev) => ({ ...prev, [id]: !open }))}>
                      <span className="rp-job-name">
                        <span className="rp-job-title">{row.displayTitle}{row.isLead && <em>대표</em>}</span>
                        {row.displayMeta && <span className="rp-job-meta">{row.displayMeta}</span>}
                        {!open && <span className="rp-job-peek">{firstLine || '아직 비어 있어요'}</span>}
                      </span>
                      <Icon.ChevronDown size={18} className="rp-chevron" aria-hidden="true" />
                    </button>
                  </h4>
                  <div id={`rp-job-${id}`} hidden={!open}>
                    {open && (
                      <>
                        <label htmlFor={`resume-bullets-${id}`} className="rp-sr">{row.displayTitle} 핵심 성과 (한 줄에 하나씩)</label>
                        <PaperField
                          id={`resume-bullets-${id}`}
                          className="rp-bullets"
                          dots
                          value={row.bullets.join('\n')}
                          aria-describedby={notice ? `rp-note-${id}` : undefined}
                          onFocus={onBulletsFocus}
                          onChange={(e) => onBulletsChange(id, e.target.value.split('\n'))}
                          onBlur={() => onBulletsBlur(id)}
                          placeholder="직접 한 일과 달라진 점을 한 줄에 하나씩 적어 보세요."
                        />
                        {notice && <p id={`rp-note-${id}`} className="rp-note">{notice}</p>}
                      </>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
        )}

        {excluded.length > 0 && (
          <div className="rp-excluded">
            {rows.length > 0 && (
              <button type="button" className="rp-text-btn" aria-expanded={excludedOpen} aria-controls="rp-excluded-list"
                onClick={() => setShowExcluded((v) => !v)}>
                이력서에서 뺀 경험 {excluded.length}개
                <Icon.ChevronDown size={16} className="rp-chevron" aria-hidden="true" />
              </button>
            )}
            <ul id="rp-excluded-list" aria-label="이력서에서 뺀 경험" hidden={!excludedOpen}>
              {excluded.map((row) => (
                <li key={row.source.id}>
                  <span className="rp-order-name"><strong>{row.displayTitle}</strong>{row.displayMeta && <span>{row.displayMeta}</span>}</span>
                  <button type="button" className="rp-btn is-small" aria-label={`${row.displayTitle} 경험을 이력서에 다시 넣기`}
                    onClick={() => {
                      focusNext.current = 'heading';
                      setToggled((prev) => ({ ...prev, [row.source.id]: true }));
                      onRestore(row.source.id);
                    }}>다시 넣기</button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}

export const ResumePane: React.FC<Props> = ({
  focusPanel, onPickExperience,
  resolvedResumeSources: liveRows,
  resumeOverlapText: liveOverlapText,
  resumeSavedOverlapText: savedOverlapText,
  docTab,
  resumeOut,
  pendingProposals,
  splitRightRef,
  resumeProposalAnchorRef,
  target,
  sources,
  onNotify,
  setMessages,
  setPendingProposals,
  setResetUndo,
  onReload,
  docNumberCheck,
  profile,
  exportBanner,
  dismissExportBanner,
  resetUndo,
  resetBusy,
  handleUndoDocReset,
  resHeadline,
  resSummary,
  resSkills,
  resBullets,
  resumeDirtyRef,
  resumeDirtyFieldsRef,
  outputUpdatedAtRef,
  resumeFocusedFieldRef,
  setResHeadline,
  resHeadlineRef,
  scheduleResumeSave,
  saveResumeContent,
  setResSummary,
  resSummaryRef,
  setResSkills,
  resSkillsRef,
  newSkillDraft,
  setNewSkillDraft,
  openDocumentImport,
  setResSourceOrder,
  resSourceOrderRef,
  resExcludedIdsRef,
  setResExcludedIds,
  resBulletsRef,
  setResBullets,
  handleScopedDocReset,
  setShowCreds,
  showCreds,
  cardGuard,
}) => {
  const skillInputRef = useRef<HTMLInputElement>(null);
  const lastSkillCompEndRef = useRef(0);
  const skillListRef = useRef<HTMLUListElement>(null);
  const prepRef = useRef<HTMLDivElement>(null);
  // 문서마다 따로 기억한다. 다른 지원서로 옮기면 그 문서의 처음 상태로 돌아간다.
  const [prepChoice, setPrepChoice] = React.useState<{ id: string; open: boolean } | null>(null);
  const [allSkillsFor, setAllSkillsFor] = React.useState('');
  if (docTab !== 'resume' || !resumeOut) return null;
  const effectiveLeadId = liveRows.active.find(row => row.isLead)?.source.id || '';
  const linkedSourceIds = resumeOut.resume_linked_source_ids ?? target.linked_source_ids ?? [];
  const hiddenAutoSkills = getHiddenAutoSkills(resSkills, resumeOut.content, liveRows.active);

  const commitSkill = (rawValue: string) => {
    const merged = mergeResumeSkill(resSkillsRef.current, rawValue);
    if (!merged.value) return;
    setNewSkillDraft('');
    if (!merged.added) {
      onNotify(`'${merged.value}' 역량은 이미 들어가 있어요.`);
      return;
    }
    setResSkills(merged.next);
    resSkillsRef.current = merged.next;
    if (merged.next.length > SKILLS_AT_ONCE) setAllSkillsFor(resumeOut.id);
    resumeDirtyFieldsRef.current.add('skills');
    void saveResumeContent({ skills: merged.next });
  };

  const removeSkill = (skill: string, index: number) => {
    const next = resSkillsRef.current.filter((x) => x !== skill);
    setResSkills(next);
    resSkillsRef.current = next;
    resumeDirtyFieldsRef.current.add('skills');
    void saveResumeContent({ skills: next });
    // 지운 단추 자리에 있던 초점을 옆 역량으로 잇는다.
    window.requestAnimationFrame(() => {
      const left = skillListRef.current?.querySelectorAll<HTMLButtonElement>('li button');
      left?.[Math.min(index, left.length - 1)]?.focus({ preventScroll: true });
    });
  };

  const moveSource = (sid: string, steps: number) => {
    const excludedIds = liveRows.excluded.map((r) => r.source.id);
    let activeIds = liveRows.active.map((r) => r.source.id);
    const activeSet = new Set(activeIds);
    let order = resSourceOrderRef.current;
    let changed = false;
    let clearLead = false;
    for (let left = Math.abs(steps); left > 0; left -= 1) {
      const moved = reorderResumeSourceOrder({
        currentOrder: order,
        activeIds,
        excludedIds,
        targetId: sid,
        delta: steps < 0 ? -1 : 1,
        leadSourceId: effectiveLeadId,
      });
      if (!moved.changed) break;
      changed = true;
      order = moved.nextOrder;
      clearLead = moved.clearLead;
      activeIds = order.filter((id) => activeSet.has(id));
    }
    if (!changed) return;
    setResSourceOrder(order);
    resSourceOrderRef.current = order;
    // 대표 경험을 아래로 옮겼다면 되살리지 않고 사용자가 정한 새 순서를 존중한다.
    void saveResumeContent({ source_order: order, ...(clearLead ? { lead_source_id: '' } : {}) });
  };

  const openPicker = () => {
    setPrepChoice({ id: resumeOut.id, open: true });
    onPickExperience();
  };

  const hasName = Boolean((profile.name || '').trim());
  // 서버가 붙여 준 제목만 있으면 아직 경험을 고르기 전이다.
  const automaticHeadline = [target.company, target.role, '지원'].filter(Boolean).join(' ');
  const headline = (resHeadline || resumeOut.content?.headline || '').trim();
  const written = Boolean((headline && headline !== automaticHeadline) || resSummary.trim() || resumeOut.content?.summary
    || liveRows.active.some((row) => row.bullets.some((b) => b.trim())));
  const showAllSkills = allSkillsFor === resumeOut.id || resSkills.length <= SKILLS_AT_ONCE;
  const shownSkills = showAllSkills ? resSkills : resSkills.slice(0, SKILLS_AT_ONCE);
  const credentialCounts = new Map<string, number>();
  for (const row of liveRows.credentials) credentialCounts.set(row.category, (credentialCounts.get(row.category) || 0) + 1);

  return (
    <div className="rp-room">
      <ProposalArrivalDock
        proposalIds={pendingProposals.filter((pp) => pp.kind === 'v3-resume-patch').map((pp) => pp.proposal_id)}
        containerRef={splitRightRef}
        anchorRef={resumeProposalAnchorRef}
      />
      <div
        ref={resumeProposalAnchorRef}
        tabIndex={-1}
        className="proposal-anchor-wrap"
        style={{
          display: pendingProposals.some((pp) => pp.kind === 'v3-resume-patch') ? 'flex' : 'none',
          flexDirection: 'column',
          gap: 12,
        }}
      >
        {pendingProposals
          .filter((pp) => pp.kind === 'v3-resume-patch')
          .map((pp) => (
            <ProposalCard
              key={pp.proposal_id}
              proposal={pp}
              currentTarget={target}
              currentOutput={resumeOut}
              sources={sources}
              guard={cardGuard(resumeOut)}
              onError={(msg) => onNotify(msg, true)}
              onDecided={async (action, res) => {
                if (res?.chat?.messages) setMessages(res.chat.messages);
                setPendingProposals((prev) => prev.filter((x) => x.proposal_id !== pp.proposal_id));
                if (action === 'discard') {
                  onNotify('이력서 AI 초안을 버렸어요.');
                  return;
                }
                setResetUndo((prev) => (prev.resume ? { ...prev, resume: null } : prev));
                await onReload();
                onNotify(action === 'edit' ? '고친 대로 맞춤 이력서에 저장했어요.' : 'AI 초안을 맞춤 이력서에 저장했어요.');
              }}
            />
          ))}
      </div>

      <NumberCheckBadge report={docNumberCheck} />
      <ExportProgressBanner
        state={exportBanner}
        onDismiss={dismissExportBanner}
      />

      <DocResetUndoBanner
        docLabel="맞춤 이력서"
        backupId={resetUndo.resume?.backupId || null}
        reason={resetUndo.resume?.reason}
        fromCompany={resetUndo.resume?.fromCompany}
        busy={resetBusy}
        onUndo={() => void handleUndoDocReset('resume')}
      />
      <ProposalUndoBanner
        scopeKey={`target:${target.id}:${resumeOut.id}`}
        watchKey={resumeOut.updated_at || ''}
        localDraftKey={JSON.stringify({ h: resHeadline, s: resSummary, sk: resSkills, b: resBullets })}
        onUndone={async (res) => {
          resumeDirtyRef.current = false;
          resumeDirtyFieldsRef.current.clear();
          if (res.result?.updated_at) outputUpdatedAtRef.current[resumeOut.id] = res.result.updated_at;
          await onReload();
        }}
        onNotify={onNotify}
      />

      <PaperPrep key={resumeOut.id} startOpen={!written} boxRef={prepRef}
        open={prepChoice?.id === resumeOut.id ? prepChoice.open : null}
        setOpen={(open) => setPrepChoice({ id: resumeOut.id, open })}>
        {focusPanel}
      </PaperPrep>

      <article className="rp-sheet" aria-label="맞춤 이력서">
        <div className="rp-page">
          <header className="rp-masthead">
            {hasName ? (
              <div className="rp-person">
                <strong>{profile.name}</strong>
                {(profile.contact || profile.link) ? (
                  <span>
                    {profile.contact && <span>{profile.contact}</span>}
                    {profile.link && <span>{profile.link}</span>}
                  </span>
                ) : <span>연락처와 링크는 설정에서 넣을 수 있어요</span>}
              </div>
            ) : <div className="rp-name-missing"><MissingNameBanner name={profile.name} onNotify={onNotify} /></div>}
            <label htmlFor="resume-headline-input" className="rp-sr">이력서 제목</label>
            <PaperField
              id="resume-headline-input"
              className="rp-headline"
              value={resHeadline}
              onFocus={() => { resumeFocusedFieldRef.current = 'headline'; }}
              onChange={(e) => {
                setResHeadline(e.target.value);
                resHeadlineRef.current = e.target.value;
                resumeDirtyFieldsRef.current.add('headline');
                scheduleResumeSave();
              }}
              onBlur={() => {
                if (resumeFocusedFieldRef.current === 'headline') resumeFocusedFieldRef.current = null;
                if (resumeDirtyRef.current) void saveResumeContent({ headline: resHeadlineRef.current });
              }}
              placeholder="직무와 가장 가까운 경험을 한 줄로 적어 보세요."
            />
          </header>

          <section className="rp-section" aria-labelledby="rp-summary-title">
            <div className="rp-rail"><h3 id="rp-summary-title"><label htmlFor="resume-summary-input">핵심 요약</label></h3></div>
            <div className="rp-main">
              <PaperField
                id="resume-summary-input"
                className="rp-summary"
                value={resSummary}
                onFocus={() => { resumeFocusedFieldRef.current = 'summary'; }}
                onChange={(e) => {
                  setResSummary(e.target.value);
                  resSummaryRef.current = e.target.value;
                  resumeDirtyFieldsRef.current.add('summary');
                  scheduleResumeSave();
                }}
                onBlur={() => {
                  if (resumeFocusedFieldRef.current === 'summary') resumeFocusedFieldRef.current = null;
                  if (resumeDirtyRef.current) void saveResumeContent({ summary: resSummaryRef.current });
                }}
                placeholder={target.application_level === 'experienced' ? '어디까지 책임졌고, 내 판단으로 무엇을 바꿨나요?' : target.application_level === 'entry' ? '수업이나 실습, 프로젝트에서 직접 해결한 일을 중심으로 적어 보세요.' : '제목만으로 알기 어려운 강점과 그 근거를 적어 보세요.'}
              />
              <ReaderCheck kind="resume" heading={resHeadline} text={resSummary} level={target.application_level}
                focus={resumeOut.content?.focus_line}/>
            </div>
          </section>

          <section className="rp-section" aria-labelledby="rp-skill-title">
            <div className="rp-rail"><h3 id="rp-skill-title"><label htmlFor="resume-new-skill-input">역량 · 도구</label></h3></div>
            <div className="rp-main">
              {resSkills.length > 0 && (
                <ul className="rp-skills" ref={skillListRef} aria-label="넣은 역량과 도구">
                  {shownSkills.map((sk, i) => (
                    <li key={sk}>
                      <span>{sk}</span>
                      <button type="button" aria-label={`${sk} 역량 지우기`} title="지우기" onClick={() => removeSkill(sk, i)}>
                        <Icon.X size={15} aria-hidden="true" />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {resSkills.length > SKILLS_AT_ONCE && (
                <button type="button" className="rp-text-btn" aria-expanded={showAllSkills}
                  onClick={() => setAllSkillsFor(showAllSkills ? '' : resumeOut.id)}>
                  {showAllSkills ? '역량 접기' : `나머지 ${resSkills.length - SKILLS_AT_ONCE}개 보기`}
                  <Icon.ChevronDown size={16} className="rp-chevron" aria-hidden="true" />
                </button>
              )}
              <div className="rp-skill-entry">
                <input
                  ref={skillInputRef}
                  id="resume-new-skill-input"
                  className="rp-skill-input"
                  enterKeyHint="done"
                  placeholder="예) 엑셀, 고객 응대"
                  value={newSkillDraft}
                  onChange={(e) => setNewSkillDraft(e.target.value)}
                  onCompositionEnd={(e) => {
                    lastSkillCompEndRef.current = Date.now();
                    setNewSkillDraft(e.currentTarget.value);
                  }}
                  onKeyDown={(e) => {
                    if (isImeComposing(e, lastSkillCompEndRef.current)) return;
                    if (e.key === 'Enter' && !e.repeat) {
                      const currentVal = e.currentTarget.value;
                      if (!currentVal.trim()) return;
                      e.preventDefault();
                      commitSkill(currentVal);
                    }
                  }}
                />
                <button
                  type="button"
                  className="btn sm resume-skill-add-btn"
                  disabled={!newSkillDraft.trim()}
                  onClick={() => commitSkill(skillInputRef.current?.value ?? newSkillDraft)}
                >
                  추가
                </button>
              </div>
              {newSkillDraft.trim() && (
                <p className="rp-note" role="status">‘추가’를 눌러야 이력서에 반영돼요.</p>
              )}
              {hiddenAutoSkills.length > 0 && (
                <p className="rp-note">
                  제외했거나 비어 있는 경험에서 자동으로 붙은 역량({hiddenAutoSkills.join(', ')})은 PDF·Word 출력에서 빠져요.
                </p>
              )}
            </div>
          </section>

          <PaperExperiences
            key={resumeOut.id}
            rows={liveRows.active}
            excluded={liveRows.excluded}
            hasRecords={sources.some((s) => s.kind !== 'credential')}
            busy={resetBusy}
            onPick={openPicker}
            onImport={() => void openDocumentImport('resume')}
            onMove={moveSource}
            onExclude={(sid) => {
              const nextExcl = Array.from(new Set([...resExcludedIdsRef.current, sid]));
              setResExcludedIds(nextExcl);
              resExcludedIdsRef.current = nextExcl;
              void saveResumeContent({ excluded_source_ids: nextExcl });
              onNotify('이 경험을 이력서에서 뺐어요. 아래에서 언제든 다시 넣을 수 있어요.');
            }}
            onRestore={(sid) => {
              const restored = prepareRestoreResumeSource({
                sourceId: sid,
                excludedIds: resExcludedIdsRef.current,
                bulletsBySource: resBulletsRef.current,
                linkedSourceIds,
                content: resumeOut.content,
              });
              setResExcludedIds(restored.nextExcludedIds);
              resExcludedIdsRef.current = restored.nextExcludedIds;
              if (restored.bulletsChanged) {
                setResBullets(restored.nextBulletsBySource);
                resBulletsRef.current = restored.nextBulletsBySource;
              }
              void saveResumeContent({
                excluded_source_ids: restored.nextExcludedIds,
                ...(restored.bulletsChanged ? { bullets_by_source: restored.nextBulletsBySource } : {}),
              });
              onNotify('이 경험을 이력서에 다시 넣었어요.');
            }}
            onBulletsFocus={() => { resumeFocusedFieldRef.current = 'bullets'; }}
            onBulletsChange={(sid, lines) => {
              const nextMap = { ...resBulletsRef.current, [sid]: lines };
              setResBullets(nextMap);
              resBulletsRef.current = nextMap;
              resumeDirtyFieldsRef.current.add('bullets');
              scheduleResumeSave();
            }}
            onBulletsBlur={(sid) => {
              if (resumeFocusedFieldRef.current === 'bullets') resumeFocusedFieldRef.current = null;
              const blurResult = cleanBulletsForBlur({
                sourceId: sid,
                bulletsBySource: resBulletsRef.current,
                bulletsDirty: resumeDirtyFieldsRef.current.has('bullets'),
              });
              if (!blurResult.shouldSave) return;
              setResBullets(blurResult.nextBulletsBySource);
              resBulletsRef.current = blurResult.nextBulletsBySource;
              void saveResumeContent({ bullets_by_source: blurResult.nextBulletsBySource });
            }}
          />

          {liveRows.credentials.length > 0 && (
            <section className="rp-section" aria-labelledby="rp-credential-title">
              <div className="rp-rail"><h3 id="rp-credential-title">이력 · 학력 · 자격</h3></div>
              <div className="rp-main">
                <button type="button" className="rp-credential-toggle" aria-expanded={showCreds} aria-controls="rp-credentials"
                  onClick={() => setShowCreds((v) => !v)}>
                  <span>{Array.from(credentialCounts, ([name, n]) => `${name} ${n}`).join(' · ')}</span>
                  <Icon.ChevronDown size={18} className="rp-chevron" aria-hidden="true" />
                </button>
                <div id="rp-credentials" hidden={!showCreds}>
                  <ul className="rp-credentials">
                    {liveRows.credentials.map((row) => (
                      <li key={row.source.id}>
                        <span className="rp-credential-period">{row.period}</span>
                        <span><strong>{row.org || row.sub}</strong>{row.org && row.sub && <span>{row.sub}</span>}</span>
                        <span className="rp-credential-kind">{row.category}</span>
                      </li>
                    ))}
                  </ul>
                  <p className="rp-note">PDF 맨 아래에 함께 실려요. 이름과 연락처는 설정에서 고칠 수 있어요.</p>
                </div>
              </div>
            </section>
          )}
        </div>
      </article>

      <section className="rp-finish" aria-labelledby="rp-finish-title">
        <h3 id="rp-finish-title">내보내기 전에</h3>
        <KoreanReview text={liveOverlapText} kind="resume" />
        <OverlapChecker
          outputId={resumeOut.id}
          text={liveOverlapText}
          savedText={savedOverlapText}
          docKind="resume"
        />
        <div className="rp-finish-acts">
          {(liveRows.active.length > 0 || liveRows.excluded.length > 0) &&
            <button type="button" className="rp-btn" disabled={resetBusy} onClick={() => void openDocumentImport('resume')}>
              <Icon.Copy size={16} aria-hidden="true" /> 다른 지원할 곳에서 가져오기
            </button>}
          <button type="button" className="rp-btn" disabled={resetBusy} onClick={() => void handleScopedDocReset('resume')}>
            <Icon.RotateCcw size={16} aria-hidden="true" /> 경험 기준으로 다시 채우기
          </button>
        </div>
      </section>
    </div>
  );
};
