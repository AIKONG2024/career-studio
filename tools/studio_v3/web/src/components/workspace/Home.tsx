import { ScopedAiPicker } from '../ScopedAiPicker';
import { useRef, useState, type CSSProperties, type Dispatch, type PointerEvent, type ReactNode, type SetStateAction } from 'react';
import { ArrowRight, BookOpen, ChevronDown, ClipboardList, ImagePlus, Layers3, Link2, PenLine, X } from 'lucide-react';
import type { SourceItem, TargetBrief } from '../../types';
import { EiBadge, EiCountUp, EiRingGauge, EiSegBar, useCardTilt } from '../intelligence/EiKit';
import { NOTES_MAX, activeTargets, decisionLabels, decisionOf, decisionTones, dueLabel, dueSignal, guidedSpot, guidedStepOf, guidedSteps, homeTelemetry,
  isSubmitKey, nextAction, requirementFit, stageLabels, startModes, startPlan,
  type ResearchStart, type StartField, type StartMode } from './homeDesk';
import { Activity } from '../motion/Activity';
import { useApprovalWaiting } from '../../utils/approvalState';
import type { Jump } from './WorkspaceNav';
import './HomeDesk.css';

const submitKey = typeof navigator !== 'undefined' && /mac/i.test(navigator.platform || '') ? '⌘↵' : 'Ctrl ↵';
const modeIcons = { url: Link2, paste: ClipboardList, manual: PenLine };

/** 마우스를 따라 유리 테두리와 면의 빛이 움직인다. 손가락으로 쓰거나 움직임을 줄인 화면에서는 켜지 않는다. */
let lightFrame = 0;
const moveLight = (e: PointerEvent<HTMLElement>) => {
  if (e.pointerType === 'touch' || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const { currentTarget: el, clientX, clientY } = e;
  cancelAnimationFrame(lightFrame);
  lightFrame = requestAnimationFrame(() => {
    const { left, top, width, height } = el.getBoundingClientRect();
    const [x, y] = [clientX - left, clientY - top];
    el.style.setProperty('--mx', x.toFixed(1) + 'px');
    el.style.setProperty('--my', y.toFixed(1) + 'px');
    el.style.setProperty('--glow-angle', (Math.atan2(x - width / 2, height / 2 - y) * 180 / Math.PI).toFixed(1) + 'deg');
    el.dataset.lit = '';
  });
};
const dropLight = (e: PointerEvent<HTMLElement>) => { cancelAnimationFrame(lightFrame); delete e.currentTarget.dataset.lit; };
const light = { onPointerMove: moveLight, onPointerLeave: dropLight, onPointerCancel: dropLight };
const Glint = () => <i className="desk-glint" aria-hidden="true" />;

export interface HomeProps {
  sources: SourceItem[];
  targets: TargetBrief[];
  jump: Jump;
  /** 적던 글은 App 이 들고 있어 다른 화면에 다녀와도 남는다 */
  form: ResearchStart;
  update: Dispatch<SetStateAction<ResearchStart>>;
  /** images 는 이미지로 바로 등록하기 */
  start: (images?: boolean) => Promise<void>;
  busy: boolean;
  stop: () => void;
}

const stepNames = { research: '조사', match: '매칭', write: '작성', submit: '점검' } as const;
const tile = (index: number) => ({ '--c': 3, '--m': 6, '--i': index }) as CSSProperties;

/** 지원 현황 네 칸: 몇 곳을 어디까지, 언제까지, 얼마나 조사했고, 무엇을 가지고 있는지 */
function Telemetry({ sources, targets, jump }: Pick<HomeProps, 'sources' | 'targets' | 'jump'>) {
  const now = homeTelemetry(sources, targets);
  const { nearest } = now;
  const due = nearest && dueSignal(nearest);
  const unresearched = now.active - now.researched;
  return <section className="ei-scope desk-scope" aria-label="지원 현황 한눈에 보기">
    <div className="ei-bento">
      <button type="button" className="ei-card ei-kpi desk-tile" style={tile(0)}
        onClick={() => jump({ space: 'targets', targetId: null, targetStep: 'dashboard' })}>
        <span className="desk-tile-name">진행 중 지원서</span>
        <span className="desk-tile-main"><b className="ei-xl"><EiCountUp value={now.active} /><small>곳</small></b>
          {now.go + now.focus > 0 && <span className="desk-tile-pill">적극 지원 {now.go} · 전략 집중 {now.focus}</span>}</span>
        <span className="desk-flow">{guidedSteps.map(step =>
          <span key={step} data-on={now.steps[step] > 0}>{stepNames[step]} <b>{now.steps[step]}</b></span>)}</span>
      </button>
      {nearest && due ? <button type="button" className="ei-card ei-kpi desk-tile" style={tile(1)} onClick={() => jump(guidedSpot(nearest))}>
        <span className="desk-tile-name">가장 임박한 마감</span>
        <span className="desk-tile-main"><b className="desk-tile-company">{nearest.company || '회사 미정'}</b><EiBadge tone={due.tone}>{due.label}</EiBadge></span>
        <span className="desk-tile-note">{due.date} · {stageLabels[guidedStepOf(nearest)]}</span>
      </button> : <div className="ei-card ei-kpi desk-tile" style={tile(1)}>
        <span className="desk-tile-name">가장 임박한 마감</span>
        <span className="desk-tile-main"><b className="desk-tile-company">없어요</b></span>
        <span className="desk-tile-note">날짜가 적힌 마감이 생기면 여기에 보여요.</span>
      </div>}
      <div className="ei-card ei-kpi desk-tile" style={tile(2)}>
        <span className="desk-tile-name">기업조사 완료 현황</span>
        <span className="desk-tile-main">
          <EiRingGauge size={54} value={now.active ? now.researched / now.active * 100 : 0} centerText={`${now.researched}/${now.active}`}
            label={`진행 중 ${now.active}곳 가운데 ${now.researched}곳 기업조사 완료`} tone={now.active && !unresearched ? 'ok' : 'info'} />
          <span className="desk-tile-note">{!now.active ? '지원서를 만들면 조사부터 시작해요.'
            : !unresearched ? '모두 조사했어요.'
            : unresearched === now.unnamedUnresearched ? '회사 이름을 적으면 조사할 수 있어요.'
            : `조사할 곳이 ${unresearched - now.unnamedUnresearched}곳 남았어요.`}</span>
        </span>
      </div>
      <button type="button" className="ei-card ei-kpi desk-tile" style={tile(3)} onClick={() => jump({ space: 'sources', sourceId: null })}>
        <span className="desk-tile-name">내 경험 · 검증된 숫자</span>
        <span className="desk-tile-main"><b className="ei-xl"><EiCountUp value={now.experiences} /><small>건</small></b></span>
        <span className="desk-tile-note">{now.checked + now.unchecked > 0
          ? <>숫자 확인됨 <b>{now.checked}</b> · 확인 필요 <b>{now.unchecked}</b></> : '적어 둔 숫자가 아직 없어요.'}</span>
      </button>
    </div>
  </section>;
}

function ActiveStrip({ targets, jump }: { targets: TargetBrief[]; jump: Jump }) {
  return <section className="desk-active" aria-labelledby="desk-active-title">
    <header>
      <h2 id="desk-active-title">진행 중인 지원서 <span>{targets.length}</span></h2>
      {targets.length > 4 && <button type="button" className="desk-link" onClick={() => jump({ space: 'targets', targetId: null, targetStep: 'dashboard' })}>
        모두 보기<ArrowRight size={14} aria-hidden="true" /></button>}
    </header>
    <ul className="desk-strip">
      {targets.slice(0, 4).map(target => {
        const due = dueLabel(target);
        const step = guidedStepOf(target);
        const decision = decisionOf(target);
        const fit = requirementFit(target);
        return <li key={target.id}><button type="button" className="desk-card glass" onClick={() => jump(guidedSpot(target))} {...light}><Glint />
          <span className="desk-card-name"><strong>{target.company || '회사 미정'}</strong><small>{target.role || '직무 미정'}</small></span>
          <span className="desk-card-meta">
            <span className="desk-stage" data-step={step}>{stageLabels[step]}</span>
            {due && <EiBadge tone={dueSignal(target).tone}>{due.label}</EiBadge>}
            {decision && <EiBadge tone={decisionTones[decision]}>{decisionLabels[decision]}</EiBadge>}
          </span>
          {fit && <span className="desk-fit">요건 {fit.met}/{fit.total}<EiSegBar {...fit.bar} tone={fit.met === fit.total ? 'ok' : 'info'} /></span>}
        </button></li>;
      })}
    </ul>
  </section>;
}

export function Home({ sources, targets, jump, form, update, start, busy, stop }: HomeProps) {
  const { mode } = form;
  const active = activeTargets(targets);
  const saved = sources.filter(s => s.kind === 'experience').length;
  const next = nextAction(sources, targets);
  const [warning, warn] = useState('');
  const dock = useRef<HTMLElement>(null);
  const hero = useCardTilt(2.5);
  const fields = useRef<Partial<Record<StartField, HTMLInputElement | HTMLTextAreaElement | null>>>({});
  const locked = useRef(false);
  const approving = useApprovalWaiting('new_target') && busy;
  const patch = (values: Partial<ResearchStart>) => { warn(''); update(now => ({ ...now, ...values })); };

  const goDock = () => {
    dock.current?.scrollIntoView({ block: 'center' });
    (fields.current[mode === 'url' ? 'url' : mode === 'paste' ? 'postingText' : 'company'])?.focus({ preventScroll: true });
  };
  const begin = async (images = false) => {
    if (busy || locked.current) return;
    const plan = startPlan(form, images);
    if ('problem' in plan) {
      warn(plan.problem);
      fields.current[plan.field]?.focus();
      return;
    }
    locked.current = true;
    warn('');
    try { await start(images); }
    catch (e) { warn(e instanceof Error ? e.message : '지원서를 만들지 못했어요. 적은 내용은 그대로 있어요.'); }
    finally { locked.current = false; }
  };
  const field = (id: string, label: ReactNode, control: ReactNode, wide = false) =>
    <div className="desk-field" data-wide={wide}><label htmlFor={id}>{label}</label>{control}</div>;
  const optional = <small>선택</small>;
  const companyRole = <div className="desk-pair">
    {field('start-company', <>회사명 {mode === 'manual' ? <small>필수</small> : optional}</>,
      <input id="start-company" autoComplete="off" ref={el => { fields.current.company = el; }} value={form.company}
        placeholder={mode === 'manual' ? '지원할 회사' : '비워 두면 공고에서 읽어요'}
        onChange={e => patch({ company: e.target.value })} />)}
    {field('start-role', <>지원 직무 {optional}</>,
      <input id="start-role" autoComplete="off" value={form.role} placeholder={mode === 'manual' ? '예: 백엔드 개발' : '비워 두면 공고에서 읽어요'}
        onChange={e => patch({ role: e.target.value })} />)}
  </div>;

  return <div className="home-desk">
    <div className="desk-space">
      {(targets.length > 0 || sources.length > 0) && <Telemetry sources={sources} targets={targets} jump={jump} />}

      <section className="desk-now glass ei-tilt" ref={hero} aria-labelledby="desk-now-title" data-next={next.key} {...light}><Glint />
        <div>
          <p className="desk-eyebrow">지금 할 일</p>
          <h1 id="desk-now-title">{next.title}</h1>
          <p>{next.body}</p>
        </div>
        <div className="desk-now-actions">
          <button type="button" className="desk-primary" onClick={() => next.where ? jump(next.key === 'research' ? { ...next.where, startResearch: true } : next.where) : goDock()}>
            {next.cta}<ArrowRight size={17} aria-hidden="true" /></button>
          {next.key === 'sources' && <button type="button" className="desk-link" onClick={goDock}>바로 새 공고 등록</button>}
        </div>
      </section>

      {active.length > 0 && <ActiveStrip targets={active} jump={jump} />}

      <section className="desk-dock glass" ref={dock} aria-labelledby="desk-dock-title" data-busy={busy} {...light}
        onKeyDown={e => { if (isSubmitKey(e)) { e.preventDefault(); void begin(); } }}>
        <Glint /><i className="desk-halo" aria-hidden="true" />
        <header>
          <h2 id="desk-dock-title">새 지원서 시작 <span>1단계 기업조사부터</span></h2>
          <div role="group" aria-label="시작 방법" className="desk-modes"
            style={{ '--mode-idx': startModes.findIndex(([key]) => key === mode) } as CSSProperties}>
            {startModes.map(([key, label]) => {
              const Icon = modeIcons[key];
              return <button type="button" key={key} aria-pressed={mode === key} disabled={busy}
                onClick={() => { if (mode !== key) patch({ mode: key as StartMode }); }}>
                <Icon size={15} aria-hidden="true" />{label}</button>;
            })}
          </div>
        </header>
        <fieldset className="desk-fields" disabled={busy}>
          {mode === 'url' && field('start-url', '채용 공고 링크',
            <input id="start-url" inputMode="url" autoComplete="off" ref={el => { fields.current.url = el; }} value={form.url}
              placeholder="https://" onChange={e => patch({ url: e.target.value })} />, true)}
          {mode === 'paste' && field('start-posting', '채용 공고 본문',
            <textarea id="start-posting" rows={5} ref={el => { fields.current.postingText = el; }} value={form.postingText}
              placeholder="공고 글을 통째로 붙여 넣어 주세요. 회사와 직무, 문항은 여기서 읽어요."
              onChange={e => patch({ postingText: e.target.value })} />, true)}
          {mode !== 'manual' && <p className="desk-more">
            {mode === 'url' ? '링크에 빠진 글이나 이미지는 읽은 뒤에 더할 수 있어요.' : '이미지로 된 내용은 다음 창에서 더할 수 있어요.'}
            <button type="button" className="desk-link" onClick={() => void begin(true)}>
              <ImagePlus size={15} aria-hidden="true" />이미지로 바로 등록</button>
          </p>}
          {companyRole}
          {mode === 'manual' && <>
            <div className="desk-level" role="group" aria-label="지원 구분" data-on={!!form.level}
              style={{ '--level-idx': form.level === 'experienced' ? 1 : 0 } as CSSProperties}>
              {(['entry', 'experienced'] as const).map(value => <button type="button" key={value} aria-pressed={form.level === value}
                onClick={() => patch({ level: form.level === value ? '' : value })}>{value === 'entry' ? '신입' : '경력'}</button>)}
            </div>
            {field('start-questions', <>자소서 문항 <small>선택 · 한 줄에 하나</small></>,
              <textarea id="start-questions" rows={2} value={form.questions} placeholder="지원 동기를 적어 주세요. (700자)"
                onChange={e => patch({ questions: e.target.value })} />, true)}
          </>}
          <details className="desk-notes">
            <summary><ChevronDown size={15} aria-hidden="true" />이미 조사한 기업 메모가 있다면 바로 넣기 (선택)
              {form.notes.trim() && <em>적어 둠</em>}</summary>
            <textarea id="start-notes" aria-label="이미 조사한 기업 메모" rows={5} maxLength={NOTES_MAX} value={form.notes}
              placeholder="기사, 현직자 이야기, 회사의 고민처럼 직접 알아본 것을 적어 주세요. 기업조사와 매칭에 함께 써요."
              onChange={e => patch({ notes: e.target.value })} />
          </details>
        </fieldset>
        <footer>
          <div className="desk-state" role="status">
            {busy ? <>{approving ? '승인 창에서 보낼 내용을 확인해 주세요.' : <><Activity variant="icon" label="" /> {mode === 'manual' ? '지원서를 만들고 있어요.' : '공고 확인 창에서 직무와 내용을 확인해 주세요.'}</>}
              <button type="button" className="desk-link" onClick={stop}><X size={14} aria-hidden="true" />중단하기</button></>
              : form.style ? <>참고 서재에서 고른 <b title={form.style.name}>{form.style.name}</b>
                <button type="button" className="desk-link" onClick={() => patch({ style: undefined })}>해제</button></>
              : mode === 'manual' ? '누르면 1단계로 이동해 자료 수집부터 AI 기업조사까지 바로 시작해요.'
              : '직무와 요건을 확인한 뒤 저장만 하거나 기업조사까지 시작할 수 있어요.'}
          </div>
          <ScopedAiPicker scopeKey="new_target" disabled={busy} />
          <button type="button" className="desk-primary" disabled={busy} aria-busy={busy && !approving} aria-keyshortcuts="Meta+Enter Control+Enter" onClick={() => void begin()}>
            {!busy ? <>{mode === 'manual' ? '1단계 AI 기업조사 시작하기' : '공고 확인하고 직무 고르기'}<ArrowRight size={17} aria-hidden="true" /></>
              : approving ? '승인을 기다려요' : <Activity variant="button" label={mode === 'manual' ? '지원서 만드는 중' : '공고 확인 중'} />}<kbd aria-hidden="true">{submitKey}</kbd>
          </button>
          {warning && <p role="alert">{warning}</p>}
        </footer>
      </section>

      <footer className="desk-foot">
        <p>저장한 경험 <b>{saved}</b>건</p>
        <button type="button" className="desk-link" onClick={() => jump({ space: 'sources', sourceId: null })}>
          <Layers3 size={15} aria-hidden="true" />내 자료 정리</button>
        <button type="button" className="desk-link" onClick={() => jump({ space: 'style' })}>
          <BookOpen size={15} aria-hidden="true" />참고 서재 (합격 스타일 · 비밀번호 다운로드)</button>
      </footer>
    </div>
  </div>;
}
