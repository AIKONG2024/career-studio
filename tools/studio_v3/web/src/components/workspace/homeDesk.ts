import type { ApplicationLevel, DecisionStatus, GuidedStep, SourceItem, TargetBrief, TargetItem } from '../../types';
import type { FromUrlPayload } from '../../api_target_extra';
import type { DeskTab, DocTab, StudioLocationState } from '../../utils/locationMemory';
import { validatePostingUrl } from '../../utils/urlCheck';
import { applicationDeadline, isArchivedTarget } from '../applicationDesk';

// ───────── 4단계 안내: 기업조사 → 나 × 회사 매칭 → 서류 쓰기 → 제출 점검 ─────────

export const guidedSteps: readonly GuidedStep[] = ['research', 'match', 'write', 'submit'];
/** 목록과 홈의 카드에 붙는 단계 이름 */
export const stageLabels: Record<GuidedStep, string> = {
  research: '1단계 기업조사 필요', match: '2단계 나 매칭', write: '3단계 서류 작성', submit: '4단계 제출 점검',
};

type Ready = { research_ready?: boolean; has_intel?: boolean; intel?: unknown };
type Guided = Ready & Pick<TargetBrief, 'id' | 'linked_source_ids' | 'stage' | 'guided_step' | 'cover_summary'>;

/** 기업조사를 마쳤는지. 서버가 알려 주지 않으면 저장된 기업 분석이 있는지로 본다. */
export const researchReady = (t: Ready) => t.research_ready ?? Boolean(t.has_intel || t.intel);

/** 다음에 할 단계. 조사를 마치지 않았으면 무엇을 써 두었든 기업조사가 먼저다. */
export function guidedStepOf(t: Guided): GuidedStep {
  if (!researchReady(t)) return 'research';
  if (t.guided_step) return t.guided_step;
  if (!t.linked_source_ids?.length) return 'match';
  const cover = t.cover_summary;
  return t.stage === '지원완료' || (cover && cover.total > 0 && cover.done === cover.total) ? 'submit' : 'write';
}

/** 단계마다 여는 자리. 3 · 4단계는 같은 작성 화면의 다른 탭이다. */
export function stepPlace(step: GuidedStep) {
  if (step === 'research') return { targetStep: 'dashboard' } as const;
  if (step === 'match') return { targetStep: 'match' } as const;
  return { targetStep: 'write', docTab: step === 'submit' ? 'submit' : 'cover' } as const;
}
export const guidedSpot = (t: Guided) => ({ space: 'targets', targetId: t.id, ...stepPlace(guidedStepOf(t)) } as const);

/** 지금 열어 둔 화면이 몇 단계인지 */
export function currentStep(step: StudioLocationState['targetStep'], docTab: DeskTab): GuidedStep {
  if (step === 'dashboard') return 'research';
  if (step === 'match') return 'match';
  return docTab === 'submit' ? 'submit' : 'write';
}

/** 스테퍼에 확인 표시를 붙일 단계. written 은 자소서 말고도 써 둔 서류가 있는지다. */
export function stepsDone(t: Guided, written = false): Record<GuidedStep, boolean> {
  const research = researchReady(t);
  return {
    research,
    match: research && Boolean(t.linked_source_ids?.length),
    write: Boolean(t.cover_summary?.done) || written,
    submit: t.stage === '지원완료',
  };
}

/** 지금 쓰는 지원서를 최근에 고친 차례로 */
export function activeTargets(targets: TargetBrief[] = [], max = Infinity) {
  const when = (t: TargetBrief) => t.updated_at || t.created_at || '';
  return targets.filter(t => !isArchivedTarget(t)).sort((a, b) => when(b).localeCompare(when(a))).slice(0, max);
}
export function dueLabel(target: Pick<TargetBrief, 'deadline' | 'dday'>) {
  const { label, tone } = applicationDeadline(target);
  return label === '미정' ? null : { label, soon: tone === 'soon' };
}

// ───────── 지원 현황 요약: 홈의 네 칸, 파이프라인 보드, 지원처 비교가 같은 말과 셈을 쓴다 ─────────

/** 지원 결정의 이름과 신호 색. 비어 있으면 아직 정하지 않은 것이다. */
export const decisionLabels: Record<DecisionStatus, string> = { go: '적극 지원', focus: '전략 집중', hold: '보류 검토', '': '결정 전' };
export const decisionTones = { go: 'ok', focus: 'info', hold: 'watch', '': 'idle' } as const satisfies Record<DecisionStatus, string>;
export const decisionOrder: readonly DecisionStatus[] = ['go', 'focus', 'hold', ''];
/** 저장된 값이 없거나 모르는 값이면 결정 전으로 본다 */
export const decisionOf = (t: Pick<TargetBrief, 'decision_status'>): DecisionStatus =>
  decisionOrder.find(key => key === t.decision_status) ?? '';

/** 마감까지 남은 날의 급한 정도: 1일 이하, 3일 이하, 7일 이하, 그 밖과 지난 마감 */
export function ddayTone(dday: number | null | undefined) {
  if (dday == null || dday < 0) return 'idle';
  return dday <= 1 ? 'crit' : dday <= 3 ? 'watch' : dday <= 7 ? 'info' : 'idle';
}
/** 날짜로 셀 수 있는 마감까지 남은 날. 상시 채용이나 지난 마감이면 null */
export function daysLeft(t: Pick<TargetBrief, 'deadline' | 'dday'>): number | null {
  return t.dday != null && t.dday >= 0 && applicationDeadline(t).date ? t.dday : null;
}
export function dueSignal(t: Pick<TargetBrief, 'deadline' | 'dday'>) {
  const { label, date } = applicationDeadline(t);
  return { label: label === '미정' ? '마감 미정' : label, date, tone: ddayTone(daysLeft(t)) } as const;
}

/** 분할 막대의 칸 수. 많으면 열 칸으로 줄이고, 다 채우지 않았으면 꽉 찬 것처럼 보이지 않게 한다. */
export function segments(part: number, whole: number, most = 10) {
  const total = Math.min(Math.max(whole, 1), most);
  if (part <= 0) return { filled: 0, total };
  return { total, filled: part >= whole ? total : Math.max(1, Math.min(total - 1, Math.round(part / whole * total))) };
}
/** 공고 요건 가운데 충족한 수. 읽은 요건이 없으면 말하지 않는다. */
export function requirementFit(t: Pick<TargetBrief, 'intel_metrics'>) {
  const m = t.intel_metrics;
  if (!m || !(m.req_total > 0)) return null;
  return { met: m.req_met, total: m.req_total, blocked: m.req_gap > 0 && m.req_met === 0, bar: segments(m.req_met, m.req_total) };
}

/** 아직 회사 이름을 적지 않은 임시 자리표시 이름. 서버의 NO_COMPANY_NAMES 와 같은 기준이다. */
const PLACEHOLDER_COMPANIES = new Set(['', '회사 미정', '회사미정', '새 기업']);
export const isPlaceholderCompany = (name?: string | null) =>
  PLACEHOLDER_COMPANIES.has(String(name || '').normalize('NFC').trim());

/** 홈 맨 위 네 칸의 숫자. 저장된 것만 센다. */
export function homeTelemetry(sources: Pick<SourceItem, 'kind' | 'numbers'>[], targets: TargetBrief[] = []) {
  const active = activeTargets(targets);
  const steps: Record<GuidedStep, number> = { research: 0, match: 0, write: 0, submit: 0 };
  for (const t of active) steps[guidedStepOf(t)] += 1;
  const dated = active.filter(t => daysLeft(t) != null).sort((a, b) => daysLeft(a)! - daysLeft(b)!);
  const numbers = sources.flatMap(s => s.numbers ?? []).filter(n => n.value?.trim());
  const checked = numbers.filter(n => n.checked === '확인됨').length;
  return {
    active: active.length, steps, nearest: dated[0] as TargetBrief | undefined,
    go: active.filter(t => decisionOf(t) === 'go').length, focus: active.filter(t => decisionOf(t) === 'focus').length,
    researched: active.filter(researchReady).length,
    unnamedUnresearched: active.filter(t => !researchReady(t) && isPlaceholderCompany(t.company)).length,
    experiences: sources.filter(s => s.kind === 'experience').length,
    checked, unchecked: numbers.length - checked,
  };
}

export type NextAction = {
  key: 'sources' | 'research' | 'match' | 'write' | 'ready';
  title: string;
  body: string;
  cta: string;
  /** 없으면 홈의 '새 지원서 시작' 칸으로 간다 */
  where?: Partial<StudioLocationState> & Pick<StudioLocationState, 'space'>;
};

/**
 * 홈의 '지금 할 일' 하나. 내 자료 → 기업조사 → 매칭 → 쓰기의 차례로 앞 단계가 남은 지원서를 먼저 고르고,
 * 같은 단계 안에서는 마감이 가까운 것, 최근에 고친 것 차례다.
 * 마감이 지난 지원서와 회사 이름이 정해지지 않은 임시 초안('회사 미정' · '새 기업')은 실제 지원할 회사가 있으면 뒤로 미룬다.
 */
export function nextAction(sources: Pick<SourceItem, 'kind'>[], targets: TargetBrief[] = []): NextAction {
  if (!sources.some(s => s.kind === 'experience')) {
    return {
      key: 'sources', title: '먼저 내 자료를 정리해 볼까요?', cta: '내 자료 정리하러 가기',
      body: '이력서나 메모를 한 번만 넣으면 AI가 경험 · 이력 · 관점 · 증빙으로 나눠 드려요. 나눈 카드는 확인한 것만 저장돼요.',
      where: { space: 'sources', sourceId: null },
    };
  }
  const stage = (t: TargetBrief) => Math.min(guidedSteps.indexOf(guidedStepOf(t)), 2);
  const late = (t: TargetBrief) => Number(t.dday != null && t.dday < 0);
  const unnamed = (t: TargetBrief) => Number(isPlaceholderCompany(t.company));
  const [target] = activeTargets(targets).sort((a, b) =>
    late(a) - late(b) || unnamed(a) - unnamed(b) || stage(a) - stage(b) || (a.dday ?? 9999) - (b.dday ?? 9999));
  if (!target) {
    return {
      key: 'ready', title: '지원할 공고를 넣으면 1단계 기업조사부터 바로 안내해 드려요.', cta: '새 지원서 시작하기',
      body: '회사를 먼저 알아야 내 경험 가운데 무엇을 꺼낼지 고를 수 있어요.',
    };
  }
  const name = target.company || '이 회사';
  const where = guidedSpot(target);
  const step = guidedStepOf(target);
  if (step === 'research' && isPlaceholderCompany(target.company)) {
    return {
      key: 'ready', title: '지원할 회사 이름을 적으면 AI 기업조사부터 바로 시작할 수 있어요.', cta: '회사 이름 입력하러 가기', where,
      body: '아직 회사 이름이 비어 있는 지원서가 있어요. 회사명이나 공고 주소를 넣으면 AI가 공식 자료를 직접 조사해 정리해 드려요.',
    };
  }
  if (step === 'research') {
    return {
      key: 'research', title: `AI가 ${name} 기업조사부터 해 드릴까요?`, cta: '1단계 AI 기업조사 시작하기', where,
      body: '공고와 DART·공식 IR 자료를 AI가 직접 조사해 정리해 드려요. 그 결과에 가장 잘 맞는 나를 바로 이어서 맞출 수 있어요.',
    };
  }
  if (step === 'match') {
    return {
      key: 'match', title: `${name} 기업조사에 맞춰 내 경험을 골라 볼까요?`, cta: '2단계 나 × 회사 매칭하기', where,
      body: '조사한 내용과 저장해 둔 경험을 나란히 놓고, 이 회사에 보여 줄 것을 골라요.',
    };
  }
  return {
    key: 'write', title: `${name} 이어서 완성해 볼까요?`, cta: '이어서 쓰기', where,
    body: step === 'submit' ? '자소서 문항을 다 채웠어요. 내기 전에 다른 회사 이름과 숫자를 점검해요.' : '고른 경험으로 서류를 이어서 써요.',
  };
}

// ───────── 새 지원서 시작: 언제나 1단계 기업조사로 연다 ─────────

export type StartMode = 'url' | 'paste' | 'manual';
export const startModes: readonly (readonly [StartMode, string])[] =
  [['url', '공고 링크'], ['paste', '공고 붙여넣기'], ['manual', '회사·직무 직접 입력']];
/** auto 는 화면이 먼저 걸어 둔 추천이라는 표시다. 사용자가 직접 고른 것에는 붙지 않는다. */
export type Choice = { kind: DocTab; name: string; choice: string; auto?: boolean };
export type ResearchStart = {
  mode: StartMode;
  url: string;
  postingText: string;
  company: string;
  role: string;
  level: ApplicationLevel;
  questions: string;
  /** 이미 조사해 둔 기업 메모 */
  notes: string;
  /** 참고 서재에서 고른 글이나 구성. 지원서를 만들면 그 서류에 저장한다. */
  style?: Choice;
};
export type StartField = 'url' | 'postingText' | 'company';
export const NOTES_MAX = 20000;

export const blankStart = (): ResearchStart =>
  ({ mode: 'url', url: '', postingText: '', company: '', role: '', level: '', questions: '', notes: '' });
export const startInProgress = (form: ResearchStart) => Boolean(form.style ||
  [form.url, form.postingText, form.company, form.role, form.questions, form.notes].some(text => text.trim()));

export type StartPlan = { problem: string; field: StartField } | { route: 'create' | 'posting'; body: FromUrlPayload };

/**
 * 고른 방식의 칸만 보낸다. 다른 방식의 칸에 남은 글은 지우지도 보내지도 않는다.
 * images 는 이미지로 바로 등록하는 길이다. 링크와 본문이 비어 있어도 된다.
 */
export function startPlan(form: ResearchStart, images = false): StartPlan {
  const { mode } = form;
  const filled = (body: FromUrlPayload) => Object.fromEntries(Object.entries(body).filter(([, value]) => value !== '')) as FromUrlPayload;
  const base = { company: form.company.trim(), role: form.role.trim(), user_research_notes: form.notes.trim() };
  if (mode === 'manual') {
    if (!base.company) return { problem: '회사명을 적어 주세요.', field: 'company' };
    return { route: 'create', body: filled({ ...base, application_level: form.level, questions_raw: form.questions.trim() }) };
  }
  const url = mode === 'url' ? form.url.trim() : '';
  const posting_text = mode === 'paste' ? form.postingText.trim() : '';
  if (mode === 'url' && !url && !images) return { problem: '채용 공고 링크를 붙여 넣어 주세요.', field: 'url' };
  if (mode === 'paste' && !posting_text && !images) return { problem: '공고 본문을 붙여 넣어 주세요.', field: 'postingText' };
  if (url) {
    const checked = validatePostingUrl(url);
    if (!checked.ok) return { problem: checked.error, field: 'url' };
  }
  return { route: 'posting', body: { ...filled({ ...base, url, posting_text }), collect_intel: false } };
}

export type StartResult =
  | { kind: 'opened'; target: TargetItem; /** 1단계 기업조사까지 바로 시작할지 */ research: boolean }
  | { kind: 'kept'; why: 'cancelled' | 'stopped' }
  | { kind: 'made'; company: string };
export interface StartDeps {
  signal: AbortSignal;
  create: (body: FromUrlPayload & { company: string }) => Promise<TargetItem>;
  /** 공고 확인 창. 읽기 · 승인 · 직무 고르기 · 저장을 맡고, 그만두면 null 이다. */
  posting: (options: { input: FromUrlPayload; signal: AbortSignal; fetchUrl?: boolean; images?: boolean }) =>
    Promise<{ target: TargetItem; research: boolean } | null>;
  /** 중단하기 전에 서버가 이미 만든 지원서 */
  madeBefore: (sent: FromUrlPayload) => Promise<Pick<TargetBrief, 'company'> | undefined>;
}

/** 지원서를 만든다. 공고가 있으면 확인 창에서 사람이 저장을 누른 때에만 만들어진다. */
export async function runResearchStart(form: ResearchStart, deps: StartDeps, images = false): Promise<StartResult> {
  const plan = startPlan(form, images);
  if ('problem' in plan) throw new Error(plan.problem);
  const { body, route } = plan;
  if (route === 'create') return { kind: 'opened', target: await deps.create({ ...body, company: body.company || '' }), research: true };
  const { signal } = deps;
  try {
    const saved = await deps.posting({ input: body, signal, ...(images ? { images } : { fetchUrl: Boolean(body.url) }) });
    if (saved) return { kind: 'opened', ...saved };
  } catch (error) {
    if (!signal.aborted) throw error;
  }
  if (!signal.aborted) return { kind: 'kept', why: 'cancelled' };
  // 견줄 것이 없으면 다른 창에서 만든 지원서를 이번 것으로 잘못 알릴 수 있어 찾지 않는다.
  const made = body.company || body.url || body.posting_text ? await deps.madeBefore(body).catch(() => undefined) : undefined;
  return made ? { kind: 'made', company: made.company } : { kind: 'kept', why: 'stopped' };
}

// ───────── 합격 글 견본 ─────────

/** 견본 목록(ReferenceDeck)이 읽는 쓰던 글 */
export type NewWriting = {
  kind: DocTab;
  company: string;
  role: string;
  question: string;
  limit: string;
  picks: Partial<Record<DocTab, Choice>>;
  /** 합격 스타일을 직접 해제했다. 다시 고르기 전에는 추천을 걸지 않는다. */
  optedOut?: boolean;
};
/**
 * 가장 잘 맞는 합격 스타일을 기본으로 건다. 문항이 바뀌면 새 1위를 따라가고, 맞는 글이 없으면 걸어 둔 추천을 뺀다.
 * 직접 고른 스타일, 직접 해제한 뜻, 다른 서류를 쓰는 중인 화면은 건드리지 않는다.
 */
export function applyDefault(form: NewWriting, best?: Pick<Choice, 'name' | 'choice'>): NewWriting {
  const now = form.picks.cover;
  if (form.kind !== 'cover' || form.optedOut || (now && !now.auto) || now?.choice === best?.choice) return form;
  return { ...form, picks: { ...form.picks, cover: best ? { kind: 'cover', name: best.name, choice: best.choice, auto: true } : undefined } };
}

/** 합격 글의 첫 두세 문장. 원문의 글자를 고치지 않고 자르기만 한다. */
export function openingText(text:string, sentences = 3, limit = 170) {
  const flat = text.replace(/\s+/g,' ').trim();
  const ends = Array.from(flat.matchAll(/[.!?]["'”’)\]]*(?=\s|$)/g), m=>m.index! + m[0].length);
  let cut = ends[Math.min(sentences,ends.length)-1] ?? flat.length;
  if (ends.length < sentences) cut = flat.length;
  const chars = Array.from(flat.slice(0,cut));
  if (chars.length > limit) return chars.slice(0,limit).join('').trimEnd()+'…';
  return chars.join('');
}
/** 문장 길이 막대의 높이(%). 가장 긴 문장이 100이다. */
export function rhythmBars(lengths:number[] = []) {
  const clean = lengths.filter(n=>Number.isFinite(n) && n > 0).slice(0,8);
  const top = Math.max(...clean, 1);
  return clean.map(n=>Math.max(14, Math.round(n / top * 100)));
}

type KeyPress = {key:string; metaKey:boolean; ctrlKey:boolean; repeat:boolean; keyCode:number; nativeEvent:{isComposing?:boolean}};
/** ⌘/Ctrl+Enter 로 초안을 부탁한다. 한글을 조합하는 중이거나 눌러 둔 채면 보내지 않는다. */
export function isSubmitKey(e:KeyPress) {
  return e.key === 'Enter' && (e.metaKey || e.ctrlKey) && !e.repeat && !e.nativeEvent.isComposing && e.keyCode !== 229;
}
