import { Activity } from '../motion/Activity';
import { type CSSProperties, lazy, Suspense, useEffect, useId, useRef, useState } from 'react';
import { ArrowRight, ChevronLeft, Ellipsis, X } from 'lucide-react';
import { api, ConflictError } from '../../api';
import { canDraftFromShelf, prepareNewDraft, type ShelfDraft } from '../../utils/newDraftRequest';
import type { OutputItem, TargetBrief, TargetItem } from '../../types';
import { confirmAndFlushBeforeLeave } from '../../utils/saveGuard';
import type { Jump } from '../workspace/WorkspaceNav';
import { DocReferencePicker } from './DocReferencePicker';
import { ReferencePicker } from './ReferencePicker';
import { loadFormats, loadReferences, rateReference, readReference, saveExample } from './referenceApi';
import { DocumentExamples, normalizeExamples, ReadingSource, SamplePicker, sampleFor, type FormatExample } from './DocumentExamples';
import { DocPreview } from './DocPreview';
import { sampleDoc } from './docPreviewModel';
import { StylePackDownload } from '../StylePackDownload';
import './ReferenceLibrary.css';

const StyleNotes = lazy(()=>import('../StyleRlhfSpace').then(mod => ({default:mod.StyleRlhfSpace})));
const labels = {cover:'자기소개서', resume:'이력서', portfolio:'포트폴리오'};
type Kind = keyof typeof labels;
interface Pick { kind:Kind; name:string; choice:string }
interface Props {
  active?:boolean;
  targets:TargetBrief[];
  compose:(pick:Pick)=>void;
  jump:(where:Parameters<Jump>[0], coverId?:string, draft?:ShelfDraft)=>void;
  notify:(msg:string,isErr?:boolean)=>void;
  refresh:()=>Promise<unknown>;
}

const NEW = 'new';
function Destination({compose,pick,targets,jump,notify,refresh,onClose}:Props & {pick:Pick;onClose:()=>void}) {
  const d = useRef<HTMLDialogElement>(null);
  const uid = useId();
  const [targetId,setTargetId] = useState(NEW);
  const fresh = targetId === NEW;
  const [oid,setOid] = useState('');
  const [target,setTarget] = useState<TargetItem>();
  const [rows,setRows] = useState<OutputItem[]>([]);
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(false);
  const [loading,setLoading] = useState(false);
  const [revision,setRevision] = useState(0);
  const saving = useRef(false);
  const row = rows.find(r=>r.target_id===targetId && r.id===oid && r.kind===pick.kind);
  const hasPrior = row && (row.content?.reference_pick || row.content?.document_format);
  const canWrite = canDraftFromShelf(target, row, pick.choice);
  const retry = () => { setTarget(undefined); setOid(''); setRows([]); setError(''); setRevision(v=>v+1); };
  const chooseTarget = (id:string) => {
    setTargetId(id);
    setLoading(Boolean(id) && id !== NEW);
    retry();
  };
  useEffect(()=>{
    const back=document.activeElement;
    const dialog=d.current!;
    dialog.showModal();
    return ()=>{dialog.close(); if(back instanceof HTMLElement && back.isConnected) back.focus({preventScroll:true});};
  },[]);
  useEffect(()=>{
    if (!targetId || targetId===NEW) return;
    let stale=false;
    setLoading(true);
    void api.getTarget(targetId).then(t=>{
      if(stale || t.id!==targetId) return;
      const docs=(t.outputs||[]).filter(r=>r.target_id===targetId && r.kind===pick.kind);
      setTarget(t);
      setRows(docs);
      if(docs.length===1) setOid(docs[0].id);
    }).catch(()=>{ if(!stale) setError('서류를 열지 못했어요. 지원서를 다시 확인해 주세요.'); })
      .finally(()=>{if(!stale) setLoading(false);});
    return ()=>{stale=true;};
  },[targetId,pick.kind,revision]);

  const submit = async () => {
    if(busy || saving.current || loading || (!fresh && (!row || !!error))) return;
    setError('');
    saving.current=true;
    setBusy(true);
    try {
      let dest;
      if (fresh) {
        onClose();
        compose(pick);
        return;
      } else if (row) {
        const saved=await saveExample(row.id,targetId,pick.choice,row.updated_at);
        const draft=(canWrite || pick.kind==='cover') && saved?.id===row.id && saved.target_id===targetId && saved.kind===pick.kind
          ? prepareNewDraft(saved,pick.choice,canWrite) : undefined;
        dest = { target_id:targetId, output_id:row.id, draft };
      } else return;
      const refreshed = await refresh().then(()=>true,()=>false);
      if (!d.current?.isConnected) return;
      if (!refreshed) {
        notify('저장했지만 목록을 다시 읽지 못했어요. 새로고침하면 지원서가 보여요.', true);
        onClose();
        return;
      }
      if (!dest.draft) notify(pick.kind==='cover' ? '고른 글을 문항에 저장했어요. 본문은 그대로예요.'
        : '구성을 저장했어요. 본문은 그대로예요.');
      onClose();
      jump({space:'targets',targetId:dest.target_id,targetStep:'write',docTab:pick.kind}, pick.kind==='cover' ? dest.output_id : undefined, dest.draft);
    } catch (e) {
      setError(
        e instanceof ConflictError ? '다른 창에서 서류를 바꿨어요. 최신 서류를 확인한 뒤 골라 주세요.' :
        '저장하지 못했어요. 참고 글이나 서류가 바뀌었는지 확인해 주세요.');
    } finally {
      saving.current=false;
      setBusy(false);
    }
  };

  const cover = pick.kind==='cover';
  const noDocs = !fresh && targetId && !loading && !error && !rows.length;
  return <dialog className="ref-destination" ref={d} aria-labelledby={uid} onCancel={e=>{
      e.preventDefault(); if (!saving.current) onClose();
    }}>
    <form onSubmit={e=>{e.preventDefault();void submit();}}>
      <header>
        <div><h2 id={uid}>어디에 쓸까요?</h2><p>{pick.name}</p></div>
        <button className="ref-x" type="button" aria-label="선택 취소" onClick={onClose} disabled={busy}><X size={20} aria-hidden="true"/></button>
      </header>
      <div className="ref-dest-body">
        {targets.length>0 && <>
          <label className="ref-field">지원서
            <select value={targetId} disabled={busy} onChange={e=>chooseTarget(e.target.value)}>
              <option value={NEW}>새 글</option>
              {targets.map(t=><option key={t.id} value={t.id}>{[t.company || '이름 없는 회사',t.role,t.deadline,
                t.stage==='지원완료' ? '지원 완료' : ''].filter(Boolean).join(' · ')}</option>)}
            </select>
          </label>
          {!fresh && targetId && (loading ? <Activity label="서류를 여는 중"/> : rows.length ?
            <fieldset className="ref-docs" disabled={busy}>
              <legend>{cover?'자소서 문항':'서류'}</legend>
              {rows.map((r,i)=><label key={r.id} className={r.id===oid?'is-on':''}>
                <input type="radio" name={uid+'-doc'} checked={r.id===oid} onChange={()=>setOid(r.id)}/>
                {rows.length>1 && <span aria-hidden="true">{i+1}</span>}
                <b>{r.title || labels[r.kind as Kind]}</b>
              </label>)}
            </fieldset> : !error && <p>이 지원서에는 아직 {labels[pick.kind]}가 없어요.</p>)}
        </>}
        {error && <div role="alert" className="ref-error">{error} {!fresh && <button type="button" onClick={retry}>다시 불러오기</button>}</div>}
        {canWrite && row?.kind==='cover' && row.content.cover_plan?.scene && <p className="ref-dest-note">
          이 문항에 쓸 장면 · {row.content.cover_plan.scene}</p>}
        {!fresh && row && !error && <p className="ref-dest-note">
          {hasPrior && hasPrior!==pick.choice ? (cover ? '이미 고른 글이 바뀌어요. ' : '이미 고른 구성이 바뀌어요. ') : ''}
          {canWrite ? '지금 고른 구성과 이 서류에 연결한 내 경험으로 새 AI 초안을 부탁해요. 받기 전에는 본문이 바뀌지 않아요.'
            : cover ? '고른 글을 문항에 저장해요. 본문은 그대로 두고, AI에 보내기 전 작성실에서 확인해요.' : '구성만 저장하고 본문은 그대로 둬요.'}</p>}
      </div>
      <footer>
        {fresh ? <button type="submit" className="ref-primary" disabled={busy}>
          새 글에 사용하기<ArrowRight size={17} aria-hidden="true"/></button>
          : noDocs
          ? <button type="button" className="ref-primary" onClick={()=>jump({space:'targets',targetId,targetStep:'write',docTab:pick.kind})}>
            작성 화면 열기<ArrowRight size={17} aria-hidden="true"/></button>
          : <button type="submit" className="ref-primary" disabled={!row || loading || !!error || busy}>
            {busy?<Activity variant="button" label="저장하는 중"/>:<>{canWrite?'이 구성으로 초안 쓰기':'저장하고 쓰러 가기'}<ArrowRight size={17} aria-hidden="true"/></>}</button>}
      </footer>
    </form>
  </dialog>;
}

function Booklets({kind,choose}:{kind:'resume'|'portfolio';choose:(pick:Pick)=>void}) {
  const [items,setItems]=useState<FormatExample[]>([]);
  const [sampleLabel,setSampleLabel]=useState('');
  const [failed,setFailed]=useState(false);
  const [tick,setTick]=useState(0);
  useEffect(()=>{
    let stale=false;
    setFailed(false);
    void loadFormats(kind).then(list=>{
      if(stale) return;
      const current=normalizeExamples(list,kind);
      setItems(current);
      if(!current.length) setFailed(true);
    })
      .catch(()=>{if(!stale) setFailed(true);});
    return ()=>{stale=true;};
  },[kind,tick]);
  return <div className="ref-booklets">
    <div className="ref-booklet-tools">
      <h2>{items.length>1 ? `같은 경험을 쓰는 ${items.length}가지 순서` : '구성 예시'}</h2>
      {items[0] && <SamplePicker item={items[0]} label={sampleLabel} change={setSampleLabel} />}
    </div>
    {failed ? <div role="alert" className="ref-failed"><p>구성 예시를 열지 못했어요.</p>
      <button type="button" onClick={()=>setTick(t=>t+1)}>다시 열기</button></div>
      : !items.length && <Activity variant="panel" label="예시를 여는 중"/>}
    <div className="ref-titles">
      {items.map(it=>{
        return <article key={it.id} data-kind={kind}>
          <div className="ref-card-head">
            <h3>{it.name}</h3>
            <DocumentExamples kind={kind} selected="" load={loadFormats}
              shelf={{items, initial:it, sampleLabel, changeSample:setSampleLabel}}
              onSelect={async id=>{
                const option=items.find(entry=>entry.id===id);
                if(option) choose({kind,choice:id,name:option.name});
              }}/>
          </div>
          <p className="ref-hint">{it.hint}</p>
          <div className="ref-sheet">
            <DocPreview density="card" label={it.name+' 미리보기'}
              doc={sampleDoc({kind,name:it.name,steps:it.steps,lines:sampleFor(it,sampleLabel)})}/>
          </div>
          <ReadingSource item={it} />
          <button type="button" className="ref-use" aria-label={it.name+' 구성으로 쓰기'} onClick={()=>choose({kind,choice:it.id,name:it.name})}>
            이 구성으로 쓰기<ArrowRight size={17} aria-hidden="true"/>
          </button>
        </article>;
      })}
    </div>
  </div>;
}

type Shelf = 'collected'|'examples';
const shelves:[Shelf,string][] = [['collected','수집 레퍼런스'],['examples','기본 구성 예시 6종']];
function DocShelf({kind,shelf,setShelf,reloadSignal,choose}:{
  kind:'resume'|'portfolio'; shelf:Shelf; setShelf:(next:Shelf)=>void; reloadSignal:number; choose:(pick:Pick)=>void;
}) {
  const switcher=useRef<HTMLDivElement>(null);
  // 빈 화면의 단추로 옮기면 그 단추가 사라지므로 초점을 갈래 단추로 넘긴다.
  const toExamples=()=>{setShelf('examples');switcher.current?.querySelectorAll('button')[1]?.focus();};
  return <>
    <div className="ref-subbar"><div className="ref-source" role="group" aria-label={labels[kind]+' 자료 갈래'} ref={switcher}>
      {shelves.map(([id,text])=>
        <button type="button" key={id} aria-pressed={id===shelf} onClick={()=>setShelf(id)}>{text}</button>)}
    </div></div>
    {shelf==='examples' ? <Booklets key={kind} kind={kind} choose={choose}/>
      : <DocReferencePicker inline kind={kind} reloadSignal={reloadSignal} hideExamplesAction onSwitchExamples={toExamples}
        onSelect={d=>choose({kind,choice:d.choice,name:d.title || labels[kind]+' 레퍼런스'})}/>}
  </>;
}

function MoreMenu({open}:{open:()=>void}) {
  const box=useRef<HTMLDetailsElement>(null);
  const shut=()=>{if(box.current) box.current.open=false;};
  return <details className="ref-more" ref={box}
    onBlur={e=>{if(e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) shut();}}
    onKeyDown={e=>{
      if(e.key!=='Escape' || !box.current?.open) return;
      e.stopPropagation(); shut(); box.current.querySelector('summary')?.focus();
    }}>
    <summary aria-label="서재 더 보기" title="더 보기"><Ellipsis size={21} aria-hidden="true"/></summary>
    <button type="button" onClick={()=>{shut();open();}}>문체와 메모</button>
  </details>;
}

export function ReferenceLibrary(props:Props) {
  const [page,setPage]=useState<Kind|'notes'>('cover');
  const [pick,setPick]=useState<Pick>();
  const [packTick,setPackTick]=useState(0);
  const [shelvesByKind,changeShelf]=useState<Record<'resume'|'portfolio',Shelf>>({resume:'collected',portfolio:'collected'});
  const [visited,visit]=useState<Kind[]>(['cover']);
  const active=props.active!==false;
  useEffect(()=>{ if (!active) setPick(undefined); },[active]);
  const switchPage = async (next:Kind|'notes')=>{
    if(page==='notes' && !await confirmAndFlushBeforeLeave()) return;
    if (next!=='notes' && !visited.includes(next)) visit(prev=>[...prev,next]);
    setPage(next);
  };
  return <div className="ref-shelf" hidden={!active} style={active?undefined:{display:'none'}}>
    <header className="ref-nav">
      {page==='notes' ? <button type="button" className="ref-return" onClick={()=>void switchPage('cover')}>
        <ChevronLeft size={19} aria-hidden="true"/>참고 서재로</button> : <>
        <h1>참고 서재</h1>
        <nav aria-label="서류별 참고 자료"
          style={{'--ref-idx':(Object.keys(labels) as string[]).indexOf(page)} as CSSProperties}>
          {(Object.keys(labels) as Kind[]).map(k=>
            <button type="button" key={k} aria-pressed={k===page} onClick={()=>void switchPage(k)}>{labels[k]}</button>)}
        </nav>
        {active && <StylePackDownload empty={false} alwaysShow variant="compact"
          onInstalled={()=>{setPackTick(n=>n+1);props.notify('참고 서재 글을 모두 내려받았어요.');}}/>}
        <MoreMenu open={()=>void switchPage('notes')}/>
      </>}
    </header>
    {active && page==='notes' && <div className="ref-notes-wrap"><Suspense fallback={<Activity variant="panel" label="메모를 여는 중"/>}>
      <StyleNotes onNotify={props.notify}/></Suspense></div>}
    {visited.map(kind=><div key={kind} hidden={page!==kind} style={{display:page===kind?'contents':'none'}}>
      {kind==='cover' ? <ReferencePicker inline reloadSignal={packTick} question="" role="" loadList={loadReferences} loadDetail={readReference}
        rateReference={rateReference} actionText="이 글로 자소서 쓰기" onClose={()=>{}}
        onSelect={d=>setPick({kind:'cover',choice:d.choice,name:[d.company,d.question].filter(Boolean).join(' · ')})}/>
        : <DocShelf kind={kind} shelf={shelvesByKind[kind]} setShelf={next=>changeShelf(prev=>({...prev,[kind]:next}))}
            reloadSignal={packTick} choose={setPick}/>}
    </div>)}
    {active && pick && <Destination {...props} pick={pick} onClose={()=>setPick(undefined)}/>}
  </div>;
}
