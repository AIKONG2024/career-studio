import { Activity } from '../motion/Activity';
import { useDeferredValue, useEffect, useId, useImperativeHandle, useMemo, useRef, useState, type Ref } from 'react';
import { ArrowRight, ChevronRight, CircleDot, FilePlus2, Layers, Search, Star, X } from 'lucide-react';
import type { OutputItem, SourceItem, TargetItem } from '../../types';
import { buildSourceEvidence } from '../evidence/evidenceMatch';
import { rankCandidates, asksMultiple, type Candidate } from './rank';
import { choiceAdvice, choiceFrom, chooseLead, experienceUse, levelHint, needsFocusReview, onlyResultRecorded, toggleSource, type Choice, type Mode } from './choice';
import { questionSignals } from '../../utils/companyPoints';
import './FocusPanel.css';

type Props = {
  mode:Mode;
  inlineSelection?:boolean;
  openEditor?:Ref<() => void>;
  output:OutputItem;
  target:TargetItem;
  ids:string[];
  sources:SourceItem[];
  question:string;
  locked:boolean;
  save:(data:Choice, version:string, targetVersion:string)=>Promise<void>;
  openSource?:(id?:string)=>void;
};

const fold = (s:string) => s.normalize('NFC').trim().toLowerCase();
const label = (s?:SourceItem) => s?.title?.trim() || s?.org?.trim() || '제목 없는 경험';

function SourceNote({source,item}:{source:SourceItem;item?:Candidate}) {
  const [open,toggle] = useState(false);
  const evidence=useMemo(()=>buildSourceEvidence(source),[source]);
  const visible=evidence.quotes;
  const first=visible.find(q=>q.label==='행동') || visible[0];
  const quote=item?.excerpt || first?.text || '';
  return <>
    {quote && !open && <p className="fc-excerpt">{quote}</p>}
    {item && <p className="fc-reason">{item.reason}</p>}
    {visible.length>0 && <button type="button" className="fc-link" aria-expanded={open}
      onClick={()=>toggle(o=>!o)}>{open?'접기':'기록 대조'}<ChevronRight size={13}/></button>}
    {open && <div className="fc-facts">{visible.map(q=><p key={q.label}><b>{q.label}</b>{q.text}</p>)}
      {evidence.hasHiddenNumbers && <small>확인 전이나 공개를 제한한 수치는 가렸어요.</small>}</div>}
    {source.kind==='experience' && !first && <p className="fc-muted">직접 한 일이 기록에 있나요? 빈칸은 대화에서 확인할 수 있어요.</p>}
  </>;
}

interface EditProps extends Props {
  seed:Choice;
  used:Map<string,number[]>;
  close:()=>void;
}
function FocusEditor({mode,output,seed,target,used,question,sources,close,save,openSource}:EditProps) {
  const [draft,setDraft] = useState(seed);
  const [query,setQuery] = useState('');
  const [chosenOnly,setChosenOnly] = useState(false);
  const [busy,setBusy] = useState(false);
  const [problem,setProblem] = useState('');
  const [beforeTrim,setBeforeTrim] = useState<Choice>();
  const ticket = useRef({version:output.updated_at, target:target.updated_at});
  const scope = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const lock = useRef(false);
  const focusSize=Array.from(draft.focus_line.normalize('NFC').trim()).length;
  const focus=useDeferredValue(focusSize>120?'':draft.focus_line);
  const search=useDeferredValue(fold(query));
  const cover=mode==='cover';
  const multiple=cover && asksMultiple(question);
  const signals=useMemo(()=>cover?questionSignals(question):[],[cover,question]);
  const advice=choiceAdvice(draft,mode,multiple,used,target.application_level,signals);
  const selectable=useMemo(()=>sources.filter(s=>s.kind!=='credential'),[sources]);
  const byId=useMemo(()=>new Map(selectable.map(s=>[s.id,s])),[selectable]);
  const ranked=useMemo(()=>rankCandidates(selectable,{
    level:target.application_level || '', role:target.role, posting:target.posting_text, question,
    focus, usedIds:[...used.keys()]
  }),[selectable,focus,question,target.application_level,target.role,target.posting_text,used]);
  // 현재 대표를 바꿔도 목록의 위치와 키보드 초점을 유지한다.
  const order=useMemo(()=>[...new Set([...ranked.map(x=>x.id),...seed.source_ids,
    ...target.linked_source_ids,...selectable.map(s=>s.id)])],[ranked,seed.source_ids,target.linked_source_ids,selectable]);
  const filtered=order.filter(id=>{
    const s=byId.get(id);
    return !!s && (!chosenOnly || draft.source_ids.includes(id)) && (!search ||
      [s.title,s.org,...s.tags,...Object.values(s.blocks)].some(v=>typeof v==='string' && fold(v).includes(search)));
  });
  const [size,setSize]=useState(16);
  useEffect(()=>setSize(16),[chosenOnly,search]);
  useEffect(()=>{
    const el=dialog.current!;
    el.showModal();
    return ()=>{el.close();};
  },[]);
  const apply=async()=>{
    if(lock.current || focusSize>120) return;
    lock.current=true;
    setBusy(true); setProblem('');
    try {
      await save({...draft,focus_line:draft.focus_line.normalize('NFC').trim()},ticket.current.version,ticket.current.target);
      close();
    } catch (e) { setProblem(e instanceof Error?e.message:'경험 선택을 저장하지 못했어요. 다시 시도해 주세요.'); }
    finally { lock.current=false;setBusy(false); }
  };
  const change=(c:Choice)=>{setBeforeTrim(undefined);setDraft(c);};
  const lead=byId.get(draft.lead_source_id);
  const checkDirection=needsFocusReview(seed,draft);
  const isNew=draft.source_ids.some(id => !target.linked_source_ids.includes(id));
  return <dialog className="fc-dialog" ref={dialog} aria-labelledby={scope+'-title'}
    onCancel={e=>{e.preventDefault();if(!lock.current)close();}}>
    <header>
      <div><h2 id={scope+'-title'}>{cover?'이 문항에서 보여 줄 일':'이력서에 실을 경험'}</h2>
        <p>{levelHint(mode,target.application_level)}</p></div>
      <button type="button" className="fc-icon" aria-label="선택 취소하고 닫기" disabled={busy} onClick={close}><X size={19}/></button>
    </header>
    <div className="fc-frame">
      <div className="fc-intent">
        <label htmlFor={scope+'-focus'}>보여 주고 싶은 점 <small>선택</small></label>
        <input id={scope+'-focus'} className="input" value={draft.focus_line} disabled={busy}
          aria-describedby={scope+'-help'} aria-invalid={focusSize>120}
          placeholder={target.application_level==='experienced'?'예) 반복되던 오류를 찾아 작업 방식을 바꾼 과정':'예) 막힌 이유를 직접 확인한 과정'}
          onChange={e=>setDraft({...draft, focus_line:e.target.value})}/>
        <small id={scope+'-help'} aria-live="polite">{focusSize>120
          ? <span className="fc-error">보여 주고 싶은 점을 한 줄로 적어 주세요. 최대 120자에서 {focusSize-120}자 넘었어요.</span>
          : '고르는 기준으로만 써요. 이 내용만으로 사실을 추가하지 않아요.'}</small>
      </div>
      <div className="fc-tools">
        <label><Search size={15}/><input type="search" aria-label="경험 검색" placeholder="경험 검색" value={query} onChange={e=>setQuery(e.target.value)}/></label>
        <button className="fc-filter" type="button" aria-pressed={chosenOnly} onClick={()=>setChosenOnly(v=>!v)}>선택한 경험 {draft.source_ids.length}</button>
      </div>
      <section className="fc-results" aria-label="경험 목록">
        {filtered.slice(0,size).map(id=>{
          const s=byId.get(id)!;
          const primary=id===draft.lead_source_id;
          const included=draft.source_ids.includes(id);
          const item=ranked.find(x=>x.id===id);
          return <article className={'fc-row'+(included?' included':'')} key={id}>
            <div className="fc-pick">
              <label><input type="checkbox" checked={included} disabled={busy} onChange={()=>change(toggleSource(draft,id,s.kind==='experience'))}/>
                <span>{label(s)}</span></label>
              {s.kind==='experience' && <button type="button" aria-pressed={primary} className="fc-lead" disabled={busy}
                aria-label={label(s)+(primary?' 대표 해제':' 대표로 선택')} onClick={()=>change(chooseLead(draft,primary?'':id))}>
                <Star size={14} fill={primary?'currentColor':'none'}/>{primary?'대표':'대표로'}</button>}
            </div>
            <div className="fc-context">
              {(s.org || s.period || used.has(id)) && <small>{[s.org,s.period,used.get(id)?.map(n=>n+'번 문항').join(' · ')].filter(Boolean).join('  ·  ')}</small>}
              <SourceNote source={s} item={item}/>
            </div>
          </article>;
        })}
        {filtered.length>size && <button type="button" className="btn" onClick={()=>setSize(n=>n+24)}>경험 더 보기</button>}
        {!filtered.length && <div className="fc-empty"><p>{chosenOnly?'조건에 맞는 선택이 없어요.':'맞는 경험이 없어요.'}</p>
          {(chosenOnly||query) && <button className="fc-link" type="button" onClick={()=>{setQuery('');setChosenOnly(false);}}>전체 보기</button>}
          {openSource && <button className="fc-link" type="button" disabled={busy}
            onClick={()=>{close();openSource();}}>내 경험으로 이동</button>}</div>}
      </section>
    </div>
    <footer>
      {problem && <p role="alert" className="fc-error">{problem}</p>}
      {checkDirection ? <p className="fc-advice" role="status">
        대표 경험이 바뀌었어요. 보여 주고 싶은 점도 그대로 맞나요?
        {' '}<button className="fc-link" type="button" disabled={busy} onClick={()=>{
          const field = document.getElementById(scope+'-focus');
          if (field instanceof HTMLInputElement) { field.focus(); field.select(); }
        }}>방향 살펴보기</button>
      </p> : advice && <p className="fc-advice">{advice}</p>}
      {isNew && <p>{cover ? '이 문항에서만 써요. 이력서나 다른 문항에 자동으로 넣지 않아요.' :
        '새로 고른 경험은 이 지원서에도 연결해요. 다른 서류의 글은 그대로 둬요.'}</p>}
      <div className="fc-foot-line">
        <div className="fc-current">{lead ? <><Star size={14} fill="currentColor"/><span>{label(lead)}</span></> :
          <span>{draft.source_ids.length?'대표 경험을 고를 수 있어요':'선택한 경험 없음'}</span>}</div>
        {cover && lead && draft.source_ids.length>1 && !multiple && signals.length<2 && <button type="button" className="fc-link" disabled={busy}
          onClick={()=>{setBeforeTrim(draft);setDraft(chooseLead(draft,lead.id,true));}}>대표만 남기기</button>}
        {beforeTrim && <button type="button" className="fc-link" disabled={busy}
          onClick={()=>{change({...beforeTrim,focus_line:draft.focus_line});}}>선택 복구</button>}
        <button className="btn" type="button" disabled={busy} onClick={close}>취소</button>
        <button className="btn accent" type="button" disabled={busy || focusSize>120} aria-busy={busy} onClick={apply}>{busy?<Activity variant="button" label="선택 저장 중" />:draft.source_ids.length?'선택 적용':'선택 없이 저장'}</button>
      </div>
    </footer>
  </dialog>;
}

export function FocusPanel(props:Props) {
  const {mode,output,target,ids,sources,question,locked,save,openSource}=props;
  const [edit,setEdit]=useState<Choice>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [prior,setPrior]=useState<Choice>();
  const lock=useRef(false);
  const current=choiceFrom(output,sources,ids);
  const used=useMemo(()=>experienceUse(target,output),[target,output]);
  const typed=useDeferredValue(question);
  const cover=mode==='cover';
  const n=current.source_ids.length;
  const fromReference=cover && Boolean(output.content?.reference_pick);
  const suggested=useMemo(()=>{
    if(fromReference || n || !sources.length || (cover && !typed.trim() && !current.focus_line)) return undefined;
    return rankCandidates(sources.filter(s => s.kind === 'experience'),{role:target.role,posting:target.posting_text,question:typed,
      focus:current.focus_line,level:target.application_level||'',usedIds:[...used.keys()]})[0];
  },[fromReference,n,cover,typed,sources,target,used,current.focus_line]);
  const candidate=suggested && sources.find(s=>s.id===suggested.id);
  const id=current.lead_source_id || current.source_ids[0];
  const first=sources.find(s=>s.id===id);
  const many=cover && asksMultiple(typed);
  const count=cover && n>1 && !current.lead_source_id;
  const hasSources=sources.some(s=>s.kind!=='credential');
  const signals=useMemo(()=>cover?questionSignals(typed):[],[cover,typed]);
  const advice=choiceAdvice(current,mode,many,used,target.application_level,signals);
  const plan=cover && output.content?.cover_plan?.scene_source_id;
  const askRole = n === 1 && !advice && onlyResultRecorded(first) && (
    cover ? !output.content?.cover_plan && !String(output.content?.text || '').trim()
          : !output.content?.bullets_by_source?.[id]?.length
  );
  const stale=plan && (!ids.includes(plan) || (current.lead_source_id && current.lead_source_id!==plan));
  const open=()=>{setError('');setEdit(current);};
  const apply=async(next:Choice,restore=false)=>{
    if (lock.current) return;
    lock.current=true; setBusy(true); setError('');
    try {
      await save(next,output.updated_at,target.updated_at);
      setPrior(restore?undefined:current);
    } catch (e) { setError(e instanceof Error?e.message:'경험을 저장하지 못했어요.'); }
    finally {lock.current=false;setBusy(false);}
  };
  const disabled=busy || locked;
  useImperativeHandle(props.openEditor, () => () => {
    if (disabled || lock.current) return;
    if (hasSources) open();
    else openSource?.();
  });
  if (props.inlineSelection && fromReference && hasSources) {
    return <div className="fc-inline-picker">
      <button type="button" className="fc-link" disabled={disabled} onClick={open}>
        모든 경험 검색·방향 설정 <ChevronRight size={14}/></button>
      {current.focus_line && <p className="fc-line">{current.focus_line}</p>}
      {edit && <FocusEditor {...props} seed={edit} close={()=>{setEdit(undefined);setPrior(undefined);}} used={used}/>}
      {error && <p role="alert">{error}</p>}
    </div>;
  }
  const canTrim=Boolean(cover && n>=2 && current.lead_source_id && !many && signals.length<2);
  return <section className={'fc-panel'+(n?' has-choice':'')} aria-label="글의 방향">
    <div className="fc-question">
      <div className="fc-core">
        {n?<CircleDot size={16}/>:<Layers size={16}/>}
        {n>0 && first ? <button type="button" className="fc-key" onClick={open} disabled={disabled}>
          <small>{current.lead_source_id?'대표 경험':n===1?'선택한 경험':'경험 '+n+'개'}</small>
          <strong>{n>1 && !current.lead_source_id?'어느 경험을 앞세울까요?':label(first)}</strong>
          {current.lead_source_id && n>1 && <small>외 {n-1}개</small>}
        </button> : <strong>{!hasSources?'먼저 경험을 남겨 보세요':candidate?'이 경험은 어떠세요?':cover?'이 문항에 쓸 경험':'먼저 보여 줄 경험'}</strong>}
      </div>
      {hasSources && <button className="fc-link fc-edit" type="button" disabled={disabled} onClick={open}>
        {props.inlineSelection ? '경험 검색·방향 설정' : n ? '경험·방향 변경' : candidate?'다른 경험':'경험 고르기'}<ChevronRight size={14}/></button>}
    </div>
    {current.focus_line && <p className="fc-line">{current.focus_line}</p>}
    {!n && candidate && suggested && <div className="fc-suggest">
      <b>{label(candidate)}</b>
      <p>{suggested.excerpt}</p>
      <div><span>{suggested.reason}</span><button type="button" className="btn sm" disabled={disabled}
        onClick={()=>void apply(chooseLead(current,candidate.id))}>이 경험 선택<ArrowRight size={14}/></button></div>
    </div>}
    {stale ? <p className="fc-advice" role="status">지금 고른 경험과 달라서 이전 계획은 AI에게 보내지 않아요. 계획을 다시 짜거나 직접 고칠 수 있어요.</p>:
      askRole ? <div className="fc-advice">
        <span>결과만 기록돼 있어요. 그 과정에서 직접 한 일은 무엇이었나요?</span>
        {openSource && <button className="fc-link" type="button" disabled={disabled} onClick={()=>openSource(id)}>이 경험 보완하기</button>}
      </div> :
      !candidate && advice && <div className="fc-advice"><span>{advice}</span>
        {canTrim && <button className="fc-link" type="button" disabled={disabled} onClick={()=>void apply(chooseLead(current,current.lead_source_id,true))}>대표만 남기기</button>}
        {count && <button className="fc-link" type="button" disabled={disabled} onClick={open}>대표 고르기</button>}
      </div>}
    {!hasSources && openSource && <button type="button" className="fc-link" onClick={()=>openSource()}><FilePlus2 size={14}/>내 경험으로 이동</button>}
    {prior && <div className="fc-after" role="status">선택을 저장했어요.<button className="fc-link" type="button" disabled={disabled} onClick={()=>void apply(prior,true)}>되돌리기</button></div>}
    {busy && <Activity label="경험 선택 저장 중" />}
    {error && <p role="alert" className="fc-error">{error}</p>}
    {edit && <FocusEditor {...props} seed={edit} close={()=>{setEdit(undefined);setPrior(undefined);}} used={used}/>}
  </section>;
}
