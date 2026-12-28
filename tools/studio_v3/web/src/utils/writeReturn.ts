import type { TargetBrief } from '../types';
import type { DeskTab, StudioLocationState, StudioSpace } from './locationMemory';

export type WriteFieldRef =
  | { kind: 'id'; id: string }
  | { kind: 'record-suffix'; suffix: string; entryIndex: number | null };

export interface WritePositionSnapshot {
  scrollTop: number;
  field: WriteFieldRef | null;
  selectionStart: number | null;
  selectionEnd: number | null;
  fieldScrollTop: number;
  slideIndex: number | null;
}

export interface WriteReturnState {
  version: 1;
  targetId: string;
  company: string;
  role: string;
  docTab: DeskTab;
  coverId: string | null;
  questionNumber: number | null;
  questionTitle: string;
  position: WritePositionSnapshot;
  savedAt: number;
}

export interface WriteReturnLabel {
  context: string;
  action: string;
  ariaLabel: string;
  title: string;
}

export const WRITE_RETURN_STORAGE_KEY = 'jaso_studio_v3_write_return_v1';

const VALID_DOC_TABS = new Set<DeskTab>(['cover', 'resume', 'portfolio', 'career', 'project', 'submit']);

export const DOC_TAB_LABELS: Record<DeskTab, string> = {
  cover: '자소서',
  resume: '이력서',
  career: '경력기술서',
  project: '프로젝트 정리',
  portfolio: '포트폴리오',
  submit: '제출 준비',
};

const STABLE_FIELD_IDS = new Set([
  'cover-question-title',
  'cover-question-body',
  'cover-max',
  'resume-headline-input',
  'resume-summary-input',
  'resume-new-skill-input',
  'port-slide-title-input',
  'port-slide-subtitle-input',
  'port-slide-metric-input',
  'port-slide-decision-input',
  'port-slide-bullets-input',
]);

const SAFE_ID_RE = /^[a-zA-Z0-9_-]{1,120}$/;
const RESUME_BULLET_ID_RE = /^resume-bullets-[a-zA-Z0-9_-]{1,100}$/;
const RECORD_SUFFIX_RE = /-(headline|summary|(\d+)-(?:title|org|period|role|context|decision|action|result|tools|link))$/;

const EMPTY_POSITION: WritePositionSnapshot = {
  scrollTop: 0,
  field: null,
  selectionStart: null,
  selectionEnd: null,
  fieldScrollTop: 0,
  slideIndex: null,
};

function toNonNegInt(v: unknown): number | null {
  if (typeof v !== 'number' || !Number.isFinite(v) || v < 0) return null;
  return Math.round(v);
}

function validDocTab(v: unknown): DeskTab {
  return typeof v === 'string' && VALID_DOC_TABS.has(v as DeskTab) ? (v as DeskTab) : 'cover';
}

function normalizeFieldRef(raw: unknown): WriteFieldRef | null {
  if (!raw || typeof raw !== 'object') return null;
  const obj = raw as Record<string, unknown>;
  if (obj.kind === 'id' && typeof obj.id === 'string' && SAFE_ID_RE.test(obj.id)) {
    return { kind: 'id', id: obj.id };
  }
  if (
    obj.kind === 'record-suffix' &&
    typeof obj.suffix === 'string' &&
    RECORD_SUFFIX_RE.test(obj.suffix)
  ) {
    const entryIndex = obj.entryIndex === null || obj.entryIndex === undefined
      ? null
      : toNonNegInt(obj.entryIndex);
    return { kind: 'record-suffix', suffix: obj.suffix, entryIndex };
  }
  return null;
}

function normalizePosition(raw: unknown, docTab: DeskTab): WritePositionSnapshot {
  if (!raw || typeof raw !== 'object') return { ...EMPTY_POSITION };
  const obj = raw as Record<string, unknown>;
  const selectionStart = toNonNegInt(obj.selectionStart);
  const rawEnd = toNonNegInt(obj.selectionEnd);
  const selectionEnd =
    selectionStart === null ? null : rawEnd === null ? selectionStart : Math.max(selectionStart, rawEnd);
  const rawSlide = toNonNegInt(obj.slideIndex);
  return {
    scrollTop: toNonNegInt(obj.scrollTop) ?? 0,
    field: normalizeFieldRef(obj.field),
    selectionStart,
    selectionEnd,
    fieldScrollTop: toNonNegInt(obj.fieldScrollTop) ?? 0,
    slideIndex: docTab === 'portfolio' ? rawSlide : null,
  };
}

function trimSnippet(raw: string, maxLen: number): string {
  const clean = raw.replace(/\s+/g, ' ').trim();
  if (!clean) return '';
  const chars = Array.from(clean);
  if (chars.length <= maxLen) return clean;
  return `${chars.slice(0, maxLen).join('').trimEnd()}…`;
}

export function normalizeWriteReturn(raw: unknown): WriteReturnState | null {
  if (!raw || typeof raw !== 'object') return null;
  const obj = raw as Record<string, unknown>;
  if (typeof obj.targetId !== 'string' || !obj.targetId.trim()) return null;
  const docTab = validDocTab(obj.docTab);
  const rawQNum = toNonNegInt(obj.questionNumber);
  const questionNumber = docTab === 'cover' && rawQNum !== null && rawQNum >= 1 ? rawQNum : null;
  const coverId =
    docTab === 'cover' && typeof obj.coverId === 'string' && obj.coverId.trim()
      ? obj.coverId.trim()
      : null;
  const questionTitle =
    docTab === 'cover' && typeof obj.questionTitle === 'string'
      ? trimSnippet(obj.questionTitle, 120)
      : '';
  return {
    version: 1,
    targetId: obj.targetId.trim(),
    company: typeof obj.company === 'string' ? obj.company.trim() : '',
    role: typeof obj.role === 'string' ? obj.role.trim() : '',
    docTab,
    coverId,
    questionNumber,
    questionTitle,
    position: normalizePosition(obj.position, docTab),
    savedAt: typeof obj.savedAt === 'number' && Number.isFinite(obj.savedAt) ? obj.savedAt : Date.now(),
  };
}

function getDefaultStorage(): Storage | null {
  if (typeof window === 'undefined') return null;
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

export function loadWriteReturn(storage: Pick<Storage, 'getItem'> | null = getDefaultStorage()): WriteReturnState | null {
  if (!storage) return null;
  try {
    const raw = storage.getItem(WRITE_RETURN_STORAGE_KEY);
    if (!raw) return null;
    return normalizeWriteReturn(JSON.parse(raw));
  } catch {
    return null;
  }
}

export function saveWriteReturn(
  state: WriteReturnState | null,
  storage: Pick<Storage, 'setItem' | 'removeItem'> | null = getDefaultStorage()
): void {
  if (!storage) return;
  try {
    if (!state) {
      storage.removeItem(WRITE_RETURN_STORAGE_KEY);
    } else {
      storage.setItem(WRITE_RETURN_STORAGE_KEY, JSON.stringify(state));
    }
  } catch {
    // ignore storage quota/privacy errors
  }
}

export function clearWriteReturn(storage: Pick<Storage, 'removeItem'> | null = getDefaultStorage()): void {
  if (!storage) return;
  try {
    storage.removeItem(WRITE_RETURN_STORAGE_KEY);
  } catch {
    // ignore storage quota/privacy errors
  }
}

export function shouldCaptureWriteReturn(
  fromSpace: StudioSpace,
  toSpace: StudioSpace,
  loc: Pick<StudioLocationState, 'targetId' | 'targetStep'>
): boolean {
  return fromSpace === 'targets' && toSpace === 'sources' && Boolean(loc.targetId) && loc.targetStep === 'write';
}

export function buildWriteReturnState(params: {
  loc: Pick<StudioLocationState, 'targetId' | 'targetStep' | 'docTab' | 'coverIdByTarget'>;
  targets: ReadonlyArray<Pick<TargetBrief, 'id' | 'company' | 'role'>>;
  questionNumber?: number | null;
  questionTitle?: string;
  position?: Partial<WritePositionSnapshot>;
  now?: number;
}): WriteReturnState | null {
  const { loc, targets, questionNumber = null, questionTitle = '', position, now = Date.now() } = params;
  if (!loc.targetId || loc.targetStep !== 'write') return null;
  const target = targets.find((t) => t.id === loc.targetId);
  if (!target) return null;
  const docTab = validDocTab(loc.docTab);
  const coverId = docTab === 'cover' ? loc.coverIdByTarget[loc.targetId] || null : null;
  return normalizeWriteReturn({
    version: 1,
    targetId: target.id,
    company: target.company || '',
    role: target.role || '',
    docTab,
    coverId,
    questionNumber,
    questionTitle,
    position: { ...EMPTY_POSITION, ...(position || {}) },
    savedAt: now,
  });
}

export function resolveWriteReturn(
  state: WriteReturnState | null,
  targets: ReadonlyArray<Pick<TargetBrief, 'id' | 'company' | 'role'>>
): WriteReturnState | null {
  if (!state) return null;
  const live = targets.find((t) => t.id === state.targetId);
  if (!live) return null;
  const company = live.company?.trim() || state.company;
  const role = live.role?.trim() || state.role;
  if (company === state.company && role === state.role) return state;
  return { ...state, company, role };
}

export function nextWriteReturnOnMove(params: {
  current: WriteReturnState | null;
  fromSpace: StudioSpace;
  toSpace: StudioSpace;
  captured: WriteReturnState | null;
  leaveConfirmed: boolean;
  preserveInSources?: boolean;
}): WriteReturnState | null {
  const { current, fromSpace, toSpace, captured, leaveConfirmed, preserveInSources = false } = params;
  if (!leaveConfirmed) return current;
  if (toSpace !== 'sources') return null;
  if (fromSpace === 'sources') return preserveInSources ? current : null;
  if (fromSpace === 'targets') return captured;
  return null;
}

export function buildReturnLocationPatch(state: WriteReturnState): {
  location: Partial<StudioLocationState>;
  coverId: string | null;
} {
  return {
    location: {
      space: 'targets',
      targetId: state.targetId,
      targetStep: 'write',
      docTab: state.docTab,
    },
    coverId: state.docTab === 'cover' ? state.coverId : null,
  };
}

export function formatWriteReturnLabel(state: WriteReturnState): WriteReturnLabel {
  const company = state.company.trim() || '지원서';
  const docBase = DOC_TAB_LABELS[state.docTab] || '서류';
  let docPart = docBase;
  if (state.docTab === 'cover' && state.questionNumber) {
    docPart = `${docBase} ${state.questionNumber}번`;
  } else if (state.docTab === 'portfolio' && state.position.slideIndex !== null) {
    docPart = `${docBase} ${state.position.slideIndex + 1}쪽`;
  }
  const snippet = state.docTab === 'cover' ? trimSnippet(state.questionTitle, 34) : '';
  const detail = snippet ? `${docPart}(${snippet})` : docPart;
  const rolePart = state.role.trim() ? ` (${state.role.trim()})` : '';
  return {
    context: `${company} · ${docPart}`,
    action: '돌아가기',
    ariaLabel: `작성 중이던 ${company} ${detail} 화면으로 돌아가기`,
    title: `${company}${rolePart} · ${detail} 작성 위치로 돌아가기`,
  };
}

export function parseWriteFieldRef(
  el: { id?: string; closest?: (selector: string) => unknown } | null
): WriteFieldRef | null {
  if (!el || typeof el.id !== 'string' || !el.id) return null;
  const id = el.id;
  if (STABLE_FIELD_IDS.has(id) || RESUME_BULLET_ID_RE.test(id)) {
    return { kind: 'id', id };
  }
  if (typeof el.closest === 'function' && el.closest('[data-record-kind]')) {
    const m = RECORD_SUFFIX_RE.exec(id);
    if (m) {
      return {
        kind: 'record-suffix',
        suffix: m[0],
        entryIndex: m[2] !== undefined ? Number(m[2]) : null,
      };
    }
  }
  return null;
}

export function clampSelectionRange(
  valueLength: number,
  start: number | null,
  end: number | null
): { start: number; end: number } | null {
  if (start === null) return null;
  const max = Math.max(0, Math.floor(valueLength));
  const clampedStart = Math.max(0, Math.min(max, Math.round(start)));
  const clampedEnd = end === null ? clampedStart : Math.max(clampedStart, Math.min(max, Math.round(end)));
  return { start: clampedStart, end: clampedEnd };
}

// ==================== 브라우저 DOM 추적 및 작성 위치 복원 ====================

interface TrackedCursor {
  targetId: string;
  docTab: DeskTab;
  coverId: string | null;
  field: WriteFieldRef;
  selectionStart: number | null;
  selectionEnd: number | null;
  fieldScrollTop: number;
}

let lastTrackedCursor: TrackedCursor | null = null;

export function resetTrackedWriteCursor(): void {
  lastTrackedCursor = null;
}

function isEditableElement(el: unknown): el is HTMLTextAreaElement | HTMLInputElement {
  if (!el || typeof el !== 'object') return false;
  const tag = (el as { tagName?: string }).tagName;
  if (tag === 'TEXTAREA') return true;
  if (tag === 'INPUT') {
    const type = ((el as HTMLInputElement).type || 'text').toLowerCase();
    return type === 'text' || type === 'search' || type === 'url' || type === 'email' || type === 'number' || type === '';
  }
  return false;
}

function readSelection(el: HTMLTextAreaElement | HTMLInputElement): {
  selectionStart: number | null;
  selectionEnd: number | null;
  fieldScrollTop: number;
} {
  let selectionStart: number | null = null;
  let selectionEnd: number | null = null;
  try {
    if (typeof el.selectionStart === 'number') {
      selectionStart = el.selectionStart;
      selectionEnd = typeof el.selectionEnd === 'number' ? el.selectionEnd : el.selectionStart;
    }
  } catch {
    selectionStart = null;
    selectionEnd = null;
  }
  return {
    selectionStart,
    selectionEnd,
    fieldScrollTop: Math.max(0, Math.round(el.scrollTop || 0)),
  };
}

function readFieldSnapshot(el: unknown): {
  field: WriteFieldRef;
  selectionStart: number | null;
  selectionEnd: number | null;
  fieldScrollTop: number;
} | null {
  if (!isEditableElement(el)) return null;
  if (typeof el.closest === 'function') {
    if (el.closest('dialog, [aria-modal="true"]')) return null;
    if (!el.closest('.desk-page')) return null;
  }
  const field = parseWriteFieldRef(el);
  if (!field) return null;
  return { field, ...readSelection(el) };
}

export function installWriteCursorTracker(getLocation: () => StudioLocationState): () => void {
  if (typeof document === 'undefined') return () => {};
  const record = (e: Event) => {
    const snap = readFieldSnapshot(e.target);
    if (!snap) return;
    const loc = getLocation();
    if (loc.space !== 'targets' || !loc.targetId || loc.targetStep !== 'write') return;
    lastTrackedCursor = {
      targetId: loc.targetId,
      docTab: loc.docTab,
      coverId: loc.docTab === 'cover' ? loc.coverIdByTarget[loc.targetId] || null : null,
      ...snap,
    };
  };
  document.addEventListener('focusin', record, true);
  document.addEventListener('keyup', record, true);
  document.addEventListener('mouseup', record, true);
  document.addEventListener('select', record, true);
  document.addEventListener('input', record, true);
  return () => {
    document.removeEventListener('focusin', record, true);
    document.removeEventListener('keyup', record, true);
    document.removeEventListener('mouseup', record, true);
    document.removeEventListener('select', record, true);
    document.removeEventListener('input', record, true);
  };
}

function findScrollContainer(docTab: DeskTab, root: Pick<Document, 'querySelector'> = document): HTMLElement | null {
  if (docTab === 'cover' || docTab === 'resume' || docTab === 'portfolio') {
    return root.querySelector<HTMLElement>('.write-room .split-right');
  }
  if (docTab === 'career' || docTab === 'project') {
    return (
      root.querySelector<HTMLElement>('.record-room .desk-scroll.record-left') ||
      root.querySelector<HTMLElement>('.desk-page .desk-scroll')
    );
  }
  return root.querySelector<HTMLElement>('.desk-page .desk-scroll');
}

export function findWriteFieldElement(
  field: WriteFieldRef | null,
  root: Pick<Document, 'getElementById' | 'querySelectorAll'> = document
): (HTMLTextAreaElement | HTMLInputElement) | null {
  if (!field) return null;
  if (field.kind === 'id') {
    const el = root.getElementById(field.id);
    return isEditableElement(el) ? el : null;
  }
  const candidates = root.querySelectorAll<HTMLElement>('[data-record-kind] input[id], [data-record-kind] textarea[id]');
  for (let i = 0; i < candidates.length; i += 1) {
    const el = candidates[i];
    if (el.id.endsWith(field.suffix) && isEditableElement(el)) {
      return el;
    }
  }
  return null;
}

export function readActiveCoverQuestion(
  root: Pick<Document, 'getElementById' | 'querySelectorAll'> = document
): { questionNumber: number | null; questionTitle: string } {
  let questionNumber: number | null = null;
  let questionTitle = '';
  const railButtons = Array.from(root.querySelectorAll<HTMLButtonElement>('.cover-rail-list .cover-rail-item'));
  let activeIdx = railButtons.findIndex((b) => {
    const cur = b.getAttribute('aria-current');
    return cur === 'true' || cur === 'page' || cur === 'step';
  });
  let activeBtn: HTMLButtonElement | undefined = activeIdx >= 0 ? railButtons[activeIdx] : undefined;
  if (!activeBtn) {
    const qButtons = Array.from(root.querySelectorAll<HTMLButtonElement>('.question-numbers button'));
    activeIdx = qButtons.findIndex((b) => b.getAttribute('aria-pressed') === 'true');
    if (activeIdx >= 0) activeBtn = qButtons[activeIdx];
  }
  if (activeBtn && activeIdx >= 0) {
    questionNumber = activeIdx + 1;
    questionTitle = activeBtn.getAttribute('title')?.trim() || '';
  }
  const titleEl = root.getElementById('cover-question-title') as HTMLTextAreaElement | null;
  if (titleEl && typeof titleEl.value === 'string' && titleEl.value.trim()) {
    questionTitle = titleEl.value.trim();
  }
  return { questionNumber, questionTitle };
}

export function captureLiveWriteContext(
  loc: StudioLocationState,
  targets: ReadonlyArray<Pick<TargetBrief, 'id' | 'company' | 'role'>>,
  root: Pick<Document, 'getElementById' | 'querySelector' | 'querySelectorAll' | 'activeElement'> | null = typeof document !== 'undefined' ? document : null
): WriteReturnState | null {
  if (!loc.targetId || loc.targetStep !== 'write') return null;
  if (!root) {
    return buildWriteReturnState({ loc, targets });
  }
  const container = findScrollContainer(loc.docTab, root);
  const scrollTop = Math.max(0, Math.round(container?.scrollTop || 0));

  let questionNumber: number | null = null;
  let questionTitle = '';
  if (loc.docTab === 'cover') {
    const captured = readActiveCoverQuestion(root);
    questionNumber = captured.questionNumber;
    questionTitle = captured.questionTitle;
  }

  let slideIndex: number | null = null;
  if (loc.docTab === 'portfolio') {
    const slideBtns = Array.from(root.querySelectorAll<HTMLButtonElement>('.port-slide-strip button:not(.ghost)'));
    const activeSlide = slideBtns.findIndex((b) => b.getAttribute('aria-current') === 'step');
    if (activeSlide >= 0) slideIndex = activeSlide;
  }

  const expectedCoverId = loc.docTab === 'cover' ? loc.coverIdByTarget[loc.targetId] || null : null;
  const activeSnap = readFieldSnapshot(root.activeElement);
  const cursor =
    activeSnap ||
    (lastTrackedCursor &&
    lastTrackedCursor.targetId === loc.targetId &&
    lastTrackedCursor.docTab === loc.docTab &&
    lastTrackedCursor.coverId === expectedCoverId
      ? lastTrackedCursor
      : null);

  return buildWriteReturnState({
    loc,
    targets,
    questionNumber,
    questionTitle,
    position: {
      scrollTop,
      field: cursor ? cursor.field : null,
      selectionStart: cursor ? cursor.selectionStart : null,
      selectionEnd: cursor ? cursor.selectionEnd : null,
      fieldScrollTop: cursor ? cursor.fieldScrollTop : 0,
      slideIndex,
    },
  });
}

export function applyWritePositionToDom(
  state: WriteReturnState,
  root: Pick<Document, 'getElementById' | 'querySelector' | 'querySelectorAll'> = document
): { restoredScroll: boolean; restoredField: boolean } {
  const container = findScrollContainer(state.docTab, root);
  let restoredScroll = false;
  let restoredField = false;

  if (container && state.position.scrollTop > 0) {
    container.scrollTop = state.position.scrollTop;
    restoredScroll = true;
  }

  const fieldEl = findWriteFieldElement(state.position.field, root);
  if (fieldEl && !fieldEl.disabled) {
    try {
      fieldEl.focus({ preventScroll: true });
    } catch {
      fieldEl.focus();
    }
    const range = clampSelectionRange(
      fieldEl.value.length,
      state.position.selectionStart,
      state.position.selectionEnd
    );
    if (range && typeof fieldEl.setSelectionRange === 'function') {
      try {
        fieldEl.setSelectionRange(range.start, range.end);
      } catch {
        // ignore inputs that reject setSelectionRange (e.g. number)
      }
    }
    if (state.position.fieldScrollTop > 0) {
      fieldEl.scrollTop = state.position.fieldScrollTop;
    }
    restoredField = true;
    // WebKit 계열이 setSelectionRange 뒤 바깥 스크롤을 살짝 움직이는 경우를 보정한다
    if (container && state.position.scrollTop > 0) {
      container.scrollTop = state.position.scrollTop;
    }
  }

  return { restoredScroll, restoredField };
}

export function scheduleWritePositionRestore(
  state: WriteReturnState,
  getLocation: () => StudioLocationState,
  timeoutMs = 3500
): () => void {
  if (typeof document === 'undefined' || typeof window === 'undefined') return () => {};
  let done = false;
  let clickedSlide = false;
  let expandedEntry = false;
  let applying = false;
  let containerSeenAt = 0;
  let raf1 = 0;
  let raf2 = 0;
  let fallbackTimer = 0;
  let observer: MutationObserver | null = null;

  const cleanup = () => {
    if (done) return;
    done = true;
    if (observer) {
      observer.disconnect();
      observer = null;
    }
    window.clearTimeout(hardTimer);
    window.clearTimeout(fallbackTimer);
    window.cancelAnimationFrame(raf1);
    window.cancelAnimationFrame(raf2);
    window.removeEventListener('pointerdown', onUserAction, true);
    window.removeEventListener('keydown', onUserAction, true);
    window.removeEventListener('wheel', onUserAction, true);
  };

  const onUserAction = () => {
    cleanup();
  };

  const stillMatches = (): boolean => {
    const loc = getLocation();
    return (
      loc.space === 'targets' &&
      loc.targetId === state.targetId &&
      loc.targetStep === 'write' &&
      loc.docTab === state.docTab
    );
  };

  const finishAfterPaint = () => {
    if (done || applying) return;
    applying = true;
    raf1 = window.requestAnimationFrame(() => {
      if (done || !stillMatches()) {
        cleanup();
        return;
      }
      raf2 = window.requestAnimationFrame(() => {
        if (!done && stillMatches()) {
          applyWritePositionToDom(state);
        }
        cleanup();
      });
    });
  };

  const attempt = () => {
    if (done || applying) return;
    if (!stillMatches()) {
      cleanup();
      return;
    }
    const container = findScrollContainer(state.docTab);
    if (!container) return;

    if (!containerSeenAt) {
      containerSeenAt = Date.now();
    }

    // 포트폴리오 슬라이드 복원
    if (state.docTab === 'portfolio' && state.position.slideIndex !== null && !clickedSlide) {
      const slideBtns = Array.from(document.querySelectorAll<HTMLButtonElement>('.port-slide-strip button:not(.ghost)'));
      if (slideBtns.length > state.position.slideIndex) {
        const targetBtn = slideBtns[state.position.slideIndex];
        clickedSlide = true;
        if (targetBtn.getAttribute('aria-current') !== 'step') {
          targetBtn.click();
          return;
        }
      }
    }

    // 경력기술서 · 프로젝트 정리의 접힌 항목 펼치기
    if (
      (state.docTab === 'career' || state.docTab === 'project') &&
      state.position.field?.kind === 'record-suffix' &&
      state.position.field.entryIndex !== null &&
      !expandedEntry
    ) {
      const toggles = Array.from(document.querySelectorAll<HTMLButtonElement>('[data-record-kind] .record-entry-toggle'));
      if (toggles.length > state.position.field.entryIndex) {
        const toggleBtn = toggles[state.position.field.entryIndex];
        expandedEntry = true;
        if (toggleBtn.getAttribute('aria-expanded') === 'false') {
          toggleBtn.click();
          return;
        }
      }
    }

    if (state.position.field) {
      const fieldEl = findWriteFieldElement(state.position.field);
      if (fieldEl) {
        finishAfterPaint();
        return;
      }
      // 대상 칸이 삭제되었거나 없는 경우에도 스크롤 위치만은 안전하게 복원한다
      if (Date.now() - containerSeenAt >= 450) {
        finishAfterPaint();
      } else if (!fallbackTimer) {
        fallbackTimer = window.setTimeout(() => {
          fallbackTimer = 0;
          if (!done) finishAfterPaint();
        }, 460);
      }
      return;
    }

    finishAfterPaint();
  };

  const hardTimer = window.setTimeout(cleanup, timeoutMs);
  window.addEventListener('pointerdown', onUserAction, true);
  window.addEventListener('keydown', onUserAction, true);
  window.addEventListener('wheel', onUserAction, { capture: true, passive: true });

  if (typeof MutationObserver !== 'undefined') {
    observer = new MutationObserver(() => attempt());
    observer.observe(document.body, { childList: true, subtree: true });
  }
  raf1 = window.requestAnimationFrame(() => attempt());

  return cleanup;
}
