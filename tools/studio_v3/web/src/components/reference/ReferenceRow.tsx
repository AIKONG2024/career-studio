import { Activity } from '../motion/Activity';
import { useEffect, useId, useRef, useState } from 'react';
import { ArrowRight, BookOpen, ChevronDown, RefreshCw, SlidersHorizontal, Sparkles, X } from 'lucide-react';
import type { ApplicationLevel, SourceItem } from '../../types';
import type { CoverPlanData } from '../../types_decisions';
import { ReferencePicker, type ReferenceDetail } from './ReferencePicker';
import { loadReferences, readReference, rereadReference, rateReference } from './referenceApi';
import { ReadingPair } from './ReadingPair';
import type { MyPage } from './pairPages';
import './ReferenceRow.css';

interface ReferenceRowProps {
  question: string;
  role: string;
  level?: ApplicationLevel;
  limit?: number;
  countRule?: string;
  choice: string;
  sources: SourceItem[];
  lead: string;
  focus: string;
  disabled: boolean;
  pending: boolean;
  opening: string;
  hasPlan: boolean;
  hasDraft: boolean;
  pages: MyPage[];
  previous: CoverPlanData | null;
  needsPlanReview: boolean;
  save: (choice: string) => Promise<void>;
  onConfirm: (plan: CoverPlanData, opening: string) => Promise<void>;
  onRequestDraft: () => void;
}

const failed = (e: unknown) => e instanceof Error && e.message && !/^(?:\{|HTTP)/.test(e.message)
  ? e.message : '저장하지 못했어요. 잠시 후 다시 시도해 주세요.';

function ReviewPlan({ sources, lead, focus, question, detail, opening, previous, needsPlanReview, onClose, onConfirm, disabled }:
  Pick<ReferenceRowProps, 'sources'|'lead'|'focus'|'question'|'onConfirm'|'disabled'|'previous'|'opening'|'needsPlanReview'> &
  {detail: ReferenceDetail; onClose: () => void}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  const [start, setStart] = useState(opening);
  const [selected, setSelected] = useState(lead || previous?.scene_source_id || (sources.length === 1 ? sources[0].id : ''));
  const source = sources.find(s => s.id === selected);
  const [claim, setClaim] = useState(previous ? previous.claim || '' : focus);
  const [scenes, setScenes] = useState<Record<string,string>>(() => ({
    [selected]: previous?.scene && previous.scene !== source?.title ? previous.scene : '',
  }));
  const scene = scenes[selected] || '';
  const reviewedScene = scene.trim() || source?.title?.trim() || '';
  const [link, setLink] = useState(previous?.link || '');
  const [omit, setOmit] = useState(previous?.leave_out || '');
  const [answers, setAnswers] = useState(previous?.ask_answers || []);
  const sending = useRef(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const d = dialog.current!;
    const restore = document.activeElement;
    d.showModal();
    return () => {
      d.close();
      if (restore instanceof HTMLElement && restore.isConnected) restore.focus({preventScroll:true});
    };
  }, []);

  return <dialog ref={dialog} className="review-plan" aria-labelledby={title}
    onCancel={e => {e.preventDefault(); if (!sending.current) onClose();}}>
    <form onSubmit={e => {
      e.preventDefault();
      if (!source || !reviewedScene || sending.current || disabled || (lead && lead !== selected)) return;
      setError('');
      setSubmitting(true);
      sending.current = true;
      const plan: CoverPlanData = { ...previous, ...(previous?.ask_answers ? {ask_answers:answers} : {}), claim: claim.trim(), scene:reviewedScene, scene_source_id:source.id,
        scene_source_title:source.title, link:link.trim(), leave_out:omit.trim(), ask_me:previous?.ask_me || '' };
      void onConfirm(plan, start).then(onClose, err => {
        sending.current = false;
        setSubmitting(false);
        setError(failed(err));
      });
    }}>
      <header><h2 id={title}>이 글처럼 쓰기</h2>
        <button type="button" className="icon-btn" onClick={onClose} disabled={submitting} aria-label="계획 확인 닫기"><X size={18}/></button>
      </header>
      <div className="review-plan-body" tabIndex={0} role="region" aria-label="쓰기 전 계획">
        <fieldset disabled={submitting}>
        <p className="review-question">{question}</p>
        {previous && <p className="review-hint">{needsPlanReview
          ? '문항이나 경험이 바뀌었어요. 이전 계획과 답을 살펴보고 이번 글에 쓸 내용만 남겨 주세요.'
          : '저장해 둔 계획이에요. 지금 고른 글과 경험에 맞게 바꿀 수 있어요.'}</p>}
        <ol className="review-steps">
          {!!detail.openings?.length && <li><select aria-label="첫머리 선택" className="review-opening"
            value={start} onChange={e=>setStart(e.target.value)}>
            <option value="">{detail.shape.steps[0] && !detail.shape.steps[0].includes('뚜렷하지 않음')
              ? detail.shape.steps[0] + ' · 참고 글' : '첫머리 직접 고르기 · 선택 사항'}</option>
            {detail.openings.map(o=><option key={o.value} value={o.value}>{o.label}</option>)}
          </select></li>}
          {detail.shape.steps.slice(detail.openings?.length ? 1 : 0).filter(s=>!s.includes('뚜렷하지 않음')).map((step,i)=>
            <li key={i}>{(!!detail.openings?.length || i>0) && <ArrowRight size={13} aria-hidden="true"/>}{step}</li>)}
        </ol>
        <label>중심에 둘 경험
          <select className="select" value={selected} disabled={Boolean(lead) || sources.length === 1}
            onChange={e => setSelected(e.target.value)}>
            <option value="">경험을 골라 주세요</option>
            {sources.map(s => <option key={s.id} value={s.id}>{s.title || '제목 없는 경험'}</option>)}
          </select>
        </label>
        <label>특히 보여 줄 장면 {source?.title?.trim() && <span>선택</span>}
          <textarea rows={2} className="textarea" required={!source?.title?.trim()} disabled={!selected}
            value={scene} onChange={e=>setScenes({...scenes, [selected]:e.target.value})}
            placeholder={source?.title?.trim() ? '비워 두면 위 경험 전체를 참고해요.' : '내가 무엇을 했는지 한 장면을 적어 주세요.'}/>
        </label>
        <label>이 경험으로 할 말 <span>선택</span>
          <input className="input" value={claim} onChange={e=>setClaim(e.target.value)}
            placeholder="예) 서로 다른 기준을 맞출 때 먼저 한 일"/>
        </label>
        {answers.length > 0 && <details open={needsPlanReview || undefined}>
          <summary>저장한 내 답 {answers.length}개</summary>
          {answers.map((q,i)=><label key={i}>{q.question}
            <textarea className="textarea" rows={2} value={q.answer} onChange={e=>{
              const answer = e.target.value;
              setAnswers(old => old.map((a,n)=> n === i ? {...a, answer} : a));
            }}/>
          </label>)}
        </details>}
        <details open={(needsPlanReview && !!(link || omit)) || undefined}><summary>직무와 이어지는 점과 뺄 내용</summary>
          <label>직무와 이어지는 점<input className="input" value={link} onChange={e=>setLink(e.target.value)}/></label>
          <label>뺄 내용<input className="input" value={omit} onChange={e=>setOmit(e.target.value)}/></label>
        </details>
        <p className="review-hint">다음 화면에서 {detail.company} 참고 답변 원문과 내 경험을 확인한 뒤 AI에 보낼 수 있어요.</p>
        </fieldset>
      </div>
      {error && <p className="review-error" role="alert">{error}</p>}
      <footer>
        <button className="btn" type="button" disabled={submitting} onClick={onClose}>취소</button>
        <button className="btn review-submit" type="submit" disabled={disabled || submitting || !source || !reviewedScene || !!(lead && lead !== selected)}>
          {submitting ? <Activity variant="button" label="계획 저장 중" /> : '저장하고 보낼 내용 확인'}
        </button>
      </footer>
    </form>
  </dialog>;
}

export function ReferenceRow(props: ReferenceRowProps) {
  const {choice, disabled, sources, question, role, hasPlan, pending, needsPlanReview} = props;
  const [detail, setDetail] = useState<ReferenceDetail>();
  const [unavailable, setUnavailable] = useState('');
  const [open, setOpen] = useState<'browse'|'read'|'plan'|'pair'>();
  const [failure, setFailure] = useState('');
  const [saving, setSaving] = useState(false);
  const lock = useRef(false);
  const selected = detail && detail.choice === choice ? detail : undefined;

  useEffect(() => {
    setUnavailable('');
    if (!choice) { setDetail(undefined); return; }
    const ctl = new AbortController();
    void rereadReference(choice, ctl.signal).then(d => {
      if (!ctl.signal.aborted) setDetail(d);
    }).catch(() => {
      if (!ctl.signal.aborted) {
        setDetail(undefined);
        setUnavailable('참고 글을 열 수 없어요. 다른 글을 고르거나 선택을 해제해 주세요.');
      }
    });
    return () => ctl.abort();
  }, [choice]);

  const change = async (next?: ReferenceDetail) => {
    if (disabled || lock.current) return;
    lock.current = true;
    setSaving(true);
    setFailure('');
    try {
      await props.save(next?.choice || '');
      setDetail(next);
      setOpen(undefined);
    } catch (e) {
      setFailure(failed(e));
    } finally {
      lock.current = false;
      setSaving(false);
    }
  };
  const show = (tab: 'browse'|'read'|'plan'|'pair') => { setFailure(''); setOpen(tab); };
  const sceneId = props.previous?.scene_source_id;
  // 옛 장면을 다른 경험에 붙이지 않는다. 같은 경험이면 문항과 답을 여기서 바로 다시 검토한다.
  const sameSource = Boolean(sceneId && (!props.lead || props.lead === sceneId) && sources.some(s=>s.id === sceneId));
  const ready = Boolean(question && sources.length && !pending && (!needsPlanReview || sameSource));
  const reviewed = hasPlan && !needsPlanReview;
  const write = () => {
    if (!selected || !ready || disabled || saving) return;
    if (!reviewed) { show('plan'); return; }
    setOpen(undefined);
    props.onRequestDraft();
  };
  const again = props.hasDraft || props.pages.some(p=>p.name === '내 글' && p.text.trim());
  const writeText = again ? '이 글처럼 다시 쓰기' : '이 글처럼 쓰기';
  const selectedName = selected && [selected.company, selected.role || selected.role_group].filter(Boolean).join(' · ');
  const menu = useRef<HTMLDetailsElement>(null);
  useEffect(()=>{
    if (!choice) return;
    const outside = (e: PointerEvent)=>{
      if (menu.current?.open && !menu.current.contains(e.target as Node)) menu.current.open=false;
    };
    document.addEventListener('pointerdown', outside);
    return ()=>document.removeEventListener('pointerdown', outside);
  },[choice]);
  const settings = (tab?:'browse'|'plan') => {
    if (menu.current) {
      menu.current.open=false;
      menu.current.querySelector('summary')?.focus({preventScroll:true});
    }
    if (tab) show(tab);
    else void change();
  };
  return <div className={'example-line' + (choice ? ' is-chosen' : '')}>
    <div className="example-actions">
      <button className="example-lead" type="button" aria-haspopup="dialog"
        disabled={saving || disabled} onClick={()=>show(selected ? 'read' : 'browse')}>
        <span className="example-spine" aria-hidden="true"><i/><i/><i/></span>
        <span className="example-lead-copy">
          <small>{selected ? '참고 합격 글' : '합격 글 스타일'}</small>
          <strong title={selectedName || undefined}>{saving ? <Activity variant="button" label="선택을 저장하는 중" /> : selectedName ||
            (choice && !unavailable ? <Activity variant="button" label="고른 글을 여는 중" /> : '참고 글 고르기')}</strong>
        </span>
      </button>
      {choice && <details ref={menu} className="example-options" onBlur={e=>{
        if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget as Node)) e.currentTarget.open=false;
      }} onKeyDown={e=>{
        if (e.key === 'Escape') { e.currentTarget.open=false; e.currentTarget.querySelector('summary')?.focus(); }
      }}>
        <summary aria-label="참고 글 설정" title="참고 글 설정"><span>설정</span><ChevronDown size={15} aria-hidden="true"/></summary>
        <div>
          <button type="button" onClick={()=>settings('browse')} disabled={disabled || saving}>
            <RefreshCw size={14} aria-hidden="true"/> 다른 글 고르기</button>
          {ready && selected && <button type="button" onClick={()=>settings('plan')} disabled={disabled || saving}>
            <SlidersHorizontal size={14} aria-hidden="true"/> 첫머리와 계획</button>}
          <button type="button" onClick={()=>settings()} disabled={disabled || saving}>
            <X size={14} aria-hidden="true"/> 선택 해제</button>
        </div>
      </details>}
      {selected && props.pages.length>0 &&
        <button type="button" aria-haspopup="dialog" className="example-compare" onClick={()=>show('pair')}>
          <BookOpen size={15} aria-hidden="true"/>나란히 읽기
        </button>}
      {selected && ready && <button type="button" className="example-write" aria-haspopup="dialog"
        disabled={disabled || saving} onClick={write}>
        <Sparkles size={16} aria-hidden="true" /> {writeText}
      </button>}
      {!choice && <button className="example-pick" type="button" aria-haspopup="dialog"
        disabled={disabled||saving} onClick={()=>show('browse')}>서재 열기 <ArrowRight size={15} aria-hidden="true"/></button>}
    </div>
    {selected && !ready && <span className="example-note">{pending ? '도착한 계획을 먼저 확인해 주세요.' :
      !question ? '문항을 입력해 주세요.' : !sources.length ? '경험을 고르면 이 글의 문체로 쓸 수 있어요.' :
      '내 계획에서 바뀐 경험을 확인해 주세요.'}</span>}
    {unavailable && <span role="alert">{unavailable}</span>}
    {failure && !open && <span role="alert">{failure}</span>}
    {(open==='browse' || open==='read') && <ReferencePicker
      question={question} compareQuestion={question} role={role} selectedKey={choice} limit={props.limit} countRule={props.countRule}
      initialDetail={open==='read' ? selected : undefined} saving={saving || disabled} saveError={failure}
      loadList={loadReferences} loadDetail={readReference} rateReference={rateReference}
      onSelect={v => void change(v)} onClose={()=>{if (!lock.current) { setOpen(undefined); setFailure(''); }}}/>}
    {open==='pair' && selected && props.pages.length>0 &&
      <ReadingPair detail={selected} onWrite={ready && !disabled && !saving ? write : undefined}
        writeText={writeText} pages={props.pages} question={question} level={props.level} close={()=>setOpen(undefined)}/>}
    {open==='plan' && selected &&
      <ReviewPlan {...props} detail={selected} onClose={()=>setOpen(undefined)}/>}
  </div>;
}
