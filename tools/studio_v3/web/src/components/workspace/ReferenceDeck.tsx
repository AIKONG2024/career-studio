import { Activity } from '../motion/Activity';
import { useEffect, useRef, useState } from 'react';
import { ArrowUpRight, BookOpen, Check, RefreshCw, Sparkles } from 'lucide-react';
import { ReferencePicker, type ReferenceItem, type ReferenceDetail } from '../reference/ReferencePicker';
import { aiRank, layoutName, libraryIsEmpty, loadReferences, readReference, rateReference, loadFormats, useCompanyStyles,
  type AiStyleRecommendResponse, type MatchedReferenceItem } from '../reference/referenceApi';
import { charsLabel, hasAnchor, metaLine, passYearLabel } from '../reference/referencePickerUtils';
import { ProposalModelTag } from '../ProposalModelTag';
import { StylePackDownload } from '../StylePackDownload';
import { DocumentExamples, normalizeExamples, type FormatExample } from '../reference/DocumentExamples';
import { applyDefault, openingText, rhythmBars, type Choice, type NewWriting } from './homeDesk';

type Leaf = {key:string; choice:string; title:string; meta:string; text:string; prompt?:string; amount?:string; lengths?:number[]; itemKey?:string; name?:string;
  matches?:string[]; rank?:number; reason?:string; tip?:string};
function fromItem(item:MatchedReferenceItem|ReferenceDetail):Leaf {
  const cut=item.chars>Array.from(item.preview||'').length && !item.preview?.endsWith('…');
  return { key:item.item_key, itemKey:item.item_key, choice:item.choice||'',
    title:item.company||'회사 미상', meta:metaLine([item.role,passYearLabel(item.pass_year)]), prompt:item.question,
    text:'answer' in item ? openingText(item.answer) : (item.preview||'').trimEnd()+(cut?'…':''),
    amount:charsLabel(item.chars), lengths:item.glance?.lengths,
    matches:'match_reasons' in item?item.match_reasons:undefined };
}
function fromExample(item:FormatExample):Leaf {
  return { key:item.id,choice:item.id,title:item.name,meta:item.hint,text:item.sample.slice(0,3).join('\n') };
}
const pickName=(d:ReferenceItem)=>metaLine([d.company,d.role||d.question]);
// 목록의 미리보기는 두 문장이 채 안 될 때가 있어, 보일 세 편만 첫 두세 문장을 이 컴퓨터에서 더 읽는다.
// 이때 받은 정식 choice 와 이름이 있는 글만 기본 스타일로 걸 수 있다.
async function withOpening(item:MatchedReferenceItem):Promise<Leaf> {
  const leaf=fromItem(item);
  try {
    const d=await readReference(item.item_key,item.choice);
    return {...leaf,choice:d.choice,name:pickName(d),text:openingText(d.answer)||leaf.text};
  }
  catch { return leaf; }
}
// AI 의 까닭과 살릴 점은 순위가 붙은 글에만 있다. 모자란 자리를 채운 글에는 붙이지 않는다.
const withAdvice=(result:AiStyleRecommendResponse)=>Promise.all(result.items.slice(0,3).map(async (item,i)=>
  ({...await withOpening(item),rank:aiRank(result.items,i),reason:item.ai_reason,tip:item.ai_focus_tip})));
const PERIOD_PILLS=[['before_2024','2023년까지'],['before_ai','2022년까지'],['all','전체']];

function Rhythm({lengths}:{lengths?:number[]}) {
  const bars=rhythmBars(lengths);
  if(!bars.length) return null;
  const label='문장 길이 흐름: '+lengths!.filter(n=>n>0).slice(0,8).map(n=>n+'자').join(', ');
  return <span className="specimen-rhythm" role="img" aria-label={label} title={label}>
    {bars.map((h,i)=><i key={i} style={{height:h+'%'}}/>)}
  </span>;
}

interface Props {
  form:NewWriting;
  choose:(pick?:Choice)=>void;
  /** 추천 1위를 기본으로 건다. 걸지 말지는 applyDefault 한 곳이 정한다. */
  suggest:(best?:Pick<Choice,'name'|'choice'>)=>void;
  disabled:boolean;
  year:string;
  setYear:(year:string)=>void;
}

export function ReferenceDeck({form,choose,suggest,disabled,year,setYear}:Props) {
  const {kind}=form;
  const cover=kind==='cover';
  const selected=form.picks[kind]?.choice;
  const [attempt,reload]=useState(0);
  const [leaves,setLeaves]=useState<Leaf[]>([]);
  const [pinned,setPinned]=useState<Leaf>();
  const [status,setStatus]=useState<'busy'|'ready'|'failed'>('busy');
  const [reader,setReader]=useState<{detail?:ReferenceDetail}>();
  const [opening,setOpening]=useState('');
  const [error,setError]=useState('');
  const intent=useRef(0);
  const question=cover?form.question.trim():'';
  const role=cover?form.role.trim():'';
  const limit=cover?Number(form.limit):0;
  const company=cover?form.company.trim():'';
  const [noLibrary,setNoLibrary]=useState(false);
  const ai=useCompanyStyles({company,role,question,year,...(limit>0?{char_limit:limit}:{})});
  const [advised,setAdvised]=useState<{of:AiStyleRecommendResponse;leaves:Leaf[]}>();

  useEffect(()=>{
    const active=++intent.current;
    setOpening('');
    setError('');
    const timer=window.setTimeout(async()=>{
      setStatus('busy');
      try {
        const list = kind==='cover'
          ? await Promise.all((await loadReferences({question,role,term:'',year,liked:false,page:1,size:3,
              ...(company?{company}:{}),...(limit>0?{char_limit:limit}:{})})).items.map(withOpening))
          : normalizeExamples(await loadFormats(kind),kind).map(fromExample);
        // 시기를 좁혀 비었는지, 글이 한 편도 없는지 가른다. 없을 때만 받기를 권한다.
        const bare=cover&&!list.length&&await libraryIsEmpty().catch(()=>false);
        if(active!==intent.current) return;
        setLeaves(list);setNoLibrary(bare);setStatus('ready');
      } catch { if(active===intent.current) setStatus('failed'); }
    }, cover ? 265 : 0);
    return ()=>{window.clearTimeout(timer);intent.current++;};
  },[attempt,cover,kind,question,role,company,limit,year]);

  // 받은 추천도 첫머리를 이 컴퓨터에서 더 읽은 뒤에 한꺼번에 바꿔 보인다. 읽는 사이에 1위가 풀렸다 걸리지 않게 한다.
  const result=ai.result;
  useEffect(()=>{
    let current=true;
    if(result) void withAdvice(result).then(list=>{ if(current) setAdvised({of:result,leaves:list}); });
    return ()=>{current=false;};
  },[result]);
  const aiOn=cover&&ai.on&&!!advised&&advised.of===result;
  const thinking=ai.busy||(cover&&ai.on&&!aiOn);
  const shown=aiOn?advised.leaves:leaves;

  // 직접 고르거나 해제하지 않았으면 가장 잘 맞는 글이 기본이다. 초안을 여는 중에는 바꾸지 않는다.
  const best=shown.find(l=>l.name);
  useEffect(()=>{
    if(!cover||disabled||thinking||(!aiOn&&status!=='ready')) return;
    const next=applyDefault(form,best&&{name:best.name!,choice:best.choice});
    if(next===form) return;
    if(best) setPinned(best);
    suggest(best&&{name:best.name!,choice:best.choice});
  },[cover,disabled,thinking,aiOn,status,best,form,suggest]);

  // 서재에서 넘어온 한 편은 검색 결과가 바뀌어도 유지한다.
  useEffect(()=>{
    let current=true;
    if(cover&&selected&&selected!==pinned?.choice) {
      void readReference('',selected).then(item=>{ if(current) setPinned(fromItem(item)); })
        .catch(()=>{ if(current) setError('고른 글을 다시 열 수 없어요. 다른 글을 골라 주세요.'); });
    }
    return ()=>{current=false;};
  },[cover,selected,pinned?.choice,attempt]);

  const busy=disabled||Boolean(opening);
  const take=(d:ReferenceDetail)=>{
    setPinned(fromItem(d));
    choose({kind,choice:d.choice,name:pickName(d)});
    setReader(undefined);setError('');
  };
  const open=async (leaf:Leaf,use:(d:ReferenceDetail)=>void)=>{
    if(busy) return;
    setError('');
    const active=intent.current;
    setOpening(leaf.key);
    try {
      const d=await readReference(leaf.itemKey||'',leaf.choice);
      if(active===intent.current) use(d);
    } catch { if(active===intent.current) setError('이 글을 다시 열 수 없어요. 서재에서 다른 글을 골라 주세요.'); }
    finally { if(active===intent.current) setOpening(''); }
  };
  const press=(leaf:Leaf)=>{
    setError('');
    if(leaf.choice===selected) choose();
    else if(cover) void open(leaf,take);
    else choose({kind,choice:leaf.choice,name:leaf.title});
  };
  // 고른 글이 이미 보이면 자리를 움직이지 않는다. 읽던 글과 클릭이 엇갈리지 않게 한다.
  const rows=shown.slice();
  if(cover&&selected&&pinned?.choice===selected&&!rows.some(l=>l.choice===selected)) {rows.unshift(pinned);rows.splice(aiOn?4:3);}
  const near=hasAnchor(question,role)||!!company;
  const askAi=()=>{
    if(!company) {document.getElementById('start-company')?.focus();return;}
    if(ai.result&&!ai.stale) ai.show(true);
    else void ai.run();
  };
  const hint=!cover?'가상 경험 한 편을 구성만 바꿔 썼어요.'
    :aiOn?'AI가 고른 차례예요. 까닭을 보고 마음에 드는 글을 고르세요.'
    :form.picks.cover?.auto?(near?'적은 회사·직무·문항과 가장 가까운 글을 기본으로 적용했어요.':'추천 글을 기본으로 적용했어요. 회사나 문항을 적으면 더 가까운 글로 바뀌어요.')
    :near?'적은 회사·직무·문항과 가까운 글이에요.':'회사나 문항을 적으면 가까운 글로 바뀌어요.';
  return <>
    <section className="specimens" data-kind={kind} aria-label={cover?'합격 자소서 스타일':'구성 예시'}>
      <header className="specimens-head">
        <h2>{cover?'합격 자소서 스타일':'구성 예시'}</h2>
        {cover&&<div className="specimens-period" role="group" aria-label="합격 시기">
          {PERIOD_PILLS.map(([value,label])=><button type="button" key={value} aria-pressed={year===value} disabled={busy}
            onClick={()=>setYear(value)}>{label}</button>)}
        </div>}
        {cover?<button type="button" className="specimens-all" onClick={()=>{setError('');setReader({});}} disabled={busy}>서재 전체<ArrowUpRight size={15} aria-hidden="true"/></button>
          :<DocumentExamples kind={kind} selected={selected||''} load={loadFormats} disabled={busy}
            onSelect={async id=>choose(id?{kind,choice:id,name:leaves.find(l=>l.choice===id)?.title||'고른 구성'}:undefined)}/>}
        {cover&&!aiOn&&!(status==='ready'&&!leaves.length)&&<button type="button" className="specimens-ask" data-ready={!!company} disabled={disabled||thinking} onClick={askAi}>
          {thinking?<Activity variant="button" label="AI가 고르는 중"/>:<><Sparkles size={15} aria-hidden="true"/>{company?'AI 회사 맞춤 추천':'회사명 입력 후 AI 추천'}</>}</button>}
        <p>{hint}</p>
      </header>
      {thinking&&aiOn&&<Activity variant="panel" label="회사에 맞는 합격 글을 다시 고르는 중"/>}
      {status==='busy'&&!thinking&&!aiOn&&<Activity variant="panel" label={cover?'합격 자소서를 읽는 중':'서류 구성을 불러오는 중'}/>}
      {opening&&<Activity variant="panel" label="고른 합격 글을 여는 중"/>}
      {ai.message&&<p className="specimens-alert" role="alert">{ai.message}</p>}
      {aiOn&&!thinking&&<div className="advice" role="region" aria-label="AI 회사 스타일 브리프">
        <header><strong><Sparkles size={15} aria-hidden="true"/>{result!.company}에 맞춘 스타일</strong>
          <ProposalModelTag agent={result!.agent} model={result!.model}/></header>
        <p>{result!.company_style_brief}</p>
        {layoutName(result!.preferred_layout)&&<p className="advice-layout">어울리는 모양: <b>{layoutName(result!.preferred_layout)}</b></p>}
        <footer>
          {ai.stale&&<span role="status">조건이 바뀌었어요</span>}
          <button type="button" disabled={disabled} onClick={()=>void ai.run(true)}><RefreshCw size={14} aria-hidden="true"/>다시 추천</button>
          <button type="button" disabled={disabled} onClick={()=>ai.show(false)}>기본 목록</button>
        </footer>
      </div>}
      {error&&<p className="specimens-alert" role="alert">{error}</p>}
      <div className="specimens-list" key={aiOn?'ai':'list'} aria-busy={status==='busy'}>
        {rows.map(leaf=>{
          const current=!!selected && leaf.choice===selected;
          const top=cover&&leaf.key===best?.key;
          const state=current?(form.picks[kind]?.auto?'추천 기본':'선택됨'):'';
          const badge=leaf.rank?`AI 추천 ${leaf.rank}위`:state||(top&&!aiOn?'추천 1위':'');
          const act=current?'선택됨':cover?'이 스타일 선택':'이 구성 선택';
          return <article className="specimen" key={leaf.key} data-current={current} aria-busy={opening===leaf.key}>
            <header><h3>{leaf.title}</h3>{leaf.meta&&<span>{leaf.meta}</span>}{badge&&<em className="specimen-badge">{badge}</em>}</header>
            {!!leaf.matches?.length&&<ul className="specimen-matches" aria-label="맞는 점">{leaf.matches.map(m=><li key={m}>{m}</li>)}</ul>}
            {leaf.prompt&&<p className="specimen-prompt" title={leaf.prompt}>{leaf.prompt}</p>}
            <p className="specimen-text">{leaf.text}</p>
            {!!leaf.rank&&<dl className="specimen-advice"><div><dt>고른 까닭</dt><dd>{leaf.reason}</dd></div>
              {leaf.tip&&<div><dt>살릴 점</dt><dd>{leaf.tip}</dd></div>}</dl>}
            <footer>
              {cover&&<><Rhythm lengths={leaf.lengths}/><small>{leaf.amount}</small>
                <button type="button" className="specimen-read" disabled={busy} aria-label={leaf.title+' 원문 읽기'}
                  onClick={()=>void open(leaf,d=>setReader({detail:d}))}><BookOpen size={14} aria-hidden="true"/>원문 읽기</button></>}
              <button type="button" className="specimen-choose" disabled={busy} aria-pressed={current}
                aria-label={leaf.title+' '+act} title={current?'다시 누르면 해제해요':undefined} onClick={()=>press(leaf)}>
                {act}{current&&<Check size={14} strokeWidth={2.7} aria-hidden="true"/>}
              </button>
            </footer>
          </article>;
        })}
        {!rows.length&&!noLibrary&&status==='busy'&&<div className="specimens-skeleton" aria-hidden="true"><i/><i/><i/></div>}
        {!rows.length&&noLibrary&&status!=='failed'&&<div className="specimens-empty">
          <span>아직 합격 자소서가 없어요. 예시를 받으면 여기에서 바로 골라 쓸 수 있어요.</span>
          <StylePackDownload empty={true} onInstalled={()=>reload(a=>a+1)}/>
        </div>}
        {((!aiOn&&status==='failed')||(!rows.length&&!noLibrary&&(aiOn||status==='ready')))&&<div className="specimens-empty">
          <span>{!aiOn&&status==='failed'?'예시를 불러오지 못했어요.':cover?'이 시기에는 맞는 글이 없어요. 시기를 바꾸거나 서재 전체에서 찾아보세요.':'내 경험만으로 시작할 수 있어요.'}</span>
          {!aiOn&&status==='failed'&&<button type="button" onClick={()=>reload(a=>a+1)} disabled={busy}><RefreshCw size={14} aria-hidden="true"/>다시 시도</button>}
        </div>}
      </div>
    </section>
    {reader&&<ReferencePicker question={question} compareQuestion={question} role={role} company={company} limit={limit} selectedKey={selected}
      initialDetail={reader.detail} initialYear={year} rateReference={rateReference} loadList={loadReferences} loadDetail={readReference}
      onClose={()=>setReader(undefined)} onSelect={take}/>}
  </>;
}
