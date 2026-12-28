import type { OutputItem, SourceItem } from '../types';
import { moveResumeSourceId } from './resumeOrder.ts';

export type ResumeBulletOrigin = 'saved' | 'legacy' | 'legacy_unavailable';

export interface ResumeExperienceRow {
  source: SourceItem;
  displayTitle: string;
  displayMeta: string;
  bullets: string[];
  bulletOrigin: ResumeBulletOrigin;
  isLead: boolean;
  willPrint: boolean;
  hasExportFilteredBullets: boolean;
  visibleTags: string[];
}

export interface ResumeExcludedRow {
  source: SourceItem;
  displayTitle: string;
  displayMeta: string;
}

export interface ResumeCredentialRow {
  source: SourceItem;
  category: string;
  org: string;
  sub: string;
  period: string;
}

export interface ResolvedResumeRows {
  legacy: boolean;
  active: ResumeExperienceRow[];
  excluded: ResumeExcludedRow[];
  credentials: ResumeCredentialRow[];
  hiddenCredentialCount: number;
}

export interface ResolveResumeRowsInput {
  sources: SourceItem[];
  linkedSourceIds?: string[];
  content?: Record<string, unknown> | null;
  /** 서버가 구판(source_link_snapshot 없음)에 대해 계산해 내려준 안전 불릿 맵 */
  legacyBulletsBySource?: Record<string, string[]> | null;
  /** 화면 편집 상태 override (생략 시 content의 값 사용) */
  sourceOrder?: string[];
  excludedIds?: string[];
  bulletsBySource?: Record<string, string[]>;
  leadSourceId?: string;
}

export type ResumeOutputWithLegacy = OutputItem & {
  legacy_bullets_by_source?: Record<string, string[]>;
};

const SOURCE_TITLES = new Set(['새 경험', '새 이력', '새 관점', '새 자료', '새 소스']);
const NEW_SLIDE_HINTS = [
  '새 프로젝트 슬라이드',
  '핵심 맥락 한 줄',
  '문제와 배경을 한 줄로 적어 주세요.',
  '내가 직접 실행한 핵심 행동을 적어 주세요.',
];
const SLIDE_HINT = '경험 카드에서 배경과 직접 실행한 내용을 채워 주세요.';
const HINT_LINES = new Set([SLIDE_HINT, NEW_SLIDE_HINTS[2], NEW_SLIDE_HINTS[3]]);
const RESUME_HINTS = new Set([
  ...HINT_LINES,
  ...SOURCE_TITLES,
  ...NEW_SLIDE_HINTS,
  '핵심 경험:',
]);

const NOTE_BODY =
  '(?:확인\\s*필요|내부\\s*메모|이쪽은 문서에 숫자가 없다|이 숫자는 이력서에만 있다|(?:비공개|미공개)(?:\\s*(?:메모|수치))?\\s*[:：])';
const INLINE_NOTE_RE = new RegExp(
  `[ \\t]*(?:\\(${NOTE_BODY}[^)\\r\\n]*\\)|\\[${NOTE_BODY}[^\\]\\r\\n]*\\])\\.?`,
  'g'
);
const NOTE_LINE_RE = new RegExp(`^\\s*[-*•]?\\s*${NOTE_BODY}`);
const PLACEHOLDER_RE =
  /\[(?:수치|숫자|내용|입력|작성\s*예정|추가\s*예정)\]|\{\{[^{}]+\}\}|^\s*[-*•]?\s*(?:TODO|TBD|XXX)(?:\s*[:：]|\s*$)/i;
const PRIVATE_MARKER_RE =
  /file:|[a-z]:[\\/]|\\\\|(?:^|[\s('"\[=])(?:~|\.{1,2})?[/\\]\S|\/(?:users|home|private|var|tmp|volumes|api\/v3\/files)\/|확인 필요|이쪽은 문서에 숫자가 없다|이 숫자는 이력서에만 있다|AI 초안/i;
const SENTENCE_SPLIT_RE = /(?<=[.!?。！？])\s+|[\r\n]+/;

function isPlainRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

export function normalizeSourceIds(values: unknown): string[] {
  if (!Array.isArray(values)) return [];
  const out: string[] = [];
  for (const v of values) {
    if (typeof v === 'string' && v) out.push(v);
  }
  return out;
}

function uniqueStrings(values: Iterable<string>): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const v of values) {
    if (!v || seen.has(v)) continue;
    seen.add(v);
    out.push(v);
  }
  return out;
}

function hasBulletArray(map: Record<string, string[]> | null | undefined, sid: string): boolean {
  return Boolean(map && Object.prototype.hasOwnProperty.call(map, sid) && Array.isArray(map[sid]));
}

function normalizeBulletsMap(raw: unknown): Record<string, string[]> {
  if (!isPlainRecord(raw)) return {};
  const out: Record<string, string[]> = {};
  for (const [k, v] of Object.entries(raw)) {
    if (Array.isArray(v)) {
      out[k] = v.filter((line): line is string => typeof line === 'string');
    }
  }
  return out;
}

/**
 * 구판 이력서 여부 판단. resume_layout.py와 동일하게 source_link_snapshot 키 유무만 본다.
 */
export function isLegacyResumeContent(content: Record<string, unknown> | null | undefined): boolean {
  if (!isPlainRecord(content)) return true;
  return !Object.prototype.hasOwnProperty.call(content, 'source_link_snapshot');
}

/**
 * 서버가 내려준 구판 안전 불릿 맵을 읽는다.
 * OutputItem 최상위(권장) 또는 content 내부의 legacy_bullets_by_source를 모두 허용한다.
 */
export function readServerLegacyBullets(
  output: ResumeOutputWithLegacy | null | undefined
): Record<string, string[]> | null {
  if (!output) return null;
  if (isPlainRecord(output.legacy_bullets_by_source)) {
    return normalizeBulletsMap(output.legacy_bullets_by_source);
  }
  if (isPlainRecord(output.content) && isPlainRecord(output.content.legacy_bullets_by_source)) {
    return normalizeBulletsMap(output.content.legacy_bullets_by_source);
  }
  return null;
}

/**
 * resume_layout.clean_text와 같은 규칙으로 안내문·메모·자리표시자만 걷는다.
 * 저장된 사용자 원문은 바꾸지 않고 미리보기/출력 판정에만 쓴다.
 */
export function cleanResumeNoteText(value: unknown): string {
  if (typeof value !== 'string') return '';
  const kept: string[] = [];
  for (const rawLine of value.split(/\r?\n/)) {
    const line = rawLine.replace(INLINE_NOTE_RE, '');
    if (NOTE_LINE_RE.test(line) || PLACEHOLDER_RE.test(line) || RESUME_HINTS.has(line.trim())) {
      continue;
    }
    kept.push(line);
  }
  return kept.join('\n').trim();
}

export function cleanCredentialTitle(value: unknown): string {
  const text = typeof value === 'string' ? value.trim() : '';
  if (!text || SOURCE_TITLES.has(text)) return '';
  return cleanResumeNoteText(text);
}

/**
 * 소스 숫자 목록 중 확인 전이거나 그대로 공개할 수 없는 값만 뽑는다.
 */
export function getWithheldNumbers(source: SourceItem | null | undefined): string[] {
  const out: string[] = [];
  for (const row of source?.numbers || []) {
    const val = typeof row?.value === 'string' ? row.value.trim() : '';
    if (!val) continue;
    if (row.checked !== '확인됨' || row.public !== '그대로 써도 됨') {
      out.push(val);
    }
  }
  return out;
}

function hasPrivateMarker(text: string): boolean {
  let decoded = text;
  try {
    decoded = decodeURIComponent(text);
  } catch {
    decoded = text;
  }
  return PRIVATE_MARKER_RE.test(decoded) || HINT_LINES.has(text.trim());
}

function containsWithheldValue(text: string, withheld: string[]): boolean {
  if (!withheld.length) return false;
  return withheld.some((val) => Boolean(val) && text.includes(val));
}

function filterExportText(
  value: unknown,
  withheld: string[],
  opts?: { sentences?: boolean }
): { text: string; filtered: boolean } {
  const raw = typeof value === 'string' ? value.trim() : '';
  if (!raw) return { text: '', filtered: false };

  const cleaned = cleanResumeNoteText(raw);
  const noteRemoved = cleaned !== raw;
  if (!cleaned) return { text: '', filtered: true };
  if (hasPrivateMarker(cleaned)) return { text: '', filtered: true };

  if (!containsWithheldValue(cleaned, withheld)) {
    return { text: cleaned, filtered: noteRemoved };
  }

  if (opts?.sentences) {
    const parts = cleaned
      .split(SENTENCE_SPLIT_RE)
      .map((s) => s.trim())
      .filter(Boolean);
    const kept = parts.filter((s) => !hasPrivateMarker(s) && !containsWithheldValue(s, withheld));
    return { text: kept.join(' '), filtered: true };
  }

  return { text: '', filtered: true };
}

export function safeSourceDisplayTitle(source: SourceItem | null | undefined): string {
  if (!source) return '제목 없는 경험';
  const withheld = getWithheldNumbers(source);
  const cleanTitle = filterExportText(source.title, withheld).text;
  if (cleanTitle) return cleanTitle;
  const cleanOrg = filterExportText(source.org, withheld).text;
  if (cleanOrg) return cleanOrg;
  return '제목 없는 경험';
}

function safeSourceMeta(source: SourceItem, withheld: string[]): { org: string; period: string; meta: string } {
  const org = filterExportText(source.org, withheld).text;
  const period = filterExportText(source.period, withheld).text;
  const meta = [org, period].filter(Boolean).join(' · ');
  return { org, period, meta };
}

/**
 * resume_layout.py::build 및 pdf_gen.py/editable.py와 같은 순서·제외·대표·출력 기준으로
 * 이력서 화면의 활성 경험·제외 경험·이력/자격 목록을 계산한다.
 *
 * 중요: 구판(source_link_snapshot 없음)에서 bullets_by_source에 키가 없는 연결 경험은
 * 서버가 내려준 legacyBulletsBySource만 사용하며, 원문 blocks(action/result_metric/result_qual)를
 * 임의로 부활시키지 않는다.
 */
export function resolveResumeRows(input: ResolveResumeRowsInput): ResolvedResumeRows {
  const sources = input.sources || [];
  const rawContent = isPlainRecord(input.content) ? input.content : {};
  const legacy = isLegacyResumeContent(rawContent);
  const linked = normalizeSourceIds(input.linkedSourceIds);
  const linkedSet = new Set(linked);

  const sourceOrder =
    input.sourceOrder !== undefined
      ? normalizeSourceIds(input.sourceOrder)
      : normalizeSourceIds(rawContent.source_order);
  const excludedList =
    input.excludedIds !== undefined
      ? normalizeSourceIds(input.excludedIds)
      : normalizeSourceIds(rawContent.excluded_source_ids);
  const excludedSet = new Set(excludedList);

  const bulletsMap =
    input.bulletsBySource !== undefined
      ? normalizeBulletsMap(input.bulletsBySource)
      : normalizeBulletsMap(rawContent.bullets_by_source);

  const legacyMap =
    input.legacyBulletsBySource !== undefined
      ? input.legacyBulletsBySource
        ? normalizeBulletsMap(input.legacyBulletsBySource)
        : null
      : isPlainRecord(rawContent.legacy_bullets_by_source)
        ? normalizeBulletsMap(rawContent.legacy_bullets_by_source)
        : null;

  const byId = new Map<string, SourceItem>();
  for (const s of sources) {
    if (s && s.id && s.kind !== 'credential') {
      byId.set(s.id, s);
    }
  }

  const order = uniqueStrings([...sourceOrder, ...linked, ...Object.keys(bulletsMap)]);
  const fallbackSet = legacy
    ? new Set(linked.filter((sid) => !hasBulletArray(bulletsMap, sid)))
    : new Set<string>();

  const activeIds: string[] = [];
  const excludedIds: string[] = [];

  for (const sid of order) {
    if (!byId.has(sid)) continue;
    if (excludedSet.has(sid)) {
      excludedIds.push(sid);
    } else if (fallbackSet.has(sid) || hasBulletArray(bulletsMap, sid)) {
      activeIds.push(sid);
    }
  }

  const rawLead =
    input.leadSourceId !== undefined
      ? input.leadSourceId
      : typeof rawContent.lead_source_id === 'string'
        ? rawContent.lead_source_id
        : '';
  const leadApplied = Boolean(rawLead && linkedSet.has(rawLead) && activeIds.includes(rawLead));
  if (leadApplied) {
    const idx = activeIds.indexOf(rawLead);
    activeIds.splice(idx, 1);
    activeIds.unshift(rawLead);
  }

  const active: ResumeExperienceRow[] = activeIds.map((sid) => {
    const source = byId.get(sid)!;
    const withheld = getWithheldNumbers(source);
    const { org, period, meta } = safeSourceMeta(source, withheld);
    const visibleTags = (source.tags || [])
      .map((tag) => filterExportText(tag, withheld).text)
      .filter(Boolean);

    let bullets: string[];
    let bulletOrigin: ResumeBulletOrigin;
    let hasExportFilteredBullets = false;
    let printableBulletCount = 0;

    if (hasBulletArray(bulletsMap, sid)) {
      bullets = bulletsMap[sid];
      bulletOrigin = 'saved';
      for (const line of bullets) {
        if (!line.trim()) continue;
        const checked = filterExportText(line, withheld, { sentences: true });
        if (checked.filtered) hasExportFilteredBullets = true;
        if (checked.text) printableBulletCount += 1;
      }
    } else if (legacyMap && hasBulletArray(legacyMap, sid)) {
      bullets = legacyMap[sid];
      bulletOrigin = 'legacy';
      printableBulletCount = bullets.filter((line) => line.trim()).length;
    } else {
      bullets = [];
      bulletOrigin = 'legacy_unavailable';
    }

    const willPrint = Boolean(org || period || visibleTags.length > 0 || printableBulletCount > 0);
    return {
      source,
      displayTitle: safeSourceDisplayTitle(source),
      displayMeta: meta,
      bullets,
      bulletOrigin,
      isLead: leadApplied && sid === rawLead,
      willPrint,
      hasExportFilteredBullets,
      visibleTags,
    };
  });

  const excluded: ResumeExcludedRow[] = excludedIds.map((sid) => {
    const source = byId.get(sid)!;
    const withheld = getWithheldNumbers(source);
    return {
      source,
      displayTitle: safeSourceDisplayTitle(source),
      displayMeta: safeSourceMeta(source, withheld).meta,
    };
  });

  const credentials: ResumeCredentialRow[] = [];
  let hiddenCredentialCount = 0;
  for (const c of sources) {
    if (!c || c.kind !== 'credential') continue;
    if (excludedSet.has(c.id)) {
      hiddenCredentialCount += 1;
      continue;
    }
    const blocks = c.blocks || {};
    const title = cleanCredentialTitle(c.title);
    const org = cleanResumeNoteText(c.org) || title;
    let role = cleanResumeNoteText(blocks.role) || title;
    if (role === org) {
      role = cleanResumeNoteText(blocks.detail);
    }
    const period = cleanResumeNoteText(c.period);
    if (!org && !role && !period) {
      hiddenCredentialCount += 1;
      continue;
    }
    const category = cleanResumeNoteText(blocks.category) || '이력';
    credentials.push({ source: c, category, org, sub: role, period });
  }

  return { legacy, active, excluded, credentials, hiddenCredentialCount };
}

/**
 * 제외된 경험·휴지통 경험의 기존 슬롯을 유지한 채 활성 경험만 위/아래로 이동한다.
 */
export function reorderResumeSourceOrder(params: {
  currentOrder: string[];
  activeIds: string[];
  excludedIds: string[];
  targetId: string;
  delta: -1 | 1;
  leadSourceId?: string;
}): { changed: boolean; nextOrder: string[]; clearLead: boolean } {
  const { currentOrder, activeIds, excludedIds, targetId, delta, leadSourceId } = params;
  const movedActive = moveResumeSourceId(activeIds, targetId, delta);
  const unchanged =
    movedActive.length === activeIds.length && movedActive.every((id, idx) => id === activeIds[idx]);
  if (unchanged) {
    return { changed: false, nextOrder: currentOrder, clearLead: false };
  }

  const activeSet = new Set(activeIds);
  const baseOrder = uniqueStrings([...currentOrder, ...activeIds, ...excludedIds]);
  let cursor = 0;
  const nextOrder = baseOrder.map((id) => (activeSet.has(id) ? movedActive[cursor++] : id));
  while (cursor < movedActive.length) {
    nextOrder.push(movedActive[cursor++]);
  }

  const clearLead = Boolean(leadSourceId && activeSet.has(leadSourceId) && movedActive[0] !== leadSourceId);
  return { changed: true, nextOrder, clearLead };
}

/**
 * 제외한 경험을 복원할 때 기존 사용자 불릿·저장된 빈 목록·구판 연결 상태를 유지한다.
 * 신판(또는 연결 해제 상태)에서 bullets_by_source 키가 없던 항목만 빈 목록([])으로 열어
 * 원문 부활 없이 바로 편집 가능하고 출력 기준과 일치하게 만든다.
 */
export function prepareRestoreResumeSource(params: {
  sourceId: string;
  excludedIds: string[];
  bulletsBySource: Record<string, string[]>;
  linkedSourceIds: string[];
  content: Record<string, unknown> | null | undefined;
}): {
  nextExcludedIds: string[];
  nextBulletsBySource: Record<string, string[]>;
  bulletsChanged: boolean;
} {
  const { sourceId, excludedIds, bulletsBySource, linkedSourceIds, content } = params;
  const nextExcludedIds = excludedIds.filter((id) => id !== sourceId);
  const hasSaved = hasBulletArray(bulletsBySource, sourceId);
  const legacy = isLegacyResumeContent(content);
  const isLinked = normalizeSourceIds(linkedSourceIds).includes(sourceId);

  if (!hasSaved && (!legacy || !isLinked)) {
    return {
      nextExcludedIds,
      nextBulletsBySource: { ...bulletsBySource, [sourceId]: [] },
      bulletsChanged: true,
    };
  }
  return {
    nextExcludedIds,
    nextBulletsBySource: bulletsBySource,
    bulletsChanged: false,
  };
}

/**
 * 불릿 입력칸을 떠날 때(blur) 실제로 수정된 키만 정리한다.
 * 다른 칸(제목·요약)이 수정 중이더라도 손대지 않은 구판 카드에 빈 목록을 덮어쓰지 않는다.
 */
export function cleanBulletsForBlur(params: {
  sourceId: string;
  bulletsBySource: Record<string, string[]>;
  bulletsDirty: boolean;
}): { shouldSave: boolean; nextBulletsBySource: Record<string, string[]> } {
  const { sourceId, bulletsBySource, bulletsDirty } = params;
  if (!hasBulletArray(bulletsBySource, sourceId)) {
    return { shouldSave: false, nextBulletsBySource: bulletsBySource };
  }
  const current = bulletsBySource[sourceId];
  const hasBlankLine = current.some((line) => line.trim() === '');
  if (!bulletsDirty && !hasBlankLine) {
    return { shouldSave: false, nextBulletsBySource: bulletsBySource };
  }
  const clean = current.map((line) => line.trim()).filter(Boolean);
  return {
    shouldSave: true,
    nextBulletsBySource: { ...bulletsBySource, [sourceId]: clean },
  };
}

/**
 * 뺀 경험이나 빈 경험 때문에 PDF·Word에서 빠질 자동 역량(auto_skills)만 찾는다.
 */
export function getHiddenAutoSkills(
  skills: string[],
  content: Record<string, unknown> | null | undefined,
  activeRows: ResumeExperienceRow[]
): string[] {
  const autoSkills = new Set(normalizeSourceIds(isPlainRecord(content) ? content.auto_skills : []));
  if (autoSkills.size === 0) return [];
  const visibleTags = new Set<string>();
  for (const row of activeRows) {
    if (!row.willPrint) continue;
    for (const tag of row.visibleTags) visibleTags.add(tag);
  }
  return skills.filter((sk) => {
    const cleaned = cleanResumeNoteText(sk);
    return Boolean(cleaned) && autoSkills.has(cleaned) && !visibleTags.has(cleaned);
  });
}

/**
 * 맞춤법·중복 검사에 넘길 이력서 텍스트.
 * 원문 blocks로 되돌아가지 않고 실제로 화면·출력에 실리는 활성 행의 불릿만 모은다.
 */
export function buildResumePreviewText(
  headline: string,
  summary: string,
  activeRows: ResumeExperienceRow[]
): string {
  const parts: string[] = [];
  if ((headline || '').trim()) parts.push(headline.trim());
  if ((summary || '').trim()) parts.push(summary.trim());
  for (const row of activeRows) {
    for (const line of row.bullets) {
      if (String(line || '').trim()) parts.push(String(line).trim());
    }
  }
  return parts.join('\n');
}

/** 첫인상은 인쇄되는 첫 항목만 읽는다. 제목만 남은 첫 항목을 건너뛰어 뒷글을 보내지 않는다. */
export function resumeReading(headline: string, summary: string, rows: ResumeExperienceRow[]) {
  const first = rows.find(row => row.willPrint);
  const header = [headline, summary].some(t => t.trim());
  const hasWritten = rows.some(row => row.bulletOrigin === 'saved' && row.bullets.some(s => s.trim()));
  const firstText = first?.bulletOrigin === 'saved' && first.bullets.some(b =>
    filterExportText(b, getWithheldNumbers(first.source), { sentences: true }).text);
  const ready = Boolean(header || firstText);
  let hint = '';
  if (!ready && hasWritten) {
    hint = '첫인상은 제목·요약과 첫 경험만 읽어요. 첫 경험에 공개할 수 있는 설명을 쓰거나, 읽어 볼 경험을 맨 앞으로 옮겨 주세요.';
  }
  return { ready, hint };
}
