import type { api } from '../../api';
import type { AppSheetData } from '../../api_safety';
import type { OutputItem, SourceItem, TargetItem } from '../../types';
import type { NumberCheckReport } from '../../types_proposals';
import { checkPostedLimits, countByRule, toCountRule } from '../../utils/charCount.ts';
import {
  cleanResumeNoteText, getHiddenAutoSkills, getWithheldNumbers, normalizeSourceIds,
  readServerLegacyBullets, resolveResumeRows, type ResumeExperienceRow,
} from '../../utils/resumeRows.ts';
import { sanitizeRecordContent } from '../records/recordPure.ts';

export type Kind = OutputItem['kind'];
export type Format = Parameters<typeof api.downloadExport>[0];
export type Row = { kind: Kind; title: string; count: string; ready: boolean; notes: string[]; items: OutputItem[];
  office: Format; pdf?: Format; preview?: Format;
  resume?: {
    experiences: { id: string; title: string; isLead: boolean }[];
    credentialCount: number;
    hasFilteredBullets: boolean;
    numberCheckData: {
      headline: string; summary: string; skills: string[];
      bullets_by_source: Record<string, string[]>; excluded_source_ids: string[];
    };
  };
};
export const text = (v: unknown) => typeof v === 'string' ? v.trim() : '';
const list = (v: unknown): any[] => Array.isArray(v) ? v : [];
export const stamp = (target: TargetItem) => JSON.stringify([target.updated_at, target.outputs?.map(o => [o.id, o.updated_at])]);

// 제출할 칸만 읽는다. 편집 메모, 내부 식별자와 제외한 경험은 검사 대상이 아니다.
const mark = /(?:(?:지원|AI|포트폴리오|이력서|자기소개서|경력기술서|작성|서류)\s*초안(?:\s|[.,:)\]·]|$)|\[\s*확인\s*필요[^\]]*\]|\bTODO\b|○○)/i;
export type ExportPrivacy = { omitProfile: boolean; omitCredentials: boolean };

export function readPrivacy(value: string | null): ExportPrivacy {
  try {
    const parsed = JSON.parse(value || '{}');
    return {omitProfile: parsed?.omitProfile === true, omitCredentials: parsed?.omitCredentials === true};
  } catch { return {omitProfile:false, omitCredentials:false}; }
}

// resolveResumeRows가 주는 불릿은 편집용 원문이다. 제출 검사에는 출력에 남는 문장만 보낸다.
const privateResumeText = /file:|[a-z]:[\\/]|\\\\|(?:^|[\s('"\[=])(?:~|\.{1,2})?[/\\]\S|\/(?:users|home|private|var|tmp|volumes|api\/v3\/files)\/|확인 필요|이쪽은 문서에 숫자가 없다|이 숫자는 이력서에만 있다|AI 초안/i;
const sentenceBreak = /(?<=[.!?。！？])\s+|[\r\n]+/;

function resumePrintBullets(row: ResumeExperienceRow): string[] {
  if (row.bulletOrigin !== 'saved') return row.bullets.map(text).filter(Boolean);
  const withheld = getWithheldNumbers(row.source);
  const isWithheld = (value: string) => withheld.some(number => value.includes(number));
  return row.bullets.map(line => {
    const cleaned = cleanResumeNoteText(line);
    let decoded = cleaned;
    try { decoded = decodeURIComponent(cleaned); } catch { /* 원문으로 검사한다. */ }
    if (privateResumeText.test(decoded)) return '';
    return isWithheld(cleaned)
      ? cleaned.split(sentenceBreak).map(text).filter(value => value && !isWithheld(value)).join(' ')
      : cleaned;
  }).filter(Boolean);
}

function resumeSelection(
  target: TargetItem, output: OutputItem, sources: SourceItem[], privacy?: ExportPrivacy,
) {
  const content = output.content || {};
  const layout = resolveResumeRows({
    sources,
    linkedSourceIds: output.resume_linked_source_ids ?? target.linked_source_ids,
    content,
    legacyBulletsBySource: readServerLegacyBullets(output),
  });
  const printed = layout.active.filter(row => row.willPrint);
  const experiences = printed.map(row => ({id: row.source.id, title: row.displayTitle, isLead: row.isLead}));
  const credentials = privacy?.omitCredentials ? [] : layout.credentials;
  const counts = [];
  if (experiences.length) counts.push('경험 ' + experiences.length + '개');
  if (credentials.length) counts.push('이력·자격 ' + credentials.length + '건');
  const skills = normalizeSourceIds(content.skills).map(cleanResumeNoteText).filter(Boolean);
  const hiddenSkills = new Set(getHiddenAutoSkills(skills, content, printed));
  const data = {
    headline: cleanResumeNoteText(content.headline),
    summary: cleanResumeNoteText(content.summary),
    skills: skills.filter(skill => !hiddenSkills.has(skill)),
    bullets_by_source: Object.fromEntries(printed.map(row => [row.source.id, resumePrintBullets(row)])),
    excluded_source_ids: normalizeSourceIds(content.excluded_source_ids),
  };
  return {
    count: counts.join(' · ') || '기본 정보',
    ready: Boolean(counts.length || data.headline || data.summary || data.skills.length),
    fields: [
      data.headline, data.summary, ...data.skills,
      ...printed.flatMap(row => [
        row.displayTitle, row.displayMeta, ...row.visibleTags, ...data.bullets_by_source[row.source.id],
      ]),
      ...credentials.flatMap(row => [row.category, row.org, row.sub, row.period]),
    ],
    resume: {
      experiences,
      credentialCount: layout.credentials.length,
      hasFilteredBullets: layout.active.some(row => row.hasExportFilteredBullets),
      numberCheckData: data,
    },
  };
}

export function selection(target: TargetItem, privacy?: ExportPrivacy, name = '', sources?: SourceItem[]): Row[] {
  function draftNotes(fields: unknown[]): string[] {
    const values = fields.map(text);
    const token = values.find(s => mark.test(s))?.match(mark)?.[0].trim();
    const notes = token ? ['‘' + token.slice(0,24) + '’ 표시가 남아 있어요. 제출할 내용인지 확인해 주세요.'] : [];
    if (privacy?.omitProfile) {
      const phoneOrEmail = /(?:[a-zA-Z0-9._%+-]+@[\w.-]+\.[a-zA-Z]{2,}|(?:^|\D)01[016789][-. ]?\d{3,4}[-. ]?\d{4}(?!\d))/;
      const label = name.trim();
      if (values.some(v => phoneOrEmail.test(v) || (label.length >= 2 && v.includes(label)))) {
        notes.push('본문에 이름이나 연락처로 보이는 글이 남아 있어요. 직접 확인해 주세요.');
      }
    }
    return notes;
  }
  const all = target.outputs || [];
  const items = (kind: Kind) => all.filter(o => o.kind === kind);
  const covers = items('cover');
  const filled = covers.filter(c => text(c.content?.text));
  const resumeItems = items('resume');
  const resumeOutput = resumeItems[0];
  const resume = sources && resumeOutput ? resumeSelection(target, resumeOutput, sources, privacy) : undefined;
  // 자료를 받지 않는 기존 호출에는 저장 칸을 기준으로 한 결과를 유지한다.
  const cv = resumeOutput?.content || {};
  const excluded = new Set(list(cv.excluded_source_ids));
  const usable = resume ? [] : Object.entries(cv.bullets_by_source || {}).filter(([sid, b]) =>
    !excluded.has(sid) && (list(b).some(text) || text(b)));
  const cvNotes = draftNotes(resume?.fields ??
    [cv.headline, cv.summary, ...list(cv.skills), ...usable.flatMap(([, b]) => Array.isArray(b) ? b : [b])]);
  const deck = items('portfolio')[0]?.content || {};
  const skip = new Set(list(deck.excluded_source_ids));
  const slides = list(deck.slides).filter(s => s && typeof s === 'object' && !skip.has(s.source_id));
  const slideNotes = draftNotes(slides.flatMap(s => {
    const autoName = privacy?.omitProfile && s.id === 's-cover' && s.kind === 'cover' && text(s.subtitle) === name.trim();
    return [s.title,autoName ? '' : s.subtitle,s.metric,s.decision,s.image_caption,...list(s.bullets),...list(s.tags)];
  }));
  if (slides.some(s => !text(s.title))) slideNotes.push('제목이 없는 페이지를 확인해 주세요.');
  const actual = slides.filter(s => list(s.bullets).some(text) || text(s.metric) || text(s.decision) || text(s.image_url) || text(s.image_caption));
  const notes = draftNotes(filled.flatMap(c => [c.title,c.content.text]));
  if (filled.length < covers.length) notes.push('빈 문항 ' + (covers.length - filled.length) + '개는 파일에서 빠져요.');
  const over = filled.filter(c => c.limit_chars && countByRule(c.content.text, c.count_rule) > c.limit_chars);
  if (over.length) notes.push('분량을 넘긴 문항이 ' + over.length + '개예요.');
  const short: number[] = [];
  const verify: number[] = [];
  covers.forEach((c, index) => {
    if (!text(c.content?.text)) return;
    const rule = toCountRule(c.count_rule);
    const bounds = checkPostedLimits(c.title || '', c.limit_chars || 0, rule);
    if (bounds.suggest || bounds.review) {
      verify.push(index + 1);
    } else if (bounds.minimum > countByRule(c.content.text, rule)) {
      short.push(index + 1);
    }
  });
  if (verify.length) notes.push('문항 ' + verify.join(', ') + '의 상한과 세는 기준을 공고에서 확인해 주세요.');
  if (short.length) notes.push('문항 ' + short.join(', ') + '이 공고에 적힌 최소 분량보다 짧아요.');
  const sourceIds = sources && new Set(sources.map(source => source.id));
  const records = (['career', 'project'] as const).map((kind): Row => {
    const doc = sanitizeRecordContent(items(kind)[0]?.content);
    const incomplete = doc.entries.filter(e => !e.action.trim() || !e.result.trim()).length;
    const missing = doc.entries.filter(e => !target.linked_source_ids.includes(e.source_id) || (sourceIds && !sourceIds.has(e.source_id))).length;
    const notes = draftNotes([doc.headline, doc.summary, ...doc.entries.flatMap(({source_id: _, ...fields}) => Object.values(fields))]);
    if (incomplete) notes.push(incomplete + '개 항목에 직접 한 일이나 결과가 비어 있어요.');
    if (missing) notes.push(missing + '개 항목의 원자료 연결이 끊겼어요.');
    return {kind, title: kind === 'career' ? '경력기술서' : '프로젝트 정리', count: doc.entries.length + '개 항목',
      ready: doc.entries.some(e => [e.role,e.context,e.action,e.result,e.decision].some(text)) || !!doc.summary.trim(),
      notes, items: items(kind), office:'record-docx', pdf:'record-pdf', preview:'record-html'};
  });
  return [
    {kind:'cover', title:'자기소개서', count: filled.length + ' / ' + covers.length + '문항', ready: !!filled.length,
      notes, items:covers, office:'cover-docx', pdf:'cover-pdf', preview:'cover-html'},
    {kind:'resume', title:'이력서', count: resume?.count ?? (usable.length ? '경험 ' + usable.length + '개' : '기본 정보'),
      ready: resume?.ready ?? Boolean(usable.length ||
        (!text(cv.summary).startsWith('핵심 경험: ') && text(cv.summary)) || list(cv.skills).some(text)),
      notes: cvNotes, items: resume && resumeOutput ? [resumeOutput] : resumeItems, resume: resume?.resume,
      office:'resume-docx', pdf:'resume-pdf', preview:'resume-html'},
    ...records,
    {kind:'portfolio', title:'포트폴리오', count: slides.length + '장', ready: !!actual.length,
      notes: slideNotes,
      items:items('portfolio'), office:'portfolio-pptx', pdf:'portfolio-pdf', preview:'portfolio-html'},
  ];
}

export type NumberCheckEntry =
  | { status: 'ok'; report: NumberCheckReport }
  | { status: 'failed' };

export type SheetCheckState =
  | { status: 'idle'; data: null }
  | { status: 'loading'; data: null }
  | { status: 'ready'; data: AppSheetData }
  | { status: 'failed'; data: null };

export type CheckStore = {
  key: string;
  entries: Record<string, NumberCheckEntry>;
};

export type SheetStore = {
  key: string;
  state: SheetCheckState;
};

export type CheckTarget = {
  id: string;
  kind: Kind;
  data: Record<string, any>;
};

export type CoverQuestionCheck = {
  id: string;
  index: number;
  title: string;
  hasOtherCompany: boolean;
  otherCompanies: string[];
  hasDeletedSource: boolean;
  deletedSourceTitles: string[];
  numberStatus: 'pending' | 'ok' | 'flagged' | 'failed';
  numberReport: NumberCheckReport | null;
  hasIssue: boolean;
  hasFailure: boolean;
};

export type RowCheckSummary = {
  kind: Kind;
  title: string;
  ready: boolean;
  notes: string[];
  sheetStatus: 'idle' | 'loading' | 'ready' | 'failed';
  companyKnown: boolean;
  questions: CoverQuestionCheck[];
  numberStatus: 'idle' | 'pending' | 'ok' | 'flagged' | 'failed';
  numberReport: NumberCheckReport | null;
  pending: boolean;
  hasIssue: boolean;
  hasFailure: boolean;
  needsAttention: boolean;
};

export type BundleSummaryItem = {
  key: string;
  label: string;
  details: string[];
};

export type BundleCheckSummary = {
  includedKinds: Kind[];
  pending: boolean;
  hasIssue: boolean;
  hasFailure: boolean;
  companyCheckSkipped: boolean;
  issueItems: BundleSummaryItem[];
  failureItems: BundleSummaryItem[];
  autoExcludedTitles: string[];
};

export type PickedSelectionState = {
  targetId: string;
  touched: boolean;
  picked: Kind[];
};

const BLANK_QUESTION_TITLES = new Set(['', '새 문항', '새 항목']);

function cleanQuestionTitle(raw: unknown): string {
  const title = text(raw);
  return BLANK_QUESTION_TITLES.has(title) ? '' : title;
}

function portfolioCheckData(content: any, privacy?: ExportPrivacy, name = ''): Record<string, any> {
  const deck = content && typeof content === 'object' ? content : {};
  const skip = new Set(list(deck.excluded_source_ids));
  const label = name.trim();
  const slides = list(deck.slides)
    .filter(s => s && typeof s === 'object' && !skip.has(s.source_id))
    .map(s => {
      const autoName = Boolean(privacy?.omitProfile && s.id === 's-cover' && s.kind === 'cover' && label && text(s.subtitle) === label);
      return autoName ? { ...s, subtitle: '' } : s;
    });
  return { ...deck, slides };
}

/** 실제 제출 파일에 포함되는 서류·문항만 숫자 대조 대상으로 모은다. */
export function collectCheckTargets(rows: Row[], privacy?: ExportPrivacy, name = ''): CheckTarget[] {
  const targets: CheckTarget[] = [];
  for (const row of rows) {
    if (!row.ready) continue;
    if (row.kind === 'cover') {
      for (const item of row.items) {
        if (!text(item.content?.text)) continue;
        targets.push({ id: item.id, kind: 'cover', data: item.content || {} });
      }
      continue;
    }
    if (row.kind === 'resume') {
      for (const item of row.items) {
        targets.push({ id: item.id, kind: 'resume', data: row.resume?.numberCheckData ?? item.content ?? {} });
      }
      continue;
    }
    if (row.kind === 'portfolio') {
      for (const item of row.items) {
        targets.push({ id: item.id, kind: 'portfolio', data: portfolioCheckData(item.content, privacy, name) });
      }
      continue;
    }
    for (const item of row.items) {
      targets.push({ id: item.id, kind: row.kind, data: item.content || {} });
    }
  }
  return targets;
}

export function buildCheckRunKey(
  targetId: string, watch: string, hasCoverQuestions: boolean, checkTargets: CheckTarget[],
): string {
  return JSON.stringify([targetId, watch, hasCoverQuestions, checkTargets]);
}

export function applyCheckEntry(
  store: CheckStore, expectedKey: string, itemId: string, entry: NumberCheckEntry,
): CheckStore {
  if (store.key !== expectedKey) return store;
  return { key: store.key, entries: { ...store.entries, [itemId]: entry } };
}

export function applySheetResult(
  store: SheetStore, expectedKey: string, targetId: string, data: AppSheetData | null, failed: boolean,
): SheetStore {
  if (store.key !== expectedKey) return store;
  if (failed || !data || data.target_id !== targetId || !Array.isArray(data.items)) {
    return { key: store.key, state: { status: 'failed', data: null } };
  }
  return { key: store.key, state: { status: 'ready', data } };
}

export function formatNumberFlagSummary(report: NumberCheckReport): string {
  const parts: string[] = [];
  if (report.needs_check_count > 0) parts.push(`확인 필요 숫자 ${report.needs_check_count}개`);
  if (report.unrecorded_count > 0) parts.push(`기록에 없는 숫자 ${report.unrecorded_count}개`);
  if (parts.length) return parts.join(' · ');
  return `확인 안 한 숫자 ${report.total_flagged}개`;
}

export function evaluateRowChecks(
  rows: Row[],
  targetId: string,
  entries: Record<string, NumberCheckEntry>,
  sheetState: SheetCheckState,
): Record<Kind, RowCheckSummary> {
  const validSheet = sheetState.status === 'ready' && sheetState.data.target_id === targetId
    ? sheetState.data
    : null;
  const sheetById = new Map((validSheet?.items || []).map(item => [item.id, item]));
  const result = {} as Record<Kind, RowCheckSummary>;

  for (const row of rows) {
    if (!row.ready) {
      result[row.kind] = {
        kind: row.kind,
        title: row.title,
        ready: false,
        notes: row.notes,
        sheetStatus: 'idle',
        companyKnown: true,
        questions: [],
        numberStatus: 'idle',
        numberReport: null,
        pending: false,
        hasIssue: false,
        hasFailure: false,
        needsAttention: false,
      };
      continue;
    }

    if (row.kind === 'cover') {
      const sheetStatus: RowCheckSummary['sheetStatus'] =
        sheetState.status === 'ready' && !validSheet ? 'failed'
        : sheetState.status === 'idle' ? 'loading'
        : sheetState.status;
      const questions: CoverQuestionCheck[] = [];
      row.items.forEach((item, idx) => {
        if (!text(item.content?.text)) return;
        const sheetItem = sheetById.get(item.id);
        const hasOtherCompany = Boolean(sheetItem?.has_other_company);
        const otherCompanies = hasOtherCompany
          ? (sheetItem?.company_check?.other || []).map(text).filter(Boolean)
          : [];
        const hasDeletedSource = Boolean(sheetItem?.has_deleted_source);
        const deletedSourceTitles = hasDeletedSource
          ? (sheetItem?.cited_sources || []).filter(c => c.deleted).map(c => text(c.title)).filter(Boolean)
          : [];
        const entry = entries[item.id];
        const numberStatus: CoverQuestionCheck['numberStatus'] = !entry
          ? 'pending'
          : entry.status === 'failed'
            ? 'failed'
            : entry.report.total_flagged > 0
              ? 'flagged'
              : 'ok';
        const numberReport = entry?.status === 'ok' && entry.report.total_flagged > 0 ? entry.report : null;
        const hasIssue = hasOtherCompany || hasDeletedSource || numberStatus === 'flagged';
        const hasFailure = numberStatus === 'failed';
        questions.push({
          id: item.id,
          index: idx + 1,
          title: cleanQuestionTitle(item.title),
          hasOtherCompany,
          otherCompanies,
          hasDeletedSource,
          deletedSourceTitles,
          numberStatus,
          numberReport,
          hasIssue,
          hasFailure,
        });
      });
      const pending = sheetStatus === 'loading' || questions.some(q => q.numberStatus === 'pending');
      const hasIssue = row.notes.length > 0 || questions.some(q => q.hasIssue);
      const hasFailure = sheetStatus === 'failed' || questions.some(q => q.hasFailure);
      result.cover = {
        kind: 'cover',
        title: row.title,
        ready: true,
        notes: row.notes,
        sheetStatus,
        companyKnown: validSheet ? validSheet.company_known : true,
        questions,
        numberStatus: questions.some(q => q.numberStatus === 'pending')
          ? 'pending'
          : questions.some(q => q.numberStatus === 'failed')
            ? 'failed'
            : questions.some(q => q.numberStatus === 'flagged')
              ? 'flagged'
              : 'ok',
        numberReport: null,
        pending,
        hasIssue,
        hasFailure,
        needsAttention: hasIssue || hasFailure,
      };
      continue;
    }

    const item = row.items[0];
    const entry = item ? entries[item.id] : undefined;
    const numberStatus: RowCheckSummary['numberStatus'] = !item
      ? 'idle'
      : !entry
        ? 'pending'
        : entry.status === 'failed'
          ? 'failed'
          : entry.report.total_flagged > 0
            ? 'flagged'
            : 'ok';
    const numberReport = entry?.status === 'ok' && entry.report.total_flagged > 0 ? entry.report : null;
    const pending = numberStatus === 'pending';
    const hasIssue = row.notes.length > 0 || numberStatus === 'flagged';
    const hasFailure = numberStatus === 'failed';
    result[row.kind] = {
      kind: row.kind,
      title: row.title,
      ready: true,
      notes: row.notes,
      sheetStatus: 'idle',
      companyKnown: true,
      questions: [],
      numberStatus,
      numberReport,
      pending,
      hasIssue,
      hasFailure,
      needsAttention: hasIssue || hasFailure,
    };
  }

  return result;
}

export function computeAutoPicked(rows: Row[], summaries: Record<Kind, RowCheckSummary>): Kind[] {
  return rows.filter(r => r.ready && !summaries[r.kind]?.needsAttention).map(r => r.kind);
}

export function resolvePickedKinds(
  state: PickedSelectionState | null,
  targetId: string,
  rows: Row[],
  summaries: Record<Kind, RowCheckSummary>,
): Kind[] {
  if (state && state.targetId === targetId && state.touched) {
    return state.picked;
  }
  return computeAutoPicked(rows, summaries);
}

export function togglePickedKind(
  state: PickedSelectionState | null,
  targetId: string,
  kind: Kind,
  rows: Row[],
  summaries: Record<Kind, RowCheckSummary>,
): PickedSelectionState {
  const readyKinds = new Set(rows.filter(r => r.ready).map(r => r.kind));
  const current = resolvePickedKinds(state, targetId, rows, summaries).filter(k => readyKinds.has(k));
  const next = current.includes(kind) ? current.filter(k => k !== kind) : [...current, kind];
  return { targetId, touched: true, picked: next };
}

export function summarizeBundle(
  rows: Row[],
  included: Row[],
  summaries: Record<Kind, RowCheckSummary>,
  touched: boolean,
): BundleCheckSummary {
  const issueItems: BundleSummaryItem[] = [];
  const failureItems: BundleSummaryItem[] = [];

  for (const row of included) {
    const summary = summaries[row.kind];
    if (!summary) continue;

    if (row.kind === 'cover') {
      if (summary.notes.length) {
        issueItems.push({ key: 'cover:notes', label: row.title, details: [...summary.notes] });
      }
      for (const q of summary.questions) {
        const qDetails: string[] = [];
        if (q.hasOtherCompany) {
          qDetails.push(q.otherCompanies.length ? `다른 회사 이름(${q.otherCompanies.join(', ')})` : '다른 회사 이름');
        }
        if (q.hasDeletedSource) {
          qDetails.push(
            q.deletedSourceTitles.length
              ? `삭제한 경험 연결(${q.deletedSourceTitles.join(', ')})`
              : '삭제한 경험 연결',
          );
        }
        if (q.numberStatus === 'flagged' && q.numberReport) {
          qDetails.push(formatNumberFlagSummary(q.numberReport));
        }
        if (qDetails.length) {
          issueItems.push({
            key: `cover:q:${q.id}`,
            label: `${row.title} 문항 ${q.index}`,
            details: qDetails,
          });
        }
        if (q.numberStatus === 'failed') {
          failureItems.push({
            key: `cover:num-fail:${q.id}`,
            label: `${row.title} 문항 ${q.index}`,
            details: ['숫자 대조 실패'],
          });
        }
      }
      if (summary.sheetStatus === 'failed') {
        failureItems.push({
          key: 'cover:sheet-fail',
          label: row.title,
          details: ['문항별 회사명·삭제 경험 검사 실패'],
        });
      }
      continue;
    }

    const docDetails = [...summary.notes];
    if (summary.numberStatus === 'flagged' && summary.numberReport) {
      docDetails.push(formatNumberFlagSummary(summary.numberReport));
    }
    if (docDetails.length) {
      issueItems.push({ key: `${row.kind}:issues`, label: row.title, details: docDetails });
    }
    if (summary.numberStatus === 'failed') {
      failureItems.push({ key: `${row.kind}:num-fail`, label: row.title, details: ['숫자 대조 실패'] });
    }
  }

  const pending = included.some(r => Boolean(summaries[r.kind]?.pending));
  const companyCheckSkipped = included.some(
    r => r.kind === 'cover' && summaries.cover?.sheetStatus === 'ready' && !summaries.cover.companyKnown,
  );
  const autoExcludedTitles = touched
    ? []
    : rows.filter(r => r.ready && summaries[r.kind]?.needsAttention).map(r => r.title);

  return {
    includedKinds: included.map(r => r.kind),
    pending,
    hasIssue: issueItems.length > 0,
    hasFailure: failureItems.length > 0,
    companyCheckSkipped,
    issueItems,
    failureItems,
    autoExcludedTitles,
  };
}
