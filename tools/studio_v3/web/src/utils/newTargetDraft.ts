import { useSyncExternalStore } from 'react';
import type { ApplicationLevel } from '../types';
import { registerSaveGuard } from './saveGuard';

/** 사람이 적거나 공고 페이지에서 읽어 채우는 칸 */
export interface Fields {
  company: string;
  role: string;
  deadline: string;
  postingText: string;
  questionsRaw: string;
}

export type RegisterMode = 'url' | 'manual' | 'paste' | 'paste-confirm';

/** 홈 '본문 붙여넣기'에서 회사명 재확인이 필요할 때만 여는 격리 초안. 기존 수기 초안과 섞이지 않아요 */
export interface PasteConfirmDraft extends Fields {
  level: ApplicationLevel;
  hint: string;
}

/** 지원할 곳을 새로 등록하는 칸. 다른 화면에 다녀와도 이 창에 남아요 */
export interface NewTargetDraft extends Fields {
  level: ApplicationLevel;
  url: string;
  /** 이미 조사해 둔 기업 메모. 어느 방법으로 등록하든 함께 보내요 */
  notes: string;
  showManual: boolean;
  hint: string;
  fetchFailed: boolean;
  pastedText: string;
  pasteLevel: ApplicationLevel;
  pasteConfirm: PasteConfirmDraft | null;
  confirmingPaste: boolean;
  /** 보내서 등록하는 중. 다른 화면에 다녀와도 보낸 칸은 잠겨 있고 '중단하기'가 보여요 */
  sending: Sending | null;
}

interface Sending {
  /** 무엇으로 등록하는지 */
  mode: RegisterMode;
  steps: string[];
  since: number;
  stop: AbortController;
}

export interface TargetCreateRequestPayload {
  application_level: ApplicationLevel;
  url?: string;
  company?: string;
  role?: string;
  deadline?: string;
  posting_text?: string;
  questions_raw?: string;
  user_research_notes?: string;
  collect_intel: boolean;
}

const BLANK: Fields = { company: '', role: '', deadline: '', postingText: '', questionsRaw: '' };
const KEYS = Object.keys(BLANK) as (keyof Fields)[];
let draft: NewTargetDraft = { ...BLANK, level: '', url: '', notes: '', showManual: false, hint: '', fetchFailed: false, pastedText: '', pasteLevel: '', confirmingPaste: false, pasteConfirm: null, sending: null };
/** 페이지에서 채운 글. 그대로 있는 칸은 사람이 적은 것이 아니에요 */
let filled = BLANK;
/** 어느 주소에서 채웠는지 */
let filledFrom = '';
const listeners = new Set<() => void>();

const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
};

function patchDraft(patch: Partial<NewTargetDraft>): void {
  draft = { ...draft, ...patch };
  listeners.forEach((fn) => fn());
}

const typedIn = (cur: Fields, base: Fields, key: keyof Fields) => Boolean(cur[key].trim()) && cur[key] !== base[key];
const typed = (key: keyof Fields) => typedIn(draft, filled, key);

registerSaveGuard('new-target', {
  keptOnMove: true,
  place: '지원할 곳을 새로 등록하는 칸',
  isDirty: () =>
    [draft.url, draft.notes, draft.pastedText, ...KEYS.map((key) => draft[key])].some((text) => text.trim()) ||
    Boolean(draft.pasteConfirm && KEYS.some((key) => draft.pasteConfirm![key].trim())),
});

export function useNewTargetField<K extends keyof NewTargetDraft>(key: K): [NewTargetDraft[K], (next: NewTargetDraft[K]) => void] {
  const value = useSyncExternalStore(subscribe, () => draft[key], () => draft[key]);
  return [value, (next) => patchDraft({ [key]: next })];
}

/** 기존 수기 입력 칸에 사용자가 적어 둔 초안(회사·직무·마감·문항·주소)이 남아 있는지 확인한다. */
export function hasResidualManualDraft(cur: Pick<NewTargetDraft, 'url' | keyof Fields> = draft): boolean {
  return Boolean(cur.url.trim()) || KEYS.some((key) => typedIn(cur, filled, key));
}

/**
 * 홈 '본문 붙여넣기' 응답이 needs_confirm일 때 기존 수기 초안을 덮거나 섞지 않고 별도 확인 초안을 연다.
 */
export function openPasteConfirm(got: Partial<Fields>, hint = '', preservePrev = false): void {
  const prev = preservePrev ? draft.pasteConfirm : null;
  const nextPosting = prev?.postingText ?? (got.postingText || draft.pastedText);
  patchDraft({
    confirmingPaste: true,
    pasteConfirm: {
      company: prev?.company ?? got.company ?? '',
      role: prev?.role ?? got.role ?? '',
      deadline: prev?.deadline ?? got.deadline ?? '',
      postingText: nextPosting,
      questionsRaw: prev?.questionsRaw ?? got.questionsRaw ?? '',
      level: prev?.level ?? draft.pasteLevel,
      hint: hint || prev?.hint || '회사명을 확인해 입력해 주세요.',
    },
  });
}

/** 붙여넣기 확인 초안의 칸만 갱신한다. 기존 수기 초안은 건드리지 않는다. */
export function patchPasteConfirm(patch: Partial<PasteConfirmDraft>): void {
  if (!draft.pasteConfirm) return;
  patchDraft({ pasteConfirm: { ...draft.pasteConfirm, ...patch } });
}

/**
 * 붙여넣기 재확인을 취소한다.
 * 보완 중 고친 공고 본문과 지원 구분은 붙여넣기 초안에 남기고, 따로 보관하던 수기 초안은 그대로 유지한다.
 */
export function cancelPasteConfirm(): void {
  const pc = draft.pasteConfirm;
  if (!pc) return;
  patchDraft({
    pasteConfirm: null,
    confirmingPaste: false,
    pastedText: pc.postingText,
    pasteLevel: pc.level,
    showManual: draft.showManual || KEYS.some(typed),
  });
}

/**
 * 등록 방식에 따라 실제로 보낼 칸만 고른다.
 * 홈의 '본문 붙여넣기'(paste)와 재확인(paste-confirm)은 수기 초안(회사·직무·마감·문항)과 주소를 함께 보내지 않는다.
 */
export function selectNewTargetPayload(
  cur: Pick<NewTargetDraft, 'level' | 'url' | 'pastedText' | 'pasteLevel' | 'pasteConfirm' | keyof Fields> & Partial<Pick<NewTargetDraft, 'notes'>>,
  mode: RegisterMode,
  ignoreUrl = false
): TargetCreateRequestPayload {
  const notes = cur.notes?.trim() ? { user_research_notes: cur.notes.trim() } : {};
  if (mode === 'paste-confirm') {
    const pc = cur.pasteConfirm;
    return {
      application_level: pc?.level ?? cur.pasteLevel,
      url: undefined,
      company: pc?.company.trim() || undefined,
      role: pc?.role.trim() || undefined,
      deadline: pc?.deadline.trim() || undefined,
      posting_text: (pc?.postingText ?? cur.pastedText).trim() || undefined,
      questions_raw: pc?.questionsRaw.trim() || undefined,
      ...notes,
      collect_intel: true,
    };
  }
  const effectiveUrl = mode === 'paste' || (mode === 'manual' && ignoreUrl) ? '' : cur.url.trim();
  return {
    application_level: mode === 'paste' ? cur.pasteLevel : cur.level,
    url: effectiveUrl || undefined,
    company: mode === 'manual' ? cur.company.trim() : undefined,
    role: mode === 'manual' ? cur.role.trim() : undefined,
    deadline: mode === 'manual' ? cur.deadline.trim() : undefined,
    posting_text: mode === 'paste' ? cur.pastedText.trim() : mode === 'manual' ? cur.postingText.trim() : undefined,
    questions_raw: mode === 'manual' ? cur.questionsRaw.trim() : undefined,
    ...notes,
    collect_intel: true,
  };
}

export function buildNewTargetPayload(mode: RegisterMode, ignoreUrl = false): TargetCreateRequestPayload {
  return selectNewTargetPayload(draft, mode, ignoreUrl);
}

/**
 * 늦게 온 공고의 글은 빈 칸과 앞서 페이지에서 채운 칸에만 넣어요. 사람이 적은 글은 덮지 않아요.
 * 다른 주소에서 채운 칸은 새 공고에 없으면 비워요: 앞 공고의 직무나 마감일이 이 회사 것으로 등록되지 않게.
 */
export function fillFromPage(url: string, got: Partial<Fields>): void {
  const patch: Partial<Fields> = {};
  for (const key of KEYS) if (!typed(key)) patch[key] = got[key] || (url === filledFrom ? draft[key] : '');
  filledFrom = url;
  filled = { ...filled, ...patch };
  patchDraft(patch);
}

/** 등록을 마친 뒤 보낸 칸만 비우고, 보내지 않은 수기 초안(및 paste 시 주소)은 보존한다. */
export function clearRegistered(modeOrByUrl: RegisterMode | boolean): boolean {
  const mode: RegisterMode = typeof modeOrByUrl === 'boolean' ? (modeOrByUrl ? 'url' : 'manual') : modeOrByUrl;
  if (mode === 'paste' || mode === 'paste-confirm') {
    const kept = KEYS.some(typed);
    patchDraft({
      notes: '',
      pastedText: '',
      pasteLevel: '',
      pasteConfirm: null,
      confirmingPaste: false,
      showManual: kept || draft.showManual,
    });
    return kept;
  }
  const kept = mode === 'url' ? KEYS.filter(typed) : [];
  patchDraft({
    ...BLANK,
    level: kept.length ? draft.level : '',
    ...Object.fromEntries(kept.map((key) => [key, draft[key]])),
    url: '',
    notes: '',
    hint: '',
    fetchFailed: false,
    confirmingPaste: false,
    showManual: kept.length > 0,
  });
  filled = BLANK;
  return kept.length > 0;
}

/** 단위 시험용 현재 초안 스냅샷 읽기(읽기 전용 복사본). */
export function getNewTargetDraftSnapshot(): Readonly<NewTargetDraft> {
  return {
    ...draft,
    pasteConfirm: draft.pasteConfirm ? { ...draft.pasteConfirm } : null,
  };
}

/** 단위 시험용 초안 칸 갱신(실제 앱에서는 useNewTargetField 사용). */
export function setNewTargetFieldForTest<K extends keyof NewTargetDraft>(key: K, value: NewTargetDraft[K]): void {
  patchDraft({ [key]: value });
}
