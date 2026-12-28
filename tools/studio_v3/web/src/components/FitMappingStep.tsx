import { ScopedAiPicker } from './ScopedAiPicker';
import React, { useDeferredValue, useEffect, useId, useMemo, useRef, useState } from 'react';
import { ArrowRight, Check, ChevronDown, Link2, RefreshCw, Sparkles } from 'lucide-react';
import { api, ConflictError, enc, keepalivePut } from '../api';
import { freepassApi, type TargetStrategySheet } from '../api_freepass';
import type { DecisionStatus, SourceItem, SourceKind, TargetItem } from '../types';
import { canDraftFromShelf, prepareNewDraft, type ShelfDraft } from '../utils/newDraftRequest';
import { isBlankCoverTitle } from '../utils/companyPoints';
import { enqueueRecordSave, formatSaveError, registerSaveGuard } from '../utils/saveGuard';
import { firstLine } from '../utils/experienceDesk';
import { useApprovalWaiting } from '../utils/approvalState';
import { filterAndSortSources } from '../utils/sourceSearch';
import { CHANGED_EVIDENCE_NOTE, findCandidateSources, hasCurrentEvidenceQuote } from './evidence/evidenceMatch';
import { EiBadge, EiRingGauge, EiSegBar, useCardTilt, type EiTone } from './intelligence/EiKit';
import { Activity } from './motion/Activity';
import { ProposalModelTag } from './ProposalModelTag';
import { SourceSearchBar } from './SourceSearchBar';
import {
  aiRank,
  layoutName,
  loadReferences,
  readReference,
  saveExample,
  useCompanyStyles,
  type AiRecommendedReferenceItem,
  type MatchedReferenceItem,
} from './reference/referenceApi';
import { DEFAULT_YEAR, charsLabel, metaLine, passYearLabel } from './reference/referencePickerUtils';
import './FitMappingStep.css';

export interface FitMappingStepProps {
  target: TargetItem;
  sources: SourceItem[];
  agentId: string;
  onReload: (saved?: TargetItem) => Promise<void>;
  onRefreshSources?: (saved: SourceItem) => Promise<void>;
  onGoResearch: (startAnalysis?: boolean) => void;
  onGoWrite: (draft?: ShelfDraft) => void | Promise<void>;
  onGoSources?: (id?: string) => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}

/* ---------- 화면에 그리기 전의 계산 ---------- */

export type FitStatus = '충족' | '보강 필요' | '빈칸';
export interface FitRow {
  key: string;
  group: '공고 요건' | '담당 업무' | '우대 사항' | '회사 과제';
  text: string;
  detail: string;
  status: FitStatus;
  /** 이 줄에 맞는 내 자료. why 는 AI가 고른 것인지, 글의 표현이 겹친 것인지 */
  matches: { source: SourceItem; why: string }[];
}

const KIND_NAME: Record<SourceKind, string> = {
  experience: '경험',
  credential: '이력',
  perspective: '관점',
  artifact: '증빙',
};
const KINDS = Object.keys(KIND_NAME) as SourceKind[];
const FIRST_CARDS = 12;
const MAX_MATCHES = 3;

const list = <T,>(value: T[] | null | undefined): T[] => (Array.isArray(value) ? value : []);
/** AI의 글에 섞인 내부 번호는 화면에 내지 않는다. */
const plain = (value: unknown) =>
  typeof value === 'string' ? value.replace(/[([]?\bsrc_[\w-]+[)\]]?/g, '').replace(/ {2,}/g, ' ').trim() : '';
const squeeze = (value: string) => value.normalize('NFC').replace(/[\s'"‘’“”·]/g, '').toLowerCase();
const pointKey = (text: string) => squeeze(text.replace(/^(?:[-*•●▪]\s+|\d+[.)]\s+)/, '').replace(/\.$/, ''));
const isOptionalFit = (row: FitRow) => row.group === '담당 업무' || row.group === '우대 사항';

export function fitStatus(raw: unknown): FitStatus {
  const value = squeeze(String(raw || ''));
  if (value === '충족') return '충족';
  return value.startsWith('보강') ? '보강 필요' : '빈칸';
}

type PostingRequirement = NonNullable<NonNullable<NonNullable<TargetItem['intel']>['posting_breakdown']>['must_haves']>[number]
  & { evidence_quote?: string };

export function currentRequirementEvidence(item: PostingRequirement | string, source?: SourceItem) {
  if (typeof item === 'string') return { status: '빈칸' as FitStatus, detail: '', changed: false };
  if (item.source_id && !source) return { status: '빈칸' as FitStatus, detail: '', changed: false };
  const status = fitStatus(item.match);
  if (source && !hasCurrentEvidenceQuote(item, source)) {
    return { status: status === '충족' ? '보강 필요' as const : status, detail: CHANGED_EVIDENCE_NOTE, changed: true };
  }
  return { status, detail: plain(item.evidence), changed: false };
}

/** AI가 적은 자료 이름을 내 자료에서 찾는다. 글자가 같거나, 넉 자 넘는 이름이 통째로 들어 있을 때만 같다고 본다. */
function sourceByTitle(title: unknown, sources: SourceItem[]): SourceItem | undefined {
  const wanted = squeeze(plain(title));
  if (!wanted) return undefined;
  const exact = sources.filter(source => squeeze(source.title) === wanted);
  if (exact.length) return exact.length === 1 ? exact[0] : undefined;
  const included = sources.filter(source => {
    const name = squeeze(source.title);
    return name.length >= 4 && wanted.includes(name);
  });
  return included.length === 1 ? included[0] : undefined;
}

/* ---------- 경험 알맹이(6요소 증거) 등급 ---------- */

export type EvidenceGrade = 'A' | 'B' | 'C';
export type EvidencePromptKey = 'decision' | 'result_qual' | 'insight';
export interface EvidenceReport {
  grade: EvidenceGrade;
  /** 채운 요소 수(0~6) */
  score: number;
  present: string[];
  missing: string[];
  /** 지금 물어볼 것. 많아도 둘 */
  prompts: { key: EvidencePromptKey; question: string }[];
}

const EVIDENCE_PROMPTS: { key: EvidencePromptKey; element: string; question: string }[] = [
  { key: 'decision', element: '판단 기준', question: '다른 방법 대신 이 방식을 선택한 판단 기준은 무엇이었나요?' },
  { key: 'result_qual', element: '확인된 변화', question: '이 행동 뒤로 실제로 달라진 점이나 확인된 변화는 무엇인가요?' },
  { key: 'insight', element: '체득 기준', question: '이 경험에서 얻어 앞으로도 지킬 일하는 기준이 있다면 한 줄로 적어 주세요.' },
];
const MAX_PROMPTS = 2;
const PROOF_WORDS = /검증|비교|테스트|측정|기준|전후|운영|유지|확인|배포|재현/;

/** 숫자가 없을 때 변화를 말하는 네 가지 틀. 빈 자리는 사용자가 채운다. */
export const NON_NUMERIC_PROOF_CHIPS = [
  { id: 'before_after', label: '전후 상태 변화', template: '전에는 …였지만, 변경 후에는 …로 달라졌어요.' },
  { id: 'still_running', label: '이후 계속 운영', template: '적용 이후에도 팀/현장에서 계속 운영 중이에요.' },
  { id: 'verifier', label: '확인자·문서', template: '담당자/리뷰 문서에서 동작과 결과를 확인받았어요.' },
  { id: 'scale_runs', label: '검증 횟수·기간', template: '총 N회(또는 N주) 반복 검증해 안정성을 확인했어요.' },
] as const;

/** 틀의 빈 자리가 남은 글. 자리표시가 내 경험에 그대로 저장되지 않게 한다. */
export const hasOpenBlank = (text: string) => /전에는 …|에는 …로|N회|N주/.test(text);

/** 틀을 넣는다. 비었거나 다른 틀 그대로면 바꾸고, 이미 쓴 글은 지우지 않고 뒤에 잇는다. */
export function withProofChip(text: string, template: string): string {
  const now = text.trim();
  if (!now || NON_NUMERIC_PROOF_CHIPS.some((chip) => chip.template === now)) return template;
  return now.includes(template) ? text : `${text.trimEnd()}\n${template}`;
}

export function gradeSourceEvidence(source: SourceItem): EvidenceReport {
  if (source.kind !== 'experience') return { grade: 'A', score: 6, present: ['기록 완료'], missing: [], prompts: [] };
  const b = source.blocks || {};
  const has = (...keys: string[]) => keys.some((key) => Boolean(b[key]?.trim()));
  const numbers = list(source.numbers).filter((n) => n.value?.trim());
  // 숫자가 있다는 사실만으로 확인된 변화가 되지 않는다. 공개할 수 없는 값도 제외한다.
  const usable = numbers.filter((n) => n.checked === '확인됨' && (!n.public || n.public === '그대로 써도 됨'));
  // 같은 칸에 아직 확인하지 않은 수치가 있어도 따로 쓴 정성적 변화는 살린다.
  const results = [b.result_qual, b.result_metric].flatMap(v => (v || '').split(/\n|[.?!](?=\s|$)/))
    .filter(v => v.trim() && !hasOpenBlank(v) && !/확인 필요|\d/.test(v));
  const checks: [string, boolean][] = [
    // 내 경험 화면의 '배경 · 문제' 칸은 context 에 저장된다
    ['제약·상황', has('context', 'situation', 'task')],
    ['판단 기준', has('decision')],
    ['직접 한 일', has('action', 'role')],
    ['검증 근거', usable.length > 0 || PROOF_WORDS.test([...results, b.action].filter(Boolean).join('\n'))],
    ['확인된 변화', results.length > 0 || usable.length > 0],
    ['체득 기준', has('insight')],
  ];
  const present = checks.filter(([, ok]) => ok).map(([name]) => name);
  const missing = checks.filter(([, ok]) => !ok).map(([name]) => name);
  const got = (name: string) => present.includes(name);
  const grade: EvidenceGrade =
    got('직접 한 일') && got('판단 기준') && got('확인된 변화') && present.length >= 5 ? 'A'
      : got('직접 한 일') && (got('판단 기준') || got('확인된 변화') || got('체득 기준')) ? 'B' : 'C';
  const prompts = EVIDENCE_PROMPTS.filter((p) => missing.includes(p.element))
    .slice(0, MAX_PROMPTS)
    .map(({ key, question }) => ({ key, question }));
  return { grade, score: present.length, present, missing, prompts };
}

const GRADE_LOOK: Record<EvidenceGrade, { tone: EiTone; label: string }> = {
  A: { tone: 'ok', label: 'A 완결' },
  B: { tone: 'info', label: 'B 보강' },
  C: { tone: 'info', label: 'C 행동만' },
};
const GradeBadge: React.FC<{ grade: EvidenceGrade }> = ({ grade }) => (
  <EiBadge tone={GRADE_LOOK[grade].tone} className={`fm-grade is-${grade.toLowerCase()}`}>{GRADE_LOOK[grade].label}</EiBadge>
);

export function buildFitRows(target: TargetItem, sources: SourceItem[]): FitRow[] {
  const linked = new Set(target.linked_source_ids || []);
  const rows: FitRow[] = [];
  const seen = new Set<string>();
  const add = (
    key: string, group: FitRow['group'], text: string, detail = '', status: FitStatus = '빈칸', chosen?: SourceItem, changed = false,
  ) => {
    const point = pointKey(text);
    if (!point || seen.has(point)) return;
    seen.add(point);
    const matches: FitRow['matches'] = chosen ? [{ source: chosen, why: changed ? '다시 볼 경험' : 'AI가 고른 근거' }] : [];
    for (const found of findCandidateSources(text, sources, linked)) {
      if (matches.length >= MAX_MATCHES) break;
      if (matches.some((m) => m.source.id === found.source.id)) continue;
      matches.push({ source: found.source, why: `겹친 표현 · ${list(found.matchedTerms).slice(0, 3).join(', ')}` });
    }
    rows.push({ key, group, text, detail, status, matches });
  };

  const focus = target.posting_focus;
  const required = list(focus?.required).map(plain);
  const duties = list(focus?.duties).map(plain);
  const preferred = list(focus?.preferred).map(plain);
  const requiredPoints = new Set(required.map(pointKey));
  const optionalPoints = new Set([...duties, ...preferred].map(pointKey));
  const breakdown = target.intel?.posting_breakdown;
  const addAnalyzed = (items: (PostingRequirement | string)[] | undefined, prefix: string, group: FitRow['group']) => {
    list(items).forEach((item, i) => {
      const text = plain(typeof item === 'string' ? item : item?.text);
      if (!text) return;
      const point = pointKey(text);
      // 공고 원문에서 업무나 우대로 분명히 적힌 항목을 분석이 필수로 올리지 않게 한다.
      if (group === '공고 요건' && optionalPoints.has(point) && !requiredPoints.has(point)) return;
      const chosen = typeof item === 'string' ? undefined : sources.find((s) => s.id === item.source_id);
      const { status, detail, changed } = currentRequirementEvidence(item, chosen);
      add(`${prefix}-${i}`, group, text, detail, status, chosen, changed);
    });
  };
  addAnalyzed(breakdown?.must_haves, 'must', '공고 요건');
  required.forEach((text, i) => add(`posting-must-${i}`, '공고 요건', text));
  duties.forEach((text, i) => add(`posting-duty-${i}`, '담당 업무', text));
  addAnalyzed(breakdown?.nice_to_haves, 'nice', '우대 사항');
  preferred.forEach((text, i) => add(`posting-nice-${i}`, '우대 사항', text));
  list(target.intel?.strategy?.attack_points).forEach((item, i) => {
    const text = plain(item?.title);
    if (!text) return;
    const chosen = sourceByTitle(item.source_title, sources);
    const status: FitStatus = !chosen ? '빈칸' : gradeSourceEvidence(chosen).grade === 'A' ? '충족' : '보강 필요';
    add(`attack-${i}`, '회사 과제', text, plain(item.why_company_cares) || plain(item.how_to_frame), status, chosen);
  });
  return rows;
}

/** 빈칸이라도 맞는 자료를 직접 연결했으면 '보강 필요'까지만 올린다. '충족'은 연결만으로 만들지 않는다. */
export function liveFitRows(rows: FitRow[], linkedIds: ReadonlySet<string>): FitRow[] {
  return rows.map((r) =>
    r.status === '빈칸' && r.matches.some((m) => linkedIds.has(m.source.id)) ? { ...r, status: '보강 필요' } : r,
  );
}

/** 요건 충족 현황(%). 보강은 반으로 친다. 요건이 없으면 연결한 자료의 비율이고, 둘 다 없으면 0. */
export function fitScore(rows: Pick<FitRow, 'status'>[], linked: number, total: number): number {
  if (!rows.length) return total ? Math.round((linked / total) * 100) : 0;
  const points = rows.reduce((sum, r) => sum + (r.status === '충족' ? 1 : r.status === '보강 필요' ? 0.5 : 0), 0);
  return Math.round((points / rows.length) * 100);
}

const STATUS_TONE: Record<FitStatus, EiTone> = { '충족': 'ok', '보강 필요': 'watch', '빈칸': 'idle' };
const DECISIONS: Record<Exclude<DecisionStatus, ''>, { tone: EiTone; label: string }> = {
  go: { tone: 'ok', label: '적극 지원' },
  focus: { tone: 'info', label: '전략 집중' },
  hold: { tone: 'watch', label: '보류 검토' },
};
/** 공고 요건인데 맞는 자료도 없으면 가장 급한 빈칸이다. */
const rowTone = (r: FitRow): EiTone =>
  r.status === '빈칸' && r.group === '공고 요건' && !r.matches.length ? 'crit' : STATUS_TONE[r.status];
const rowStrength = (r: FitRow) => (r.status === '충족' ? 5 : r.status === '보강 필요' ? 3 : r.matches.length ? 1 : 0);

/** AI가 추천한 것 가운데 지금 내 자료에 있는 것만. */
export function recommendedIds(target: TargetItem, sources: SourceItem[]): string[] {
  const mine = new Set(sources.map((s) => s.id));
  return [...new Set(list(target.intel?.strategy?.recommended_source_ids))].filter((id) => mine.has(id));
}

const checkedNumbers = (source: SourceItem) => list(source.numbers).filter((n) => n.value && n.checked === '확인됨').length;

/* ---------- 스타일 고르기 ---------- */

const StylePick: React.FC<Pick<FitMappingStepProps, 'target' | 'agentId' | 'onNotify'> & {
  leaving: boolean;
  openCover: (save: () => Promise<ShelfDraft>) => Promise<void>;
}> = ({
  target, agentId, leaving, openCover, onNotify,
}) => {
  const covers = useMemo(
    () => list(target.outputs).filter((o) => o.kind === 'cover').sort((a, b) => a.sort_order - b.sort_order),
    [target.outputs],
  );
  const [coverId, setCoverId] = useState('');
  const picked = covers.find(c => c.id === coverId) || covers[0];
  const canWrite = (item: { choice?: string; item_key: string }) => canDraftFromShelf(target, picked, item.choice || item.item_key);
  const title = picked?.title || '';
  const question = isBlankCoverTitle(title) ? '' : title;
  const company = (target.company || '').trim();
  const role = target.role || '';
  const ai = useCompanyStyles({ company, role, question, target_id: target.id, year: DEFAULT_YEAR, agent: agentId });

  const approving = useApprovalWaiting() && ai.busy;
  const [items, setItems] = useState<MatchedReferenceItem[]>([]);
  const [status, setStatus] = useState<'busy' | 'ready' | 'failed'>('busy');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let alive = true;
    setStatus('busy');
    loadReferences({ company, role, question, term: '', year: DEFAULT_YEAR, liked: false, page: 1, size: 3 })
      .then((found) => {
        if (!alive) return;
        setItems(found.items);
        setStatus('ready');
      })
      .catch(() => alive && setStatus('failed'));
    return () => {
      alive = false;
    };
  }, [company, role, question, attempt]);

  const [saving, setSaving] = useState('');
  const applied: string = picked?.content?.reference_pick || '';
  const advised = ai.on ? ai.result : undefined;
  const shown: (MatchedReferenceItem & Partial<AiRecommendedReferenceItem>)[] = (advised ? advised.items : items).slice(0, 3);
  const isApplied = (item: MatchedReferenceItem) => Boolean(applied) &&
    (item.choice ? applied === item.choice : applied.split('@')[0] === item.item_key);
  const apply = async (item: MatchedReferenceItem) => {
    if (saving || leaving || !picked) return;
    setSaving(item.item_key);
    try {
      await openCover(async () => {
        const { choice } = await readReference(item.item_key, item.choice);
        // 다른 문항이 같은 스타일이어도 덮어쓰지 않는다.
        const saved = choice === applied ? picked : await enqueueRecordSave('output:' + picked.id, () =>
          saveExample(picked.id, target.id, choice, picked.updated_at));
        if (saved.id !== picked.id || saved.target_id !== target.id || saved.content?.reference_pick !== choice) {
          throw new Error('문항과 참고 글을 다시 확인해 주세요.');
        }
        return prepareNewDraft(saved, choice, canDraftFromShelf(target, picked, choice));
      });
    } catch (e) {
      onNotify(formatSaveError(e, '스타일을 적용하지 못했어요. 잠시 뒤 다시 눌러 주세요.'), true);
    } finally {
      setSaving('');
    }
  };

  return (
    <section className="fm-section" aria-labelledby="fm-style">
      <header className="fm-head">
        <div>
          <h2 id="fm-style">회사에 맞는 합격 스타일 <small>골라도 되고 건너뛰어도 돼요</small></h2>
          <p>합격 글에 나온 질문에 내 경험으로 답해요. 지원서 문항과 원고는 그대로예요.</p>
          {covers.length > 1 && <label className="fm-style-destination">쓸 문항
            <select value={covers.indexOf(picked)} disabled={leaving || !!saving} onChange={e => setCoverId(covers[e.currentTarget.selectedIndex].id)}>
              {covers.map((c, i) => <option value={i} key={c.id}>{i + 1}. {c.title || '새 문항'}</option>)}
            </select>
          </label>}
        </div>
        {!!company && <span><ScopedAiPicker scopeKey={`target:${target.id}`} disabled={ai.busy || leaving || !!saving} /></span>}
        {advised ? (
          <button type="button" className="fm-btn" onClick={() => ai.show(false)}>기본 목록 보기</button>
        ) : (
          <button
            type="button"
            className="fm-btn fm-tint"
            disabled={ai.busy || !company}
            aria-busy={ai.busy && !approving}
            onClick={() => (ai.result && !ai.stale ? ai.show(true) : void ai.run())}
          >
            {approving ? '승인을 기다려요' : ai.busy ? <Activity variant="button" label="AI가 고르는 중" />
              : <><Sparkles size={15} aria-hidden="true" /> AI 회사 맞춤 스타일 추천</>}
          </button>
        )}
      </header>
      {ai.busy && <p className="fm-note" role="status">{approving ? '승인 창에서 보낼 내용을 확인해 주세요.' : '내 기업조사를 읽고 어울리는 스타일을 고르고 있어요.'}</p>}
      {ai.message && <p className="fm-note fm-bad" role="alert">{ai.message}</p>}
      {advised && (
        <div className="fm-brief">
          {ai.stale && <p role="status">추천 조건이나 AI 설정이 바뀌었어요. 다시 추천받아 보세요.</p>}
          <p>{advised.company_style_brief}</p>
          <div>
            {layoutName(advised.preferred_layout) && <span>어울리는 모양 · {layoutName(advised.preferred_layout)}</span>}
            <ProposalModelTag agent={advised.agent} model={advised.model} />
            <button type="button" className="fm-btn" disabled={ai.busy} aria-busy={ai.busy && !approving} onClick={() => void ai.run(true)}>
              {ai.busy && !approving ? <Activity variant="button" label="다시 고르는 중" /> : <><RefreshCw size={14} aria-hidden="true" /> 다시 추천</>}
            </button>
          </div>
        </div>
      )}
      {shown.length > 0 && status !== 'busy' ? (
        <ul className="fm-styles">
          {shown.map((item, i) => {
            const on = isApplied(item);
            const action = canWrite(item) ? (picked.content?.text ? '이 글로 다시 쓰기' : '이 글로 초안 쓰기')
              : !question ? '고르고 경험 선택' : picked.content?.plan_needs_review ? '고르고 구성 확인' : picked.content?.cited_source_ids?.length ? '고르고 근거 확인' : '고르고 경험 선택';
            const rank = advised ? aiRank(advised.items, i) : 0;
            return (
              <li key={item.item_key} className="fm-style" data-on={on || undefined}>
                <div className="fm-badges">
                  {rank > 0 && <span className="fm-badge is-accent">AI 추천 {rank}위</span>}
                  {list(item.match_reasons).map((reason) => <span key={reason} className="fm-badge">{reason}</span>)}
                </div>
                <h3>{item.company || '회사 미상'}</h3>
                <small>{metaLine([item.role || item.role_group, passYearLabel(item.pass_year), charsLabel(item.chars)])}</small>
                {item.question && <p className="fm-style-question">{item.question}</p>}
                {item.preview && <p className="fm-clamp">{item.preview}</p>}
                {item.ai_reason && <p className="fm-why">{item.ai_reason}</p>}
                <button
                  type="button"
                  className="fm-btn"
                  aria-label={[item.company, item.role || item.role_group, action].filter(Boolean).join(' ')}
                  disabled={Boolean(saving) || leaving || !covers.length}
                  aria-busy={saving === item.item_key}
                  onClick={() => void apply(item)}
                >
                  {saving === item.item_key ? <Activity variant="button" label="적용하는 중" /> : <>{on && <Check size={15} aria-hidden="true" />}{action}</>}
                </button>
              </li>
            );
          })}
        </ul>
      ) : status === 'busy' && !advised ? (
        <div role="status">
          <p className="fm-note"><Activity live={false} label="스타일을 찾고 있어요" /></p>
          <div className="fm-skeleton" aria-hidden="true"><i /><i /><i /></div>
        </div>
      ) : status === 'failed' && !advised ? (
        <p className="fm-note">
          스타일을 불러오지 못했어요.{' '}
          <button type="button" className="fm-btn" onClick={() => setAttempt((n) => n + 1)}>다시 불러오기</button>
        </p>
      ) : (
        <p className="fm-note">맞는 합격 글을 찾지 못했어요. 스타일 없이도 바로 쓸 수 있어요.</p>
      )}
      {!covers.length && shown.length > 0 && <p className="fm-note">3단계에서 자소서 문항을 만들면 스타일을 적용할 수 있어요.</p>}
    </section>
  );
};

/* ---------- 지원 전략 한 장 ---------- */

type StrategyDraft = Pick<TargetStrategySheet, 'persona_line' | 'swot_strengths' | 'swot_doubt' | 'swot_silence'>;
const STRATEGY_KEYS = ['persona_line', 'swot_strengths', 'swot_doubt', 'swot_silence'] as const;
const LINE_MAX = 120;
const NOTE_MAX = 200;
const text = (value: unknown) => (typeof value === 'string' ? value : '');

/** 서버의 값이 비었거나 모양이 달라도 네 블록을 그릴 수 있게 맞춘다. */
export function strategyDraft(sheet?: Partial<TargetStrategySheet> | null): StrategyDraft {
  const strengths = list(sheet?.swot_strengths).map(text);
  return {
    persona_line: text(sheet?.persona_line),
    swot_strengths: [strengths[0] || '', strengths[1] || ''],
    swot_doubt: text(sheet?.swot_doubt),
    swot_silence: text(sheet?.swot_silence),
  };
}
const tidyStrategy = (draft: StrategyDraft): StrategyDraft => ({
  persona_line: draft.persona_line.trim(),
  swot_strengths: draft.swot_strengths.map((s) => s.trim()).filter(Boolean),
  swot_doubt: draft.swot_doubt.trim(),
  swot_silence: draft.swot_silence.trim(),
});
/** 저장된 것과 달라진 칸만. */
export function strategyChanges(draft: StrategyDraft, saved: StrategyDraft): Partial<StrategyDraft> {
  const now = tidyStrategy(draft);
  const was = tidyStrategy(saved);
  return Object.fromEntries(
    STRATEGY_KEYS.filter((key) => JSON.stringify(now[key]) !== JSON.stringify(was[key])).map((key) => [key, now[key]]),
  );
}

function carryStrategyEdits(saved: StrategyDraft, typed: StrategyDraft, base: StrategyDraft): StrategyDraft {
  return { ...saved, ...Object.fromEntries(Object.keys(strategyChanges(typed, base)).map(key => [key, typed[key as keyof StrategyDraft]])) };
}

const StrategyCard: React.FC<Pick<FitMappingStepProps, 'target' | 'onNotify'>> = ({ target, onNotify }) => {
  const base = useId();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<StrategyDraft>(() => strategyDraft());
  const [saved, setSaved] = useState<StrategyDraft>(() => strategyDraft());
  const [load, setLoad] = useState<'busy' | 'ready' | 'failed'>('busy');
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const [everSaved, setEverSaved] = useState(false);

  // 저장과 떠나기 확인은 언제나 마지막에 그린 값을 읽는다
  const live = useRef({ draft, saved, failed });
  live.current = { draft, saved, failed };

  useEffect(() => {
    const stop = new AbortController();
    setLoad('busy');
    freepassApi.getTargetStrategy(target.id, stop.signal)
      .then((sheet) => {
        if (stop.signal.aborted) return;
        const found = strategyDraft(sheet);
        // 불러오는 사이 적은 칸은 덮지 않는다
        setSaved(found);
        setDraft(carryStrategyEdits(found, live.current.draft, live.current.saved));
        setEverSaved(Boolean(sheet?.updated_at));
        setLoad('ready');
      })
      .catch(() => {
        if (!stop.signal.aborted) setLoad('failed');
      });
    return () => stop.abort();
  }, [target.id, attempt]);

  const dirty = Object.keys(strategyChanges(draft, saved)).length > 0;

  const save = async (silent = false): Promise<boolean> => {
    const { draft: now, saved: was } = live.current;
    const changes = strategyChanges(now, was);
    if (!Object.keys(changes).length) return true;
    setSaving(true);
    try {
      // 다른 창에서 고친 칸을 덮지 않도록 이 창에서 바꾼 칸만 저장한다.
      const result = await enqueueRecordSave('strategy:' + target.id, () => freepassApi.saveTargetStrategy(target.id, changes));
      const found = strategyDraft(result);
      const next = carryStrategyEdits(found, live.current.draft, now);
      live.current = { draft: next, saved: found, failed: false };
      setSaved(found);
      setDraft(next);
      setFailed(false);
      setEverSaved(true);
      if (!silent) onNotify('지원 전략을 저장했어요.');
      return true;
    } catch (e) {
      live.current = { ...live.current, failed: true };
      setFailed(true);
      if (!silent) onNotify(formatSaveError(e, '지원 전략을 저장하지 못했어요. 잠시 뒤 다시 눌러 주세요.'), true);
      return false;
    } finally {
      setSaving(false);
    }
  };
  const saveRef = useRef(save);
  saveRef.current = save;
  useEffect(() => {
    const isDirty = () => Object.keys(strategyChanges(live.current.draft, live.current.saved)).length > 0;
    return registerSaveGuard(`strategy:${target.id}`, {
      isDirty,
      isFailed: () => live.current.failed && isDirty(),
      flushNow: () => saveRef.current(true),
      flushKeepalive: () => {
        keepalivePut(`/targets/${enc(target.id)}/strategy`, strategyChanges(live.current.draft, live.current.saved));
      },
      retryFailed: () => saveRef.current(true),
      place: '지원 전략 한 장',
    });
  }, [target.id]);

  const put = (patch: Partial<StrategyDraft>) => setDraft((prev) => ({ ...prev, ...patch }));
  const persona = draft.persona_line.trim();
  const state = saving ? '저장하고 있어요' : load === 'busy' ? '저장한 전략을 불러오고 있어요' : failed && dirty ? '저장하지 못했어요' : dirty ? '아직 저장 전이에요' : everSaved ? '저장됨' : '';

  return (
    <section className="ei-card fm-strategy" aria-labelledby={`${base}-title`}>
      <h2 id={`${base}-title`}>
        <button type="button" aria-expanded={open} aria-controls={open ? `${base}-body` : undefined} onClick={() => setOpen((v) => !v)}>
          <span>지원 전략 한 장 <small>내가 보는 메모</small></span>
          <ChevronDown size={18} aria-hidden="true" />
        </button>
      </h2>
      {!open && (
        <p className={persona ? 'fm-strategy-peek' : 'fm-strategy-peek is-empty'}>
          {persona || (load === 'busy' ? <Activity label="저장한 전략을 불러오고 있어요" /> : '앞세울 강점과 뺄 내용을 정리해 두세요. 이 메모는 AI 초안에 자동으로 들어가지 않아요.')}
        </p>
      )}
      {open && (
        <div id={`${base}-body`} className="fm-strategy-body">
          <p className="fm-strategy-peek is-empty is-wide">이 메모는 AI에 보내지 않아요. 자소서에 반영할 내용은 ‘이번 문항 구성’에 적어 주세요.</p>
          <label className="fm-field is-wide">
            <span>한 줄 페르소나</span>
            <input
              className="input" maxLength={LINE_MAX} value={draft.persona_line}
              placeholder="예: 현장의 불편을 도면으로 풀어내는 설비 담당자"
              onChange={(e) => put({ persona_line: e.target.value })}
            />
          </label>
          <fieldset className="fm-field is-wide">
            <legend>앞세울 강점 2가지</legend>
            <div className="fm-pair">
              {[0, 1].map((i) => (
                <input
                  key={i} className="input" maxLength={LINE_MAX} value={draft.swot_strengths[i] || ''}
                  aria-label={`앞세울 강점 ${i + 1}`}
                  placeholder={i ? '예: 끝까지 다시 재 보는 습관' : '예: 원인을 현장에서 직접 찾아낸 경험'}
                  onChange={(e) => {
                    const value = e.target.value;
                    setDraft((prev) => ({ ...prev, swot_strengths: [0, 1].map((n) => (n === i ? value : prev.swot_strengths[n] || '')) }));
                  }}
                />
              ))}
            </div>
          </fieldset>
          <label className="fm-field">
            <span>읽는 사람의 의심 해명 1가지</span>
            <input
              className="input" maxLength={NOTE_MAX} value={draft.swot_doubt}
              placeholder="예: 전공이 다른데도 할 수 있는 까닭"
              onChange={(e) => put({ swot_doubt: e.target.value })}
            />
          </label>
          <label className="fm-field">
            <span>침묵할 것 (뺄 이야기)</span>
            <input
              className="input" maxLength={NOTE_MAX} value={draft.swot_silence}
              placeholder="예: 이 직무와 이어지지 않는 동아리 이야기"
              onChange={(e) => put({ swot_silence: e.target.value })}
            />
          </label>
        </div>
      )}
      {(open || dirty) && (
        <div className="fm-strategy-foot">
          {load === 'failed' && (
            <p className="fm-strategy-miss">
              저장해 둔 전략을 불러오지 못했어요.{' '}
              <button type="button" className="fm-btn" onClick={() => setAttempt((n) => n + 1)}>다시 불러오기</button>
            </p>
          )}
          <p role="status">{(saving || load === 'busy') && <Activity variant="icon" label="" />} {state}</p>
          <button type="button" className="fm-btn fm-tint" disabled={!dirty || saving || load === 'busy'} aria-busy={saving} onClick={() => void save()}>
            {saving ? <Activity variant="button" label="저장 중" /> : '전략 저장'}
          </button>
        </div>
      )}
    </section>
  );
};

/* ---------- 알맹이 보강 드로어 ---------- */

type DigDraft = Partial<Record<EvidencePromptKey, string>>;
const SKIPPED = new Set<string>();
const digDraftsByTarget = new Map<string, Record<string, DigDraft>>();
if (typeof window !== 'undefined') window.addEventListener('jaso:data-restored', () => digDraftsByTarget.clear());

/** 카드 바로 아래에 펼치는 두 물음. 값은 보드가 들고 있어 닫았다 열어도 적던 글이 남는다. */
const EvidenceDig: React.FC<{
  id: string;
  name: string;
  report: EvidenceReport;
  draft: DigDraft;
  saving: boolean;
  onChange: (key: EvidencePromptKey, value: string) => void;
  onSave: () => void;
  onSkip: () => void;
}> = ({ id, name, report, draft, saving, onChange, onSave, onSkip }) => {
  const filled = report.prompts.some((p) => draft[p.key]?.trim());
  const blank = report.prompts.some((p) => hasOpenBlank(draft[p.key] || ''));
  return (
    <section id={id} className="fm-dig" aria-label={`${name} 알맹이 보강`}>
      <p className="fm-dig-lead">아직 비어 있는 것 · {report.missing.join(' · ')}</p>
      {report.prompts.map((p, i) => (
        <div key={p.key} className="fm-dig-ask">
          <label htmlFor={`${id}-${p.key}`}>{p.question}</label>
          <textarea
            id={`${id}-${p.key}`}
            className="textarea"
            rows={2}
            autoFocus={i === 0}
            readOnly={saving}
            value={draft[p.key] || ''}
            onChange={(e) => onChange(p.key, e.target.value)}
          />
          {p.key === 'result_qual' && (
            <div className="fm-chips" role="group" aria-label="숫자 없이 변화를 말하는 틀">
              {NON_NUMERIC_PROOF_CHIPS.map((chip) => (
                <button
                  key={chip.id}
                  type="button"
                  disabled={saving}
                  onClick={() => {
                    onChange(p.key, withProofChip(draft[p.key] || '', chip.template));
                    document.getElementById(`${id}-${p.key}`)?.focus();
                  }}
                >
                  {chip.label}
                </button>
              ))}
            </div>
          )}
        </div>
      ))}
      <div className="fm-dig-foot">
        <button type="button" className="fm-btn fm-primary" disabled={!filled || blank || saving} aria-busy={saving} onClick={onSave}>
          {saving ? <Activity variant="button" label="저장 중" /> : '저장하고 반영'}
        </button>
        <button type="button" className="fm-btn fm-ghost" disabled={saving} onClick={onSkip}>모름 · 그대로 쓰기</button>
        <p role="status">{blank ? '틀의 … 와 N 자리를 내 말로 채우면 저장할 수 있어요.' : ''}</p>
      </div>
    </section>
  );
};

/* ---------- 매칭 보드 ---------- */

/** 2단계: 확정한 기업조사와 내 자료를 맞춰 본다. */
export const FitMappingStep: React.FC<FitMappingStepProps> = (props) => {
  const { target, sources, onGoResearch, onGoSources } = props;
  const ready = target.research_ready ?? Boolean(target.has_intel || target.user_research_notes?.trim());
  const focus = target.posting_focus;
  const hasPostingPoints = [focus?.required, focus?.duties, focus?.preferred].some((items) => list(items).some(plain));
  if (ready || hasPostingPoints) return <FitBoard key={target.id} {...props} />;
  return (
    <div className="fit-step">
      <section className="fm-empty">
        <h1>아직 1단계 기업조사가 비어 있어요</h1>
        <p>
          회사를 알아야 {sources.length > 0 ? `내 자료 ${sources.length}개 가운데 ` : ''}무엇을 꺼낼지 정할 수 있어요.
          아는 것을 메모로 적거나 AI 기업 분석을 받아 주세요.
        </p>
        <button type="button" className="fm-btn fm-primary" onClick={() => onGoResearch()}>
          1단계 기업조사 먼저 하기 <ArrowRight size={17} aria-hidden="true" />
        </button>
        {!sources.length && onGoSources && (
          <button type="button" className="fm-btn" onClick={() => onGoSources()}>내 경험 먼저 적기</button>
        )}
      </section>
    </div>
  );
};

const FitBoard: React.FC<FitMappingStepProps> = ({
  target, sources: given, agentId, onReload, onRefreshSources, onGoResearch, onGoWrite, onGoSources, onNotify,
}) => {
  const searchId = useId();
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  /* 저장 직후의 경험. 부모의 목록이 새로 올 때까지 이 값으로 등급을 다시 매긴다 */
  const [fresh, setFresh] = useState<Record<string, SourceItem>>({});
  const sources = useMemo(
    () => given.map((s) => (fresh[s.id] && fresh[s.id].updated_at > s.updated_at ? fresh[s.id] : s)),
    [given, fresh],
  );

  /* 알맹이 보강: 한 번에 한 자리만 펼친다 */
  const [digAt, setDigAt] = useState('');
  const [digDrafts, setDigDrafts] = useState(() => digDraftsByTarget.get(target.id) || {});
  const updateDigDraft = (id: string, change: (draft: DigDraft) => DigDraft) => {
    const { [id]: previous, ...next } = digDraftsByTarget.get(target.id) || {};
    const draft = change(previous || {});
    if (Object.values(draft).some(Boolean)) next[id] = draft;
    if (Object.keys(next).length) digDraftsByTarget.set(target.id, next);
    else digDraftsByTarget.delete(target.id);
    if (alive.current) setDigDrafts(next);
  };
  const [digSaving, setDigSaving] = useState(false);
  const digSavingRef = useRef(false);
  const [skipped, setSkipped] = useState<ReadonlySet<string>>(() => new Set(SKIPPED));
  const closeDig = (place: string) => {
    setDigAt((now) => (now === place ? '' : now));
    // 단추가 사라져도 보던 카드에 머문다
    setTimeout(() => document.getElementById(`${place}-spot`)?.focus({ preventScroll: true }), 0);
  };
  const markSkipped = (id: string, on: boolean) => {
    if (on) SKIPPED.add(id);
    else SKIPPED.delete(id);
    setSkipped(new Set(SKIPPED));
  };
  const saveDig = async (source: SourceItem, place: string) => {
    const typed = digDrafts[source.id] || {};
    const filledPatch = Object.fromEntries(
      gradeSourceEvidence(source).prompts.flatMap(({ key }) => (typed[key]?.trim() ? [[key, typed[key]!.trim()]] : [])),
    );
    if (digSavingRef.current || !Object.keys(filledPatch).length) return;
    digSavingRef.current = true;
    setDigSaving(true);
    try {
      const saved = await enqueueRecordSave('source:' + source.id, () =>
        api.updateSource(source.id, { blocks: { ...source.blocks, ...filledPatch }, expected_updated_at: source.updated_at }),
      );
      updateDigDraft(source.id, draft => Object.fromEntries(Object.entries(draft).filter(([key, value]) =>
        !(key in filledPatch) || value !== typed[key as EvidencePromptKey],
      )));
      if (alive.current) {
        setFresh((prev) => ({ ...prev, [source.id]: saved }));
        markSkipped(source.id, false);
        closeDig(place);
      }
      onNotify('경험 알맹이를 반영했어요.');
      await (onRefreshSources ? onRefreshSources(saved) : onReload()).catch(() => {});
    } catch (e) {
      // 다른 창에서 먼저 고쳤으면 그 글을 받아 두고, 적은 답은 그대로 남긴다
      const current = e instanceof ConflictError ? (e.current as SourceItem | undefined) : undefined;
      if (current?.id === source.id && alive.current) setFresh((prev) => ({ ...prev, [source.id]: current }));
      onNotify(
        e instanceof ConflictError
          ? '다른 창에서 이 경험을 고쳤어요. 최신 글을 불러왔으니 다시 저장해 주세요.'
          : formatSaveError(e, '경험 알맹이를 저장하지 못했어요. 잠시 뒤 다시 눌러 주세요.'),
        true,
      );
      return;
    } finally {
      digSavingRef.current = false;
      if (alive.current) setDigSaving(false);
    }
  };
  const digToggle = (source: SourceItem, report: EvidenceReport, place: string) => {
    if (report.grade === 'A') return null;
    const name = source.title || '제목 없는 자료';
    if (!report.prompts.length) {
      return onGoSources ? (
        <button type="button" className="fm-dig-btn" aria-label={`${name} 내 경험에서 보강`} onClick={() => onGoSources(source.id)}>내 경험에서 보강</button>
      ) : null;
    }
    const open = digAt === place;
    return (
      <>
        <button
          type="button"
          className="fm-dig-btn"
          aria-expanded={open}
          aria-controls={open ? place : undefined}
          aria-label={`${name} 알맹이 보강`}
          onClick={() => setDigAt(open ? '' : place)}
        >
          알맹이 보강 <ChevronDown size={14} aria-hidden="true" />
        </button>
        {skipped.has(source.id) && !open && <small>건너뜀</small>}
      </>
    );
  };
  const digPanel = (source: SourceItem, report: EvidenceReport, place: string) =>
    digAt === place && report.grade !== 'A' && report.prompts.length > 0 ? (
      <EvidenceDig
        id={place}
        name={source.title || '제목 없는 자료'}
        report={report}
        draft={digDrafts[source.id] || {}}
        saving={digSaving}
        onChange={(key, value) => updateDigDraft(source.id, draft => ({ ...draft, [key]: value }))}
        onSave={() => void saveDig(source, place)}
        onSkip={() => {
          markSkipped(source.id, true);
          closeDig(place);
        }}
      />
    ) : null;

  /* 연결: 누른 즉시 보이고, 저장이 끝나면 서버의 값으로 돌아간다 */
  const [pending, setPending] = useState<Record<string, boolean>>({});
  const linkSaves = useRef(new Map<string, Promise<boolean>>());
  const leavingRef = useRef(false);
  const savingLinks = Object.keys(pending).length > 0;
  const linkedIds = useMemo(() => {
    const ids = new Set(target.linked_source_ids || []);
    for (const [id, on] of Object.entries(pending)) {
      if (on) ids.add(id);
      else ids.delete(id);
    }
    return ids;
  }, [target.linked_source_ids, pending]);
  const targetRef = useRef(target);
  if (target.updated_at >= targetRef.current.updated_at) targetRef.current = target;

  const setLinked = (requested: string[], on: boolean) => {
    const ids = requested.filter(id => !linkSaves.current.has(id));
    if (!ids.length) return;
    setPending(before => ({ ...before, ...Object.fromEntries(ids.map(id => [id, on])) }));
    const saved = enqueueRecordSave('target:' + target.id, async () => {
      let updated: TargetItem;
      try {
        updated = await api.changeTarget(targetRef.current, (now) => {
          const rest = (now.linked_source_ids || []).filter((id) => !ids.includes(id));
          return { linked_source_ids: on ? [...rest, ...ids] : rest };
        });
      } catch (e) {
        if (alive.current) onNotify(
          e instanceof ConflictError
            ? '다른 창에서 연결을 바꿨어요. 최신 상태를 불러올게요. 다시 눌러 주세요.'
            : formatSaveError(e, '내 자료 연결을 저장하지 못했어요.'),
          true,
        );
        await onReload().catch(() => {});
        return false;
      }
      if (updated.updated_at >= targetRef.current.updated_at) targetRef.current = updated;
      // 서버 응답을 먼저 적용하므로 목록을 다시 읽지 못해도 연결한 자료로 쓸 수 있다.
      await onReload(updated).catch(() => {
        if (alive.current) onNotify('연결을 저장했어요. 지원서 목록은 새로 읽지 못했어요.', true);
      });
      return true;
    }).finally(() => {
      ids.forEach(id => linkSaves.current.delete(id));
      if (alive.current) {
        setPending(before => {
          const rest = { ...before };
          ids.forEach(id => delete rest[id]);
          return rest;
        });
      }
    });
    ids.forEach(id => linkSaves.current.set(id, saved));
  };

  const baseRows = useMemo(() => buildFitRows(target, sources), [target, sources]);
  const rows = useMemo(() => liveFitRows(baseRows, linkedIds), [baseRows, linkedIds]);
  const focus = target.posting_focus;
  const research = target.research_brief?.items ?? [];
  const customer = research.find(x => x.kind === 'customer' && x.basis === 'company')
    ?? research.find(x => x.kind === 'solution' && x.basis === 'company');
  const jobDuty = research.find(x => x.kind === 'duty' && x.basis === 'posting');
  const sceneQuestion = research.find(x => x.kind === 'experience' && x.basis === 'question');
  const scoredRows = rows.filter((row) => row.group === '공고 요건' || (!focus && row.group === '회사 과제'));
  const highlights = focus ? (['담당 업무', '공고 요건', '우대 사항'] as const).flatMap(group => {
    const items = rows.filter(row => row.group === group);
    return items.length ? [{ group, first: items[0], more: items.length - 1 }] : [];
  }) : [];
  const recommended = useMemo(() => recommendedIds(target, sources), [target, sources]);
  const waiting = recommended.filter((id) => !linkedIds.has(id));
  const linkedCount = sources.filter((s) => linkedIds.has(s.id)).length;
  const counts = (['충족', '보강 필요', '빈칸'] as FitStatus[]).map((name) => ({
    name, n: scoredRows.filter((r) => r.status === name).length,
  }));

  const score = fitScore(scoredRows, linkedCount, sources.length);
  const tilt = useCardTilt();

  /* 고르기 */
  const sourcesHeading = useRef<HTMLHeadingElement>(null);
  const recommendButton = useRef<HTMLButtonElement>(null);
  const [kind, setKind] = useState<SourceKind | ''>('');
  const [query, setQuery] = useState('');
  const deferred = useDeferredValue(query);
  const [all, setAll] = useState(false);
  // 연결한 것과 추천을 앞에 둔다. 누를 때마다 카드가 자리를 옮기지 않게, 처음 열었을 때의 연결로 정한다.
  const [first] = useState(() => new Set(target.linked_source_ids || []));
  const found = useMemo(() => {
    const rank = (s: SourceItem) => (recommended.includes(s.id) ? 0 : first.has(s.id) ? 1 : 2);
    return filterAndSortSources(sources.filter((s) => !kind || s.kind === kind), deferred, 'updated')
      .map((s, i) => ({ s, i }))
      .sort((a, b) => rank(a.s) - rank(b.s) || a.i - b.i)
      .map((x) => x.s);
  }, [sources, kind, deferred, recommended, first]);
  const cards = all || deferred.trim() ? found : found.slice(0, FIRST_CARDS);

  /* 다음 단계 */
  const [asking, setAsking] = useState(false);
  // 무엇 때문에 기다리는지. 스타일을 고른 것이면 그 카드의 단추가 말해요
  const [leavingFor, setLeavingFor] = useState<'' | 'write' | 'linked' | 'style'>('');
  const leaving = leavingFor !== '';
  const writeWithoutExperience = useRef<HTMLButtonElement>(null);
  const goWrite = async (linkRecommended = false, selectStyle?: () => Promise<ShelfDraft>) => {
    if (leavingRef.current) return;
    leavingRef.current = true;
    setLeavingFor(selectStyle ? 'style' : linkRecommended ? 'linked' : 'write');
    try {
      if (linkRecommended) setLinked(waiting, true);
      const saves = [...new Set(linkSaves.current.values())];
      if (saves.length && !(await Promise.all(saves)).every(Boolean)) return;
      if (!alive.current) return;
      if (!selectStyle) { await onGoWrite(); return; }
      let draft: ShelfDraft;
      try {
        draft = await selectStyle();
      } finally {
        if (alive.current) await onReload();
      }
      if (alive.current) await onGoWrite(draft);
    } finally {
      leavingRef.current = false;
      if (alive.current) setLeavingFor('');
    }
  };
  const warn = asking && linkedCount === 0 && !savingLinks;
  useEffect(() => {
    if (warn && document.activeElement === document.body) writeWithoutExperience.current?.focus();
  }, [warn]);
  const toggleLink = (ids: string[], on: boolean) => {
    if (!leavingRef.current) setLinked(ids, on);
  };

  const intel = target.intel;
  const position = plain(intel?.strategy?.one_sentence) || plain(intel?.company_summary?.one_liner);
  const notes = (target.user_research_notes || '').trim();
  const terms = list(intel?.company_summary?.official_terms).map(plain).filter(Boolean);
  const decision = target.decision_status ? DECISIONS[target.decision_status] : undefined;
  const avoid = list(intel?.strategy?.watch_outs).map(plain).filter(Boolean);

  return (
    <div className="fit-step">
      <header className="fm-title">
        <h1>나 × {target.company || '회사'}</h1>
        <p>이 회사가 찾는 것과 내가 가진 것을 맞춰 보고, 꺼내 쓸 자료를 골라요.</p>
      </header>

      <div className="ei-scope">
      <div className="ei-bento">
      <section className="ei-card fm-context" aria-label={focus ? '선택한 직무와 기업 정보' : '확정한 기업 핵심'} style={{ '--c': 7, '--m': 7, '--i': 0 } as React.CSSProperties}>
        {focus && target.role && (
          <div className="fm-badges"><small>선택한 직무</small><EiBadge tone="info">{target.role}</EiBadge></div>
        )}
        {highlights.length > 0 && (
          <div className="fm-posting-links" aria-label="직무별 경험 연결 위치">
            {highlights.map(({ group, first, more }) => (
              <button key={group} type="button" onClick={() => {
                const row = document.getElementById('fm-row-' + first.key);
                row?.focus({ preventScroll: true });
                row?.scrollIntoView({ block: 'center' });
              }}>
                <span>{group === '공고 요건' ? '필수 요건' : group}</span>
                <b>{first.text}</b>
                {more > 0 && <small>외 {more}개</small>}
                <ArrowRight size={15} aria-hidden="true" />
              </button>
            ))}
          </div>
        )}
        {decision && (
          <div className="fm-badges"><small>1단계에서 정한 방향</small><EiBadge tone={decision.tone}>{decision.label}</EiBadge></div>
        )}
        {position && <p className="fm-position">{position}</p>}
        {notes && (
          <div className="fm-mine">
            <h2>내 조사 메모</h2>
            <p className={position ? 'fm-clamp' : 'fm-position'}>
              {notes.length > 220 ? `${notes.slice(0, 220).trimEnd()}…` : notes}
            </p>
          </div>
        )}
        {terms.length > 0 && (
          <div>
            <h2>회사가 쓰는 공식 용어</h2>
            <ul className="fm-pills">{terms.map((t, i) => <li key={i}>{t}</li>)}</ul>
          </div>
        )}
        {avoid.length > 0 && (
          <div>
            <h2>피해야 할 뻔한 지원동기</h2>
            <ul className="fm-pills is-avoid">{avoid.map((t, i) => <li key={i}>{t}</li>)}</ul>
          </div>
        )}
      </section>

      <section aria-label="요건 충족 현황" className="fm-gauge" style={{ '--c': 5, '--m': 5, '--i': 1 } as React.CSSProperties}>
        <div ref={tilt} className="ei-card ei-tilt">
          <div className="ei-head">
            <h3>요건 충족 현황</h3>
            {scoredRows.length > 0 && <small>{focus ? '필수 요건' : '찾는 것'} {scoredRows.length}개 기준</small>}
          </div>
          <div className="fm-gauge-body">
            <EiRingGauge
              prism
              size={148}
              value={score}
              label={scoredRows.length ? '요건 충족 현황' : '내 자료 연결 비율'}
              sublabel={scoredRows.length ? '요건 충족' : '자료 연결'}
            />
            {scoredRows.length > 0 ? (
              <ul>
                {counts.map(({ name, n }) => (
                  <li key={name}>
                    <EiBadge tone={n ? STATUS_TONE[name] : 'idle'}>{name === '보강 필요' ? '보강' : name}</EiBadge>
                    <EiSegBar tone={STATUS_TONE[name]} filled={Math.ceil((n / scoredRows.length) * 5)} />
                    <b className="ei-num">{n}</b>
                  </li>
                ))}
              </ul>
            ) : (
              <p>확인한 필수 요건이 비어 있어 내 자료를 연결한 비율을 보여요.</p>
            )}
          </div>
          <p className="fm-gauge-foot">
            <span>연결한 내 자료 <b className="ei-num">{linkedCount}개</b></span>
            {scoredRows.length > 0 && <small>보강은 절반으로 세요. 빈칸에 맞는 자료를 연결하면 보강으로 올라가요.</small>}
          </p>
        </div>
      </section>
      </div>
      </div>

      <div className="ei-scope"><StrategyCard target={target} onNotify={onNotify} /></div>

      <section className="fm-section" aria-labelledby="fm-matrix">
        <header className="fm-head">
          <div>
            <h2 id="fm-matrix">회사가 찾는 것 ↔ 내 자료</h2>
            <p>{focus
              ? '공고에서 확인한 업무와 요건을 내 경험과 맞춰 봐요. 연결하기 전에 경험이 어떤 근거가 되는지 확인해 주세요.'
              : '공고 요건은 AI의 판단이고, 회사 과제는 맞는 내 경험이 얼마나 정리됐는지예요. 직접 확인해 주세요.'}</p>
          </div>
        </header>
        {(customer || jobDuty) && (
          <dl className="fm-connection" aria-label="회사와 내 경험의 접점">
            {customer && <div><dt>{customer.kind === 'customer' ? '고객의 문제' : '회사에서 하는 일'}</dt><dd>{customer.text}</dd></div>}
            {jobDuty && <div><dt>공고의 업무</dt><dd>{jobDuty.text}</dd></div>}
            {sceneQuestion && <div><dt>내 경험에서 찾기</dt><dd>{jobDuty && sceneQuestion.text.includes(jobDuty.text)
              ? '같은 업무를 맡았던 때, 무엇을 직접 결정했고 어떤 변화가 있었나요?' : sceneQuestion.text}</dd></div>}
          </dl>
        )}
        {rows.length > 0 ? (
          <ul className="fm-rows">
            {rows.map((r) => (
              <li key={r.key} className="fm-row" id={'fm-row-' + r.key} tabIndex={-1}>
                <div className="fm-need">
                  <div className="fm-badges">
                    {!isOptionalFit(r) && <>
                      <EiBadge tone={rowTone(r)}>{r.status}</EiBadge>
                      <EiSegBar tone={rowTone(r)} filled={rowStrength(r)} />
                    </>}
                    <small>{focus && r.group === '공고 요건' ? '필수 요건' : r.group}</small>
                  </div>
                  <h3>{r.text}</h3>
                  {r.detail && <p>{r.detail}</p>}
                </div>
                <div className="fm-have">
                  {r.matches.map(({ source, why }, mi) => {
                    const on = linkedIds.has(source.id);
                    const name = source.title || '제목 없는 자료';
                    const report = source.kind === 'experience' ? gradeSourceEvidence(source) : null;
                    const place = `${searchId}-${r.key}-${mi}`;
                    return (
                      <div key={source.id} id={`${place}-spot`} className="fm-spot" tabIndex={-1}>
                      <div className="fm-match" data-on={on || undefined}>
                        <div>
                          <strong>{name}</strong>
                          <small>{KIND_NAME[source.kind]} · {why}</small>
                          {report && (
                            <div className="fm-grade-row"><GradeBadge grade={report.grade} />{digToggle(source, report, place)}</div>
                          )}
                        </div>
                        <button
                          type="button"
                          className="fm-btn"
                          aria-pressed={on}
                          aria-disabled={pending[source.id] !== undefined || leaving}
                          aria-busy={pending[source.id] !== undefined}
                          aria-label={`${name} ${on ? '연결됨' : '연결하기'}`}
                          onClick={() => toggleLink([source.id], !on)}
                        >
                          {pending[source.id] !== undefined ? <Activity variant="button" label="저장 중" /> : on ? <>연결됨 <Check size={14} aria-hidden="true" /></> : '연결하기'}
                        </button>
                      </div>
                      {report && digPanel(source, report, place)}
                      </div>
                    );
                  })}
                  {!r.matches.length && <p className="fm-none">{r.group === '담당 업무'
                    ? '비슷한 업무를 직접 맡았던 경험이 있나요?'
                    : r.group === '우대 사항' ? '이 우대 사항을 보여 줄 경험이나 증빙이 있나요?' : '아직 맞는 내 자료가 없어요.'}</p>}
                  {isOptionalFit(r) && !r.matches.length && onGoSources && (
                    <button type="button" className="fm-btn" onClick={() => onGoSources()}>
                      내 경험 적기 <ArrowRight size={15} aria-hidden="true" />
                    </button>
                  )}
                  {!isOptionalFit(r) && r.status !== '충족' && onGoSources && (
                    <button
                      type="button"
                      className="fm-btn fm-gap"
                      onClick={() => onGoSources(r.status === '보강 필요' ? r.matches[0]?.source.id : undefined)}
                    >
                      이 빈칸 채울 경험 정리하기 <ArrowRight size={15} aria-hidden="true" />
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <div className="fm-note">
            <p>AI 기업 분석을 받으면 공고 요건과 내 자료를 한 줄씩 맞춰 볼 수 있어요. 지금은 아래에서 바로 골라도 돼요.</p>
            <button type="button" className="fm-btn" onClick={() => onGoResearch(true)}>1단계에서 분석 받기</button>
          </div>
        )}
      </section>

      <section className="fm-section" id="fm-pick" aria-labelledby="fm-sources">
        <header className="fm-head">
          <div>
            <h2 ref={sourcesHeading} id="fm-sources" tabIndex={-1}>이 회사에 꺼내 쓸 내 자료</h2>
            <p aria-live="polite">{savingLinks ? <><Activity variant="icon" label="" /> 연결을 저장하고 있어요</> : linkedCount ? `${linkedCount}개를 연결했어요.` : '카드를 누르면 바로 연결돼요.'}</p>
          </div>
          {waiting.length > 0 && (
            <button ref={recommendButton} type="button" className="fm-btn fm-tint" aria-disabled={leaving} onClick={() => {
              if (leavingRef.current) return;
              toggleLink(waiting, true);
              if (document.activeElement === recommendButton.current) sourcesHeading.current?.focus({ preventScroll: true });
            }}>
              <Sparkles size={15} aria-hidden="true" /> AI 추천 경험 자동 연결 <b>{waiting.length}</b>
            </button>
          )}
        </header>
        {sources.length > 0 ? (
          <>
            <div className="fm-filter">
              <div className="fm-tabs" role="group" aria-label="자료 종류">
                <button type="button" aria-pressed={!kind} onClick={() => setKind('')}>전체 {sources.length}</button>
                {KINDS.map((k) => {
                  const n = sources.filter((s) => s.kind === k).length;
                  return n ? (
                    <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)}>{KIND_NAME[k]} {n}</button>
                  ) : null;
                })}
              </div>
              <SourceSearchBar id={searchId} label="내 자료 찾기" value={query} onChange={setQuery} className="fm-search" />
            </div>
            {cards.length > 0 ? (
              <ul className="fm-cards">
                {cards.map((s, ci) => {
                  const on = linkedIds.has(s.id);
                  const numbers = checkedNumbers(s);
                  const summary = firstLine(s);
                  const report = s.kind === 'experience' ? gradeSourceEvidence(s) : null;
                  const place = `${searchId}-card-${ci}`;
                  return (
                    <li key={s.id} id={`${place}-spot`} className="fm-spot" tabIndex={-1}>
                      <button type="button" className="fm-card" aria-pressed={on} aria-disabled={pending[s.id] !== undefined || leaving}
                        aria-busy={pending[s.id] !== undefined}
                        onClick={() => toggleLink([s.id], !on)}>
                        <span className="fm-badges">
                          <small>{KIND_NAME[s.kind]}</small>
                          {report && <GradeBadge grade={report.grade} />}
                          {recommended.includes(s.id) && <span className="fm-badge is-accent">추천</span>}
                          {numbers > 0 && <span className="fm-badge">확인된 숫자 {numbers}개</span>}
                        </span>
                        <strong>{s.title || '제목 없는 자료'}</strong>
                        {(s.org || s.period) && <small>{metaLine([s.org, s.period])}</small>}
                        {summary && <span className="fm-clamp">{summary}</span>}
                        <span className="fm-link">
                          {pending[s.id] !== undefined ? <Activity variant="button" label={on ? '연결하는 중' : '연결 빼는 중'} />
                            : on ? <>이 회사에 연결됨 <Check size={15} aria-hidden="true" /></> : <><Link2 size={15} aria-hidden="true" /> 연결하기</>}
                        </span>
                      </button>
                      {report && report.grade !== 'A' && <div className="fm-grade-row">{digToggle(s, report, place)}</div>}
                      {report && digPanel(s, report, place)}
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="fm-note">찾는 자료가 없어요. 다른 말로 찾아보세요.</p>
            )}
            {cards.length < found.length && (
              <button type="button" className="fm-btn fm-more" onClick={() => setAll(true)}>
                {found.length - cards.length}개 더 보기
              </button>
            )}
          </>
        ) : (
          <div className="fm-note">
            <p>아직 적어 둔 내 경험이 없어요. 하나만 적어도 이 회사와 바로 맞춰 볼 수 있어요.</p>
            {onGoSources && <button type="button" className="fm-btn" onClick={() => onGoSources()}>내 경험 적으러 가기</button>}
          </div>
        )}
      </section>

      <StylePick target={target} agentId={agentId} leaving={leaving} openCover={save => goWrite(false, save)} onNotify={onNotify} />

      <footer className="fm-bar" aria-label="다음 할 일">
        <p role="status">
          {leaving && savingLinks ? '연결을 저장한 뒤 서류 쓰기로 이동해요.'
            : warn ? '아직 연결한 내 자료가 없어요. 연결하면 서류를 쓸 때 꺼내 쓸 수 있어요.'
              : linkedCount ? `연결한 내 자료 ${linkedCount}개` : '연결한 경험은 서류를 쓸 때 꺼내 쓸 수 있어요.'}
        </p>
        {warn ? (
          <div className="fm-bar-actions">
            <button ref={writeWithoutExperience} type="button" className="fm-btn" disabled={leaving} aria-busy={leavingFor === 'write'} onClick={() => void goWrite()}>
              {leavingFor === 'write' ? <Activity variant="button" label="서류 여는 중" /> : '경험 없이 바로 쓰기'}
            </button>
            {waiting.length > 0 && (
              <button type="button" className="fm-btn fm-primary" disabled={leaving} aria-busy={leavingFor === 'linked'} onClick={() => void goWrite(true)}>
                {leavingFor === 'linked' ? <Activity variant="button" label="서류 여는 중" /> : '추천 경험 연결하고 가기'}
              </button>
            )}
          </div>
        ) : (
          <button
            type="button"
            className="fm-btn fm-primary"
            disabled={leaving}
            aria-busy={leavingFor === 'write' || leavingFor === 'linked'}
            onClick={() => (linkedCount || !sources.length || linkSaves.current.size ? void goWrite() : setAsking(true))}
          >
            {leavingFor === 'write' || leavingFor === 'linked' ? <Activity variant="button" label="서류 여는 중" />
              : <>이 조합으로 3단계 서류 쓰기 <ArrowRight size={18} aria-hidden="true" /></>}
          </button>
        )}
      </footer>
    </div>
  );
};
