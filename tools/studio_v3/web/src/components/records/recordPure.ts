import type { SourceItem } from '../../types';

export type RecordKind = 'career' | 'project';

export interface RecordEntry {
  source_id: string;
  title: string;
  org: string;
  period: string;
  role: string;
  context: string;
  decision: string;
  action: string;
  result: string;
  tools: string;
  link: string;
}

export interface RecordContent {
  headline: string;
  summary: string;
  entries: RecordEntry[];
}

export const RECORD_ENTRY_KEYS = [
  'source_id',
  'title',
  'org',
  'period',
  'role',
  'context',
  'decision',
  'action',
  'result',
  'tools',
  'link',
] as const;

export type RecordEntryKey = (typeof RECORD_ENTRY_KEYS)[number];
export type EditableEntryField = Exclude<RecordEntryKey, 'source_id'>;
export type NarrativeField = 'context' | 'decision' | 'action' | 'result';

export interface RemovedRecordEntry {
  entry: RecordEntry;
  index: number;
}

export interface EntryGapReport {
  missingKeys: EditableEntryField[];
  filledCoreCount: number;
  totalCoreCount: number;
}

export interface EvidenceBlockView {
  key: string;
  label: string;
  text: string;
  isLongRaw?: boolean;
}

export type SeedOmissionReason = 'number' | 'private_or_hint' | 'link' | 'other';

export interface SeedOmissionField {
  field: EditableEntryField;
  mode: 'cleared' | 'partial';
  reasons: SeedOmissionReason[];
}

export interface SeedOmissionInfo {
  fields: SeedOmissionField[];
}

export interface ServerSeedOmissionNotice {
  fields?: string[];
  reasons?: Record<string, string[]>;
  cleared?: string[];
  partial?: string[];
}

export type SeedApiResponse =
  | RecordEntry
  | { entry: RecordEntry; omitted?: ServerSeedOmissionNotice | null };

export interface RecordCopy {
  docName: string;
  itemNoun: string;
  headlineLabel: string;
  headlinePlaceholder: string;
  summaryLabel: string;
  summaryPlaceholder: string;
  addButtonLabel: string;
  emptySourcesTitle: string;
  emptySourcesBody: string;
  emptyEntriesTitle: string;
  emptyEntriesBody: string;
  titleLabel: string;
  titlePlaceholder: string;
  orgLabel: string;
  orgPlaceholder: string;
  periodLabel: string;
  periodPlaceholder: string;
  roleLabel: string;
  rolePlaceholder: string;
  narrativeLabels: Record<NarrativeField, { label: string; short: string; placeholder: string; helper: string }>;
  toolsLabel: string;
  toolsPlaceholder: string;
  linkLabel: string;
  linkPlaceholder: string;
}

const CORE_GAP_FIELDS: readonly EditableEntryField[] = [
  'title',
  'role',
  'context',
  'decision',
  'action',
  'result',
];

const FIELD_SHORT_LABELS: Record<EditableEntryField, string> = {
  title: '제목',
  org: '소속',
  period: '기간',
  role: '내 역할',
  context: '원래 문제',
  decision: '고민과 선택',
  action: '내가 한 일',
  result: '달라진 점',
  tools: '도구·기술',
  link: '증빙 링크',
};

const SOURCE_BLOCK_ORDER: readonly { key: string; label: string; isLongRaw?: boolean }[] = [
  { key: 'summary', label: '한 줄 핵심' },
  { key: 'role', label: '역할 · 직책' },
  { key: 'context', label: '배경 · 문제' },
  { key: 'decision', label: '핵심 선택과 이유' },
  { key: 'action', label: '내가 직접 한 행동' },
  { key: 'result_qual', label: '바뀐 모습(글)' },
  { key: 'result_metric', label: '성과 메모' },
  { key: 'insight', label: '배운 점 · 직무 연결' },
  { key: 'topic', label: '주제' },
  { key: 'stance', label: '핵심 관점' },
  { key: 'story', label: '근거 경험' },
  { key: 'future', label: '현업 적용 방향' },
  { key: 'caption', label: '자료 설명' },
  { key: 'link_url', label: '링크 주소' },
  { key: 'related_note', label: '연결 메모' },
  { key: 'category', label: '분류' },
  { key: 'detail', label: '세부 내용' },
  { key: 'proof', label: '증빙 메모' },
  { key: 'raw_text', label: '원문 메모', isLongRaw: true },
];

const FIELD_TO_EVIDENCE_KEYS: Record<EditableEntryField, readonly string[]> = {
  title: ['summary', 'topic', 'caption'],
  org: ['summary', 'category'],
  period: ['summary'],
  role: ['role', 'summary', 'action'],
  context: ['context', 'story', 'caption'],
  decision: ['decision', 'stance'],
  action: ['action', 'detail'],
  result: ['result_qual', 'result_metric', '__numbers__'],
  tools: ['__tags__', 'action'],
  link: ['link_url', '__attachments__'],
};

function toStr(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

export function sanitizeRecordEntry(raw: Partial<RecordEntry> | null | undefined): RecordEntry | null {
  if (!raw || typeof raw !== 'object') return null;
  const sourceId = toStr(raw.source_id).trim();
  if (!sourceId) return null;
  return {
    source_id: sourceId,
    title: toStr(raw.title),
    org: toStr(raw.org),
    period: toStr(raw.period),
    role: toStr(raw.role),
    context: toStr(raw.context),
    decision: toStr(raw.decision),
    action: toStr(raw.action),
    result: toStr(raw.result),
    tools: toStr(raw.tools),
    link: toStr(raw.link),
  };
}

export function sanitizeRecordContent(value: RecordContent | null | undefined): RecordContent {
  const seen = new Set<string>();
  const entries: RecordEntry[] = [];
  const rawEntries = Array.isArray(value?.entries) ? value.entries : [];
  for (const item of rawEntries) {
    const clean = sanitizeRecordEntry(item);
    if (!clean || seen.has(clean.source_id)) continue;
    seen.add(clean.source_id);
    entries.push(clean);
  }
  return {
    headline: toStr(value?.headline),
    summary: toStr(value?.summary),
    entries,
  };
}

export function updateRecordHeadline(content: RecordContent, headline: string): RecordContent {
  const clean = sanitizeRecordContent(content);
  return {
    headline,
    summary: clean.summary,
    entries: clean.entries,
  };
}

export function updateRecordSummary(content: RecordContent, summary: string): RecordContent {
  const clean = sanitizeRecordContent(content);
  return {
    headline: clean.headline,
    summary,
    entries: clean.entries,
  };
}

export function updateRecordEntryField(
  content: RecordContent,
  sourceId: string,
  field: EditableEntryField,
  nextVal: string,
): RecordContent {
  const clean = sanitizeRecordContent(content);
  return {
    headline: clean.headline,
    summary: clean.summary,
    entries: clean.entries.map((entry) => {
      if (entry.source_id !== sourceId) return entry;
      return {
        ...entry,
        [field]: nextVal,
      };
    }),
  };
}

export function moveRecordEntry(
  content: RecordContent,
  sourceId: string,
  delta: -1 | 1,
): RecordContent {
  const clean = sanitizeRecordContent(content);
  const idx = clean.entries.findIndex((entry) => entry.source_id === sourceId);
  const nextIdx = idx + delta;
  if (idx < 0 || nextIdx < 0 || nextIdx >= clean.entries.length) {
    return clean;
  }
  const entries = [...clean.entries];
  const [moved] = entries.splice(idx, 1);
  entries.splice(nextIdx, 0, moved);
  return {
    headline: clean.headline,
    summary: clean.summary,
    entries,
  };
}

export function removeRecordEntry(
  content: RecordContent,
  sourceId: string,
): { next: RecordContent; removed: RemovedRecordEntry | null } {
  const clean = sanitizeRecordContent(content);
  const index = clean.entries.findIndex((entry) => entry.source_id === sourceId);
  if (index < 0) {
    return { next: clean, removed: null };
  }
  const entry = clean.entries[index];
  const entries = clean.entries.filter((item) => item.source_id !== sourceId);
  return {
    next: {
      headline: clean.headline,
      summary: clean.summary,
      entries,
    },
    removed: { entry, index },
  };
}

export function restoreRecordEntry(
  content: RecordContent,
  removed: RemovedRecordEntry,
): RecordContent {
  const clean = sanitizeRecordContent(content);
  const cleanEntry = sanitizeRecordEntry(removed.entry);
  if (!cleanEntry) return clean;
  if (clean.entries.some((item) => item.source_id === cleanEntry.source_id)) {
    return clean;
  }
  const insertAt = Math.max(0, Math.min(removed.index, clean.entries.length));
  const entries = [...clean.entries];
  entries.splice(insertAt, 0, cleanEntry);
  return {
    headline: clean.headline,
    summary: clean.summary,
    entries,
  };
}

export function getAvailableSources(sources: SourceItem[], content: RecordContent): SourceItem[] {
  const used = new Set(sanitizeRecordContent(content).entries.map((entry) => entry.source_id));
  return sources.filter((source) => Boolean(source.id) && !used.has(source.id));
}

export function analyzeEntryGaps(entry: RecordEntry): EntryGapReport {
  const missingKeys: EditableEntryField[] = [];
  for (const key of CORE_GAP_FIELDS) {
    if (!entry[key].trim()) {
      missingKeys.push(key);
    }
  }
  return {
    missingKeys,
    filledCoreCount: CORE_GAP_FIELDS.length - missingKeys.length,
    totalCoreCount: CORE_GAP_FIELDS.length,
  };
}

export function getFieldShortLabel(field: EditableEntryField): string {
  return FIELD_SHORT_LABELS[field];
}

export function getSourceEvidenceBlocks(source: SourceItem | null | undefined): EvidenceBlockView[] {
  if (!source || !source.blocks || typeof source.blocks !== 'object') return [];
  const seen = new Set<string>();
  const out: EvidenceBlockView[] = [];
  for (const spec of SOURCE_BLOCK_ORDER) {
    const raw = source.blocks[spec.key];
    if (typeof raw === 'string' && raw.trim()) {
      seen.add(spec.key);
      out.push({
        key: spec.key,
        label: spec.label,
        text: raw.trim(),
        isLongRaw: spec.isLongRaw,
      });
    }
  }
  for (const [key, raw] of Object.entries(source.blocks)) {
    if (seen.has(key)) continue;
    if (typeof raw === 'string' && raw.trim()) {
      out.push({
        key,
        label: key,
        text: raw.trim(),
      });
    }
  }
  return out;
}

export function getHighlightedEvidenceKeys(field: EditableEntryField | null): Set<string> {
  if (!field) return new Set();
  return new Set(FIELD_TO_EVIDENCE_KEYS[field] || []);
}

/** 원자료와 옮긴 문장이 다를 때만 대조를 권한다. 공개 여부는 추측하지 않는다. */
export function hasOmittedQuantity(source: SourceItem | null | undefined, field: NarrativeField, written: string): boolean {
  if (!source) return false;
  const key = field === 'result' ? 'result_qual' : field;
  const original = toStr(source.blocks?.[key] || (field === 'result' ? source.blocks?.result : ''));
  const quantities = original.match(/\d[\d,.]*(?:%|건|회|명|개월|시간|년|일)?|(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*(?:번|명|건|개|달|해)(?![가-힣])/g);
  return !!quantities?.some(q => !written.includes(q));
}

const EDITABLE_FIELD_SET = new Set<string>(RECORD_ENTRY_KEYS.filter((k) => k !== 'source_id'));
const VALID_OMISSION_REASONS = new Set<SeedOmissionReason>(['number', 'private_or_hint', 'link', 'other']);

/**
 * 서버가 별도 메타(omitted)로 내려준 칸 이름과 사유 코드만 정규화한다.
 * 클라이언트에서 원자료 숫자 가리기를 따로 추측하지 않으며, 옛 서버 응답 등 메타가 없으면 null을 돌려준다.
 */
export function normalizeSeedOmissionNotice(
  seededEntry: RecordEntry,
  serverNotice?: ServerSeedOmissionNotice | null,
): SeedOmissionInfo | null {
  if (!serverNotice || typeof serverNotice !== 'object' || !Array.isArray(serverNotice.fields)) {
    return null;
  }
  const clearedSet = new Set(Array.isArray(serverNotice.cleared) ? serverNotice.cleared : []);
  const partialSet = new Set(Array.isArray(serverNotice.partial) ? serverNotice.partial : []);
  const rawReasonsMap =
    serverNotice.reasons && typeof serverNotice.reasons === 'object' ? serverNotice.reasons : null;
  const seen = new Set<EditableEntryField>();
  const fields: SeedOmissionField[] = [];
  for (const rawKey of serverNotice.fields) {
    if (typeof rawKey !== 'string' || !EDITABLE_FIELD_SET.has(rawKey)) continue;
    const field = rawKey as EditableEntryField;
    if (seen.has(field)) continue;
    seen.add(field);
    const rawList =
      rawReasonsMap && Object.prototype.hasOwnProperty.call(rawReasonsMap, field)
        ? rawReasonsMap[field]
        : null;
    const reasons: SeedOmissionReason[] = [];
    if (Array.isArray(rawList)) {
      for (const r of rawList) {
        if (typeof r === 'string' && VALID_OMISSION_REASONS.has(r as SeedOmissionReason)) {
          const reason = r as SeedOmissionReason;
          if (!reasons.includes(reason)) reasons.push(reason);
        }
      }
    }
    const mode: 'cleared' | 'partial' = clearedSet.has(field)
      ? 'cleared'
      : partialSet.has(field)
        ? 'partial'
        : !seededEntry[field].trim()
          ? 'cleared'
          : 'partial';
    fields.push({
      field,
      mode,
      reasons: reasons.length > 0 ? reasons : ['other'],
    });
  }
  return fields.length > 0 ? { fields } : null;
}

/**
 * POST /targets/{id}/record-entry 응답을 11칸 RecordEntry와 별도 안내 메타로 분리한다.
 * 옛 서버의 평탄 11칸 JSON 응답에서는 안내를 추정하지 않고 notice: null을 돌려준다.
 */
export function unpackSeedEntryResponse(
  raw: SeedApiResponse | null | undefined,
): { entry: RecordEntry; notice: SeedOmissionInfo | null } {
  if (raw && typeof raw === 'object' && 'entry' in raw && raw.entry && typeof raw.entry === 'object') {
    const entry = sanitizeRecordEntry(raw.entry);
    if (!entry) throw new Error('경험 항목을 불러오지 못했어요. 다시 시도해 주세요.');
    return {
      entry,
      notice: normalizeSeedOmissionNotice(entry, raw.omitted),
    };
  }
  const entry = sanitizeRecordEntry(raw as Partial<RecordEntry>);
  if (!entry) throw new Error('경험 항목을 불러오지 못했어요. 다시 시도해 주세요.');
  return { entry, notice: null };
}

export function pruneSeedOmissionField(
  info: SeedOmissionInfo | undefined,
  field: EditableEntryField,
): SeedOmissionInfo | undefined {
  if (!info || info.fields.length === 0) return undefined;
  const remaining = info.fields.filter((f) => f.field !== field);
  return remaining.length > 0 ? { fields: remaining } : undefined;
}

export function formatSeedOmissionMessage(info: SeedOmissionInfo): string {
  const labels = info.fields.map((f) => FIELD_SHORT_LABELS[f.field]).join(' · ');
  const allReasons = new Set(info.fields.flatMap((f) => f.reasons));
  if (allReasons.size === 1 && allReasons.has('number')) {
    return `자동 옮기기에서 일부 내용을 비우거나 줄였어요 (${labels}). 확인 전이거나 공개 제한된 숫자가 든 문장은 자동으로 넣지 않아요. 원자료 대조에서 확인한 뒤 직접 적어 주세요.`;
  }
  if (allReasons.size === 1 && allReasons.has('link')) {
    return `자동 옮기기에서 증빙 링크를 옮기지 않았어요. 공개된 웹 주소(http:// 또는 https://)만 자동으로 옮겨요. 원자료 대조에서 확인해 주세요.`;
  }
  if (allReasons.size === 1 && allReasons.has('private_or_hint')) {
    return `자동 옮기기에서 일부 내용을 옮기지 않았어요 (${labels}). 로컬 경로나 내부 표시 등 공개할 수 없는 표현은 자동으로 넣지 않아요. 원자료 대조에서 확인한 뒤 직접 적어 주세요.`;
  }
  return `자동 옮기기에서 원자료 일부를 그대로 옮기지 않았어요 (${labels}). 확인 전 숫자나 공개할 수 없는 표현, 주소 형식 등이 있으면 안전을 위해 제외해요. 원자료 대조에서 확인한 뒤 직접 적어 주세요.`;
}

export function sourceHasEvidenceForField(source: SourceItem | null | undefined, field: EditableEntryField): boolean {
  if (!source) return false;
  const targets = FIELD_TO_EVIDENCE_KEYS[field] || [];
  for (const key of targets) {
    if (key === '__numbers__') {
      if ((source.numbers || []).some((n) => Boolean((n.value || '').trim()))) return true;
      continue;
    }
    if (key === '__tags__') {
      if ((source.tags || []).some((t) => Boolean(t.trim()))) return true;
      continue;
    }
    if (key === '__attachments__') {
      if ((source.attachments || []).length > 0) return true;
      continue;
    }
    const text = source.blocks?.[key];
    if (typeof text === 'string' && text.trim()) return true;
  }
  return false;
}

export function safeHttpUrl(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return parsed.href;
    }
    return null;
  } catch {
    return null;
  }
}

export function splitToolsDisplay(tools: string): string[] {
  return tools
    .split(/[,·/|]+/)
    .map((part) => part.trim())
    .filter(Boolean);
}

export function getRecordCopy(kind: RecordKind): RecordCopy {
  if (kind === 'project') {
    return {
      docName: '프로젝트 정리',
      itemNoun: '프로젝트',
      headlineLabel: '한 줄 제목',
      headlinePlaceholder: '이 프로젝트 정리를 대표하는 한 줄을 적어 주세요',
      summaryLabel: '전체 요약',
      summaryPlaceholder: '어떤 문제를 어떤 방식으로 풀어 왔는지 2~3문장으로 묶어 주세요',
      addButtonLabel: '프로젝트 추가',
      emptySourcesTitle: '연결된 원자료가 아직 없어요',
      emptySourcesBody: '프로젝트 정리는 연결한 내 경험 원자료에서 직접 골라 채워요. 먼저 이 지원서에 쓸 원자료를 연결해 주세요.',
      emptyEntriesTitle: '정리할 프로젝트를 골라 주세요',
      emptyEntriesBody: '아래 연결된 원자료에서 항목을 고르면 원자료 내용을 바탕으로 초안을 채워 드려요.',
      titleLabel: '프로젝트명',
      titlePlaceholder: '프로젝트 이름을 적어 주세요',
      orgLabel: '소속 · 맥락',
      orgPlaceholder: '팀, 회사, 학회 또는 개인 프로젝트',
      periodLabel: '기간',
      periodPlaceholder: '시작 ~ 종료 기간을 적어 주세요',
      roleLabel: '내 역할 · 범위',
      rolePlaceholder: '팀 몫과 구분해 내가 직접 맡은 범위',
      narrativeLabels: {
        context: {
          label: '원래 문제 · 출발선',
          short: '문제',
          placeholder: '프로젝트를 시작할 때 해결하려던 문제와 처음 상태를 적어 주세요',
          helper: '처음 막혀 있던 지점이나 기준선을 사실대로 적어요.',
        },
        decision: {
          label: '고민과 선택',
          short: '선택',
          placeholder: '고민했던 대안들과 지금 방식을 택한 이유를 적어 주세요',
          helper: '트레이드오프와 내가 세운 판단 기준을 남겨요.',
        },
        action: {
          label: '내가 직접 한 일',
          short: '행동',
          placeholder: '설계, 구현, 실험, 조율 가운데 내가 직접 수행한 일을 적어 주세요',
          helper: '팀 성과가 아니라 내가 직접 움직인 내용만 적어요.',
        },
        result: {
          label: '달라진 점 · 결과',
          short: '결과',
          placeholder: '관찰된 변화나 결과를 적어 주세요 (숫자가 없어도 괜찮아요)',
          helper: '확인된 사실과 달라진 장면만 담백하게 적어요.',
        },
      },
      toolsLabel: '도구 · 기술',
      toolsPlaceholder: '실제로 사용한 기술, 도구, 프레임워크를 적어 주세요',
      linkLabel: '증빙 링크',
      linkPlaceholder: '확인할 수 있는 일반 웹 주소 (https://...)',
    };
  }

  return {
    docName: '경력기술서',
    itemNoun: '경력 항목',
    headlineLabel: '한 줄 제목',
    headlinePlaceholder: '이 경력기술서를 대표하는 한 줄을 적어 주세요',
    summaryLabel: '핵심 요약',
    summaryPlaceholder: '연결한 경력들을 관통하는 담당 영역과 일하는 방식을 2~3문장으로 적어 주세요',
    addButtonLabel: '경력 항목 추가',
    emptySourcesTitle: '연결된 원자료가 아직 없어요',
    emptySourcesBody: '경력기술서는 연결한 내 경험 원자료에서 직접 골라 채워요. 먼저 이 지원서에 쓸 원자료를 연결해 주세요.',
    emptyEntriesTitle: '담을 경력 항목을 골라 주세요',
    emptyEntriesBody: '아래 연결된 원자료에서 항목을 고르면 원자료 내용을 바탕으로 초안을 채워 드려요.',
    titleLabel: '경력 · 업무 제목',
    titlePlaceholder: '맡았던 핵심 업무나 과제 이름을 적어 주세요',
    orgLabel: '소속 · 팀',
    orgPlaceholder: '회사, 기관 또는 소속 팀',
    periodLabel: '기간',
    periodPlaceholder: '재직 또는 수행 기간을 적어 주세요',
    roleLabel: '내 역할 · 범위',
    rolePlaceholder: '팀 몫과 구분해 내가 직접 맡은 책임 범위',
    narrativeLabels: {
      context: {
        label: '원래 문제 · 출발선',
        short: '문제',
        placeholder: '업무를 맡았을 때 기존 상황과 해결해야 했던 문제를 적어 주세요',
        helper: '원래 상태와 출발 기준선을 사실대로 적어요.',
      },
      decision: {
        label: '고민과 선택',
        short: '선택',
        placeholder: '여러 대안 사이에서 따진 기준과 선택한 이유를 적어 주세요',
        helper: '현실적인 제약과 트레이드오프를 어떻게 풀었는지 적어요.',
      },
      action: {
        label: '내가 직접 한 일',
        short: '행동',
        placeholder: '기획, 실행, 협업, 개선 가운데 내가 직접 수행한 일을 적어 주세요',
        helper: '내가 직접 책임지고 실행한 행동에 초점을 맞춰요.',
      },
      result: {
        label: '달라진 점 · 결과',
        short: '결과',
        placeholder: '관찰된 변화나 결과를 적어 주세요 (숫자가 없어도 괜찮아요)',
        helper: '확인된 수치나 실제 변화만 적고, 없는 숫자는 비워 둬요.',
      },
    },
    toolsLabel: '도구 · 기술',
    toolsPlaceholder: '실무에서 직접 사용한 도구, 언어, 시스템을 적어 주세요',
    linkLabel: '증빙 링크',
    linkPlaceholder: '확인할 수 있는 일반 웹 주소 (https://...)',
  };
}

export function buildGapAskMessage(
  kind: RecordKind,
  entry: RecordEntry,
  missingKeys: EditableEntryField[],
  sourceTitle?: string,
): string {
  const copy = getRecordCopy(kind);
  const label = entry.title.trim() || sourceTitle?.trim() || `선택한 ${copy.itemNoun}`;
  const targets = missingKeys.slice(0, 1).map((key) => `'${FIELD_SHORT_LABELS[key]}'`).join(', ');
  if (targets) {
    return `${copy.docName}의 「${label}」 항목에서 비어 있는 ${targets} 칸을 내 말로 채우고 싶어요. 연결된 원자료에 없는 사실은 지어내지 말고, 내가 직접 떠올려 적을 수 있게 한 가지만 물어봐 주세요.`;
  }
  return `${copy.docName}의 「${label}」 항목을 더 또렷하게 다듬고 싶어요. 연결된 원자료에 있는 사실만 바탕으로, 더 필요한 내용 하나만 물어봐 주세요.`;
}

export function buildLeadAskMessage(kind: RecordKind, content: RecordContent): string {
  const copy = getRecordCopy(kind);
  const missingLead: string[] = [];
  if (!content.headline.trim()) missingLead.push(copy.headlineLabel);
  if (!content.summary.trim()) missingLead.push(copy.summaryLabel);
  const targetText = missingLead.length > 0 ? missingLead.join('과 ') : `${copy.headlineLabel}과 ${copy.summaryLabel}`;
  return `${copy.docName}의 ${targetText}을 지금 적어 둔 항목 내용과 연결된 원자료 사실만 바탕으로 정리할 수 있게 방향을 제안해 주세요. 없는 사실이나 숫자는 넣지 마세요.`;
}
