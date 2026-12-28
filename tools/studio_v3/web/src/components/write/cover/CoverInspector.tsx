// 자소서 작성실의 오른쪽 패널. 합격 스타일 · 재료와 구성 · AI 대화를 한 자리에 둔다.
// 구성(쓰기 전 계획)은 여기 한 곳에서만 보이고 고친다. 상태와 저장은 TargetWriteView 가 갖고 있다.
import { ScopedAiPicker } from '../../ScopedAiPicker';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle, ArrowRight, ArrowUpRight, BookOpen, Building2, Check, ChevronDown, Columns2, Edit3, RefreshCw, RotateCcw, SlidersHorizontal, Sparkles, Star, X, Zap,
} from 'lucide-react';
import { createPortal } from 'react-dom';
import { freepassApi, type ReferenceFitPlan, type ReferenceFitSlot, type ReferenceFitStatus, type ReferenceSlotAction } from '../../../api_freepass';
import type { OutputItem, SourceItem, TargetIntel, TargetItem } from '../../../types';
import type { CoverPlanData, PlanAskAnswer, ParagraphNote } from '../../../types_decisions';
import type { NumberCheckReport, PendingProposalItem } from '../../../types_proposals';
import type { CoverCountRule } from '../../../utils/charCount';
import { isBlankCoverTitle, recommendDefaultPointIds, type CompanyPoint } from '../../../utils/companyPoints';
import { hasAnyAnswerText } from '../../../utils/planQuestions';
import { confirmAndFlushBeforeLeave, registerSaveGuard } from '../../../utils/saveGuard';
import { AcceptedDraftChecksAccordion, type AcceptedDraftChecksSnapshot } from '../../AcceptedDraftChecksAccordion';
import { AiPolicyNotice } from '../../AiPolicyNotice';
import { AutoGrowTextarea } from '../../AutoGrowTextarea';
import { BrokenSourceRefsBanner } from '../../BrokenSourceRefsBanner';
import { CardBoundary } from '../../CardBoundary';
import { CoverHistory } from '../../CoverHistory';
import { hasPlanContent } from '../../CoverPlanPanel';
import { InterviewNotes } from '../../InterviewNotes';
import { NumberCheckBadge } from '../../NumberCheckBadge';
import { OverlapChecker } from '../../OverlapChecker';
import { PlanAskAnswersSection } from '../../PlanAskAnswersSection';
import { ProposalModelTag } from '../../ProposalModelTag';
import { StylePackDownload } from '../../StylePackDownload';
import { KoreanReview } from '../../desk/KoreanReview';
import { Activity } from '../../motion/Activity';
import { ReaderCheck } from '../../focus/ReaderCheck';
import { chooseLead, choiceFrom, toggleSource, type Choice } from '../../focus/choice';
import { ReferenceEvidence, type EvidenceCandidate, type EvidenceRow } from './ReferenceEvidence';
import { EvidenceEditor, type EvidenceInput } from './EvidenceEditor';
import { requiresEvidenceReview } from '../../../utils/newDraftRequest';
import { evidenceKey, evidenceTicket, addEvidence, withEvidenceAnswer } from './evidenceChoice';
import { useSavedSelection } from '../../reference/useSavedSelection';
import type { MyPage } from '../../reference/pairPages';
import { ReadingPair } from '../../reference/ReadingPair';
import { ReferencePicker, compareQuestions, realQuestion, sameQuestion, type ReferenceDetail, type ReferenceItem } from '../../reference/ReferencePicker';
import { aiRank, layoutName, libraryIsEmpty, loadReferences, rateReference, readReference, rereadReference, useCompanyStyles,
  type AiRecommendedReferenceItem, type MatchedReferenceItem } from '../../reference/referenceApi';
import { DEFAULT_YEAR, PERIODS, buildQuery, flowOf, metaLine, passYearLabel, sentenceOrder } from '../../reference/referencePickerUtils';
import { openingText, rhythmBars } from '../../workspace/homeDesk';
import { proposalNumberRequest, useProposalNumberCheck } from '../state/useNumberCheck';
import type { SendAI, SendOpts } from '../sendOpts';
import './CoverInspector.css';

export type InspectorTab = 'style' | 'brief' | 'chat';
export type ChatView = 'talk' | 'checks';

const failed = (e: unknown, fallback: string) =>
  e instanceof Error && e.message && !/^(?:\{|HTTP)/.test(e.message) ? e.message : fallback;
const nameOf = (s?: SourceItem) => s?.title?.trim() || s?.org?.trim() || '제목 없는 경험';
export { flowOf } from '../../reference/referencePickerUtils';

/* ---------- 초안을 부탁하는 말 ---------- */

const FOLLOW_REFERENCE = '실제 문항에 답해 주세요. 문단마다 같은 질문에 어떤 주장과 근거로 답했는지, 경험과 회사를 어떻게 이어 갔는지 살펴보고 문장마다 주어와 끝말까지 그 말투를 따라';

/** 합격 글을 골랐으면 계획보다 그 글의 구성을 앞세워 새로 쓰게 한다. 마감 바로 쓰기도 말은 같고 약속(fastTrack)만 다르다. */
export function coverDraftAsk({ hasReference, switchingStyle = false }: { hasReference: boolean; switchingStyle?: boolean; fastTrack?: boolean }): string {
  if (!hasReference) return '이 계획대로 초안을 써 주세요';
  return switchingStyle
    ? `바꾼 합격 글의 ${FOLLOW_REFERENCE} 이전 글의 틀은 버리고 내 경험과 계획 내용으로 처음부터 새로 초안을 써 주세요.`
    : `선택한 합격 글의 ${FOLLOW_REFERENCE} 내 경험과 계획 내용으로 처음부터 새로 초안을 써 주세요.`;
}

/** 초안 부탁 한 번에 보낼 말과 약속. 고른 글이 있거나 마감 바로 쓰기면 언제나 새 글(writeNew)로 부탁한다. */
export function coverDraftRequest(opts: Parameters<typeof coverDraftAsk>[0]): [message: string, opts?: SendOpts] {
  const message = coverDraftAsk(opts);
  return opts.hasReference || opts.fastTrack ? [message, { writeNew: true, ...(opts.fastTrack ? { fastTrack: true } : {}) }] : [message];
}

/** 구성을 저장하고 쓸 때 함께 넘기는 것. 저장하고 나면 스타일을 바꿨는지 알 수 없어 누른 때의 값을 싣는다. */
export interface WriteStyleOpts { useReferenceStyle?: boolean; switchingStyle?: boolean }

/* ---------- 기업조사 먼저 ---------- */

/** 서버의 판단을 먼저 믿고, 그 칸이 없는 옛 자료는 분석이나 내 조사 메모가 있는지로 본다. */
export function isResearchReady(target: Pick<TargetItem, 'research_ready' | 'has_intel' | 'user_research_notes'>): boolean {
  return target.research_ready ?? Boolean(target.has_intel || (target.user_research_notes || '').trim());
}

export function ResearchGate({ onGoResearch }: { onGoResearch?: () => void }) {
  return (
    <aside className="research-gate" aria-label="기업조사 먼저 하기">
      <Building2 size={20} aria-hidden="true" />
      <div>
        <strong>기업조사가 먼저 끝나야 회사에 가장 적합하게 나를 녹여 쓸 수 있어요.</strong>
        <p>AI 초안은 그때 열려요. 직접 쓰는 글은 지금도 그대로 저장돼요.</p>
      </div>
      {onGoResearch && <button type="button" className="btn accent" onClick={onGoResearch}>1단계 기업조사 하러 가기 <ArrowRight size={15} aria-hidden="true" /></button>}
    </aside>
  );
}

/** 문항에 맞는 회사 포인트. 회사나 직무를 묻는 문항이면 내 조사 메모도 함께 고른다. */
export function recommendedPoints(target: Pick<TargetItem, 'intel' | 'user_research_notes'>, question: string): string[] {
  const picked = recommendDefaultPointIds(target.intel, question);
  if (!(target.user_research_notes || '').trim()) return picked;
  // 분석이 아직 없어도 문항이 회사 · 직무를 묻는지는 같은 규칙으로 가린다.
  const asksCompany = picked.length > 0
    || recommendDefaultPointIds({ posting_breakdown: { must_haves: [{ text: '문항 가르기', match: '' }] } }, question).length > 0;
  return asksCompany ? [...picked, 'user_notes'] : picked;
}

/** 아직 손대지 않은 문항에 처음 담을 재료. 한 번이라도 고른 문항이면 null 이다. */
export function startingMaterials(target: TargetItem, cover: OutputItem, linked: SourceItem[]): { sourceIds: string[]; pointIds: string[] } | null {
  const content = cover.content || {};
  if (content.points_initialized || content.cover_plan || isBlankCoverTitle(cover.title)) return null;
  const cited: string[] = Array.isArray(content.cited_source_ids) ? content.cited_source_ids : [];
  const points: string[] = Array.isArray(content.selected_point_ids) ? content.selected_point_ids : [];
  const advised = target.intel?.strategy?.recommended_source_ids || [];
  const rank = (s: SourceItem) => { const at = advised.indexOf(s.id); return at < 0 ? advised.length : at; };
  // 많이 넣을수록 하고 싶은 말이 흐려진다. 대표가 될 경험과 뒷받침 둘까지만 담는다.
  const sourceIds = cited.length ? cited
    : linked.filter((s) => s.kind === 'experience').sort((a, b) => rank(a) - rank(b)).slice(0, 3).map((s) => s.id);
  const pointIds = points.length ? points : recommendedPoints(target, cover.title);
  return sourceIds.length > cited.length || pointIds.length > points.length ? { sourceIds, pointIds } : null;
}

const INTERNAL_ID = /\b(?:src|tgt|out)_[\w-]+/;
const plain = (x: string) => x.normalize('NFC').replace(/\s+/g, '').toLowerCase();
const lines = (x: unknown): string[] => (Array.isArray(x)
  ? [...new Set(x.filter((v): v is string => typeof v === 'string').map((v) => v.trim()).filter((v) => v && !INTERNAL_ID.test(v)))] : []);

/** 회사 공식 용어가 글에 있는지 글자로만 본다. AI를 부르지 않는다. */
export function companyReflection(text: string, intel: TargetIntel | null | undefined) {
  const body = plain(text);
  const terms = lines(intel?.company_summary?.official_terms).map((term) => ({ term, used: body.includes(plain(term)) }));
  return { terms, used: terms.filter((t) => t.used).length, watchOuts: lines(intel?.strategy?.watch_outs) };
}

export function CompanyReflectionCard({ text, intel, notes = '' }: { text: string; intel: TargetIntel | null | undefined; notes?: string }) {
  const { terms, used, watchOuts } = companyReflection(text, intel);
  const memo = notes.trim();
  if (!text.trim() || !(terms.length || watchOuts.length || memo)) return null;
  return (
    <section className="ci-reflect" aria-label="기업조사 반영 확인">
      <header><strong><Building2 size={14} aria-hidden="true" /> 기업조사 반영 확인</strong><small>이 컴퓨터에서만 봐요</small></header>
      {terms.length > 0 && <>
        <p>공식 용어 {used}/{terms.length}개 반영됨</p>
        <ul className="ci-terms">{terms.map((t) => (
          <li key={t.term} data-used={t.used}>{t.used && <Check size={12} aria-hidden="true" />}{t.term}<span className="fix3b-sr-only">{t.used ? ' 글에 있음' : ' 글에 없음'}</span></li>
        ))}</ul>
        <small>글자가 같은지만 봤어요. 어울리는 것만 쓰면 돼요.</small>
      </>}
      {memo && <details className="ci-memo"><summary>내가 조사한 메모와 견주기</summary><p>{memo}</p></details>}
      {watchOuts.length > 0 && <>
        <p>피해야 할 뻔한 지원동기</p>
        <ul className="ci-watch">{watchOuts.map((w) => <li key={w}>{w}</li>)}</ul>
        <small>내 글이 여기에 걸리지 않는지 직접 읽어 보세요.</small>
      </>}
    </section>
  );
}

/* ---------- 합격 글 한 편 ---------- */

function Rhythm({ lengths }: { lengths?: number[] }) {
  const bars = rhythmBars(lengths);
  if (!bars.length) return null;
  const label = '문장 길이 흐름: ' + lengths!.filter((n) => n > 0).slice(0, 8).map((n) => `${n}자`).join(', ');
  return (
    <span className="ci-rhythm" role="img" aria-label={label} title={label}>
      {bars.map((h, i) => <i key={i} style={{ height: `${h}%` }} />)}
    </span>
  );
}

function StyleHead({ item }: { item: ReferenceItem }) {
  return (
    <header>
      <h4>{item.company || '회사 미상'}</h4>
      <span>{metaLine([item.role || item.role_group, passYearLabel(item.pass_year)])}</span>
      <Rhythm lengths={item.glance?.lengths} />
    </header>
  );
}

/** 문항이 바뀌면 가까운 합격 글 세 편을 다시 찾는다. 늦게 온 옛 답은 버린다. */
// 진행 중인 추천을 같은 조건으로 다시 연다. 화면에 남기는 값은 문항 ID와 시기뿐이다.
const periodsByCover = new Map<string, string>();
function useStyleList(coverId: string, question: string, role: string, company: string, limit: number, countRule: CoverCountRule) {
  const [year, updateYear] = useState(() => periodsByCover.get(coverId) ?? DEFAULT_YEAR);
  const setYear = (value: string) => {
    periodsByCover.delete(coverId);
    periodsByCover.set(coverId, value);
    if (periodsByCover.size > 60) periodsByCover.delete(periodsByCover.keys().next().value!);
    updateYear(value);
  };
  const [attempt, setAttempt] = useState(0);
  const [items, setItems] = useState<MatchedReferenceItem[]>([]);
  const [noLibrary, setNoLibrary] = useState(false);
  const [status, setStatus] = useState<'busy' | 'ready' | 'failed'>('busy');
  useEffect(() => {
    let alive = true;
    const timer = window.setTimeout(async () => {
      setStatus('busy');
      try {
        const list = await loadReferences({ ...buildQuery({
          question, role, scope: 'same', term: '', year, liked: false, page: 1, size: 3,
          char_limit: limit, count_rule: countRule,
        }), ...(company ? { company } : {}) });
        const bare = !list.items.length && await libraryIsEmpty().catch(() => false);
        if (!alive) return;
        setItems(list.items);
        setNoLibrary(bare);
        setStatus('ready');
      } catch {
        if (alive) setStatus('failed');
      }
    }, 250);
    return () => { alive = false; window.clearTimeout(timer); };
  }, [question, role, company, limit, countRule, year, attempt]);
  return { year, setYear, items, noLibrary, status, retry: () => setAttempt((n) => n + 1) };
}

/** 화면에 보이는 세 편만 읽는다. 같은 판의 원문과 순서를 열거나 선택할 때 다시 읽지 않는다. */
function usePreviews(items: ReferenceItem[]) {
  const [details, setDetails] = useState<Record<string, ReferenceDetail>>({});
  useEffect(() => {
    setDetails({});
    const ctl = new AbortController();
    for (const item of items) {
      void readReference(item.item_key, item.choice, ctl.signal).then(d => {
        if (!ctl.signal.aborted && d.item_key === item.item_key && (!item.choice || item.choice === d.choice)) {
          setDetails(prev => ({ ...prev, [item.item_key]: d }));
        }
      }).catch(() => {});
    }
    return () => ctl.abort();
  }, [items]);
  return (item: ReferenceItem) => {
    const loaded = details[item.item_key];
    return loaded && (!item.choice || loaded.choice === item.choice) ? loaded : undefined;
  };
}

/* ---------- 원본 → 맞춤 골격 ---------- */

const FIT_LABEL: Record<Exclude<ReferenceFitStatus, 'none'>, string> = { good: '바로 맞춤', adapt: '자동 조정', mismatch: '다른 글 권장' };
const SLOT_LABEL: Record<ReferenceSlotAction, string> = { fill: '채움', merge: '합침', replace: '치환', drop: '뺌' };

/** 화면에 보일 말만 남긴다. 서버 안쪽의 영문 이름은 보이지 않는다. */
const shown = (x?: string) => { const text = (x || '').trim(); return /[가-힣]/.test(text) || !/[A-Za-z]/.test(text) ? text : ''; };
const count = (x?: number) => (typeof x === 'number' && Number.isFinite(x) && x >= 0 ? Math.round(x) : undefined);

/** 고른 글의 구조를 한눈에 견줄 짧은 말들. 구조 자료(dna)가 없으면 문단별 결과에서 아는 것만 뽑는다. */
export function referenceDnaPills(fit: Pick<ReferenceFitPlan, 'dna' | 'slots' | 'original_slot_count'>): string[] {
  const { dna, slots } = fit;
  if (!dna) {
    const headed = slots.filter((s) => s.heading_hint && !s.heading_hint.includes('없이')).length;
    // 빼거나 합친 문단은 소제목 정보가 비어 온다. 그때는 원본에 없다고 단정하지 않는다.
    const complete = slots.every((s) => s.heading_hint);
    return [
      `원본 ${fit.original_slot_count}문단`,
      headed ? `소제목 ${headed}개${complete ? '' : ' 이상'}` : complete ? '소제목 없음' : '',
    ].filter(Boolean);
  }
  const headings = count(dna.heading_count);
  const template = shown(dna.heading_template);
  const opening = shown(dna.opening_label) || (dna.has_quote_hook ? '따옴표 한 줄 훅' : '');
  const closing = shown(dna.closing_label);
  const speech = shown(dna.speech_level);
  const average = count(dna.avg_sentence_chars);
  return [
    `${count(dna.paragraph_count) || fit.original_slot_count}문단`,
    headings === 0 ? '소제목 없음' : template ? `소제목: ${template}${headings ? ` ${headings}개` : ''}` : headings ? `소제목 ${headings}개` : '',
    opening && `도입: ${opening}`,
    speech,
    shown(dna.rhythm_summary) || (average ? `문장 평균 ${average}자` : ''),
    closing && `맺음: ${closing}`,
  ].filter(Boolean);
}

const slotSize = (slot: ReferenceFitSlot) => {
  const share = count(slot.share_pct);
  const sentences = count(slot.sentence_count);
  return [share ? `약 ${share}%` : '', sentences ? `${sentences}문장` : ''].filter(Boolean).join(' · ');
};

/** 근거 목록이 길어도 바뀐 기준을 먼저 보여 주고, 같은 입력칸으로 돌아가게 한다. */
export function ConfirmedDirection({ plan, fit, review, open }: {
  plan: CoverPlanData; fit?: ReferenceFitPlan | null; review: boolean; open: (field: string) => void;
}) {
  const notes = plan.paragraph_notes || [];
  const copy = plan.correction?.trim();
  const fields = PLAN_FIELDS.filter(([key]) => key !== 'ask_me' && plan[key]?.trim()
    && !(key === 'scene' && plan.scene.trim() === plan.scene_source_title?.trim()));
  const requests = [copy && '사실 정정', ...notes.map(n => n.index + '문단')].filter(Boolean);
  if (!requests.length && !fields.length) return null;
  const first = copy ? 'correction' : notes.length ? 'note-' + notes[0].index : fields[0][0];
  return <details className="ci-confirmed">
    <summary>
      <strong>{review ? '다시 볼 요청' : requests.length ? '이 문항에 반영한 요청' : '이번 문항의 구성'}</strong>
      <span>{requests.length ? requests.join(' · ') : plan[fields[0][0]]}</span>
      <ChevronDown size={14} aria-hidden="true" />
    </summary>
    {copy && <p className="ci-revision-copy"><strong>바로잡은 사실</strong>{copy}</p>}
    {!!notes.length && <p className="ci-hint">문단 요청은 이 합격 글에만 적용돼요. 다른 글을 살펴보고 돌아와도 남아 있어요.</p>}
    {notes.map(n => <p key={n.index} className="ci-revision-copy">
      <strong>{n.index}문단{fit && n.index > fit.adapted_slot_count ? ' · 지금 구성에서는 보류' : ''}</strong>{n.text}
    </p>)}
    {fields.map(([key, label]) => <p key={key} className="ci-revision-copy"><strong>{label}</strong>{plan[key]}</p>)}
    <button type="button" className="ci-link" onClick={() => open(first)}>
      재료 · 계획에서 수정 <ArrowRight size={13} aria-hidden="true"/>
    </button>
  </details>;
}

/** 고른 합격 글의 문단이 내 경험에 어떻게 맞춰지는지. AI를 부르기 전에 이 컴퓨터에서 따져 본 결과다. */
export function ReferenceFitCard({ fit, busy = false, onSwap }: { fit: ReferenceFitPlan | null | undefined; busy?: boolean; onSwap: () => void }) {
  if (!fit || fit.status === 'none' || !fit.slots?.length) return null;
  return (
    <section className="ci-fit" data-status={fit.status} aria-label="내 경험을 담을 문단과 문장 순서">
      <details>
        <summary>
          <span className="ci-fit-badge">{FIT_LABEL[fit.status]}</span>
          <strong>{fit.original_slot_count === fit.adapted_slot_count
            ? fit.adapted_slot_count + '문단 · 목적과 근거 보기'
            : <>원본 {fit.original_slot_count}문단 → 맞춤 {fit.adapted_slot_count}문단</>}</strong>
          <ChevronDown size={15} aria-hidden="true" />
          <span className="ci-fit-dna">
            <span className="fix3b-sr-only">고른 글의 구조: </span>
            {referenceDnaPills(fit).map((pill, i) => <React.Fragment key={i}>{i > 0 && <span className="fix3b-sr-only">, </span>}<span className="ci-fit-pill">{pill}</span></React.Fragment>)}
          </span>
          {fit.summary && <small>{fit.summary}</small>}
        </summary>
        <ol>
          {fit.slots.map((slot, i) => {
            const fields = [...new Set(slot.flow?.steps.flatMap(step => step.basis || []))].join(' · ');
            return (
              <li key={i} data-action={slot.action}>
                <b aria-label={`${i + 1}번째 문단`}>{i + 1}</b>
                <div>
                  <p><span className="ci-fit-role">{slot.shared_question || slot.flow?.purpose || slot.sequence?.purpose || slot.original_role}</span><em>{SLOT_LABEL[slot.action]}</em></p>
                  {slot.move && <p>{slot.move}</p>}
                  {slot.bridge && <small>{slot.bridge}</small>}
                  {slot.flow && <>
                    {slot.flow.intent?.transfer && <p>비슷한 근거가 뚜렷하지 않아 내 경험에서 보여 줄 수 있는 부분을 찾아요.</p>}
                    {i > 0 && !slot.bridge && <small>{slot.flow.transition}</small>}
                    <p className="ci-sentence-order">{sentenceOrder(slot.flow.steps)}</p>
                    {slot.flow.tone && <small>말투 · {slot.flow.tone}</small>}
                    {!!slot.flow.changes?.length && <small>{slot.flow.changes.join(' · ')}</small>}
                  </>}
                  {(slotSize(slot) || shown(slot.heading_template)) && (
                    <p className="ci-fit-meta">
                      {slotSize(slot) && <span>{slotSize(slot)}</span>}
                      {shown(slot.heading_template) && <span>소제목 {shown(slot.heading_template)}</span>}
                    </p>
                  )}
                  {slot.source_title && (!slot.flow || slot.flow.steps.some(s => s.side === 'experience' || s.role === 'bridge')) &&
                    <p className="ci-fit-source">{slot.source_title}{slot.flow?.intent?.basis ? <small> · {slot.flow.intent.basis}</small>
                        : fields && <small> 〈{fields}〉</small>}</p>}
                  {slot.paragraph_note && <p className="ci-revision-copy"><strong>내 요청</strong>{slot.paragraph_note}</p>}
                  {slot.reason && <p>{slot.reason}</p>}
                  {!slot.flow && slot.closing_style && <small>맺음 · {slot.closing_style}</small>}
                </div>
              </li>
            );
          })}
        </ol>
      </details>
      {fit.suggest_swap && (
        <div className="ci-fit-swap">
          {fit.swap_reason && <p>{fit.swap_reason}</p>}
          <button type="button" className="ci-btn" disabled={busy} onClick={onSwap}>다른 추천 글 보기</button>
        </div>
      )}
    </section>
  );
}

/** 새로 비교하는 동안 같은 합격 글의 펼친 자리는 유지하고, 이전 응답의 선택은 잠근다. */
function useReferenceFit(target: TargetItem, cover: OutputItem, choice: string, sources: SourceItem[]) {
  const identity = JSON.stringify([target.id, cover.id, choice]);
  const key = JSON.stringify([identity, evidenceKey(cover, sources), target.company, target.role, target.linked_source_ids,
    target.intel, target.user_research_notes, target.posting_text]);
  const [found, setFound] = useState<{ key: string; identity: string; fit?: ReferenceFitPlan; error?: boolean }>();
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!choice) { setFound(undefined); return; }
    const ctl = new AbortController();
    freepassApi.getReferenceFit(target.id, cover.id, ctl.signal)
      .then(fit => { if (!ctl.signal.aborted) setFound({ key, identity, fit }); })
      .catch(() => { if (!ctl.signal.aborted) setFound({ key, identity, error: true }); });
    return () => ctl.abort();
  }, [target.id, cover.id, choice, key, tick]);
  return {
    fit: found?.identity === identity ? found.fit : undefined,
    loading: Boolean(choice && found?.key !== key),
    failed: found?.key === key && found.error,
    retry: () => { setFound(undefined); setTick(n => n + 1); },
  };
}

/* ---------- 스타일과 구성이 함께 쓰는 자리 ---------- */

export interface WorkbenchProps {
  tab: InspectorTab;
  setTab: (tab: InspectorTab) => void;
  target: TargetItem;
  cover: OutputItem;
  question: string;
  limit: number;
  countRule: CoverCountRule;
  /** 저장 · 응답 대기 · 겹친 글 때문에 지금 바꿀 수 없는 때 */
  locked: boolean;
  /** 1단계 기업조사를 마치기 전. 재료는 고를 수 있고 초안과 구성 부탁만 잠근다 */
  researchLocked: boolean;
  onGoResearch?: () => void;
  /** 이 경험의 줄을 보여 달라는 부탁. 접힌 재료 칸을 편다 */
  revealSource?: { coverId: string; area: 'materials' | 'plan'; id?: string };
  streaming: boolean;
  pages: MyPage[];
  openPairRef?: React.Ref<() => void>;
  planFromChat?: React.Ref<PlanFromChat>;
  onPlanEdit?: (id: string) => void;
  hasDraft: boolean;
  focusTitle: () => void;
  // 재료
  sources: SourceItem[];
  linkedSources: SourceItem[];
  citedIds: string[];
  toggleSourceId: (id: string) => void;
  saveEvidence: (input: EvidenceInput) => Promise<void>;
  changeChoice: (choice: Choice, version: string, targetVersion: string, onSaved?: (revision: string) => void) => Promise<void>;
  focusPanel: React.ReactNode;
  credentials: SourceItem[];
  includeCreds: boolean;
  companyPoints: CompanyPoint[];
  pointIds: string[];
  togglePoint: (id: string) => void;
  saveCitation: (ids: string[], creds: boolean, points: string[]) => Promise<void>;
  onReload: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
  // 구성
  plan: CoverPlanData | null;
  proposal: PendingProposalItem | null;
  planRef: React.RefObject<HTMLDivElement>;
  decideProposal: (action: 'accept' | 'edit' | 'discard', edited?: CoverPlanData, writeNext?: boolean) => Promise<boolean>;
  savePlan: (plan: CoverPlanData, opening?: string, keepReview?: boolean) => Promise<void>;
  writePlan: (plan: CoverPlanData, opening: string, fastTrack?: boolean, style?: WriteStyleOpts) => Promise<void>;
  /** 마감 바로 쓰기. 저장해 둔 구성 그대로, 빠진 알맹이를 묻지 않고 초안을 부탁한다 */
  onFastTrackDraft?: (style?: WriteStyleOpts) => unknown;
  clearPlan: () => Promise<void>;
  canUndoClear: boolean;
  undoClear: () => Promise<void>;
  subtitle: boolean;
  toggleSubtitle: () => Promise<void>;
  /** 예전 화면에서 골라 둔 유형이나 강도. 보이지 않는 채로 초안을 바꾸지 않게 알리고 풀 수 있게 한다. */
  oldSettings: boolean;
  clearOldSettings: () => Promise<void>;
  chooseStyle: (choice: string) => Promise<void | string>;
  /** 같은 지원서 안의 비어 있는 다른 문항 수와 일괄 적용 함수 */
  emptySiblings?: Pick<OutputItem, 'id' | 'title'>[];
  onApplyStyleToEmptySiblings?: (choice: string, question: string) => Promise<void>;
  /** 지금 문항은 비어 있지만 다른 문항에 이미 적용된 스타일 */
  siblingStyleChoice?: string;
  /** 적용한 글의 이름을 원고의 표시에도 쓴다. */
  onStyleName: (name: string) => void;
  sendAI: SendAI;
  openSource: (title: string, shown?: string, sourceId?: string) => void;
}

export interface PlanFromChat {
  hasEdits: () => boolean;
  saveForChat: () => Promise<boolean>;
  use: (text: string, field: 'correction' | 'claim' | 'scene' | 'link' | 'leave_out') => void;
}

interface Brief {
  claim: string; sceneId: string; scene: string; link: string; leave_out: string; opening: string;
  correction: string; paragraph_notes: ParagraphNote[];
}

const PLAN_FIELDS = [
  ['claim', '핵심 메시지'], ['scene', '강조할 장면'], ['link', '직무와 이어지는 점'], ['leave_out', '뺄 내용'], ['ask_me', '나에게 묻는 것'],
] as const;
const EMPTY_PLAN: CoverPlanData = { claim: '', scene: '', scene_source_id: '', scene_source_title: '', link: '', leave_out: '', ask_me: '' };

/** 선택한 재료로만 시작한다. 저장된 구성이 없으면 경험 제목과 직접 적은 한 줄만 담는다. */
export function planForSelection(cover: OutputItem, sources: SourceItem[], plan?: CoverPlanData | null): CoverPlanData | null {
  const ids: string[] = cover.content?.cited_source_ids || [];
  const byId = new Map(sources.filter(s => s.kind !== 'credential').map(s => [s.id, s]));
  const cited = ids.map(id => byId.get(id)).filter((s): s is SourceItem => !!s);
  if (!cited.length || cited.length !== ids.length) return null;
  const lead = cover.content.lead_source_id;
  if (lead && !ids.includes(lead)) return null;
  const source = cited.find(s => s.id === lead) || cited.find(s => s.id === plan?.scene_source_id)
    || cited.find(s => s.kind === 'experience') || cited[0];
  if (plan?.scene_source_id && plan.scene_source_id !== source.id) return null;
  return {
    ...(plan || EMPTY_PLAN),
    claim: hasPlanContent(plan) ? plan?.claim || '' : (cover.content.focus_line || '').trim(),
    scene: plan?.scene?.trim() || source.title?.trim() || '',
    scene_source_id: source.id, scene_source_title: source.title || '',
  };
}

const EVIDENCE_FIELDS: Record<string, string> = {
  context: '배경과 문제', decision: '핵심 선택과 이유', action: '직접 한 일', result_qual: '바뀐 모습',
  insight: '배운 점', summary: '한 줄 핵심', verification: '확인 과정', task: '맡은 일',
};

function EvidenceLinks({ rows, sources, fit, inspect }: {
  rows?: CoverPlanData['paragraph_evidence']; sources: SourceItem[]; fit?: ReferenceFitPlan;
  inspect: (id: string) => void;
}) {
  if (!Array.isArray(rows)) return null;
  const cards = new Map(sources.map(s => [s.id, s]));
  const visible = rows.filter(row => row && cards.has(row.source_id) && EVIDENCE_FIELDS[row.field]);
  if (!visible.length) return null;
  return <details className="ci-links" open>
    <summary>AI가 고른 문단별 근거 · {visible.length}곳</summary>
    <ol>{visible.map(row => <li key={row.index}>
      <span>{row.index}문단 · {fit?.slots.find(s => s.index === row.index)?.shared_question || fit?.slots.find(s => s.index === row.index)?.sequence?.purpose || '경험으로 보여 줄 점'}</span>
      <button type="button" className="ci-link" onClick={() => inspect(row.source_id)}>
        {cards.get(row.source_id)?.title || '제목 없는 경험'} · {EVIDENCE_FIELDS[row.field]} {row.sentence}번째 문장
      </button>
    </li>)}</ol>
  </details>;
}

/** AI가 짠 구성. 받기 전에는 저장되지 않는다. */
function PlanProposal({ proposal, busy, streaming, decide, replan, openSource, canWrite, cited, leadId, fit, inspect }: {
  cited: SourceItem[]; leadId: string; fit?: ReferenceFitPlan; inspect: (id: string) => void;
  canWrite: boolean;
  proposal: PendingProposalItem; busy: boolean; streaming: boolean;
  decide: WorkbenchProps['decideProposal']; replan: (plan: CoverPlanData) => void; openSource: WorkbenchProps['openSource'];
}) {
  const data = useMemo<CoverPlanData>(() => ({ ...EMPTY_PLAN, ...proposal.data }), [proposal]);
  const [draft, setDraft] = useState<CoverPlanData | null>(null);
  const [working, setWorking] = useState('');
  const workLock = useRef(false);
  const answers = useRef<PlanAskAnswer[] | null>(null);
  const [withAnswers, setWithAnswers] = useState(false);
  const changed = Boolean(draft && JSON.stringify(draft) !== JSON.stringify(data));
  const changedRef = useRef(false);
  changedRef.current = changed;
  useEffect(() => registerSaveGuard('cover-plan-proposal', { isDirty: () => false, hasProposalEdit: () => changedRef.current }), []);
  const request = useMemo(
    () => (changed && draft ? proposalNumberRequest(proposal, { kind: 'cover_plan', data: draft }) : null),
    [proposal, draft, changed]
  );
  const numbers = useProposalNumberCheck(request, changed, proposal.number_check);
  const act = async (action: 'accept' | 'edit' | 'discard', edited?: CoverPlanData, writeNext = false) => {
    if (busy || workLock.current) return;
    workLock.current = true;
    setWorking(writeNext ? 'nested' : action === 'discard' ? '구성 버리는 중' : '구성 저장 중');
    try {
      // 받기를 눌러도 이 카드에서 적은 답은 함께 저장한다.
      if (action === 'accept' && answers.current) await decide('edit', { ...data, ask_answers: answers.current }, writeNext);
      else await decide(action, edited, writeNext);
    } finally { workLock.current = false; setWorking(''); }
  };
  const off = busy || Boolean(working);
  const current = draft || data;
  const wrongLead = Boolean(leadId && current.scene_source_id && current.scene_source_id !== leadId);
  const missing = Boolean(current.scene_source_id && !cited.some(s => s.id === current.scene_source_id));
  const fixScene = current.scene_source_valid === false || wrongLead || missing;
  return (
    <div className="ci-proposal" role="region" aria-label="AI가 짠 구성">
      <div className="ci-proposal-head">
        <strong><Sparkles size={14} aria-hidden="true" /> AI 초안</strong>
        <ProposalModelTag agent={proposal.agent} model={proposal.model} />
        <small>받기 전에는 저장되지 않아요.</small>
      </div>
      {fixScene && <p className="ci-warn" role="alert"><AlertTriangle size={14} aria-hidden="true" />
        {wrongLead ? '구성의 장면이 중심 경험과 달라요.' : current.scene_warning || '고른 경험에 없는 장면이에요.'}
        {draft ? ' 아래에서 장면을 가져올 경험을 골라 주세요.' : ' 고쳐서 받기에서 장면을 바꿀 수 있어요.'}</p>}
      {!draft && <EvidenceLinks rows={data.paragraph_evidence} sources={cited} fit={fit} inspect={inspect} />}
      {draft && cited.length > 0 && <label className="ci-field"><span>장면을 가져올 경험</span>
        <select className="ci-input" disabled={off} value={fixScene ? '' : draft.scene_source_id || ''}
          onChange={e => {
            const card = cited.find(s => s.id === e.target.value);
            if (card) setDraft({ ...draft, scene_source_id: card.id, scene_source_title: card.title,
              scene_source_valid: true, scene_warning: '', scene: '', paragraph_evidence: undefined });
          }}>
          <option value="" disabled>고른 경험에서 선택</option>
          {cited.filter(s => !leadId || s.id === leadId).map(s => <option key={s.id} value={s.id}>{nameOf(s)}</option>)}
        </select>
      </label>}
      {numbers.message && <div role="status">{numbers.message}</div>}
      <NumberCheckBadge forDraft compact report={numbers.report} onOpenSource={openSource} />
      {draft ? PLAN_FIELDS.map(([key, label]) => (
        <label className="ci-field" key={key}><span>{label}</span>
          <AutoGrowTextarea className="ci-input" minRows={2} maxHeight={260} value={String(draft[key] || '')}
            onChange={(e) => setDraft({ ...draft, [key]: e.target.value })} />
        </label>
      )) : (
        <dl className="ci-plan-read">
          {PLAN_FIELDS.map(([key, label]) => key !== 'ask_me' && String(data[key] || '').trim() && (
            <div key={key}><dt>{label}{key === 'scene' && data.scene_source_title ? ` · ${data.scene_source_title}` : ''}</dt><dd>{data[key]}</dd></div>
          ))}
        </dl>
      )}
      {data.correction && <p className="ci-revision-copy"><strong>그대로 이어 갈 사실 정정</strong>{data.correction}</p>}
      {data.paragraph_notes?.map(n => <p key={n.index} className="ci-revision-copy"><strong>내 글 {n.index}문단</strong>{n.text}</p>)}
      {(data.ask_me?.trim() || hasAnyAnswerText(data.ask_answers || [])) && (
        <div hidden={!!draft}>
          <PlanAskAnswersSection guardId={`prop-${proposal.proposal_id}`} plan={data} isProposal streaming={streaming} busy={off}
            onAnswersDraftChange={(next) => { answers.current = next; setWithAnswers(next !== null); }}
            onReplanWithAnswers={replan} />
        </div>
      )}
      {working && working !== 'nested' && <Activity label={working} />}
      <div className="ci-actions" aria-busy={!!working}>
        {canWrite && !fixScene && <button type="button" className="ci-btn primary"
          disabled={off} onClick={() => void act(draft ? 'edit' : 'accept', draft || undefined, true)}>
          <Sparkles size={14} aria-hidden="true" /> {draft ? '고쳐 받고 초안 쓰기' : withAnswers ? '구성과 답 받고 초안 쓰기' : '받고 초안 쓰기'}</button>}
        {draft ? <>
          <button type="button" className="ci-btn" disabled={off || fixScene} onClick={() => void act('edit', draft)}><Check size={14} aria-hidden="true" /> 고친 대로 받기</button>
          <button type="button" className="ci-btn quiet" disabled={off} onClick={() => {
            if (!changed || window.confirm('고친 내용을 버리고 취소할까요?')) setDraft(null);
          }}>편집 취소</button>
        </> : <>
          <button type="button" className="ci-btn" disabled={off || fixScene} onClick={() => void act('accept')}><Check size={14} aria-hidden="true" /> {withAnswers ? '구성과 답만 받기' : '받기'}</button>
          <button type="button" className="ci-btn" disabled={off}
            onClick={() => setDraft({ ...data, ...(answers.current ? { ask_answers: answers.current } : {}) })}><Edit3 size={13} aria-hidden="true" /> 고쳐서 받기</button>
          <button type="button" className="ci-btn quiet" disabled={off} onClick={() => void act('discard')}><X size={13} aria-hidden="true" /> 버리기</button>
        </>}
      </div>
    </div>
  );
}

/** 문항 하나의 스타일과 구성. 문항이 바뀌면 새로 만든다(key). 두 탭이 같은 구성을 본다. */
export function CoverWorkbench(p: WorkbenchProps) {
  const { cover, plan, target, sources, citedIds, locked, onNotify, setTab } = p;
  const choice: string = cover.content.reference_pick || '';
  const blank = isBlankCoverTitle(p.question);
  const question = blank ? '' : p.question;
  const company = (target.company || '').trim();
  const list = useStyleList(cover.id, question, target.role || '', company, p.limit, p.countRule);
  const ai = useCompanyStyles({
    company, role: target.role || '', question, year: list.year, target_id: target.id,
    ...(p.limit > 0 ? { char_limit: p.limit, count_rule: p.countRule } : {}),
  }, cover.id);
  const advised = ai.on ? ai.result : undefined;
  const shownItems: MatchedReferenceItem[] = useMemo(() => (advised ? advised.items.slice(0, 3) : list.items), [advised, list.items]);
  const preview = usePreviews(shownItems);
  const openItem = (item: ReferenceItem, signal: AbortSignal) => preview(item) || readReference(item.item_key, item.choice, signal);

  /* 고른 합격 글 */
  const [detail, setDetail] = useState<ReferenceDetail>();
  const [unavailable, setUnavailable] = useState('');
  const [reader, setReader] = useState<{ detail?: ReferenceDetail }>();
  const [pairing, setPairing] = useState(false);
  const [activity, setActivity] = useState('');
  const [selectionPending, setSelectionPending] = useState(false);
  const busy = Boolean(activity || selectionPending);
  const [error, setError] = useState('');
  const lock = useRef<AbortController>();
  useEffect(() => () => lock.current?.abort(), []);
  const picked = detail?.choice === choice && choice ? detail : undefined;
  const selectedQuestion = realQuestion(picked?.question);
  const matchingCount = picked ? p.emptySiblings?.filter(c => sameQuestion(c.title, picked.question)).length || 0 : 0;
  const needsQuestion = blank && !selectedQuestion;
  const taskNote = (item: ReferenceItem) => {
    const ref = realQuestion(item.question);
    const match = compareQuestions(question, item.question);
    return ref ? <div className="ci-task" data-different={match === 'different' || undefined}>
      <strong>{match === 'same' ? '지금 문항과 같은 질문' : '합격 글이 답한 문항'}</strong>
      <p>{ref}</p>
      {match === 'different' && <small>지원서 문항과 달라요. 구성과 초안은 위 질문에 맞춰요. 받기 전에 지원서의 요구도 확인해 주세요.</small>}
      {blank && <small>이 문항으로 구성과 초안을 제안해요. 지원서 제목은 직접 정할 수 있어요.</small>}
    </div> : <p className="ci-warn">문항을 확인할 수 없어 읽기만 할 수 있어요.</p>;
  };
  React.useImperativeHandle(p.openPairRef, () => () => {
    if (picked && p.pages.length) setPairing(true);
    else onNotify(unavailable || '고른 글을 불러오는 중이에요. 잠시 뒤 다시 열어 주세요.', true);
  }, [picked, p.pages.length, unavailable, onNotify]);
  useEffect(() => {
    setUnavailable('');
    if (!choice) { setDetail(undefined); return; }
    if (choice === detail?.choice) return;
    const ctl = new AbortController();
    void rereadReference(choice, ctl.signal).then((d) => { if (!ctl.signal.aborted) setDetail(d); }).catch(() => {
      if (ctl.signal.aborted) return;
      setDetail(undefined);
      setUnavailable('참고 글을 열 수 없어요. 다른 글을 고르거나 선택을 해제해 주세요.');
    });
    return () => ctl.abort();
  }, [choice, detail?.choice]);

  const { fit, loading: fitting, failed: fitFailed, retry: retryFit } = useReferenceFit(target, cover, choice, sources);
  const [answer, setAnswer] = useState<EvidenceRow>();
  const evidenceRef = useRef<HTMLDivElement>(null);
  const [revealEvidence, setRevealEvidence] = useState(false);
  const showEvidence = () => {
    setPairing(false);
    setTab('style');
    setRevealEvidence(true);
  };
  useEffect(() => {
    if (!revealEvidence || !picked || pairing || p.tab !== 'style' || fitting) return;
    const frame = requestAnimationFrame(() => {
      const el = evidenceRef.current;
      if (!el) return;
      if (!answer) el.focus({ preventScroll: true });
      el.scrollIntoView({block: 'nearest'});
      setRevealEvidence(false);
    });
    return () => cancelAnimationFrame(frame);
  });
  useEffect(() => setAnswer(undefined), [choice]);
  const moreStyles = useRef<HTMLDetailsElement>(null);

  const pickedName = picked ? metaLine([picked.company, picked.role || picked.role_group]) : '';
  const { onStyleName } = p;
  useEffect(() => { onStyleName(pickedName); }, [pickedName, onStyleName]);

  const once = async (work: (signal: AbortSignal) => Promise<void>, fallback: string, label = '구성 저장 중') => {
    if (lock.current || locked) return false;
    const task = new AbortController();
    lock.current = task;
    setActivity(label);
    setError('');
    try {
      await work(task.signal);
      return !task.signal.aborted;
    } catch (e) {
      if (!task.signal.aborted) setError(failed(e, fallback));
      return false;
    } finally {
      lock.current = undefined;
      if (!task.signal.aborted) setActivity('');
    }
  };
  const read = (item: ReferenceItem) => once(async signal => {
    const detail = await openItem(item, signal);
    if (!signal.aborted) setReader({ detail });
  }, '이 글을 다시 열 수 없어요. 전체 서재에서 다른 글을 골라 주세요.', '참고 글 읽는 중');

  /* 재료 */
  const cited = useMemo(() => citedIds.map((id) => sources.find((s) => s.id === id)).filter((s): s is SourceItem => !!s && s.kind !== 'credential'), [citedIds, sources]);
  const leadId: string = cover.content.lead_source_id && citedIds.includes(cover.content.lead_source_id) ? cover.content.lead_source_id : '';
  const rows = useMemo(() => {
    const linked = p.linkedSources.filter((s) => s.kind !== 'credential');
    return [...linked, ...cited.filter((s) => !linked.some((x) => x.id === s.id))];
  }, [p.linkedSources, cited]);
  const [adjusting, setAdjusting] = useState(false);
  const adjust = adjusting || !cited.length;
  const [shownRows, setShownRows] = useState(8);
  const saveChoice = (next: Choice) => once(
    () => p.changeChoice(next, cover.updated_at, target.updated_at), '경험 선택을 저장하지 못했어요. 다시 시도해 주세요.', '경험 선택 저장 중');
  const current = choiceFrom(cover, sources, citedIds);
  const toggleRow = (s: SourceItem) => {
    // 첫 경험은 대표가 되고, 대표를 빼면 대표 표시도 함께 지운다. 나머지는 고른 목록만 바꾼다.
    const experience = s.kind === 'experience';
    if (s.id === leadId || (experience && !citedIds.length)) void saveChoice(toggleSource(current, s.id, experience));
    else p.toggleSourceId(s.id);
  };

  /* 구성: 저장한 것 하나와, 아직 저장하지 않은 지금 입력 */
  const hasPlan = hasPlanContent(plan);
  const sceneSource = cited.find((s) => s.id === leadId) || cited.find((s) => s.id === plan?.scene_source_id)
    || cited.find((s) => s.kind === 'experience') || cited[0];
  const seed = useMemo<Brief>(() => {
    const same = !plan?.scene_source_id || plan.scene_source_id === sceneSource?.id;
    return {
      claim: hasPlan ? plan?.claim || '' : cover.content.focus_line || '',
      correction: typeof plan?.correction === 'string' ? plan.correction : '',
      paragraph_notes: Array.isArray(plan?.paragraph_notes) ? plan.paragraph_notes : [],
      sceneId: sceneSource?.id || '',
      // 옛 장면을 다른 경험에 붙이지 않는다. 제목만 담긴 장면은 빈칸으로 보여 준다.
      scene: same && plan?.scene && plan.scene !== sceneSource?.title ? plan.scene : '',
      link: plan?.link || '', leave_out: plan?.leave_out || '', opening: cover.content.reference_opening || '',
    };
  }, [plan, hasPlan, sceneSource, cover.content.focus_line, cover.content.reference_opening]);
  const [brief, setBrief] = useState(seed);
  const [dirty, setDirty] = useState(false);
  const seedKey = JSON.stringify(seed);
  const seededChoice = useRef(choice);
  useEffect(() => {
    const switched = seededChoice.current !== choice;
    seededChoice.current = choice;
    if (switched && dirty) setBrief(b => ({ ...b, paragraph_notes: seed.paragraph_notes, opening: seed.opening }));
    if (!dirty) { setBrief(seed); return; }
    // 적던 말은 두고, 대표 경험이 바뀌었을 때만 그 경험의 장면으로 맞춘다.
    if (brief.sceneId !== seed.sceneId && (leadId || !citedIds.includes(brief.sceneId))) {
      setBrief((b) => ({ ...b, sceneId: seed.sceneId, scene: seed.scene }));
    }
  }, [seedKey, dirty, choice]);
  const edit = (patch: Partial<Brief>) => { setBrief((b) => ({ ...b, ...patch })); setDirty(true); };
  const dirtyRef = useRef(false);
  dirtyRef.current = dirty;
  useEffect(() => registerSaveGuard('cover-plan-edit', { isDirty: () => false, hasProposalEdit: () => dirtyRef.current }), []);
  const answers = useRef<PlanAskAnswer[] | null>(null);
  const answersKey = JSON.stringify([plan?.ask_me, plan?.ask_answers]);
  const [answersEdited, setAnswersEdited] = useState(false);
  useEffect(() => { answers.current = null; setAnswersEdited(false); }, [answersKey]);
  useEffect(() => {
    p.onPlanEdit?.((dirty || answersEdited) && !p.proposal ? cover.id : '');
    return () => p.onPlanEdit?.('');
  }, [p.onPlanEdit, p.proposal, dirty, answersEdited, cover.id]);

  const needsReview = Boolean((plan && cover.content.plan_needs_review) || (plan?.scene_source_id
    && (!citedIds.includes(plan.scene_source_id) || (leadId && leadId !== plan.scene_source_id))));
  const otherStyle = Boolean(hasPlan && choice && cover.content.plan_reference !== choice);
  const review = needsReview || (otherStyle && requiresEvidenceReview(plan));
  const openings = picked?.openings || [];

  const buildPlan = (): CoverPlanData => {
    const initial = !dirty && !answers.current && !needsReview && !hasPlan && planForSelection(cover, cited, plan);
    if (initial) return initial;
    const source = cited.find((s) => s.id === brief.sceneId) || sceneSource;
    const kept = answers.current ?? plan?.ask_answers;
    const next: CoverPlanData = {
      ...(plan || EMPTY_PLAN), claim: brief.claim.trim(), scene: brief.scene.trim() || source?.title?.trim() || '',
      scene_source_id: source?.id || '', scene_source_title: source?.title || '',
      link: brief.link.trim(), leave_out: brief.leave_out.trim(), ask_me: plan?.ask_me || '',
      ...(kept ? { ask_answers: kept } : {}),
    };
    const notes = brief.paragraph_notes.filter(n => n.text.trim());
    if (notes.length) next.paragraph_notes = notes;
    else delete next.paragraph_notes;
    if (brief.correction.trim()) next.correction = brief.correction.trim();
    else delete next.correction;
    return next;
  };
  const lockNotice = () => onNotify('1단계 기업조사를 마치면 AI에게 초안과 구성을 부탁할 수 있어요.', true);
  const [destination, setDestination] = useState<{ area: 'plan' | 'materials'; id?: string }>();
  useEffect(() => {
    const reveal = p.revealSource;
    if (!reveal || reveal.coverId !== cover.id) return;
    if (reveal.area === 'materials') setAdjusting(true);
    setDestination(reveal);
  }, [p.revealSource, cover.id]);
  const visit = (area: 'plan' | 'materials') => {
    setPairing(false);
    if (area === 'materials') setAdjusting(true);
    setTab('brief');
    setDestination({ area });
  };
  useEffect(() => {
    if (!destination || p.tab !== 'brief') return;
    const frame = requestAnimationFrame(() => {
      const row = destination.id && Array.from(document.querySelectorAll<HTMLElement>('[data-cover-source-id]'))
        .find(node => node.dataset.coverSourceId === destination.id);
      const el = row || (destination.area === 'plan' ? p.planRef.current : document.getElementById('ci-materials'));
      if (el?.isConnected) {
        el.focus({ preventScroll: true });
        el.scrollIntoView({ block: 'nearest' });
      }
      setDestination(undefined);
    });
    return () => cancelAnimationFrame(frame);
  }, [destination, p.tab, p.planRef]);
  const [highlight, setHighlight] = useState<string>();
  const [addingCorrection, setAddingCorrection] = useState(false);
  useEffect(() => { if (!dirty) setAddingCorrection(false); }, [dirty]);
  React.useImperativeHandle(p.planFromChat, () => ({
    hasEdits: () => dirtyRef.current || !!answers.current || !!p.proposal,
    saveForChat: async () => {
      if (p.proposal || (!dirtyRef.current && !answers.current)) return true;
      if (review || !cited.length || answer) {
        if (answer) showEvidence();
        else visit(cited.length ? 'plan' : 'materials');
        onNotify('바뀐 근거와 구성을 먼저 확인해 주세요. 대화에 적은 내용은 그대로예요.', true);
        return false;
      }
      // 채팅 전송이 이 문항을 이미 잠갔다. 그 잠금을 유지한 채 저장을 마친 뒤에만 보낸다.
      if (busy || lock.current) return false;
      try {
        await p.savePlan(buildPlan(), brief.opening);
        setDirty(false);
        answers.current = null;
        setAnswersEdited(false);
        return true;
      } catch (e) {
        setError(failed(e, '구성을 저장하지 못했어요. 적은 내용은 그대로예요.'));
        visit('plan');
        return false;
      }
    },
    use: (text, field) => {
      if (p.proposal || busy || answer) {
        if (p.proposal) visit('plan');
        else if (answer) showEvidence();
        onNotify('열어 둔 구성이 있어요. 먼저 확인해 주세요.', true);
        return;
      }
      // 사용자가 직접 쓴 문장만 옮긴다. 기존 메모를 덮지 않고 저장 전까지 입력칸에만 둔다.
      const more = text.trim();
      const previous = brief[field].trim();
      if (field === 'correction') setAddingCorrection(true);
      if (previous !== more && !previous.split('\n').includes(more)) {
        edit({ [field]: previous ? previous + '\n' + more : more });
      }
      visit('plan');
      setHighlight(field);
    },
  }));
  useEffect(() => {
    if (!highlight || p.tab !== 'brief') return;
    const frame = requestAnimationFrame(() => {
      const field = p.planRef.current?.querySelector<HTMLTextAreaElement>(`[data-plan-field="${highlight}"] textarea`);
      if (field) {
        const more = field.closest('details');
        if (more) more.open = true;
        field.focus({ preventScroll: true });
        field.setSelectionRange(field.value.length, field.value.length);
        field.scrollIntoView({ block: 'nearest' });
      }
      setHighlight(undefined);
    });
    return () => cancelAnimationFrame(frame);
  }, [highlight, p.tab, p.planRef]);
  const ready = () => {
    if (p.researchLocked) { lockNotice(); return false; }
    if (choice && !selectedQuestion) { setTab('style'); onNotify('문항이 있는 합격 글을 확인해 주세요.', true); return false; }
    if (needsQuestion) { p.focusTitle(); onNotify('먼저 자소서 문항을 적어 주세요.', true); return false; }
    if (!cited.length) {
      if (evidenceAvailable) showEvidence();
      else visit('materials');
      onNotify('이 문항에 쓸 경험을 하나 이상 골라 주세요.', true);
      return false;
    }
    if (p.proposal) { visit('plan'); onNotify('도착한 구성을 먼저 받거나 버려 주세요.', true); return false; }
    return true;
  };
  const again = p.hasDraft || p.pages.some((page) => page.name === '내 글');
  const write = async (fast = false) => {
    if (!ready()) return;
    const settled = hasPlan && !dirty && !answers.current && !needsReview && !otherStyle;
    // 구성을 저장하면 otherStyle 이 풀리므로 누른 때의 값을 끝까지 들고 간다.
    const style: WriteStyleOpts = { useReferenceStyle: Boolean(choice), switchingStyle: Boolean(choice && (otherStyle || again)) };
    if (settled) {
      setPairing(false);
      if (fast && p.onFastTrackDraft) { await p.onFastTrackDraft(style); return; }
      await p.sendAI(...coverDraftRequest({ hasReference: Boolean(choice), switchingStyle: style.switchingStyle, fastTrack: fast }));
      return;
    }
    if (await once(() => p.writePlan(buildPlan(), brief.opening, fast, style), '구성을 저장하지 못했어요. 적은 내용은 그대로예요.')) {
      setDirty(false);
      setPairing(false);
    }
  };
  const writeInStyle = async (fast = false) => {
    // 문항이나 경험이 바뀌었는데 예전 구성으로 곧장 쓰지 않는다. 구성 칸에서 한 번 보고 쓴다.
    if (review && !dirty && ready()) {
      visit('plan');
      onNotify(`이 문항의 구성을 살펴보고 ‘${fast ? '마감 바로 쓰기' : '구성 확인하고 쓰기'}’를 눌러 주세요.`);
      return;
    }
    await write(fast);
  };
  const checkPriorPlan = hasPlan && requiresEvidenceReview(plan);
  const saveBeforeSwitch = (dirty || answersEdited) && !p.proposal;
  const chooseAction = p.proposal ? '먼저 구성 확인' : saveBeforeSwitch ? '구성 저장하고 글 선택' : p.researchLocked ? '이 글 선택' : !cited.length ? '고르고 경험 선택'
    : (needsReview && !dirty) ? '고르고 구성 확인' : checkPriorPlan ? '고르고 근거 확인' : again ? '이 글로 다시 쓰기' : '이 글로 초안 쓰기';
  const afterSelection = useSavedSelection(choice, cover.updated_at, locked,
    () => {
      setSelectionPending(false);
      if (p.researchLocked) return;
      if (checkPriorPlan || fitFailed || fit?.guidance?.rows.some(row => row.state === 'recommend' && row.candidates?.length)) {
        showEvidence();
        onNotify(fitFailed ? '근거를 불러오지 못했어요. 다시 확인해 주세요.' :
          checkPriorPlan ? '이전 구성은 남겨 뒀어요. 새 글의 문단에 맞게 근거를 확인해 주세요.' :
            '이 글을 채울 다른 경험을 찾았어요. 고르면 문단에 바로 반영돼요.');
        return;
      }
      void writeInStyle();
    },
    () => {
      setSelectionPending(false);
      onNotify('선택한 글이나 문항이 달라져 초안 요청을 멈췄어요. 지금 선택을 확인해 주세요.', true);
    }, fitting);
  const apply = (item: ReferenceItem | string | null) => once(async signal => {
    if (item && p.proposal) {
      setReader(undefined);
      visit('plan');
      onNotify('앞서 도착한 구성을 먼저 받거나 버려 주세요. 참고 글은 그대로예요.');
      return;
    }
    const d = typeof item === 'string' ? await rereadReference(item, signal) :
      item && ('answer' in item ? (item as ReferenceDetail) : await openItem(item, signal));
    if (signal.aborted) return;
    if (d && !realQuestion(d.question)) throw new Error('문항이 있는 글을 골라 주세요.');
    if (saveBeforeSwitch && (d?.choice || '') !== choice) {
      setActivity('바꾸기 전 구성 저장 중');
      await p.savePlan(buildPlan(), brief.opening, review);
      if (signal.aborted) return;
      setDirty(false);
      answers.current = null;
      setAnswersEdited(false);
    }
    setActivity(item ? '참고 글 선택 저장 중' : '참고 글 선택 해제 중');
    const revision = await p.chooseStyle(d?.choice || '');
    if (signal.aborted) return;
    if (d?.choice !== choice) setBrief(b => ({ ...b, opening: '' }));
    setDetail(d || undefined);
    setReader(undefined);
    if (!d) return;
    // “고르고 경험 선택” 등을 눌렀다면 저장하는 사이에 재료가 채워져도 글을 부탁하지 않는다.
    if (p.researchLocked) lockNotice();
    else if (!cited.length) showEvidence();
    else if (needsReview && !dirty) visit('plan');
    else {
      setSelectionPending(true);
      afterSelection(d.choice, revision);
    }
  }, '참고 글을 저장하지 못했어요. 잠시 후 다시 시도해 주세요.', item ? '참고 글 읽는 중' : '참고 글 선택 해제 중');

  const decide: WorkbenchProps['decideProposal'] = async (action, edited, writeNext) => {
    const done = await p.decideProposal(action, edited, writeNext);
    // 받은 구성이 이 문항의 구성이 된다. 그 전에 적던 칸은 비켜 준다.
    if (done && action !== 'discard') setDirty(false);
    return done;
  };
  const askPlan = (override?: CoverPlanData) => {
    if (p.researchLocked) { lockNotice(); return; }
    // 와 있는 구성의 물음에 답한 것은 그 구성을 받기 전에도 다시 짤 수 있다.
    if (!(override && p.proposal)) {
      if (!ready()) return;
      if (override && (needsReview || otherStyle)) {
        onNotify('문항이나 경험이 바뀌었어요. 예전 구성과 답을 확인하고 저장해 주세요.', true);
        return;
      }
    }
    const entered = !p.proposal && (dirty || answers.current) ? buildPlan() : undefined;
    if (entered && (needsReview || otherStyle)) {
      visit('plan');
      onNotify('경험이나 합격 글이 바뀌었어요. 편집한 구성을 확인한 뒤 저장해 주세요.', true);
      return;
    }
    const current = entered && override ? { ...entered, ask_answers: override.ask_answers } : entered || override;
    void p.sendAI(current ? '적어 둔 구성과 답을 반영해 쓰기 전 계획을 다시 짜 주세요.'
      : '이 문항을 어떻게 풀지 내 기록과 고른 기업 포인트로 쓰기 전 계획을 먼저 짜 줘.',
    { planMode: true, ...(current ? { coverPlanOverride: current } : {}) });
  };
  const off = locked || busy;
  const askOff = off || p.researchLocked || !!answer || Boolean(choice && !selectedQuestion);
  const inspectEvidence = (id: string) => {
    const card = sources.find(s => s.id === id);
    if (!card) return;
    setPairing(false);
    p.openSource(card.title, undefined, id);
  };
  const quickEvidence = !dirty && !review && !p.proposal && !p.researchLocked && !needsQuestion && !answers.current;
  const afterEvidence = useSavedSelection(evidenceTicket(cover.id, choice, current, sources), cover.updated_at, locked,
    () => {
      setSelectionPending(false);
      if (quickEvidence && !fitFailed) void write();
      else onNotify('경험을 저장했어요. 현재 문항과 근거를 확인한 뒤 초안을 요청해 주세요.');
    },
    () => {
      setSelectionPending(false);
      onNotify('저장하는 사이에 문항이나 경험이 바뀌어 AI 요청을 멈췄어요.', true);
    }, fitting);
  const chooseEvidence = async (candidate: EvidenceCandidate, andWrite = false) => {
    if (off || fitting) return;
    if (p.proposal) { visit('plan'); onNotify('도착한 구성을 먼저 확인해 주세요.'); return; }
    const next = addEvidence(current, candidate, sources);
    if (!next) { retryFit(); return; }
    if (dirty && next.lead_source_id !== current.lead_source_id && brief.scene.trim()) {
      visit('plan');
      onNotify('적고 있던 장면이 있어요. 구성을 저장한 뒤 중심 경험을 바꿔 주세요.');
      return;
    }
    if (andWrite && quickEvidence) {
      let revision = '';
      const ticket = evidenceTicket(cover.id, choice, next, sources);
      const done = await once(() => p.changeChoice(next, cover.updated_at, target.updated_at, rev => { revision = rev; }),
        '경험을 저장하지 못했어요. AI에게는 보내지 않았어요.', '초안에 쓸 경험 저장 중');
      if (done && revision) {
        setSelectionPending(true);
        afterEvidence(ticket, revision);
      }
      return;
    }
    const ok = await saveChoice(next);
    if (ok) onNotify(candidate.action === 'move' ? '대표 경험을 바꿔 문단을 다시 맞췄어요.' : '이 문항에 경험을 골랐어요. 원고는 그대로예요.');
  };
  const closeAnswer = () => { setError(''); setAnswer(undefined); showEvidence(); };
  const saveAnswer = async (input: EvidenceInput) => {
    if (off || fitting || !answer || answer.index !== input.index) return;
    if (input.kind === 'experience') {
      if (await once(() => p.saveEvidence(input), '적은 경험을 저장하지 못했어요.', '경험 저장 중')) closeAnswer();
      return;
    }
    const withAnswer = withEvidenceAnswer(dirty ? buildPlan() : plan || buildPlan(), input, answers.current);
    if (await once(() => p.savePlan(withAnswer, dirty ? brief.opening : undefined, review), '이 문항의 답을 저장하지 못했어요.', '내 답 저장 중')) {
      setDirty(false);
      if (review) {
        setAnswer(undefined);
        visit('plan');
        onNotify('답을 저장했어요. 바뀐 구성을 확인하면 이번 문항에 함께 써요.');
      } else closeAnswer();
    }
  };
  const evidenceAvailable = Boolean(fit?.guidance?.rows?.some(row => row.state !== 'skip'));
  const evidencePane = (
    <div className="ci-evidence" ref={evidenceRef} tabIndex={-1} aria-busy={fitting}>
      {fitting && !busy && <Activity label="문단별 근거를 대조하는 중" />}
      {fitFailed && <div className="ci-warn" role="alert">문단별 근거를 확인하지 못했어요.{' '}
        <button className="ci-link" type="button" disabled={off} onClick={retryFit}>다시 확인</button></div>}
      {answer ? <EvidenceEditor row={answer} key={answer.index} selected={cited} busy={off || fitting} saveWithPlan={dirty}
          error={error} onCancel={closeAnswer} onSave={input => void saveAnswer(input)} />
        : <ReferenceEvidence guidance={fit?.guidance} sources={sources} busy={off || fitting}
          onChooseAndWrite={quickEvidence ? candidate => void chooseEvidence(candidate, true) : undefined}
          onChoose={candidate => void chooseEvidence(candidate)} onInspect={inspectEvidence}
          onAnswer={row => {
            if (p.proposal) { visit('plan'); onNotify('도착한 구성을 먼저 확인해 주세요.'); return; }
            setError(''); setAnswer(row); showEvidence();
          }} />}
      {!answer && evidenceAvailable && <>
        {p.proposal ? <button type="button" className="ci-btn wide" onClick={() => visit('plan')}>AI가 고른 근거와 구성 확인</button>
          : cited.length > 0 && <button type="button" className="ci-btn wide" disabled={askOff || fitting}
            onClick={() => askPlan()}><Sparkles size={14} aria-hidden="true" /> AI로 문단별 근거 고르기</button>}
        <button type="button" className="ci-link" disabled={off} onClick={() => visit('materials')}>경험 직접 고르기</button>
      </>}
    </div>
  );
  const lockLine = p.researchLocked && (
    <p className="ci-hint">1단계 기업조사를 마치면 열려요.
      {p.onGoResearch && <>{' '}<button type="button" className="ci-link" onClick={p.onGoResearch}>기업조사 하러 가기 <ArrowRight size={13} aria-hidden="true" /></button></>}</p>
  );
  const chosenPoints = p.companyPoints.filter((x) => p.pointIds.includes(x.id));
  const withProof = chosenPoints.filter(x => x.id.startsWith('fact_'));
  const ownAction = sceneSource?.blocks?.action?.trim();
  const [allPoints, setAllPoints] = useState(false);
  const points = allPoints ? p.companyPoints : [
    ...p.companyPoints.filter((x) => p.pointIds.includes(x.id)),
    ...p.companyPoints.filter((x) => !p.pointIds.includes(x.id)),
  ].slice(0, Math.max(6, p.pointIds.length));
  const suggestions = shownItems.filter((x) => !choice || (x.choice !== choice && x.item_key !== picked?.item_key));

  const showOtherStyles = () => {
    const box = moreStyles.current;
    if (!box || !suggestions.length) { setError(''); setReader({}); return; }
    box.open = true;
    box.querySelector('summary')?.focus({ preventScroll: true });
    box.scrollIntoView({ block: 'nearest' });
  };
  const fastButton = (run: () => void) => p.onFastTrackDraft && (
    <button type="button" className="ci-btn ci-fast" disabled={askOff} onClick={run}
      title="빠진 경험 알맹이가 있어도 지금 확인된 사실만으로 바로 초안을 써요">
      <Zap size={14} aria-hidden="true" /> 마감 바로 쓰기</button>
  );

  const rankOf = (item?: ReferenceItem) => (advised && item ? aiRank(advised.items, advised.items.findIndex((x) => x.item_key === item.item_key)) : 0);
  const tips = (item?: ReferenceItem) => rankOf(item) > 0 && (
    <dl className="ci-advice">
      <div><dt>고른 까닭</dt><dd>{(item as AiRecommendedReferenceItem).ai_reason}</dd></div>
      {(item as AiRecommendedReferenceItem).ai_focus_tip && <div><dt>살릴 점</dt><dd>{(item as AiRecommendedReferenceItem).ai_focus_tip}</dd></div>}
    </dl>
  );
  const card = (item: MatchedReferenceItem) => {
    const detail = preview(item);
    const flow = detail && flowOf(detail);
    return (
    <article className="ci-style" key={item.item_key} data-rank={rankOf(item) || undefined}>
      {rankOf(item) > 0 && <em className="ci-rank">AI 추천 {rankOf(item)}위</em>}
      <StyleHead item={item} />
      {taskNote(item)}
      {!!item.match_reasons?.length && <ul className="ci-matches" aria-label="맞는 점">{item.match_reasons.map((m) => <li key={m}>{m}</li>)}</ul>}
      {flow && flow.length > 0 && <div className="ci-overview">{detail?.sequence?.length ? detail.sequence.length + '문단 · ' : ''}{flow.join(' → ')}</div>}
      <p>{detail ? openingText(detail.answer, 2) : item.preview}</p>
      {tips(item)}
      <footer>
        <button type="button" className="ci-btn quiet" disabled={busy} onClick={() => void read(item)}>원문 읽기</button>
        <button type="button" className="ci-btn primary" disabled={off || !realQuestion(item.question)} onClick={() => void apply(item)}>{chooseAction}</button>
      </footer>
    </article>
    );
  };
  const styleList = list.noLibrary && list.status !== 'failed'
    ? <div className="ci-empty"><p>아직 합격 자소서가 없어요. 예시를 받으면 여기에서 바로 골라 쓸 수 있어요.</p>
      <StylePackDownload empty={true} onInstalled={list.retry} /></div>
    : advised && suggestions.length > 0 ? <div className="ci-styles" aria-busy={ai.busy}>{suggestions.map(card)}</div>
    : list.status === 'failed'
    ? <p className="ci-empty" role="alert">추천 글을 불러오지 못했어요. <button type="button" className="ci-link" onClick={list.retry}>다시 불러오기</button></p>
    : list.status === 'busy'
    ? <Activity variant="panel" label="추천 글 찾는 중" />
    : !suggestions.length ? <p className="ci-empty">조건에 맞는 글이 없어요. 시기를 넓히거나 전체 서재에서 찾아보세요.</p>
    : <div className="ci-styles">{suggestions.map(card)}</div>;
  const askable = !(list.status === 'ready' && !list.items.length);
  const advice = (
    <>
      {ai.busy ? <Activity variant="panel" label="회사에 맞는 합격 글 찾는 중" />
        : advised ? (
          <div className="ci-ai" role="region" aria-label="AI 회사 스타일 인사이트">
            <header><strong><Sparkles size={14} aria-hidden="true" /> {advised.company}에 맞춘 스타일</strong>
              <ProposalModelTag agent={advised.agent} model={advised.model} /></header>
            <p>{advised.company_style_brief}</p>
            {layoutName(advised.preferred_layout) && <p className="ci-ai-layout">어울리는 모양: <b>{layoutName(advised.preferred_layout)}</b></p>}
            <footer>
              {ai.stale && <span role="status">추천 조건이나 AI 설정이 바뀌었어요</span>}
              <button type="button" className="ci-btn quiet" onClick={() => void ai.run(true)}><RefreshCw size={13} aria-hidden="true" /> 다시 추천</button>
              <button type="button" className="ci-btn quiet" onClick={() => ai.show(false)}>기본 목록</button>
            </footer>
          </div>
        ) : askable && (company
          ? <button type="button" className="ci-btn ci-ask" onClick={() => (ai.result && !ai.stale ? ai.show(true) : void ai.run())}>
            <Sparkles size={14} aria-hidden="true" /> AI 회사 맞춤 추천</button>
          : <p className="ci-hint">지원서에 회사 이름을 적으면 AI가 그 회사에 맞는 스타일을 골라 줘요.</p>)}
      {ai.message && <p className="ci-error" role="alert">{ai.message}</p>}
    </>
  );
  const periods = (
    <div className="ci-periods" role="group" aria-label="합격 시기">
      {PERIODS.map((x) => (
        <button key={x.value} type="button" aria-pressed={list.year === x.value} onClick={() => list.setYear(x.value)}>
          {x.value === 'all' ? '전체' : x.label}</button>
      ))}
    </div>
  );

  return (
    <>
      {(activity || selectionPending) && !reader && <div className="ci-work-status">
        <Activity label={activity || '초안 요청 준비 중'} />
      </div>}
      <div className="ci-pane scroll-edge" role="tabpanel" id="ci-panel-style" aria-labelledby="ci-tab-style" hidden={p.tab !== 'style'}>
        {choice ? (
          <>
            <article className="ci-locked" aria-label="적용한 합격 스타일">
              {picked ? (
                <>
                  <StyleHead item={picked} />
                  {taskNote(picked)}
                  <p className="ci-locked-text">{openingText(picked.answer, 2, 114)}</p>
                  {/* 적용한 글은 아래 목록에서 빠지므로 AI의 까닭을 여기에 둔다 */}
                  {tips(shownItems.find((x) => x.item_key === picked.item_key))}
                  {flowOf(picked).length > 0 && (
                    <ol className="ci-flow" aria-label="글의 흐름">{flowOf(picked).map((step, i) => <li key={i}>{step}</li>)}</ol>
                  )}
                </>
              ) : unavailable ? <p className="ci-empty" role="alert">{unavailable}</p>
                : !activity && <Activity label="고른 글 읽는 중" />}
              {picked && (
                <div className="ci-write-row">
                  <button type="button" className="ci-btn primary wide" disabled={askOff} onClick={() => void writeInStyle()}>
                    <Sparkles size={15} aria-hidden="true" /> {again ? '이 스타일로 다시 쓰기' : '이 스타일로 초안 쓰기'}
                  </button>
                  {fastButton(() => void writeInStyle(true))}
                </div>
              )}
              {picked && plan && <ConfirmedDirection plan={plan} fit={fit} review={review}
                open={field => { visit('plan'); if (!p.proposal) setHighlight(field); }} />}
              {picked && evidencePane}
              {picked && <ReferenceFitCard key={picked.choice} fit={fit} busy={off} onSwap={showOtherStyles} />}
              {picked && matchingCount > 0 && p.onApplyStyleToEmptySiblings && (
                <button
                  type="button"
                  className="ci-btn quiet wide"
                  disabled={off}
                  onClick={() => void once(() => p.onApplyStyleToEmptySiblings!(picked.choice, picked.question), '다른 문항에 스타일을 적용하지 못했어요.', '다른 문항에 스타일 적용 중')}
                >
                  질문이 같은 빈 문항 {matchingCount}개에도 적용
                </button>
              )}
              {picked && lockLine}
              <div className="ci-locked-more">
                {picked && p.pages.length > 0 && <button type="button" className="ci-link" onClick={() => setPairing(true)}><Columns2 size={14} aria-hidden="true" /> 나란히 비교</button>}
                {picked && <button type="button" className="ci-link" onClick={() => { setError(''); setReader({ detail: picked }); }}><BookOpen size={14} aria-hidden="true" /> 원문 읽기</button>}
                <button type="button" className="ci-link" disabled={off} onClick={() => { setError(''); setReader({}); }}><RefreshCw size={13} aria-hidden="true" /> 다른 글 고르기</button>
                <button type="button" className="ci-link" disabled={off} onClick={() => void apply(null)}>{saveBeforeSwitch ? '구성 저장하고 해제' : '해제'}</button>
              </div>
            </article>
            {!cited.length && !evidenceAvailable && !fitting && <p className="ci-hint">쓸 경험을 고르면 이 스타일로 바로 쓸 수 있어요.
              {' '}<button type="button" className="ci-link" onClick={() => setTab('brief')}>경험 고르기 <ArrowRight size={13} aria-hidden="true" /></button></p>}
            {advice}
            <details ref={moreStyles} className="ci-more" open={advised || ai.busy || ai.message ? true : undefined}>
              <summary>{advised ? 'AI가 고른 합격 글' : '비슷한 추천 합격 글'} {suggestions.length > 0 ? `${suggestions.length}편` : ''}<ChevronDown size={15} aria-hidden="true" /></summary>
              {periods}
              {styleList}
            </details>
          </>
        ) : (
          <>
            <div className="ci-head">
              <h3>이 문항에 추천하는 합격 스타일</h3>
              <button type="button" className="ci-link" onClick={() => { setError(''); setReader({}); }}>전체 서재 <ArrowUpRight size={14} aria-hidden="true" /></button>
              {periods}
            </div>
            {p.siblingStyleChoice && (
              <button
                type="button"
                className="ci-btn wide"
                disabled={off}
                onClick={() => void once(async signal => {
                  const other = await rereadReference(p.siblingStyleChoice!, signal);
                  if (!signal.aborted) setReader({ detail: other });
                }, '참고 글을 열 수 없어요.', '참고 글 읽는 중')}
              >
                <Sparkles size={14} aria-hidden="true" /> 다른 문항에서 고른 합격 글 읽기
              </button>
            )}
            {advice}
            {blank && <p className="ci-hint">문항을 적으면 더 가까운 글로 바뀌어요.</p>}
            {styleList}
          </>
        )}
        {error && !answer && <p className="ci-error" role="alert">{error}</p>}
      </div>

      <div className="ci-pane scroll-edge" role="tabpanel" id="ci-panel-brief" aria-labelledby="ci-tab-brief" hidden={p.tab !== 'brief'}>
        {picked && taskNote(picked)}
        <section aria-labelledby="ci-mix">
          <div className="ci-mix">
            <h3 id="ci-mix">{cited.length ? '이 회사 공략 × 내 대표 경험' : '이 문항에 쓸 경험을 골라 주세요'}</h3>
            {cited.length > 0 ? (
              <ul className="ci-mix-row" aria-label="이번 글에 쓸 내 경험">
                {[...cited].sort((x, y) => Number(y.id === sceneSource?.id) - Number(x.id === sceneSource?.id)).map((s) => (
                  <li key={s.id} className={s.id === sceneSource?.id ? 'is-lead' : undefined}>
                    {s.id === sceneSource?.id && <Star size={12} fill="currentColor" aria-hidden="true" />}<span>{nameOf(s)}</span></li>
                ))}
              </ul>
            ) : null}
            {chosenPoints.length > 0 ? (
              <ul className="ci-mix-points" aria-label="이번 글에 담을 회사 포인트">
                {chosenPoints.map((x) => (
                  <li key={x.id} title={x.detail || x.title}><b>{x.category}</b><span>{x.id === 'pos_one_line' && x.detail ? x.detail : x.title}</span></li>
                ))}
                {withProof.length > 0 && sceneSource && (
                  <li><b>내가 한 일</b><span title={ownAction}>{ownAction || '이 업무와 닮은 상황에서 직접 한 일은 무엇인가요?'}</span></li>
                )}
              </ul>
            ) : cited.length > 0 && p.companyPoints.length > 0 && <p className="ci-hint">경험을 중심으로 써요. 회사 포인트는 담지 않았어요.</p>}
            {withProof.length > 0 && (
              <details className="ci-proof">
                <summary>고른 근거와 내 행동 자세히 보기</summary>
                {withProof.map(x => <p key={x.id}>{x.detail}</p>)}
                {ownAction && <p><b>{sceneSource && nameOf(sceneSource)}</b> · {ownAction}</p>}
              </details>
            )}
            {cited.length > 0 && (
              <button type="button" className="ci-link" aria-expanded={adjust} aria-controls="ci-adjust" onClick={() => setAdjusting((v) => !v)}>
                <SlidersHorizontal size={14} aria-hidden="true" /> {adjust ? '직접 조정 접기' : '재료 · 포인트 직접 조정'}</button>
            )}
          </div>
          {choice && evidenceAvailable && <button type="button" className="ci-link" onClick={showEvidence}>문단별 근거 맞추기</button>}
          <BrokenSourceRefsBanner rawCitedIds={cover.content?.cited_source_ids} sources={sources}
            onChangeCitedIds={(ids) => p.saveCitation(ids, p.includeCreds, p.pointIds)} onReload={p.onReload} onNotify={onNotify} />
        </section>

        <div id="ci-adjust" className="ci-adjust" hidden={!adjust}>
        <section aria-labelledby="ci-materials">
          <div className="ci-head"><h3 id="ci-materials" tabIndex={-1}>내 경험</h3><span className="ci-count">{cited.length}개 선택</span></div>
          {rows.length > 0 ? (
            <ul className="ci-rows">
              {rows.slice(0, shownRows).map((s) => {
                const on = citedIds.includes(s.id);
                const lead = on && s.id === leadId;
                return (
                  <li key={s.id} data-on={on}>
                    <button type="button" className="ci-row" data-cover-source-id={s.id} aria-pressed={on} disabled={off} onClick={() => { setAdjusting(true); toggleRow(s); }}>
                      <span className="ci-check" aria-hidden="true">{on && <Check size={12} />}</span>
                      <span>{nameOf(s)}</span>
                    </button>
                    {on && s.kind === 'experience' && (
                      <button type="button" className="ci-lead" aria-pressed={lead} disabled={off}
                        aria-label={`${nameOf(s)} ${lead ? '대표 해제' : '대표로 선택'}`}
                        onClick={() => void saveChoice(chooseLead(current, lead ? '' : s.id))}>
                        <Star size={13} fill={lead ? 'currentColor' : 'none'} aria-hidden="true" /> 대표</button>
                    )}
                  </li>
                );
              })}
            </ul>
          ) : <p className="ci-empty">아직 이 지원서에 연결한 경험이 없어요.</p>}
          {rows.length > shownRows && <button type="button" className="ci-link" onClick={() => setShownRows((n) => n + 20)}>경험 {rows.length - shownRows}개 더 보기</button>}
          <div className="ci-focus">{p.focusPanel}</div>
          <div className="ci-material-more">
            {p.credentials.length > 0 && (
              <label className="ci-toggle"><input type="checkbox" checked={p.includeCreds}
                onChange={() => void p.saveCitation(citedIds, !p.includeCreds, p.pointIds)} /> 이력·자격도 함께 참고</label>
            )}
          </div>
        </section>

        {p.companyPoints.length > 0 && (
          <section aria-labelledby="ci-points">
            <div className="ci-head"><h3 id="ci-points">기업 포인트</h3>
              {!needsQuestion && <button type="button" className="ci-link" onClick={() => {
                const next = recommendedPoints(target, selectedQuestion || p.question);
                void p.saveCitation(citedIds, p.includeCreds, next);
                onNotify(next.length ? `이 문항에 맞는 기업 포인트 ${next.length}개를 골랐어요.` : '경험 중심 문항이라 기업 포인트를 비워 두었어요.');
              }}>추천으로 고르기</button>}
            </div>
            <div className="ci-chips">
              {points.map((x) => (
                <button key={x.id} type="button" aria-pressed={p.pointIds.includes(x.id)} title={x.detail || x.title} onClick={() => p.togglePoint(x.id)}>
                  {p.pointIds.includes(x.id) && <Check size={12} aria-hidden="true" />}<span>{x.title}</span></button>
              ))}
            </div>
            {(allPoints || points.length < p.companyPoints.length) && (
              <button type="button" className="ci-link" aria-expanded={allPoints} onClick={() => setAllPoints((v) => !v)}>
                {allPoints ? '접기' : `모두 보기 ${p.companyPoints.length}개`}</button>
            )}
          </section>
        )}
        </div>

        <section aria-labelledby="ci-plan" tabIndex={-1} ref={p.planRef}>
          <div className="ci-head"><h3 id="ci-plan">이번 문항 구성</h3>
            {!p.proposal && (dirty ? <span className="ci-count is-warn">저장 전</span>
              : hasPlan && <span className={`ci-count${review ? ' is-warn' : ''}`}>{review ? '확인 필요' : '저장됨'}</span>)}
          </div>
          <p className="ci-hint">{choice
            ? '고른 글의 문단마다 무엇을 보여 주는지 읽고, 내 경험에서 그 근거를 찾아요.'
            : '경험을 쓸 때는 상황과 과제를 짧게 짚고, 내가 선택한 이유와 행동, 확인한 변화를 중심으로 써요.'}</p>
          {p.proposal ? (
            <CardBoundary resetKey={p.proposal.proposal_id} message="구성의 모양이 달라 보여 드릴 수 없어요." onDiscard={() => p.decideProposal('discard')}>
              <PlanProposal key={p.proposal.proposal_id} proposal={p.proposal} busy={off} streaming={p.streaming}
                cited={cited} leadId={leadId} fit={fit} inspect={inspectEvidence}
                canWrite={!p.researchLocked && !needsQuestion && cited.length > 0} decide={decide} replan={askPlan} openSource={p.openSource} />
            </CardBoundary>
          ) : (
            <div className="ci-brief">
              {!dirty && !needsReview && !otherStyle && <EvidenceLinks rows={fit?.paragraph_evidence} sources={cited} fit={fit} inspect={inspectEvidence} />}
              {otherStyle && review && !needsReview && <p className="ci-warn" role="status">이전 글에 맞춘 구성이에요. 지금 고른 합격 글에도 쓸 내용만 남겨 주세요.</p>}
              {needsReview && <p className="ci-warn" role="status"><AlertTriangle size={14} aria-hidden="true" /> 문항이나 경험이 바뀌었어요. 이번 글에 쓸 내용만 남겨 주세요.</p>}
              <label className="ci-field" data-plan-field="claim"><span>핵심 메시지 (한 줄 주장)</span>
                <AutoGrowTextarea className="ci-input" minRows={1} maxHeight={160} value={brief.claim} disabled={busy}
                  placeholder="예) 서로 다른 기준을 맞출 때 먼저 한 일" onChange={(e) => edit({ claim: e.target.value })} />
              </label>
              <div className="ci-field" data-plan-field="scene">
                <label htmlFor="ci-scene">강조할 장면</label>
                {!leadId && cited.length > 1 ? (
                  <select className="ci-input" aria-label="장면을 가져올 경험" value={brief.sceneId} disabled={busy}
                    onChange={(e) => edit({ sceneId: e.target.value, scene: '' })}>
                    {cited.map((s) => <option key={s.id} value={s.id}>{nameOf(s)}</option>)}
                  </select>
                ) : <small>{sceneSource ? `${nameOf(sceneSource)}에서` : '위에서 경험을 먼저 골라 주세요.'}</small>}
                <AutoGrowTextarea id="ci-scene" className="ci-input" minRows={2} maxHeight={220} value={brief.scene} disabled={busy || !cited.length}
                  placeholder="비워 두면 고른 경험 전체를 참고해요." onChange={(e) => edit({ scene: e.target.value })} />
              </div>
              {(brief.correction || plan?.correction || addingCorrection) && (
                <label className="ci-field" data-plan-field="correction"><span>이번 문항에서 바로잡은 사실</span>
                  <AutoGrowTextarea className="ci-input" minRows={1} maxHeight={220} value={brief.correction}
                    disabled={busy} onChange={e => edit({ correction: e.target.value })} />
                  <small>이 문항에서 경험 기록보다 먼저 참고해요. 경험 원본은 그대로예요.</small>
                </label>
              )}
              {brief.paragraph_notes.map(n => <label key={n.index} className="ci-field" data-plan-field={'note-' + n.index}>
                <span>내 글 {n.index}문단에서 강조할 내용</span>
                <AutoGrowTextarea className="ci-input" minRows={1} maxHeight={180} value={n.text} maxLength={600}
                  placeholder="비우고 저장하면 요청을 지워요." disabled={busy}
                  onChange={e => edit({ paragraph_notes: brief.paragraph_notes.map(r => r.index === n.index ? { ...r, text: e.target.value } : r) })} />
                {fit && n.index > fit.adapted_slot_count && <small>현재 구성에는 이 문단이 없어 요청을 보류해요.</small>}
              </label>)}
              {plan && (plan.ask_me?.trim() || hasAnyAnswerText(plan.ask_answers || [])) && (
                <PlanAskAnswersSection guardId={`saved-${cover.id}`} plan={plan} streaming={p.streaming} busy={off}
                  onAnswersDraftChange={(next) => { answers.current = next; setAnswersEdited(next !== null); }}
                  onSaveAnswersOnly={(next) => p.savePlan({ ...plan, ask_answers: next }, undefined, needsReview || otherStyle)}
                  onReplanWithAnswers={askPlan} />
              )}
              <details className="ci-more">
                <summary>세부 글 형식 <small>{openings.length > 0 && '첫머리 · '}소제목 · 직무 연결 · 뺄 내용</small><ChevronDown size={15} aria-hidden="true" /></summary>
                {openings.length > 0 && (
                  <label className="ci-field"><span>첫머리 방식</span>
                    <select className="ci-input" value={brief.opening} disabled={busy} onChange={(e) => edit({ opening: e.target.value })}>
                      <option value="">{picked && flowOf(picked)[0] ? `${flowOf(picked)[0]} · 고른 스타일 그대로` : '고른 스타일 그대로'}</option>
                      {openings.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                    </select>
                  </label>
                )}
                <label className="ci-field" data-plan-field="link"><span>직무와 이어지는 점</span>
                  <AutoGrowTextarea className="ci-input" minRows={1} maxHeight={160} value={brief.link} disabled={busy} onChange={(e) => edit({ link: e.target.value })} /></label>
                <label className="ci-field" data-plan-field="leave_out"><span>뺄 내용</span>
                  <AutoGrowTextarea className="ci-input" minRows={1} maxHeight={160} value={brief.leave_out} disabled={busy} onChange={(e) => edit({ leave_out: e.target.value })} /></label>
                {choice ? <p className="ci-hint">소제목은 고른 글의 위치와 모양을 따라요.</p> :
                <button type="button" className="ci-switch" role="switch" aria-checked={p.subtitle} disabled={off} onClick={() => void p.toggleSubtitle()}>
                  소제목 {p.subtitle ? '켬' : '끔'}</button>}
              </details>
              {p.oldSettings && <p className="ci-hint">예전에 고른 글 유형이나 강도가 이 문항에 남아 있어요.
                {' '}<button type="button" className="ci-link" disabled={off} onClick={() => void p.clearOldSettings()}>기본으로 되돌리기</button></p>}
              <div className="ci-actions">
                <button type="button" className="ci-btn" disabled={askOff} onClick={() => askPlan()}>{choice && evidenceAvailable ? 'AI로 문단별 근거 고르기' : 'AI로 구성 짜기'}</button>
                {(dirty || review) && <button type="button" className="ci-btn" disabled={off || !cited.length} onClick={() => void once(async () => {
                  await p.savePlan(buildPlan(), brief.opening);
                  setDirty(false);
                }, '구성을 저장하지 못했어요. 적은 내용은 그대로예요.')}>구성만 저장</button>}
                {(hasPlan || dirty) && <button type="button" className="ci-btn quiet" disabled={off} onClick={() => {
                  if (!window.confirm(hasPlan ? '이 문항의 구성을 지울까요? 본문은 그대로 남아요.' : '적은 구성을 비울까요?')) return;
                  setDirty(false);
                  setBrief(seed);
                  if (hasPlan) void once(p.clearPlan, '구성을 지우지 못했어요.', '구성 지우는 중');
                }}>초기화</button>}
              </div>
              {p.canUndoClear && <p className="ci-hint" role="status">구성을 지웠어요.
                {' '}<button type="button" className="ci-link" disabled={off} onClick={() => void once(p.undoClear, '구성을 되돌리지 못했어요.', '구성 되돌리는 중')}><RotateCcw size={13} aria-hidden="true" /> 방금 지운 구성 되돌리기</button></p>}
            </div>
          )}
          {error && <p className="ci-error" role="alert">{error}</p>}
        </section>
        {!p.proposal && cited.length > 0 && <footer className="ci-draft-dock">
          {lockLine}
          <div className="ci-write-row">
            <button type="button" className="ci-btn primary wide" aria-busy={busy || p.streaming} disabled={askOff} onClick={() => void write()}>
              <Sparkles size={15} aria-hidden="true" /> {review ? '구성 확인하고 쓰기' : answersEdited ? '답 저장하고 초안 쓰기' : choice && again ? '이 글로 다시 쓰기' : '이 방향대로 초안 쓰기'}</button>
            {fastButton(() => void write(true))}
          </div>
        </footer>}
      </div>

      {reader && <ReferencePicker compareQuestion={question} question={question} role={target.role || ''} company={target.company || ''} selectedKey={choice} limit={p.limit} countRule={p.countRule}
        initialDetail={reader.detail} initialYear={list.year} saving={off} saveError={error}
        loadList={loadReferences} loadDetail={readReference} rateReference={rateReference}
        actionText={chooseAction} onSelect={(d) => void apply(d)} onClose={() => { if (!lock.current) { setReader(undefined); setError(''); } }} />}
      {pairing && picked && p.pages.length > 0 && createPortal(
        <ReadingPair detail={picked} pages={p.pages} question={question} level={target.application_level} close={() => setPairing(false)}
          onMatch={evidenceAvailable ? showEvidence : undefined}
          onWrite={askOff ? undefined : () => void writeInStyle()} writeText={again ? '이 스타일로 다시 쓰기' : '이 스타일로 초안 쓰기'} />,
        document.body
      )}
    </>
  );
}

/* ---------- 점검과 기록 ---------- */

interface ChecksProps {
  cover: OutputItem;
  target: TargetItem;
  text: string;
  question: string;
  countRule: CoverCountRule;
  numbers: NumberCheckReport | null;
  editor: React.RefObject<HTMLTextAreaElement>;
  accepted: AcceptedDraftChecksSnapshot | null;
  streaming: boolean;
  researchLocked: boolean;
  knownVersion: () => string | undefined;
  onRestored: (saved: OutputItem) => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
  openSource: WorkbenchProps['openSource'];
  requestPair: () => void;
  /** 합격 글과 겹친 곳이 있는지. 본문 아래 표시가 함께 쓴다. */
  onOverlap: (found: boolean) => void;
}

export function CoverChecks(p: ChecksProps) {
  const overlap = useRef<HTMLDivElement>(null);
  const report = useRef(p.onOverlap);
  report.current = p.onOverlap;
  useEffect(() => {
    // 겹침 검사는 결과를 밖으로 알리지 않는다. 검사 화면이 띄운 경고가 있는지만 본다.
    const box = overlap.current;
    if (!box) return;
    const look = () => report.current(Boolean(box.querySelector('.ov-summary-btn.is-bad')));
    const watch = new MutationObserver(look);
    watch.observe(box, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });
    look();
    return () => { watch.disconnect(); report.current(false); };
  }, []);
  return (
    <div className="ci-checks">
      <AiPolicyNotice sentences={p.target.ai_notice} />
      {!p.text.trim() && <p className="ci-empty">본문을 쓰면 숫자, 문장, 겹친 표현을 여기서 살펴볼 수 있어요.</p>}
      <CompanyReflectionCard text={p.text} intel={p.target.intel} notes={p.target.user_research_notes} />
      <NumberCheckBadge report={p.numbers} onOpenSource={p.openSource} />
      <div ref={overlap}>
        <OverlapChecker outputId={p.cover.id} text={p.text} savedText={p.cover.content?.text || ''} docKind="cover" editorRef={p.editor} />
      </div>
      <KoreanReview text={p.text} kind="cover" editor={p.editor} />
      <ReaderCheck key={p.cover.id} kind="cover" text={p.text} question={p.question} focus={p.cover.content?.focus_line} level={p.target.application_level} />
      <AcceptedDraftChecksAccordion outputId={p.cover.id} currentText={p.text} snapshot={p.accepted} />
      <InterviewNotes notes={p.cover.content?.interview_watchouts} />
      <CoverHistory key={p.cover.id} outputId={p.cover.id} countRule={p.countRule} disabled={p.streaming} beforeRestore={() => confirmAndFlushBeforeLeave()}
        knownVersion={p.knownVersion} onRestored={p.onRestored} onNotify={p.onNotify} />
      <div className="ci-check-ask">
        <button type="button" className="ci-btn" disabled={p.streaming || p.researchLocked} onClick={p.requestPair}><Columns2 size={14} aria-hidden="true" /> A/B 두 버전 비교 쓰기</button>
        <small>같은 경험으로 첫머리가 다른 두 글을 받아요.</small>
      </div>
    </div>
  );
}

/* ---------- 패널의 틀 ---------- */

interface InspectorProps {
  targetId?: string;
  tab: InspectorTab;
  setTab: (tab: InspectorTab) => void;
  view: ChatView;
  setView: (view: ChatView) => void;
  /** 점검에서 손볼 것의 수. 0이면 표시하지 않는다. */
  alerts: number;
  working: boolean;
  planArrived: boolean;
  workbench: React.ReactNode;
  chat: React.ReactNode;
  checks: React.ReactNode;
  chatActions?: React.ReactNode;
  close: React.ReactNode;
}

const TABS: [InspectorTab, string][] = [['style', '합격 스타일'], ['brief', '재료 · 계획'], ['chat', 'AI 대화']];

export function CoverInspector({ targetId, tab, setTab, view, setView, alerts, working, planArrived, workbench, chat, checks, chatActions, close }: InspectorProps) {
  const move = (e: React.KeyboardEvent) => {
    if (!['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(e.key)) return;
    e.preventDefault();
    const at = TABS.findIndex(([id]) => id === tab);
    const next = e.key === 'Home' ? 0 : e.key === 'End' ? TABS.length - 1 : (at + (e.key === 'ArrowLeft' ? -1 : 1) + TABS.length) % TABS.length;
    setTab(TABS[next][0]);
    document.getElementById(`ci-tab-${TABS[next][0]}`)?.focus();
  };
  return (
    <div className="ci">
      <div className="ci-top">
        <div className="ci-tabs" role="tablist" aria-label="작업 패널" data-at={TABS.findIndex(([id]) => id === tab)} onKeyDown={move}>
          {TABS.map(([id, label]) => (
            <button key={id} type="button" role="tab" id={`ci-tab-${id}`} aria-controls={`ci-panel-${id}`} aria-selected={tab === id} aria-busy={id === 'chat' && working || undefined}
              tabIndex={tab === id ? 0 : -1} onClick={() => setTab(id)}>
              {label}
              {id === 'brief' && planArrived && <span className="ci-dot" role="img" aria-label="새 구성이 왔어요" />}
              {id === 'chat' && (working ? <Activity variant="icon" label="" />
                : alerts > 0 && <span className="ci-badge" aria-label={`점검할 것 ${alerts}건`}>{alerts}</span>)}
            </button>
          ))}
        </div>
        {close}
      </div>
      {targetId && (tab !== 'chat' || view !== 'talk') && <div className="ci-ai-choice">
        <ScopedAiPicker scopeKey={`target:${targetId}`} disabled={working} />
      </div>}
      {workbench}
      {/* 적던 말과 진행 중인 답을 품고 있어 다른 탭을 볼 때도 치우지 않고 가려만 둔다. */}
      <div className="ci-chat" role="tabpanel" id="ci-panel-chat" aria-labelledby="ci-tab-chat" hidden={tab !== 'chat'}>
        <div className="ci-views" role="group" aria-label="대화와 점검">
          <button type="button" aria-pressed={view === 'talk'} onClick={() => setView('talk')}>대화</button>
          <button type="button" aria-pressed={view === 'checks'} onClick={() => setView('checks')}>점검 · 기록{alerts > 0 && <span className="ci-badge" aria-hidden="true">{alerts}</span>}</button>
          {view === 'talk' && chatActions}
        </div>
        <div className="ci-talk" hidden={view !== 'talk'}>{chat}</div>
        <div className="ci-pane scroll-edge" hidden={view !== 'checks'}>{checks}</div>
      </div>
    </div>
  );
}
