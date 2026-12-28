import type { ImportDocCandidate, ImportDocCandidatesResponse } from '../api_docs.ts';
import type { SourceItem } from '../types.ts';
import {
  cleanResumeNoteText,
  getWithheldNumbers,
  isLegacyResumeContent,
  normalizeSourceIds,
  safeSourceDisplayTitle,
} from './resumeRows.ts';

export type ApplicationLevelValue = '' | 'entry' | 'experienced';

export type ResumeImportCandidate = ImportDocCandidate;
export type ResumeImportCandidatesResponse = ImportDocCandidatesResponse;

export interface ResumeTargetIdentity {
  company: string;
  role: string;
  applicationLevel: ApplicationLevelValue;
  applicationLevelLabel: string;
}

export interface ResumeTargetComparison {
  from: ResumeTargetIdentity;
  to: ResumeTargetIdentity;
  companyChanged: boolean;
  roleChanged: boolean;
  levelChanged: boolean;
  hasContextDifference: boolean;
  contextHints: string[];
}

export interface ResumeLinkBoundary {
  destinationLinkedIds: string[] | null;
  hasLinkInfo: boolean;
  linkedIncomingIds: string[];
  unlinkedIncomingIds: string[];
  removedLinkedIds: string[];
  unlinkedLead: boolean;
}

export interface ResumeLeadComparison {
  currentLeadId: string;
  currentLeadTitle: string;
  incomingLeadId: string;
  incomingLeadTitle: string;
  incomingLeadIndex: number | null;
  changed: boolean;
  incomingLeadLinked: boolean | null;
}

export interface ResumeTextFieldDiff {
  key: 'headline' | 'summary' | 'focus_line' | 'skills';
  label: string;
  before: string;
  after: string;
  beforeEmpty: boolean;
  afterEmpty: boolean;
  changed: boolean;
  note?: string;
  addedItems?: string[];
  removedItems?: string[];
}

export type ExperienceDiffStatus =
  | 'added'
  | 'removed'
  | 'moved'
  | 'changed'
  | 'moved_and_changed'
  | 'unchanged';

export interface ResumeExperienceDiffItem {
  sourceId: string;
  title: string;
  meta: string;
  status: ExperienceDiffStatus;
  beforeIndex: number | null;
  afterIndex: number | null;
  wasLead: boolean;
  isLead: boolean;
  linkedToDestination: boolean | null;
  beforeBullets: string[];
  afterBullets: string[];
  beforeExplicitEmpty: boolean;
  afterExplicitEmpty: boolean;
  excludedInIncoming: boolean;
  excludedInCurrent: boolean;
}

export interface ResumeExperienceDiffSummary {
  currentCount: number;
  incomingCount: number;
  counts: {
    added: number;
    removed: number;
    reordered: number;
    textChanged: number;
    unchanged: number;
  };
  included: ResumeExperienceDiffItem[];
  removed: ResumeExperienceDiffItem[];
}

export interface ResumeExcludedSummary {
  count: number;
  titles: string[];
}

export interface ResumeImportDiffModel {
  targetComparison: ResumeTargetComparison;
  linkBoundary: ResumeLinkBoundary;
  leadComparison: ResumeLeadComparison;
  textFieldDiffs: ResumeTextFieldDiff[];
  experienceDiff: ResumeExperienceDiffSummary;
  excludedRetained: ResumeExcludedSummary;
  legacyNotices: string[];
  fallbackMode: boolean;
  hasAnyContentChange: boolean;
}

export interface BuildResumeImportDiffInput {
  currentSnapshot?: ResumeImportCandidate | null;
  candidate: ResumeImportCandidate;
  currentContent?: Record<string, any> | null;
  currentCompany?: string;
  currentRole?: string;
  currentApplicationLevel?: string;
  sources: SourceItem[];
}

export type ImportConflictKind = 'none' | 'destination_changed' | 'source_changed' | 'other_conflict';

export interface ClassifiedImportError {
  isConflict: boolean;
  conflictKind: ImportConflictKind;
  title: string;
  message: string;
  canRefreshPreview: boolean;
  needsParentReload: boolean;
}

interface ResolvedSnapshotView {
  company: string;
  role: string;
  applicationLevel: ApplicationLevelValue;
  updatedAt: string;
  content: Record<string, any>;
  previewSourceIds: string[];
  excludedSourceIds: string[];
  leadSourceId: string;
  focusLine: string;
  headline: string;
  summary: string;
  skills: string[];
  bulletsBySource: Record<string, string[]>;
  explicitEmptySourceIds: Set<string>;
  usedServerPreviewIds: boolean;
  usedFallbackSnapshot: boolean;
  legacyContent: boolean;
  snapshotLinkedIds: string[] | null;
}

function isPlainRecord(value: unknown): value is Record<string, any> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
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

export function normalizeApplicationLevel(raw: unknown): ApplicationLevelValue {
  const value = typeof raw === 'string' ? raw.trim().toLowerCase() : '';
  if (value === 'entry') return 'entry';
  if (value === 'experienced') return 'experienced';
  return '';
}

export function applicationLevelLabel(level: ApplicationLevelValue): string {
  if (level === 'entry') return '신입';
  if (level === 'experienced') return '경력';
  return '';
}

function normalizeText(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function normalizeSkillList(value: unknown): string[] {
  return normalizeSourceIds(value)
    .map((item) => item.trim())
    .filter(Boolean);
}

function normalizeBulletLines(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value
    .filter((line): line is string => typeof line === 'string')
    .map((line) => line.trim())
    .filter(Boolean);
}

function normalizeBulletsRecord(raw: unknown): {
  bullets: Record<string, string[]>;
  explicitEmpty: Set<string>;
} {
  const bullets: Record<string, string[]> = {};
  const explicitEmpty = new Set<string>();
  if (!isPlainRecord(raw)) return { bullets, explicitEmpty };
  for (const [sid, value] of Object.entries(raw)) {
    if (!sid || !Array.isArray(value)) continue;
    const lines = normalizeBulletLines(value);
    bullets[sid] = lines;
    if (lines.length === 0) {
      explicitEmpty.add(sid);
    }
  }
  return { bullets, explicitEmpty };
}

function readSnapshotLinkedIds(content: Record<string, any>): string[] | null {
  const snap = content.source_link_snapshot;
  if (!isPlainRecord(snap) || !Array.isArray(snap.ids)) return null;
  return uniqueStrings(normalizeSourceIds(snap.ids));
}

function safeMetaForSource(source: SourceItem | undefined): string {
  if (!source) return '';
  const withheld = getWithheldNumbers(source);
  const sanitize = (raw: string): string => {
    const cleaned = cleanResumeNoteText(raw);
    if (!cleaned) return '';
    if (withheld.some((val) => val && cleaned.includes(val))) return '';
    return cleaned;
  };
  return [sanitize(source.org), sanitize(source.period)].filter(Boolean).join(' · ');
}

function safeTitleForSource(sid: string, sourceMap: Map<string, SourceItem>): string {
  const source = sourceMap.get(sid);
  if (source) return safeSourceDisplayTitle(source);
  return '연결된 경험';
}

function sameStringList(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((item, idx) => item === b[idx]);
}

function resolveSnapshotView(params: {
  snapshot?: ResumeImportCandidate | null;
  fallbackContent?: Record<string, any> | null;
  fallbackCompany?: string;
  fallbackRole?: string;
  fallbackLevel?: string;
  sourceMap: Map<string, SourceItem>;
  hasKnownSources: boolean;
}): ResolvedSnapshotView {
  const {
    snapshot,
    fallbackContent,
    fallbackCompany,
    fallbackRole,
    fallbackLevel,
    sourceMap,
    hasKnownSources,
  } = params;

  const usedFallbackSnapshot = !snapshot;
  const content: Record<string, any> = isPlainRecord(snapshot?.content)
    ? snapshot.content
    : isPlainRecord(fallbackContent)
      ? fallbackContent
      : {};

  const legacyContent = isLegacyResumeContent(content);
  const excludedSourceIds = uniqueStrings(normalizeSourceIds(content.excluded_source_ids));
  const excludedSet = new Set(excludedSourceIds);

  const { bullets, explicitEmpty } = normalizeBulletsRecord(content.bullets_by_source);

  // 구판 fallback: 서버가 계산한 안전 불릿 맵이 content에 있을 때만 보조로 읽고,
  // 원문 source.blocks(action/result_metric/result_qual/summary)는 절대 부활시키지 않는다.
  if (legacyContent && isPlainRecord(content.legacy_bullets_by_source)) {
    for (const [sid, value] of Object.entries(content.legacy_bullets_by_source)) {
      if (!sid || excludedSet.has(sid) || Object.prototype.hasOwnProperty.call(bullets, sid)) continue;
      if (!Array.isArray(value)) continue;
      const lines = normalizeBulletLines(value);
      bullets[sid] = lines;
      if (lines.length === 0) explicitEmpty.add(sid);
    }
  }

  const rawLead = normalizeText(content.lead_source_id);
  const usedServerPreviewIds = Array.isArray(snapshot?.preview_source_ids);

  let previewSourceIds: string[];
  if (usedServerPreviewIds) {
    previewSourceIds = uniqueStrings(normalizeSourceIds(snapshot?.preview_source_ids)).filter((sid) => {
      const src = sourceMap.get(sid);
      return !src || src.kind !== 'credential';
    });
  } else {
    const order = uniqueStrings([
      ...normalizeSourceIds(content.source_order),
      ...Object.keys(bullets),
    ]);
    previewSourceIds = order.filter((sid) => {
      if (excludedSet.has(sid)) return false;
      if (!Object.prototype.hasOwnProperty.call(bullets, sid)) return false;
      if (hasKnownSources) {
        const src = sourceMap.get(sid);
        if (!src || src.kind === 'credential') return false;
      }
      return true;
    });
    if (rawLead && previewSourceIds.includes(rawLead)) {
      previewSourceIds = [rawLead, ...previewSourceIds.filter((sid) => sid !== rawLead)];
    }
  }

  const leadSourceId =
    rawLead && !excludedSet.has(rawLead) && previewSourceIds.includes(rawLead) ? rawLead : '';

  return {
    company: normalizeText(snapshot?.company) || normalizeText(fallbackCompany),
    role: normalizeText(snapshot?.role) || normalizeText(fallbackRole),
    applicationLevel: normalizeApplicationLevel(snapshot?.application_level ?? fallbackLevel),
    updatedAt: normalizeText(snapshot?.updated_at),
    content,
    previewSourceIds,
    excludedSourceIds,
    leadSourceId,
    focusLine: normalizeText(content.focus_line),
    headline: normalizeText(content.headline),
    summary: normalizeText(content.summary),
    skills: normalizeSkillList(content.skills),
    bulletsBySource: bullets,
    explicitEmptySourceIds: explicitEmpty,
    usedServerPreviewIds,
    usedFallbackSnapshot,
    legacyContent,
    snapshotLinkedIds: readSnapshotLinkedIds(content),
  };
}

/**
 * doc_transfer.py가 내려준 현재/가져올 이력서 스냅샷과 preview_source_ids를 기준으로
 * 회사·직무·지원 구분, 원자료 연결 경계, 대표 배치, 문구 및 포함/빠질 경험 차이를 계산한다.
 */
export function buildResumeImportDiff(input: BuildResumeImportDiffInput): ResumeImportDiffModel {
  const sources = input.sources || [];
  const sourceMap = new Map<string, SourceItem>();
  for (const s of sources) {
    if (s && s.id) sourceMap.set(s.id, s);
  }
  const hasKnownSources = sourceMap.size > 0;

  const current = resolveSnapshotView({
    snapshot: input.currentSnapshot,
    fallbackContent: input.currentContent,
    fallbackCompany: input.currentCompany,
    fallbackRole: input.currentRole,
    fallbackLevel: input.currentApplicationLevel,
    sourceMap,
    hasKnownSources,
  });

  const incoming = resolveSnapshotView({
    snapshot: input.candidate,
    fallbackContent: input.candidate?.content,
    fallbackCompany: input.candidate?.company,
    fallbackRole: input.candidate?.role,
    fallbackLevel: input.candidate?.application_level,
    sourceMap,
    hasKnownSources,
  });

  // 1. 회사 · 직무 · 지원 구분 비교
  const fromIdentity: ResumeTargetIdentity = {
    company: incoming.company || '다른 지원할 곳',
    role: incoming.role,
    applicationLevel: incoming.applicationLevel,
    applicationLevelLabel: applicationLevelLabel(incoming.applicationLevel),
  };
  const toIdentity: ResumeTargetIdentity = {
    company: current.company || '지금 지원할 곳',
    role: current.role,
    applicationLevel: current.applicationLevel,
    applicationLevelLabel: applicationLevelLabel(current.applicationLevel),
  };

  const companyChanged = Boolean(
    fromIdentity.company && toIdentity.company && fromIdentity.company !== toIdentity.company
  );
  const roleChanged = Boolean(
    (fromIdentity.role || toIdentity.role) && fromIdentity.role !== toIdentity.role
  );
  const levelChanged = Boolean(
    (fromIdentity.applicationLevel || toIdentity.applicationLevel) &&
      fromIdentity.applicationLevel !== toIdentity.applicationLevel
  );

  const contextHints: string[] = [];
  if (roleChanged) {
    const fromRoleLabel = fromIdentity.role || '미입력';
    const toRoleLabel = toIdentity.role || '미입력';
    contextHints.push(
      `직무가 달라요 (${fromRoleLabel} → ${toRoleLabel}). 가져온 뒤 제목과 요약에 이전 직무 표현이 남아 있는지 확인해 보세요.`
    );
  }
  if (levelChanged) {
    const fromLvl = fromIdentity.applicationLevelLabel || '미지정';
    const toLvl = toIdentity.applicationLevelLabel || '미지정';
    contextHints.push(
      `지원 구분이 달라요 (${fromLvl} → ${toLvl}). 지금 지원 구분에 맞게 강조점을 다듬어 보세요.`
    );
  }

  const targetComparison: ResumeTargetComparison = {
    from: fromIdentity,
    to: toIdentity,
    companyChanged,
    roleChanged,
    levelChanged,
    hasContextDifference: companyChanged || roleChanged || levelChanged,
    contextHints,
  };

  // 2. 원자료 연결 경계 (source_link_snapshot.ids = 목적지 target.linked_source_ids)
  const destinationLinkedIds = incoming.snapshotLinkedIds ?? current.snapshotLinkedIds;
  const destinationLinkedSet = destinationLinkedIds ? new Set(destinationLinkedIds) : null;

  const incomingSet = new Set(incoming.previewSourceIds);
  const currentSet = new Set(current.previewSourceIds);

  const linkedIncomingIds = destinationLinkedSet
    ? incoming.previewSourceIds.filter((sid) => destinationLinkedSet.has(sid))
    : [];
  const unlinkedIncomingIds = destinationLinkedSet
    ? incoming.previewSourceIds.filter((sid) => !destinationLinkedSet.has(sid))
    : [];
  const removedIds = current.previewSourceIds.filter((sid) => !incomingSet.has(sid));
  const removedLinkedIds = destinationLinkedSet
    ? removedIds.filter((sid) => destinationLinkedSet.has(sid))
    : [];

  const unlinkedLead = Boolean(
    incoming.leadSourceId && destinationLinkedSet && !destinationLinkedSet.has(incoming.leadSourceId)
  );

  const linkBoundary: ResumeLinkBoundary = {
    destinationLinkedIds,
    hasLinkInfo: destinationLinkedSet !== null,
    linkedIncomingIds,
    unlinkedIncomingIds,
    removedLinkedIds,
    unlinkedLead,
  };

  // 3. 대표 경험 배치 비교
  const incomingLeadIdx = incoming.leadSourceId
    ? incoming.previewSourceIds.indexOf(incoming.leadSourceId)
    : -1;
  const leadComparison: ResumeLeadComparison = {
    currentLeadId: current.leadSourceId,
    currentLeadTitle: current.leadSourceId ? safeTitleForSource(current.leadSourceId, sourceMap) : '',
    incomingLeadId: incoming.leadSourceId,
    incomingLeadTitle: incoming.leadSourceId ? safeTitleForSource(incoming.leadSourceId, sourceMap) : '',
    incomingLeadIndex: incomingLeadIdx >= 0 ? incomingLeadIdx + 1 : null,
    changed: current.leadSourceId !== incoming.leadSourceId,
    incomingLeadLinked:
      incoming.leadSourceId && destinationLinkedSet
        ? destinationLinkedSet.has(incoming.leadSourceId)
        : null,
  };

  // 4. 제목 · 핵심 요약 · 보여 줄 점 · 핵심 역량 비교
  const textFieldDiffs: ResumeTextFieldDiff[] = [];

  if (current.headline !== incoming.headline) {
    textFieldDiffs.push({
      key: 'headline',
      label: '이력서 제목',
      before: current.headline,
      after: incoming.headline,
      beforeEmpty: !current.headline,
      afterEmpty: !incoming.headline,
      changed: true,
      note: !incoming.headline ? '가져올 이력서에서 비워 둔 칸이에요. 그대로 빈칸으로 복사돼요.' : undefined,
    });
  }

  if (current.summary !== incoming.summary) {
    textFieldDiffs.push({
      key: 'summary',
      label: '핵심 요약',
      before: current.summary,
      after: incoming.summary,
      beforeEmpty: !current.summary,
      afterEmpty: !incoming.summary,
      changed: true,
      note: !incoming.summary ? '가져올 이력서에서 비워 둔 칸이에요. 그대로 빈칸으로 복사돼요.' : undefined,
    });
  }

  if (current.focusLine !== incoming.focusLine) {
    textFieldDiffs.push({
      key: 'focus_line',
      label: '보여 줄 점 (글 방향)',
      before: current.focusLine,
      after: incoming.focusLine,
      beforeEmpty: !current.focusLine,
      afterEmpty: !incoming.focusLine,
      changed: true,
      note: '제출 본문이 아니라 이력서를 다듬는 방향 메모예요.',
    });
  }

  if (!sameStringList(current.skills, incoming.skills)) {
    const curSkillSet = new Set(current.skills);
    const nextSkillSet = new Set(incoming.skills);
    textFieldDiffs.push({
      key: 'skills',
      label: '핵심 역량 · 도구',
      before: current.skills.join(', '),
      after: incoming.skills.join(', '),
      beforeEmpty: current.skills.length === 0,
      afterEmpty: incoming.skills.length === 0,
      changed: true,
      note:
        incoming.skills.length === 0
          ? '가져올 이력서에 등록된 역량이 비어 있어요. 그대로 빈 목록으로 복사돼요.'
          : undefined,
      addedItems: incoming.skills.filter((s) => !curSkillSet.has(s)),
      removedItems: current.skills.filter((s) => !nextSkillSet.has(s)),
    });
  }

  // 5. 실제 포함될 경험 순서 & 빠질 경험 비교
  const currentIndexMap = new Map<string, number>();
  current.previewSourceIds.forEach((sid, idx) => currentIndexMap.set(sid, idx + 1));

  const incomingExcludedSet = new Set(incoming.excludedSourceIds);
  const currentExcludedSet = new Set(current.excludedSourceIds);

  const counts = {
    added: 0,
    removed: 0,
    reordered: 0,
    textChanged: 0,
    unchanged: 0,
  };

  const included: ResumeExperienceDiffItem[] = incoming.previewSourceIds.map((sid, idx) => {
    const afterIndex = idx + 1;
    const beforeIndex = currentIndexMap.get(sid) ?? null;
    const wasIncluded = beforeIndex !== null;
    const beforeBullets = wasIncluded ? current.bulletsBySource[sid] || [] : [];
    const afterBullets = incoming.bulletsBySource[sid] || [];
    const beforeExplicitEmpty = wasIncluded && current.explicitEmptySourceIds.has(sid);
    const afterExplicitEmpty = incoming.explicitEmptySourceIds.has(sid);
    const wasLead = current.leadSourceId === sid;
    const isLead = incoming.leadSourceId === sid;
    const linkedToDestination = destinationLinkedSet ? destinationLinkedSet.has(sid) : null;

    let status: ExperienceDiffStatus;
    if (!wasIncluded) {
      status = 'added';
      counts.added += 1;
    } else {
      const moved = beforeIndex !== afterIndex || wasLead !== isLead;
      const bulletsChanged =
        !sameStringList(beforeBullets, afterBullets) ||
        beforeExplicitEmpty !== afterExplicitEmpty;
      if (moved && bulletsChanged) {
        status = 'moved_and_changed';
        counts.reordered += 1;
        counts.textChanged += 1;
      } else if (moved) {
        status = 'moved';
        counts.reordered += 1;
      } else if (bulletsChanged) {
        status = 'changed';
        counts.textChanged += 1;
      } else {
        status = 'unchanged';
        counts.unchanged += 1;
      }
    }

    return {
      sourceId: sid,
      title: safeTitleForSource(sid, sourceMap),
      meta: safeMetaForSource(sourceMap.get(sid)),
      status,
      beforeIndex,
      afterIndex,
      wasLead,
      isLead,
      linkedToDestination,
      beforeBullets,
      afterBullets,
      beforeExplicitEmpty,
      afterExplicitEmpty,
      excludedInIncoming: false,
      excludedInCurrent: currentExcludedSet.has(sid),
    };
  });

  const removed: ResumeExperienceDiffItem[] = removedIds.map((sid) => {
    counts.removed += 1;
    return {
      sourceId: sid,
      title: safeTitleForSource(sid, sourceMap),
      meta: safeMetaForSource(sourceMap.get(sid)),
      status: 'removed',
      beforeIndex: currentIndexMap.get(sid) ?? null,
      afterIndex: null,
      wasLead: current.leadSourceId === sid,
      isLead: false,
      linkedToDestination: destinationLinkedSet ? destinationLinkedSet.has(sid) : null,
      beforeBullets: current.bulletsBySource[sid] || [],
      afterBullets: [],
      beforeExplicitEmpty: current.explicitEmptySourceIds.has(sid),
      afterExplicitEmpty: false,
      excludedInIncoming: incomingExcludedSet.has(sid),
      excludedInCurrent: false,
    };
  });

  // 6. 가져온 뒤에도 제외 상태로 남는 경험 (문장 본문은 노출하지 않고 안전한 제목만 표시)
  const visibleExcludedIds = incoming.excludedSourceIds.filter((sid) => {
    if (incomingSet.has(sid)) return false;
    if (hasKnownSources) {
      const src = sourceMap.get(sid);
      return Boolean(src && src.kind !== 'credential');
    }
    return !currentSet.has(sid);
  });
  const excludedRetained: ResumeExcludedSummary = {
    count: visibleExcludedIds.length,
    titles: visibleExcludedIds.map((sid) => safeTitleForSource(sid, sourceMap)),
  };

  // 7. 구판 / fallback 안내
  const fallbackMode = !incoming.usedServerPreviewIds || !current.usedServerPreviewIds;
  const legacyNotices: string[] = [];
  if (fallbackMode) {
    legacyNotices.push(
      '서버 미리보기 목록이 없는 예전 응답이라 저장된 경험 문장만 기준으로 비교해요. 원문 기록을 임의로 채워 넣지 않아요.'
    );
  } else if (input.currentContent && isLegacyResumeContent(input.currentContent)) {
    legacyNotices.push(
      '지금 이력서는 예전 형식이라 공개 가능한 안전 문장만 반영해 비교했어요. 직접 비워 둔 칸과 제외한 경험은 그대로 유지돼요.'
    );
  }

  const hasExperienceChange =
    counts.added > 0 || counts.removed > 0 || counts.reordered > 0 || counts.textChanged > 0;
  const hasAnyContentChange =
    textFieldDiffs.length > 0 || leadComparison.changed || hasExperienceChange;

  return {
    targetComparison,
    linkBoundary,
    leadComparison,
    textFieldDiffs,
    experienceDiff: {
      currentCount: current.previewSourceIds.length,
      incomingCount: incoming.previewSourceIds.length,
      counts,
      included,
      removed,
    },
    excludedRetained,
    legacyNotices,
    fallbackMode,
    hasAnyContentChange,
  };
}

export function detectDestinationDrift(
  expectedUpdatedAt: string | null | undefined,
  serverCurrentUpdatedAt: string | null | undefined
): boolean {
  const expected = normalizeText(expectedUpdatedAt);
  const server = normalizeText(serverCurrentUpdatedAt);
  return Boolean(expected && server && expected !== server);
}

export function reconcileSelectedCandidateId(
  prevSelectedId: string,
  items: ReadonlyArray<{ target_id: string }>
): string {
  if (prevSelectedId && items.some((item) => item.target_id === prevSelectedId)) {
    return prevSelectedId;
  }
  return items[0]?.target_id || '';
}

export function classifyImportError(error: unknown, docLabel: string): ClassifiedImportError {
  const errObj = error as { code?: unknown; status?: unknown; name?: unknown; message?: unknown } | null;
  const rawMessage = typeof errObj?.message === 'string' ? errObj.message.trim() : '';
  const isConflict =
    errObj?.code === 'conflict' ||
    errObj?.status === 409 ||
    errObj?.name === 'ConflictError';

  if (isConflict) {
    if (rawMessage.includes('가져올 서류')) {
      return {
        isConflict: true,
        conflictKind: 'source_changed',
        title: '가져올 서류가 그사이 바뀌었어요',
        message: rawMessage || '가져올 서류가 바뀌었어요. 최신 미리보기를 다시 불러온 뒤 확인해 주세요.',
        canRefreshPreview: true,
        needsParentReload: false,
      };
    }
    if (rawMessage.includes('다른 창') || rawMessage.includes('새로 고쳐')) {
      return {
        isConflict: true,
        conflictKind: 'destination_changed',
        title: '지금 서류가 다른 창에서 바뀌었어요',
        message: rawMessage || '다른 창에서 서류가 바뀌었어요. 창을 닫고 화면을 새로 고쳐 최신 글을 확인해 주세요.',
        canRefreshPreview: true,
        needsParentReload: true,
      };
    }
    return {
      isConflict: true,
      conflictKind: 'other_conflict',
      title: '서류가 그사이 바뀌어 가져오지 않았어요',
      message: rawMessage || '서류가 그사이 바뀌었어요. 최신 내용을 다시 확인해 주세요.',
      canRefreshPreview: true,
      needsParentReload: true,
    };
  }

  return {
    isConflict: false,
    conflictKind: 'none',
    title: `${docLabel}를 가져오지 못했어요`,
    message: rawMessage || `${docLabel}를 가져오지 못했어요. 잠시 뒤 다시 시도해 주세요.`,
    canRefreshPreview: true,
    needsParentReload: false,
  };
}
