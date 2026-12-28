import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import {
  ArrowUpRight, Check, ChevronRight, Copy, Download, FileBadge, FileText, FolderKanban,
  LayoutPanelTop, Lock, Maximize2, PenLine, RefreshCw,
} from 'lucide-react';
import { api, BASE, enc } from '../../api';
import { downloadApplicationBundle, makeSafeDocFilename } from '../../api_bundle';
import { freepassApi, type CrossCheckConflict, type CrossCheckKind, type CrossCheckReport } from '../../api_freepass';
import { checkOverlap } from '../../api_overlap';
import { proposalsApi } from '../../api_proposals';
import { safetyApi } from '../../api_safety';
import type { OutputItem, TargetItem } from '../../types';
import type { NumberCheckReport } from '../../types_proposals';
import { countByRule, countUnit } from '../../utils/charCount';
import { saveCoverIdForTarget, type DeskTab } from '../../utils/locationMemory';
import { copyToClipboard } from '../../utils/text';
import { AiPolicyNotice } from '../AiPolicyNotice';
import { AppSheetButton } from '../AppSheetModal';
import { safeHttpUrl } from '../records/recordPure';
import { EiBadge, EiRadarChart, EiSegBar, evaluateGate, RADAR_PASS, type EiTone, type RadarAxis } from '../intelligence/EiKit';
import type { DeskProps } from './DocumentDesk';
import { Activity } from '../motion/Activity';
import { postingDocumentNotes, PostingDocChecklist } from './PostingDocNotes';
import { SubmissionSession, submissionSession, type CrossCheck, type LocalChecks, type Preview } from './submissionSession';
import './SubmitRoom.css';

import {
  applySheetResult,
  buildCheckRunKey,
  collectCheckTargets,
  evaluateRowChecks,
  formatNumberFlagSummary,
  readPrivacy,
  resolvePickedKinds,
  selection,
  stamp,
  summarizeBundle,
  text,
  togglePickedKind,
  type ExportPrivacy,
  type Format,
  type Kind,
  type NumberCheckEntry,
  type CheckTarget,
  type Row,
  type RowCheckSummary,
  type SheetCheckState,
} from './submission';

const ICONS = { cover: PenLine, resume: FileText, career: FileBadge, project: FolderKanban, portfolio: LayoutPanelTop } as const;
const FACTS_SHOWN = 5;

export type Fact = { key: string; kind: Kind; label: string; details: string[]; failed: boolean; questionId?: string };

function numberDetails(report: NumberCheckReport): string[] {
  const join = (values: unknown[]) => [...new Set(values.map(text).filter(Boolean))].join(', ');
  const needs = join((report.needs_check || []).map(item => item.shown));
  const missing = join(report.unrecorded || []);
  const lines = [needs && `확인이 필요한 숫자 ${needs}`, missing && `경험 기록에 없는 숫자 ${missing}`].filter(Boolean) as string[];
  return lines.length ? lines : [formatNumberFlagSummary(report)];
}

/** 서류마다 흩어진 점검 결과를 고칠 자리 하나에 한 줄씩 모은다. */
export function collectFacts(rows: Row[], summaries: Record<Kind, RowCheckSummary>): Fact[] {
  const facts: Fact[] = [];
  for (const row of rows) {
    const summary = summaries[row.kind];
    if (!row.ready || !summary) continue;
    const details = [...summary.notes];
    if (row.kind === 'cover') {
      if (summary.sheetStatus === 'failed') details.push('다른 회사 이름과 삭제한 경험을 점검하지 못했어요.');
    } else {
      if (summary.numberReport) details.push(...numberDetails(summary.numberReport));
      if (summary.numberStatus === 'failed') details.push('숫자를 경험 기록과 대조하지 못했어요.');
    }
    if (details.length) facts.push({ key: row.kind, kind: row.kind, label: row.title, details, failed: summary.hasFailure
      && (row.kind !== 'cover' || summary.sheetStatus === 'failed') });
    for (const q of summary.questions) {
      const lines: string[] = [];
      if (q.hasOtherCompany) lines.push('다른 회사 이름' + (q.otherCompanies.length ? ' ' + q.otherCompanies.join(', ') : '이 들어 있어요.'));
      if (q.hasDeletedSource) lines.push('삭제한 경험 연결' + (q.deletedSourceTitles.length ? ' ' + q.deletedSourceTitles.join(', ') : '이 남아 있어요.'));
      if (q.numberReport) lines.push(...numberDetails(q.numberReport));
      if (q.numberStatus === 'failed') lines.push('숫자를 경험 기록과 대조하지 못했어요.');
      if (lines.length) facts.push({ key: 'q:' + q.id, kind: 'cover', label: `자기소개서 ${q.index}번 문항`, details: lines,
        failed: q.hasFailure, questionId: q.id });
    }
  }
  return facts;
}

/* ---------- 제출 전 다섯 축 ---------- */

const tight = (value: string) => value.normalize('NFC').replace(/\s+/g, '').toLowerCase();
const writtenCovers = (rows: Row[]) => (rows.find(r => r.kind === 'cover')?.items || []).filter(o => text(o.content?.text));

/** 회사가 쓰는 말 가운데 자기소개서에 나온 것과 안 나온 것. 띄어쓰기와 대소문자는 보지 않는다. */
export function matchOfficialTerms(rows: Row[], target: Pick<TargetItem, 'intel'>): { used: string[]; missing: string[] } {
  const raw: unknown = target.intel?.company_summary?.official_terms;
  const terms = [...new Set((Array.isArray(raw) ? raw : []).map(text).filter(Boolean))];
  const written = writtenCovers(rows).map(o => tight(o.content.text)).join('\n');
  return { used: terms.filter(t => written.includes(tight(t))), missing: terms.filter(t => !written.includes(tight(t))) };
}

/**
 * 저장된 글과 점검 결과만으로 다섯 축을 센다. 아직 모르는 축은 0도 100도 아니고 null(미평가)이다.
 * 하나라도 걸리면 그대로 낼 수 없는 축(숫자 · 분량)은 몇 개 가운데 하나여도 통과 기준 아래로 둔다.
 */
export function buildSubmissionRadar(
  rows: Row[], summaries: Record<Kind, RowCheckSummary>, _facts: Fact[], target: Pick<TargetItem, 'intel'>,
): RadarAxis[] {
  const share = (part: number, whole: number) => whole ? Math.floor(part / whole * 100) : null;
  const covers = rows.find(r => r.kind === 'cover')?.items || [];
  const written = writtenCovers(rows);
  const docs = rows.filter(r => r.items.length > 0);
  const checked = rows.filter(r => r.ready).map(r => summaries[r.kind]).filter(Boolean);

  const cover = summaries.cover;
  const named = Boolean(cover?.questions.some(q => q.hasOtherCompany || q.hasDeletedSource));
  const nameKnown = Boolean(cover?.ready && cover.sheetStatus === 'ready' && cover.companyKnown);

  const numbers = checked.flatMap((s): Pick<RowCheckSummary, 'numberStatus' | 'numberReport'>[] => s.kind === 'cover' ? s.questions : [s]);
  const flags = numbers.reduce((sum, n) => sum + (n.numberReport?.total_flagged || 0), 0);
  const numbersWaiting = numbers.some(n => n.numberStatus === 'pending' || n.numberStatus === 'idle');
  const numbersFailed = numbers.some(n => n.numberStatus === 'failed');

  const limited = written.filter(o => o.limit_chars);
  const fits = limited.filter(o => countByRule(o.content.text, o.count_rule) <= o.limit_chars!).length;

  const { used, missing } = matchOfficialTerms(rows, target);

  return [
    { name: '문항 완성', value: covers.length ? share(written.length, covers.length) : share(docs.filter(r => r.ready).length, docs.length) },
    named ? { name: '타사명 안전', value: 0, blocker: true } : { name: '타사명 안전', value: nameKnown ? 100 : null },
    { name: '숫자 검증', value: !numbers.length || numbersWaiting ? null
      : flags ? Math.max(15, 90 - flags * 25) : numbersFailed ? null : 100 },
    { name: '분량 준수', value: !limited.length ? null
      : fits === limited.length ? 100 : Math.min(RADAR_PASS - 10, share(fits, limited.length)!) },
    { name: '기업 용어', value: written.length ? share(used.length, used.length + missing.length) : null },
  ];
}

export type Risk = { key: string; tone: EiTone; level: number; tag: string; label: string; detail: string; kind: Kind; questionId?: string };
const RISKS_SHOWN = 3;

/** 걸린 사실을 급한 차례로 세운다. 다른 회사 이름과 삭제한 경험 > 숫자 > 점검 못 함 > 분량과 그 밖의 것. */
export function rankRisks(facts: Fact[], summaries: Record<Kind, RowCheckSummary>): Risk[] {
  return facts.map((fact): Risk => {
    const summary = summaries[fact.kind];
    const question = fact.questionId ? summary?.questions.find(q => q.id === fact.questionId) : undefined;
    const flagged = question ? question.numberStatus === 'flagged' : fact.kind !== 'cover' && summary?.numberStatus === 'flagged';
    const [tone, level, tag]: [EiTone, number, string] = question?.hasOtherCompany ? ['crit', 5, '다른 회사 이름']
      : question?.hasDeletedSource ? ['crit', 5, '삭제한 경험']
      : flagged ? ['watch', 3, '숫자 확인']
      : fact.failed ? ['idle', 2, '점검 못 함']
      : ['info', 1, '내용 확인'];
    return { key: fact.key, tone, level, tag, label: fact.label, detail: fact.details.join(' · '), kind: fact.kind, questionId: fact.questionId };
  }).sort((a, b) => b.level - a.level);
}

/* ---------- 2계층 게이트 ---------- */

export interface FreePassGate {
  tier1Blockers: number;
  tier1Warnings: number;
  readyBadgeLocked: boolean;
  overridden: boolean;
  statusLabel: '제출 준비 완료' | '사유 기록 후 통과' | '제출 전 확인 필요';
}

/** 1단 무결성만으로 배지를 정한다. 잠기는 것은 배지뿐이고 내려받기는 막지 않는다. */
export function evaluateFreePassGate({ blockers, warnings, crossCheck, overrideReason }: {
  blockers: number; warnings: number; crossCheck: CrossCheckReport | null; overrideReason?: string;
}): FreePassGate {
  const tier1Blockers = blockers + (crossCheck?.summary?.blocker_count ?? 0);
  const tier1Warnings = warnings + (crossCheck?.summary?.warning_count ?? 0);
  const reasoned = Boolean((overrideReason || '').trim());
  const overridden = tier1Blockers > 0 && reasoned;
  return {
    tier1Blockers, tier1Warnings, overridden, readyBadgeLocked: tier1Blockers > 0 && !reasoned,
    statusLabel: tier1Blockers === 0 ? '제출 준비 완료' : overridden ? '사유 기록 후 통과' : '제출 전 확인 필요',
  };
}

const CONFLICT_LABEL: Record<CrossCheckKind, string> = {
  role_escalation: '역할 표현 차이', period_mismatch: '기간 불일치', number_mismatch: '수치 불일치',
  duplicate_scene: '문항 중복 장면', unanchored_cover: '이력서 미등재',
};
const DOC_LABEL: Record<string, string> = { cover: '자소서', resume: '이력서', portfolio: '포트폴리오' };

/** 세 서류를 서로 견준 표. 충돌마다 서류별 주장을 나란히 보이고 고칠 자리로 보낸다. */
export function CrossCheckTable({ state, onJump, onRefresh }: {
  state: Pick<CrossCheck, 'status' | 'report'>; onJump: (conflict: CrossCheckConflict) => void; onRefresh: () => void;
}) {
  const { status, report } = state;
  const conflicts = report?.conflicts ?? [];
  const checked = report?.summary?.docs_checked ?? [];
  return <div className="dr-cross" aria-busy={status === 'loading'}>
    <div className="dr-cross-head"><h4>서류끼리 맞는지</h4>
      <button type="button" className="dr-quiet" aria-label="서류 교차 확인 다시 하기" aria-busy={status === 'loading'} disabled={status === 'loading'} onClick={onRefresh}>
        {status === 'loading' ? <Activity variant="button" label="서류 비교 중"/> : <><RefreshCw size={14} aria-hidden="true"/>다시 견주기</>}</button></div>
    {status === 'failed' ? <p className="dr-cross-note" role="alert">서류끼리 견주지 못했어요. 다시 견주기를 눌러 주세요.</p>
      : !report ? <p className="dr-cross-note" role="status">세 서류를 서로 견주고 있어요…</p>
      : conflicts.length > 0 ? <ul>{conflicts.map(c => <li key={c.id} data-severity={c.severity === 'blocker' ? 'blocker' : 'check'}>
        <div className="dr-cross-title">
          <span className="dr-tag" data-tone={c.severity === 'blocker' ? 'rose' : 'indigo'}>{c.severity === 'blocker' ? '치명' : '확인'}</span>
          <small>{CONFLICT_LABEL[c.kind] ?? '내용 차이'}</small>
          <strong>{c.title}</strong>
        </div>
        {c.detail && <p>{c.detail}</p>}
        {c.docs?.length > 0 && <dl>{c.docs.map((d, i) => <div key={d.output_id + i}>
          <dt>{d.doc_label || DOC_LABEL[d.doc_kind]}</dt><dd>{d.claim || d.excerpt}</dd></div>)}</dl>}
        <button type="button" className="dr-button" aria-label={c.title + ' 바로 고치기'} onClick={() => onJump(c)}>
          바로 고치기 <span aria-hidden="true">→</span></button>
      </li>)}</ul>
      : checked.length > 0 ? <p className="dr-cross-note is-clean"><Check size={16} aria-hidden="true"/>이력서 · 포트폴리오 · 자소서 교차 모순 0건</p>
      : <p className="dr-cross-note">아직 서로 견줄 서류가 없어요.</p>}
    {status !== 'failed' && checked.length > 0 && checked.length < 3
      && <p className="dr-cross-scope">지금 견준 서류는 {checked.map(d => DOC_LABEL[d] ?? d).join(', ')}예요.</p>}
  </div>;
}

const emptyLocal = (key: string): LocalChecks => ({ key, done: false, failed: false, compared: false, coachFailed: false, overlaps: [], coach: [] });

async function readCoachNotes(value: string, signal: AbortSignal): Promise<{ label: string }[]> {
  const res = await fetch(BASE + '/korean/review', { method: 'POST', signal,
    headers: { 'Content-Type': 'application/json', 'X-Jaso-Studio': '1' }, body: JSON.stringify({ text: value, kind: 'cover' }) });
  if (!res.ok) throw new Error();
  const data = await res.json();
  return Array.isArray(data?.items) ? data.items : [];
}

function readLocalChecks(session: SubmissionSession, key: string, covers: OutputItem[], retry = false) {
  if (!retry && session.local?.key === key) return;
  session.local = emptyLocal(key);
  if (!covers.length) {
    session.stop('local');
    return;
  }
  session.read('local', '문장과 겹친 표현 확인 중', async signal => {
    const next = emptyLocal(key);
    const seen = <T,>(read: () => Promise<T>) => Promise.resolve().then(read);
    for (const { id, content } of covers) {
      if (signal.aborted) return;
      const [overlap, coach] = await Promise.allSettled([
        seen(() => checkOverlap({ output_id: id, text: content.text })),
        seen(() => readCoachNotes(content.text, signal)),
      ]);
      if (overlap.status === 'rejected') next.failed = true;
      else if (overlap.value?.corpus_available) {
        next.compared = true;
        if (overlap.value.overlap_count > 0) next.overlaps.push({ id, count: overlap.value.overlap_count });
      }
      if (coach.status === 'fulfilled') next.coach.push(...coach.value.map(note => ({ id, label: note.label })));
      else next.coachFailed = true;
    }
    if (signal.aborted) return;
    session.local = { ...next, done: true };
    session.publish();
  });
}

function readCrossCheck(session: SubmissionSession, key: string, retry = false) {
  const old = session.cross?.key === key ? session.cross : undefined;
  if (old && (!retry || old.status === 'loading')) return;
  session.cross = { key, status: 'loading', report: old?.report ?? null };
  session.read('cross', '서류끼리 비교 중', async signal => {
    try {
      const report = await freepassApi.getCrossCheck(session.targetId, signal);
      if (!signal.aborted) session.cross = { key, status: 'ready', report };
    } catch {
      if (!signal.aborted) session.cross = { key, status: 'failed', report: null };
    }
    if (!signal.aborted) session.publish();
  });
  session.publish();
}

export function rowStatus(row: Row, summary: RowCheckSummary, facts: Fact[]): { text: string; tone: '' | 'warn' } {
  if (!row.ready) return { text: '아직 쓰지 않았어요', tone: '' };
  const count = facts.filter(f => f.kind === row.kind).length;
  if (count) return { text: `확인할 곳 ${count}개`, tone: 'warn' };
  return { text: summary.pending ? '점검하고 있어요' : row.count, tone: '' };
}

export function previewPath(row: Row, privacy: ExportPrivacy): string {
  const id = row.items[0]?.id;
  if (!row.preview || !row.ready || !id) return '';
  const query = new URLSearchParams();
  if (privacy.omitProfile) query.set('omit_profile', '1');
  if (privacy.omitCredentials) query.set('omit_credentials', '1');
  return `${BASE}/export/${row.preview}/${enc(id)}` + (query.toString() ? '?' + query : '');
}

/** 출력용 문서의 모양을 화면 안의 종이에만 적용한다. 글꼴은 화면이 이미 읽은 것을 쓴다. */
export function scopeSheetCss(css: string): string {
  return css
    .replace(/@font-face\s*\{[^}]*\}/g, '')
    .replace(/:root(?=\s*[{,])/g, ':host')
    .replace(/(^|[\s},])body(?=\s*[{,>.:[])/g, '$1.sheet');
}

const SHEET_BASE = `:host { display:block; } .sheet { all:initial; display:block; box-sizing:border-box; }`;
const SHEET_FIT = {
  a4: `.sheet { width:210mm; max-width:none !important; min-height:297mm; margin:0 !important; background:#fff; }`,
  slide: `.sheet { width:297mm; margin:0 !important; background:transparent !important; }
    .sheet .slide { border-radius:3px; box-shadow:0 2px 14px #1429551f; }`,
};
// 이력서는 인쇄 여백만 있고 화면 여백이 없다. PDF의 여백과 같게 맞춘다.
const SHEET_PAD: Partial<Record<Kind, string>> = {
  resume: '.sheet { padding:15mm 16mm 16mm !important; }',
  cover: '.sheet { padding:17mm 19mm 18mm !important; }',
  career: '.sheet { padding:17mm 19mm 18mm !important; }',
  project: '.sheet { padding:17mm 19mm 18mm !important; }',
};

function drawSheet(host: HTMLElement, html: string, kind: Kind) {
  const doc = new DOMParser().parseFromString(html, 'text/html');
  const css = Array.from(doc.querySelectorAll('style')).map(node => node.textContent || '').join('\n');
  doc.querySelectorAll('script,style,link,meta,base,iframe,object,embed,form').forEach(node => node.remove());
  doc.body.querySelectorAll('*').forEach(node => {
    for (const { name } of Array.from(node.attributes)) {
      if (/^on/i.test(name) || name === 'href' || name === 'xlink:href') node.removeAttribute(name);
    }
  });
  const sheet = document.createElement('div');
  sheet.className = 'sheet';
  sheet.lang = 'ko';
  sheet.append(...Array.from(doc.body.childNodes).map(node => document.importNode(node, true)));
  const root = host.shadowRoot || host.attachShadow({ mode: 'open' });
  root.adoptedStyleSheets = [
    SHEET_BASE, scopeSheetCss(css), SHEET_FIT[kind === 'portfolio' ? 'slide' : 'a4'] + (SHEET_PAD[kind] || ''),
  ].map(rules => {
    const style = new CSSStyleSheet();
    style.replaceSync(rules);
    return style;
  });
  root.replaceChildren(sheet);
}

function readPreview(session: SubmissionSession, key: string, path: string, retry = false) {
  if (session.preview?.key === key && (!retry || session.preview.status === 'loading')) return;
  session.preview = { key, status: 'loading' };
  session.read('preview', '문서 미리보기 여는 중', async signal => {
    try {
      const res = await fetch(path, { signal, headers: { 'X-Jaso-Studio': '1' } });
      if (!res.ok || !res.headers.get('Content-Type')?.includes('text/html')) throw new Error();
      const html = await res.text();
      if (!signal.aborted) session.preview = { key, status: 'ready', html };
    } catch {
      if (!signal.aborted) session.preview = { key, status: 'failed' };
    }
    if (!signal.aborted) session.publish();
  });
  session.publish();
}

/** 내려받을 파일과 같은 출력본을 읽어 종이 한 장으로 보여 준다. 파일은 만들지 않는다. */
function PaperPreview({ preview, retry, kind, title }: { preview?: Preview; retry: () => void; kind: Kind; title: string }) {
  const stage = useRef<HTMLDivElement>(null);
  const host = useRef<HTMLDivElement>(null);
  const [failedPreview, setFailedPreview] = useState<Preview>();
  const state = preview && failedPreview === preview ? 'failed' : preview?.status ?? 'loading';

  useEffect(() => {
    if (!host.current || preview?.status !== 'ready') return;
    try {
      drawSheet(host.current, preview.html, kind);
      stage.current?.scrollTo(0, 0);
    } catch {
      setFailedPreview(preview);
    }
  }, [preview, kind]);

  useEffect(() => {
    const box = stage.current, paper = host.current;
    if (!box || !paper) return;
    const width = (kind === 'portfolio' ? 297 : 210) * 96 / 25.4;
    const fit = () => {
      const style = getComputedStyle(box);
      const room = box.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
      paper.style.setProperty('zoom', String(Math.max(.2, Math.min(1, room / width))));
    };
    const watch = new ResizeObserver(fit);
    watch.observe(box);
    fit();
    return () => watch.disconnect();
  }, [kind]);

  return <div ref={stage} className="dr-stage" role="region" aria-label={title + ' 미리보기'} aria-busy={state === 'loading'} tabIndex={0}>
    {state === 'loading' && <div className="dr-stage-note"><Activity variant="panel" label="문서 미리보기 여는 중"/></div>}
    {state === 'failed' && <div className="dr-stage-note" role="alert">
      <p>미리보기를 불러오지 못했어요.</p>
      <button type="button" className="dr-button" onClick={retry}><RefreshCw size={16} aria-hidden="true"/>다시 불러오기</button>
    </div>}
    <div ref={host} className={'dr-paper' + (kind === 'portfolio' ? ' slides' : '')} hidden={state !== 'ready'}/>
  </div>;
}

function readStoredPrivacy(key: string): ExportPrivacy | undefined {
  try {
    const raw = window.sessionStorage.getItem(key);
    return raw === null ? undefined : readPrivacy(raw);
  } catch { return undefined; }
}

const overrideKey = (targetId: string) => 'freepass_override:' + targetId;
type Override = { findings: string; reason: string };

function readOverride(targetId: string): Override {
  let saved = '';
  try { saved = window.sessionStorage.getItem(overrideKey(targetId)) || ''; } catch { /* 저장소를 열 수 없다 */ }
  try {
    const parsed = JSON.parse(saved);
    if (typeof parsed?.reason === 'string' && typeof parsed.findings === 'string') return parsed;
  } catch { /* 이전 판에 적은 사유는 다시 확인할 수 있게 입력칸에 둔다 */ }
  return { findings: '', reason: saved };
}

function readChecks(session: SubmissionSession, key: string, needSheet: boolean, targets: CheckTarget[], retry = false) {
  const prior = session.checks?.key === key ? session.checks : undefined;
  if (prior && (!retry || prior.pending)) return;
  const remaining = prior ? targets.filter(item => prior.entries[item.id]?.status === 'failed') : [...targets];
  const readSheet = needSheet && (!prior || prior.sheet.status === 'failed');
  const state = {
    key, entries: prior?.entries ?? {},
    sheet: prior?.sheet ?? (needSheet ? { status: 'loading', data: null } : { status: 'idle', data: null }),
    pending: readSheet || remaining.length > 0,
    retrying: Boolean(prior),
  } satisfies NonNullable<SubmissionSession['checks']>;
  session.checks = state;
  if (state.pending) {
    session.read('checks', '저장된 서류 점검 중', async signal => {
      const publish = () => {
        if (signal.aborted) return;
        session.checks = { ...state };
        session.publish();
      };
      const loadSheet = async () => {
        if (!readSheet) return;
        let next: SheetCheckState;
        try {
          const data = await safetyApi.getAppSheet(session.targetId);
          next = applySheetResult({ key, state: state.sheet }, key, session.targetId, data, false).state;
        } catch { next = { status: 'failed', data: null }; }
        if (signal.aborted) return;
        state.sheet = next;
        publish();
      };
      const check = async () => {
        while (!signal.aborted && remaining.length) {
          const current = remaining.shift()!;
          let entry: NumberCheckEntry = { status: 'failed' };
          try {
            const report = await proposalsApi.checkNumbers({ kind: current.kind, target_id: session.targetId, output_id: current.id, data: current.data });
            if (report && typeof report.total_flagged === 'number') entry = { status: 'ok', report };
          } catch { /* 실패한 서류만 다시 점검할 수 있다. */ }
          if (signal.aborted) return;
          state.entries = { ...state.entries, [current.id]: entry };
          publish();
        }
      };
      await Promise.all([loadSheet(), check(), check()]);
      state.pending = state.retrying = false;
      publish();
    });
  } else {
    session.stop('checks');
  }
  session.publish();
}

export function SubmitRoom({target, profile, sources, onReload, onNotify, onLinkSources, choose, visible = true}: DeskProps & {
  choose: (tab: DeskTab) => Promise<void>;
  visible?: boolean;
}) {
  const privacyKey = 'studio:export-privacy:' + target.id;
  const standalone = useRef<SubmissionSession>();
  if (typeof window === 'undefined' && standalone.current?.targetId !== target.id) standalone.current = new SubmissionSession(target.id);
  const session = standalone.current ?? submissionSession(target.id);
  const [, redraw] = useState(0);
  const privacyBinding = useRef<SubmissionSession>();
  if (privacyBinding.current !== session) {
    privacyBinding.current = session;
    const savedPrivacy = readStoredPrivacy(privacyKey);
    if (!session.privacy || (savedPrivacy && (savedPrivacy.omitProfile !== session.privacy.omitProfile
      || savedPrivacy.omitCredentials !== session.privacy.omitCredentials))) {
      session.privacy = savedPrivacy ?? readPrivacy(null);
    }
  }
  const privacy = session.privacy!;
  const updatePrivacy = (next: ExportPrivacy) => {
    session.privacy = next;
    try { window.sessionStorage.setItem(privacyKey, JSON.stringify(next)); } catch { /* 지원서 화면의 메모리에 유지한다. */ }
    session.publish();
  };

  const rows = useMemo(() => selection(target, privacy, profile.name, sources), [target, privacy, profile.name, sources]);
  const credentials = rows.find(row => row.kind === 'resume')?.resume?.credentialCount ?? 0;
  const watch = stamp(target);
  const checkTargets = useMemo(() => collectCheckTargets(rows, privacy, profile.name), [rows, privacy, profile.name]);
  const hasCoverQuestions = rows[0].items.length > 0;
  const sourceVersion = useMemo(() => JSON.stringify(sources.map(item => [item.id, item.updated_at])), [sources]);
  const version = useMemo(
    () => JSON.stringify([watch, target.linked_source_ids, sourceVersion, profile, privacy, session.revision]),
    [watch, target.linked_source_ids, sourceVersion, profile, privacy, session.revision],
  );
  const runKey = useMemo(
    () => buildCheckRunKey(target.id, version, hasCoverQuestions, checkTargets),
    [target.id, version, hasCoverQuestions, checkTargets],
  );
  const binding = useRef({ session, onReload });
  if (binding.current.session !== session) binding.current = { session, onReload };
  binding.current.onReload = onReload;
  session.exportVersion = version;
  const { selection: selectionState, editable, exporting: currentExport } = session;
  const busy = Boolean(currentExport);
  const [copiedState, setCopiedState] = useState<{ targetId: string; id: string }>({ targetId: target.id, id: '' });
  const copied = copiedState.targetId === target.id ? copiedState.id : '';
  const url = safeHttpUrl(target.url || '');

  const covers = writtenCovers(rows);
  useEffect(() => {
    session.view = binding.current;
    if (visible) readChecks(session, runKey, hasCoverQuestions, checkTargets);
  }, [session, runKey, visible]);
  useEffect(() => {
    const view = binding.current;
    session.view = view;
    const unsubscribe = session.subscribe(() => redraw(n => n + 1));
    redraw(n => n + 1);
    return () => {
      unsubscribe();
      if (session.view === view) session.view = undefined;
    };
  }, [session]);
  useEffect(() => {
    if (!visible) return;
    readLocalChecks(session, version, covers);
    readCrossCheck(session, version);
  }, [session, version, visible]);

  const currentChecks = session.checks?.key === runKey ? session.checks : undefined;
  const activeEntries = currentChecks?.entries ?? {};
  const activeSheetState: SheetCheckState = currentChecks?.sheet
    ?? (hasCoverQuestions ? { status: 'loading', data: null } : { status: 'idle', data: null });
  const retrying = Boolean(currentChecks?.retrying);
  const activeSheet = activeSheetState.status === 'ready' && activeSheetState.data.target_id === target.id
    ? activeSheetState.data
    : null;

  const summaries = useMemo(
    () => evaluateRowChecks(rows, target.id, activeEntries, activeSheetState),
    [rows, target.id, activeEntries, activeSheetState],
  );
  const userTouched = Boolean(selectionState && selectionState.targetId === target.id && selectionState.touched);
  const picked = useMemo(
    () => resolvePickedKinds(selectionState, target.id, rows, summaries),
    [selectionState, target.id, rows, summaries],
  );
  const included = useMemo(() => rows.filter(r => r.ready && picked.includes(r.kind)), [rows, picked]);
  const bundleSummary = useMemo(
    () => summarizeBundle(rows, included, summaries, userTouched),
    [rows, included, summaries, userTouched],
  );

  const hasFailedChecks = rows.some(r => summaries[r.kind].hasFailure);
  const recheck = () => {
    if (!hasFailedChecks || session.checks?.pending) return;
    readChecks(session, runKey, hasCoverQuestions, checkTargets, true);
    readLocalChecks(session, version, covers, true);
  };

  const facts = useMemo(() => collectFacts(rows, summaries), [rows, summaries]);
  const [allFacts, setAllFacts] = useState(false);
  const opened = rows.find(r => r.kind === session.opened) ?? rows.find(r => r.ready) ?? rows[0];
  const previewHeading = useRef<HTMLHeadingElement>(null);
  const focusPreview = useRef(false);
  const openPreview = (kind: Kind) => {
    if (kind === opened.kind) {
      showPreview();
      return;
    }
    focusPreview.current = true;
    session.opened = kind;
    session.publish();
  };
  const showPreview = () => {
    const heading = previewHeading.current;
    if (!heading) return;
    heading.focus({ preventScroll: true });
    if (window.matchMedia('(max-width: 800px)').matches) heading.scrollIntoView({ block: 'start' });
    else heading.scrollIntoView({ block: 'nearest' });
  };
  useEffect(() => {
    if (!focusPreview.current) return;
    focusPreview.current = false;
    showPreview();
  }, [target.id, opened.kind]);
  const showAnswers = opened.kind === 'cover' && session.answersOpen;
  const path = previewPath(opened, privacy);
  const previewKey = JSON.stringify([version, path]);
  useEffect(() => {
    if (!visible) return;
    if (path && !showAnswers) readPreview(session, previewKey, path);
    else if (session.preview && session.preview.key !== previewKey) session.forgetPreview();
  }, [session, previewKey, path, showAnswers, visible]);
  const setAnswersOpen = (open: boolean) => {
    session.answersOpen = open;
    session.publish();
  };
  const checking = rows.some(r => summaries[r.kind].pending);
  const checkLabel = activeSheetState.status === 'loading' ? '회사 이름 확인 중'
    : retrying ? '제출 점검 다시 하는 중' : '확인 안 된 숫자 찾는 중';
  const anyReady = rows.some(r => r.ready);
  const riskyTitles = included.filter(r => summaries[r.kind].needsAttention).map(r => r.title);
  const shownFacts = allFacts ? facts : facts.slice(0, FACTS_SHOWN);

  const axes = useMemo(() => buildSubmissionRadar(rows, summaries, facts, target), [rows, summaries, facts, target]);
  const gate = evaluateGate(axes);
  const [allRisks, setAllRisks] = useState(false);

  const cross = session.cross?.key === version ? session.cross : { key: version, status: 'loading' as const, report: null };
  const local = session.local?.key === version ? session.local : emptyLocal(version);

  const risks = useMemo(() => {
    const found = local.overlaps.map(({ id, count }): Risk => ({
      key: 'overlap:' + id, tone: 'crit', level: 5, tag: '30자 겹침', kind: 'cover', questionId: id,
      label: `자기소개서 ${rows[0].items.findIndex(o => o.id === id) + 1}번 문항`, detail: `합격 글과 30자 이상 같은 곳이 ${count}군데 있어요.`,
    }));
    const ranked = [...rankRisks(facts, summaries), ...found].sort((a, b) => b.level - a.level);
    const terms = axes.find(a => a.name === '기업 용어')?.value;
    if (terms == null || terms >= RADAR_PASS) return ranked;
    const { used, missing } = matchOfficialTerms(rows, target);
    return [...ranked, { key: 'terms', tone: 'info', level: 1, tag: '기업 용어', kind: 'cover', label: '회사가 쓰는 말',
      detail: `${used.length + missing.length}개 가운데 ${used.length}개를 썼어요. 아직 없는 말 ${missing.slice(0, 3).join(', ')}` } as Risk];
  }, [facts, summaries, axes, rows, target, local]);
  const shownRisks = allRisks ? risks : risks.slice(0, RISKS_SHOWN);
  const unknown = axes.filter(a => a.value === null).map(a => a.name);

  // 사유는 확인한 문제에만 쓴다. 같은 종류의 문제가 새 원고에서 생겨도 새로 살펴본다.
  const outputVersion = (id: string | undefined) => target.outputs?.find(output => output.id === id)?.updated_at;
  const findings = JSON.stringify([
    risks.filter(r => r.tone === 'crit').map(r => [r.key, r.tag, r.detail, outputVersion(r.questionId)]).sort(),
    (cross.report?.conflicts || []).filter(c => c.severity === 'blocker').map(c => [
      c.id, c.detail, c.docs.map(doc => [doc.output_id, doc.claim, outputVersion(doc.output_id)]),
    ]).sort(),
  ]);
  const [overrideState, setOverrideState] = useState(() => ({ targetId: target.id, saved: readOverride(target.id) }));
  const override = overrideState.targetId === target.id ? overrideState.saved : readOverride(target.id);
  const [typedReason, setTypedReason] = useState<{ targetId: string; text: string }>();
  const overrideReason = override.findings === findings ? override.reason : '';
  const reasonDraft = typedReason?.targetId === target.id ? typedReason.text : overrideReason ? '' : override.reason;
  const saveOverride = (reason: string) => {
    const saved = { findings, reason };
    setOverrideState({ targetId: target.id, saved });
    setTypedReason(undefined);
    try {
      if (reason) window.sessionStorage.setItem(overrideKey(target.id), JSON.stringify(saved));
      else window.sessionStorage.removeItem(overrideKey(target.id));
    } catch { /* 이 화면에서만 유지한다. */ }
  };
  const pass = evaluateFreePassGate({
    blockers: risks.filter(r => r.tone === 'crit').length, warnings: risks.filter(r => r.tone === 'watch').length,
    crossCheck: cross.report, overrideReason,
  });
  // 다 보지 못했으면 걸린 것이 없어도 완료라고 하지 않는다.
  const inspecting = checking || retrying || cross.status === 'loading' || (covers.length > 0 && !local.done);
  const unchecked = [
    ...(hasFailedChecks ? ['회사 이름이나 숫자'] : []), ...(bundleSummary.companyCheckSkipped ? ['다른 회사 이름'] : []),
    ...(local.failed ? ['30자 겹침'] : []), ...(cross.status === 'failed' ? ['서류끼리 비교'] : []),
  ];
  const pending = (!pass.tier1Blockers || pass.overridden) && (inspecting || unchecked.length > 0);
  const badge: [string, string] = pending ? ['idle', '확인 전']
    : [pass.readyBadgeLocked ? 'rose' : pass.overridden ? 'indigo' : 'emerald', pass.statusLabel];
  const namedCount = risks.filter(r => r.tag === '다른 회사 이름' || r.tag === '삭제한 경험').length;
  const numberCount = facts.filter(f => (f.questionId ? summaries.cover.questions.find(q => q.id === f.questionId)?.numberStatus
    : f.kind !== 'cover' && summaries[f.kind].numberStatus) === 'flagged').length;
  const integrity: { name: string; tone: string; text: string }[] = [
    { name: '다른 회사 이름', ...(namedCount ? { tone: 'rose', text: `${namedCount}곳` }
      : axes[1].value === null ? { tone: 'idle', text: '확인 전' } : { tone: 'emerald', text: '없음' }) },
    { name: '확인 안 된 숫자', ...(numberCount ? { tone: 'indigo', text: `${numberCount}곳` }
      : axes[2].value === null ? { tone: 'idle', text: '확인 전' } : { tone: 'emerald', text: '없음' }) },
    { name: '자소서 30자 겹침', ...(local.overlaps.length ? { tone: 'rose', text: `${local.overlaps.length}문항` }
      : local.failed ? { tone: 'idle', text: '확인 못 함' } : !covers.length ? { tone: 'idle', text: '쓴 글 없음' }
      : !local.done ? { tone: 'idle', text: '확인 중' } : local.compared ? { tone: 'emerald', text: '없음' } : { tone: 'idle', text: '견줄 글 없음' }) },
  ];
  const coachLabels = [...new Set(local.coach.map(note => note.label))].slice(0, 3);
  const firstRead = (['cover', 'resume', 'portfolio'] as const).find(kind => rows.find(r => r.kind === kind)?.ready);

  const openingEditor = useRef(false);
  const openEditor = async (tab: DeskTab, questionId?: string) => {
    if (openingEditor.current) return;
    openingEditor.current = true;
    try {
      if (questionId) saveCoverIdForTarget(target.id, questionId);
      await choose(tab);
    } finally {
      openingEditor.current = false;
    }
  };
  const openQuestion = (id: string) => void openEditor('cover', id);
  const openForFix = (at: { kind: Kind; questionId?: string }) => {
    if (at.questionId) openQuestion(at.questionId);
    else void openEditor(at.kind);
  };
  const jumpToConflict = (c: CrossCheckConflict) => {
    if (c.jump_tab === 'match') onLinkSources();
    else if (c.jump_tab === 'cover' && c.jump_output_id) openQuestion(c.jump_output_id);
    else void openEditor(c.jump_tab);
  };
  const copy = async (o:OutputItem) => {
    try {
      const value = o.kind === 'cover' ? o.content.text : await api.getRecordText(o.id);
      if (await copyToClipboard(value)) {
        setCopiedState({ targetId: target.id, id: o.id });
        onNotify(o.kind === 'cover' ? '답변을 복사했어요.' : '본문을 복사했어요.');
      } else onNotify('복사 권한을 확인해 주세요.', true);
    } catch(e) { onNotify(e instanceof Error ? e.message : '본문을 읽지 못했어요.', true); }
  };
  const download = async (row?: Row, format?: Format) => {
    if (session.exporting) return;
    const targetId = target.id;
    const revision = session.revision;
    const work = { kind: row?.kind, format };
    const outputId = row?.items[0]?.id;
    if (format && !outputId) {
      onNotify('저장된 서류를 찾지 못했어요. 제출 준비에서 다시 확인해 주세요.', true);
      return;
    }
    const filename = makeSafeDocFilename(target.company, row?.title ?? '지원서', format?.split('-')[1] ?? 'zip');
    const options = { include: included.map(r => r.kind), editable, ...privacy };
    const label = !format ? '제출 파일 묶는 중'
      : format.endsWith('-pdf') ? 'PDF 만드는 중'
      : format.endsWith('-txt') ? '텍스트 파일 만드는 중'
      : format.endsWith('-pptx') ? 'PowerPoint 파일 만드는 중' : 'Word 파일 만드는 중';
    session.exporting = { ...work, label: '최신 서류 확인 중' };
    session.publish();
    const finish = session.activity(format ? `${row?.title ?? '서류'} 내려받기` : '제출 파일 묶음 내려받기');
    try {
      const latest = await api.getTarget(targetId);
      if (session.revision !== revision) return;
      if (latest.id !== targetId || stamp(latest) !== watch || session.exportVersion !== version || session.privacy !== privacy) {
        await session.view?.onReload();
        if (session.revision === revision) onNotify('저장된 서류나 파일 설정이 달라졌어요. 제출 준비에서 다시 확인해 주세요.', true);
        return;
      }
      session.exporting = { ...work, label };
      session.publish();
      if (outputId && format) {
        await api.downloadExport(format, outputId, filename, privacy);
      } else {
        await downloadApplicationBundle(targetId, filename, options);
      }
    } catch (e) {
      if (session.revision === revision) onNotify(e instanceof Error ? e.message : '파일을 저장하지 못했어요.', true);
    } finally {
      session.exporting = undefined;
      finish();
      session.publish();
    }
  };

  const due = target.dday == null ? (target.deadline ? '마감 ' + target.deadline : '')
    : target.dday < 0 ? '저장한 마감일이 지났어요' : target.dday === 0 ? '오늘 마감' : `마감까지 ${target.dday}일`;
  const saveOptions: [string, Format][] = [
    ...(opened.pdf ? [['PDF', opened.pdf] as [string, Format]] : []),
    [opened.kind === 'portfolio' ? 'PowerPoint' : 'Word', opened.office],
    ...(opened.kind === 'cover' ? [['TXT', 'cover-txt'] as [string, Format]] : []),
  ];

  return <div className="delivery-room"><div className="dr-page">
    <header className="dr-head">
      <h2>{target.company ? target.company + '에 낼 서류' : '제출할 서류'}</h2>
      <p>{[target.role, due].filter(Boolean).join(' · ')}
        {url && <a href={url} target="_blank" rel="noopener noreferrer">채용 공고<ArrowUpRight size={16} aria-hidden="true"/></a>}</p>
      <AiPolicyNotice sentences={target.ai_notice || activeSheet?.ai_notice}/>
    </header>

    {anyReady && <div className="dr-radar ei-scope">
      <section className="dr-gate" aria-labelledby="dr-gate-title">
        <div className="dr-gate-head">
          <h3 id="dr-gate-title">제출 전 점검</h3>
          <span className="dr-tag is-state" data-tone={badge[0]} role="status">
            {pass.readyBadgeLocked && <Lock size={13} aria-hidden="true"/>}{badge[1]}</span>
          <p>{pass.tier1Blockers > 0 ? `꼭 볼 곳 ${pass.tier1Blockers}개` + (pass.tier1Warnings ? ` · 확인할 곳 ${pass.tier1Warnings}개` : '')
            : inspecting ? <Activity label="제출 전 점검 중"/>
            : unchecked.length ? `${unchecked.join(', ')} 항목은 확인하지 못했어요.`
            : pass.tier1Warnings ? `꼭 고칠 곳은 없어요. 확인할 곳 ${pass.tier1Warnings}개를 보고 내세요.` : '꼭 고칠 곳이 없어요.'}</p>
        </div>
        {pass.overridden ? <p className="dr-reason">적은 사유: {overrideReason}
          <button type="button" className="dr-quiet" onClick={() => saveOverride('')}>사유 지우기</button></p>
          : pass.readyBadgeLocked && <details className="dr-override">
            <summary>사유 적고 넘기기</summary>
            <form onSubmit={e => { e.preventDefault(); if (reasonDraft.trim()) saveOverride(reasonDraft.trim()); }}>
              <input type="text" aria-label="넘기는 사유" maxLength={120} value={reasonDraft} placeholder="예) 공고에 나온 협력사 이름이라 그대로 둬요"
                onChange={e => setTypedReason({ targetId: target.id, text: e.target.value })}/>
              <button type="submit" className="dr-button" disabled={!reasonDraft.trim()}>사유 남기기</button>
            </form>
            <small>지금 확인한 항목에 적용해요. 내려받기는 사유가 없어도 할 수 있어요.</small>
          </details>}
      </section>
      <div className="ei-bento">
      <section className="ei-card" aria-labelledby="dr-risk-title" style={{ '--c': 7, '--m': 12, '--i': 0 } as CSSProperties}>
        <div className="ei-head"><h3 id="dr-risk-title">1단 · 사실이 맞는지</h3><small>탈락을 부르는 실수부터</small></div>
        <ul className="dr-integrity">{integrity.map(item => <li key={item.name}>
          <span>{item.name}</span><b className="dr-tag" data-tone={item.tone}>{item.text}</b></li>)}</ul>
        {risks.length > 0 ? <div>
          <div className="dr-cross-head"><h4>먼저 고칠 곳</h4><small>급한 차례 · 전체 {risks.length}개</small></div>
          <ol id="dr-risk-list">{shownRisks.map(risk => <li key={risk.key} data-ei-tone={risk.tone}>
            <div className="dr-risk-mark"><EiBadge tone={risk.tone}>{risk.tag}</EiBadge><EiSegBar filled={risk.level} tone={risk.tone}/></div>
            <div className="dr-risk-text"><strong>{risk.label}</strong><p>{risk.detail}</p></div>
            <button type="button" className="dr-button" aria-label={risk.label + ' 바로 고치기'} onClick={() => openForFix(risk)}>
              바로 고치기 <span aria-hidden="true">→</span></button>
          </li>)}</ol>
          {risks.length > RISKS_SHOWN && <button type="button" className="dr-quiet dr-more" aria-expanded={allRisks} aria-controls="dr-risk-list"
            onClick={() => setAllRisks(v => !v)}>{allRisks ? '급한 것만 보기' : `나머지 ${risks.length - RISKS_SHOWN}개도 보기`}</button>}
        </div> : !inspecting && <p className="dr-cross-note is-clean"><Check size={16} aria-hidden="true"/>
          {unknown.length ? `점검한 항목에서 걸린 곳이 없어요. ${unknown.join(', ')} 항목은 직접 살펴봐 주세요.` : '한 서류 안에서 걸린 곳이 없어요.'}</p>}
        <CrossCheckTable state={cross} onJump={jumpToConflict} onRefresh={() => readCrossCheck(session, version, true)}/>
      </section>

      <section className="ei-card" aria-labelledby="dr-radar-title" style={{ '--c': 5, '--m': 12, '--i': 1 } as CSSProperties}>
        <div className="ei-head"><h3 id="dr-radar-title">2단 · 설득되고 막아 낼 수 있는지</h3><EiBadge tone={gate.tone}>{gate.label}</EiBadge></div>
        <EiRadarChart axes={axes}/>
        <p>{checking || retrying ? '저장된 글을 점검하고 있어요…'
          : gate.reasons.length ? gate.reasons.join(' · ')
          : risks.length ? `다섯 가지 기준은 넘었어요. 확인할 곳 ${risks.length}개를 보고 내세요.` : '다섯 가지 기준을 모두 넘었어요.'}</p>
        <small>점선은 통과 기준 {RADAR_PASS}점, 빈 원은 아직 확인하지 못한 항목이에요.</small>
        {covers.length > 0 && !local.done && <Activity label="문장과 겹친 표현 확인 중"/>}
        {covers.length > 0 && local.done && <div className="dr-coach">
          <span><strong>문장 점검</strong>{local.coach.length ? `다시 읽을 곳 ${local.coach.length}개 · ${coachLabels.join(', ')}` : local.coachFailed ? '이번에는 읽지 못했어요.' : '눈에 띄는 표현이 없어요.'}</span>
          {local.coach.length > 0 && <button type="button" className="dr-quiet" aria-label="문장 점검에서 짚은 문항 보기"
            onClick={() => openQuestion(local.coach[0].id)}>보러 가기</button>}
        </div>}
        {firstRead && <button type="button" className="dr-button dr-first" onClick={() => void openEditor(firstRead)}>
          5분 첫인상 확인하러 가기 <span aria-hidden="true">→</span></button>}
      </section>
    </div></div>}

    <div className="dr-bundle">
      <section className="dr-panel dr-docs" aria-labelledby="dr-docs-title">
        <h3 id="dr-docs-title">서류 고르기</h3>
        <ul>{rows.map(r => {
          const Icon = ICONS[r.kind];
          const status = rowStatus(r, summaries[r.kind], facts);
          return <li key={r.kind} className={'dr-doc ' + r.kind + (opened.kind === r.kind ? ' open' : '')}>
            <label className="dr-pick"><input type="checkbox" aria-label={r.title + ' 내려받을 파일에 넣기'}
              disabled={busy || !r.ready} checked={included.includes(r)}
              onChange={() => { session.selection = togglePickedKind(session.selection, target.id, r.kind, rows, summaries); session.publish(); }}/></label>
            <button type="button" aria-current={opened.kind === r.kind ? 'true' : undefined}
              aria-controls="dr-preview" onClick={() => openPreview(r.kind)}>
              <span><strong>{r.title}</strong><small className={status.tone}>{status.text}</small></span>
              <Icon size={20} aria-hidden="true"/>
            </button>
          </li>;
        })}</ul>
      </section>

      {anyReady && <fieldset className="dr-panel dr-options" disabled={busy}>
        <legend>파일 설정</legend>
        {target.posting_text?.includes('블라인드') && <p>공고에 ‘블라인드’라는 말이 있어요. 개인 정보를 뺄지 확인해 주세요.</p>}
        <label><input type="checkbox" checked={privacy.omitProfile}
          onChange={e => updatePrivacy({...privacy, omitProfile:e.target.checked})}/>이름·연락처·링크 빼기</label>
        {credentials > 0 && <label><input type="checkbox" checked={privacy.omitCredentials}
          onChange={e => updatePrivacy({...privacy, omitCredentials:e.target.checked})}/>이력·학력·자격 {credentials}건 빼기</label>}
        <label><input type="checkbox" checked={editable} onChange={e => { session.editable = e.target.checked; session.publish(); }}/>Word·PowerPoint도 넣기</label>
        {(privacy.omitProfile || privacy.omitCredentials) && <p role="status">직접 쓴 글과 이미지 속 정보는 그대로 남아요.</p>}
        {!privacy.omitProfile && !profile.name && <p>프로필 이름이 비어 있어요.</p>}
      </fieldset>}

      {anyReady && <div className="dr-action">
        {bundleSummary.autoExcludedTitles.length > 0
          ? <p role="status">확인할 곳이 있는 서류 {bundleSummary.autoExcludedTitles.length}종은 빼 두었어요. 넣으려면 서류 목록에서 선택하세요.</p>
          : riskyTitles.length > 0 && <p role="status">확인할 곳이 남은 서류도 함께 들어가요.</p>}
        <button type="button" className="dr-primary" disabled={busy || !included.length}
          aria-busy={Boolean(currentExport && !currentExport.kind)} onClick={() => void download()}>
          {currentExport && !currentExport.kind ? <Activity variant="button" label={currentExport.label}/>
            : <><Download size={19} aria-hidden="true"/>{included.length ? `서류 ${included.length}종 내려받기` : '서류를 선택해 주세요'}</>}</button>
        {currentExport?.kind && (currentExport.kind !== opened.kind || showAnswers) && <Activity label={currentExport.label}/>}
        {included.length > 0 && <small>{included.some(r => r.kind === 'cover') ? 'PDF와 자기소개서 TXT를' : 'PDF를'} ZIP 하나로 저장해요. 제출은 채용 사이트에서 직접 해 주세요.</small>}
      </div>}
    </div>
    <section id="dr-preview" className="dr-panel dr-view" aria-labelledby="dr-view-title">
      <header>
        <h3 ref={previewHeading} tabIndex={-1} id="dr-view-title">{opened.title}</h3>
        {opened.kind === 'cover' && opened.ready && <div className="dr-switch" role="group" aria-label="자기소개서 보는 방법">
          <button type="button" aria-pressed={!showAnswers} onClick={() => setAnswersOpen(false)}>문서</button>
          <button type="button" aria-pressed={showAnswers} onClick={() => setAnswersOpen(true)}>문항별 복사</button>
        </div>}
        {opened.ready && <div className="dr-tools">
          {path && !showAnswers && <button type="button" className="dr-quiet" aria-label={opened.title + ' 새 창에서 크게 보기'}
            onClick={() => void api.downloadExport(opened.preview!, opened.items[0].id, '', privacy)}>
            <Maximize2 size={16} aria-hidden="true"/>크게</button>}
          <button type="button" className="dr-quiet" aria-label={opened.title + ' 수정'} onClick={() => void openEditor(opened.kind)}>
            <PenLine size={16} aria-hidden="true"/>수정</button>
        </div>}
      </header>

      {!opened.ready ? <div className="dr-blank">
        <p>{anyReady ? '아직 쓴 내용이 없어요.' : '제출할 서류를 먼저 써 주세요.'}</p>
        <button type="button" className="dr-button" onClick={() => void openEditor(opened.kind)}>{opened.title} 쓰기<ChevronRight size={16} aria-hidden="true"/></button>
      </div> : showAnswers ? <div className="dr-answers">
        <AppSheetButton targetId={target.id} watchKey={watch} onNotify={onNotify} onSelectQuestion={openQuestion}/>
        <ol>{opened.items.map((o, i) => {
          const value = text(o.content?.text) ? o.content.text : '';
          const count = countByRule(value, o.count_rule);
          return <li key={o.id}>
            <button type="button" className="dr-question" onClick={() => openQuestion(o.id)}>
              <strong>{i + 1}. {o.title || '문항을 입력해 주세요'}</strong>
              <small className={o.limit_chars && count > o.limit_chars ? 'bad' : ''}>
                {count}{o.limit_chars ? ' / ' + o.limit_chars : ''}{countUnit(o.count_rule)}
                {o.count_rule === '바이트' ? ' (추정)' : ' · ' + o.count_rule}</small>
            </button>
            <button type="button" className="dr-button" disabled={!value} aria-label={(i + 1) + '번 답변 복사'} onClick={() => void copy(o)}>
              {copied === o.id ? <><Check size={16} aria-hidden="true"/>복사함</> : <><Copy size={16} aria-hidden="true"/>복사</>}</button>
          </li>;
        })}</ol>
      </div> : path ? <PaperPreview key={previewKey} preview={session.preview?.key === previewKey ? session.preview : undefined}
        retry={() => readPreview(session, previewKey, path, true)} kind={opened.kind} title={opened.title}/>
        : <div className="dr-blank"><p>이 서류는 파일로 내려받아 확인해 주세요.</p></div>}

      {opened.ready && !showAnswers && <footer>
        <p>{opened.resume?.hasFilteredBullets
          ? '확인 전이거나 공개를 제한한 문장은 빠져요.'
          : '쪽 나눔은 PDF에서 확인하세요.'}</p>
        <div role="group" aria-label={opened.title + '만 저장'}>
          <span aria-hidden="true">이 서류만</span>
          {saveOptions.map(([label, format]) => <button key={format} type="button" className="dr-quiet" disabled={busy}
            aria-label={`${opened.title} ${label} 저장`}
            aria-busy={currentExport?.kind === opened.kind && currentExport.format === format}
            onClick={() => void download(opened, format)}>
            {currentExport?.kind === opened.kind && currentExport.format === format
              ? <Activity variant="button" label={currentExport.label}/> : label}</button>)}
          {(opened.kind === 'career' || opened.kind === 'project') && <button type="button" className="dr-quiet"
            onClick={() => void copy(opened.items[0])}>{copied === opened.items[0].id ? '복사함' : '본문 복사'}</button>}
        </div>
      </footer>}
    </section>

    <div className="dr-side">
      {anyReady && <section className="dr-panel dr-facts" aria-labelledby="dr-facts-title">
        <h3 id="dr-facts-title">내기 전에 확인{facts.length > 0 && <b>{facts.length}</b>}</h3>
        <p className="dr-live" role="status">{checking || retrying ? <Activity label={checkLabel} live={false}/>
          : facts.length ? '' : bundleSummary.companyCheckSkipped ? '' : '자동 점검에서 걸린 항목은 없어요.'}</p>
        {facts.length > 0 && <ul id="dr-facts-list">{shownFacts.map(fact => <li key={fact.key} className={fact.failed ? 'failed' : ''}>
          <div><strong>{fact.label}</strong>{fact.details.map(line => <p key={line}>{line}</p>)}</div>
          <button type="button" className="dr-quiet" aria-label={fact.label + ' 고치러 가기'}
            onClick={() => openForFix(fact)}>고치기</button>
        </li>)}</ul>}
        {facts.length > FACTS_SHOWN && <button type="button" className="dr-quiet dr-more" aria-expanded={allFacts} aria-controls="dr-facts-list"
          onClick={() => setAllFacts(v => !v)}>{allFacts ? '간단히 보기' : `나머지 ${facts.length - FACTS_SHOWN}개 보기`}</button>}
        {hasFailedChecks && <button type="button" className="dr-button" disabled={retrying || checking} aria-busy={retrying} onClick={recheck}>
          {retrying ? <Activity variant="button" label="점검 다시 하는 중"/> : <><RefreshCw size={16} aria-hidden="true"/>못 한 점검 다시 하기</>}</button>}
        {bundleSummary.companyCheckSkipped && <p>회사 이름이 비어 있어 다른 회사 이름은 점검하지 못했어요.</p>}
        <p>직함, 기간, 수상처럼 숫자가 아닌 사실은 직접 확인해 주세요.</p>
      </section>}
      <PostingDocChecklist target={target} notes={postingDocumentNotes(target)} />
    </div>
  </div></div>;
}
