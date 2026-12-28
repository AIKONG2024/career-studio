import type { OutputItem, SourceItem, TargetItem } from '../../types';

export type Choice = { source_ids:string[]; lead_source_id:string; focus_line:string };
export type Mode = 'cover'|'resume';
export function choiceFrom(output:OutputItem, items:SourceItem[], ids:string[]):Choice {
  const allowed = new Set(items.filter(s => s.kind !== 'credential').map(s=>s.id));
  const chosen = [...new Set(ids.filter(id => allowed.has(id)))];
  const data = output.content || {};
  const lead = data.lead_source_id;
  return {
    source_ids:chosen,
    lead_source_id:chosen.includes(lead) && items.some(s => s.id===lead && s.kind==='experience') ? lead : '',
    focus_line:typeof data.focus_line==='string' ? data.focus_line : '',
  };
}

export function chooseLead(c:Choice, id:string, only=false):Choice {
  const ids=id ? [id,...(only ? [] : c.source_ids.filter(s=>s!==id))] : c.source_ids;
  return {...c,lead_source_id:id,source_ids:ids};
}
/** 대표를 교체한 뒤 전에 적은 방향만 남으면 한 번 읽어 보도록 돕는다. */
export function needsFocusReview(seed: Choice, draft: Choice) {
  const line = seed.focus_line.trim().normalize('NFC');
  if (!line || line !== draft.focus_line.trim().normalize('NFC')) return false;
  const prior = seed.lead_source_id || (seed.source_ids.length === 1 && seed.source_ids[0]);
  const next = draft.lead_source_id || (draft.source_ids.length === 1 && draft.source_ids[0]);
  return !!prior && !!next && prior !== next;
}

export function toggleSource(c:Choice, id:string, canLead:boolean):Choice {
  const remove=c.source_ids.includes(id);
  const next = remove ? c.source_ids.filter(s=>s!==id) : [...c.source_ids,id];
  const lead = remove && c.lead_source_id===id ? '' : c.lead_source_id;
  return !remove && canLead && next.length===1 ? chooseLead(c,id) : {...c,source_ids:next,lead_source_id:lead};
}
export function experienceUse(target:TargetItem, output:OutputItem):Map<string,number[]> {
  const used=new Map<string,number[]>();
  if (output.kind==='cover') {
    const covers=(target.outputs||[]).filter(o => o.kind==='cover');
    covers.forEach((o,index)=>{
      if (o.id===output.id) return;
      const data=o.content||{};
      const ids=Array.isArray(data.cited_source_ids) ? data.cited_source_ids : [];
      const id=data.lead_source_id || data.cover_plan?.scene_source_id || (ids.length===1 ? ids[0] : '');
      if (id && ids.includes(id)) used.set(id,[...(used.get(id)||[]),index+1]);
    });
  }
  return used;
}

export function levelHint(mode:Mode,level:TargetItem['application_level']) {
  if (level==='entry') return mode==='cover'?'직접 시도해 보고 생각이나 방법이 달라진 순간을 찾아보세요.':'직무와 관련해 직접 해 본 일부터 골라 보세요. 실습이나 인턴 경험도 좋아요.';
  if (level==='experienced') return mode==='cover'?'내가 맡은 범위와 직접 한 일을 구체적으로 설명할 수 있는 경험을 찾아보세요.':'내가 맡은 일과 그 뒤 달라진 점을 함께 설명할 수 있는 경험부터 골라 보세요.';
  return mode==='cover'?'질문에 답할 수 있는 행동이 담긴 경험부터 고르세요.':'지원 직무에서 다시 쓸 수 있는 경험부터 고르세요.';
}

export function choiceAdvice(c:Choice,mode:Mode,multiple:boolean,used:Map<string,number[]>,level:TargetItem['application_level'], signals: string[] = []) {
  if (mode==='cover' && !multiple && signals.length>1) {
    const points=signals.length>3 ? '문항이 함께 묻는 내용' : signals.join(' · ');
    return points + '까지 한 장면으로 답할 수 있나요? 부족한 부분에만 다른 근거를 더해 보세요.';
  }
  const n=c.source_ids.length, last=used.get(c.lead_source_id);
  if (!n) return levelHint(mode,level);
  if (multiple && n<2) return '서로 다른 사례를 묻는지 문항을 다시 보세요. 필요하면 경험을 더 고를 수 있어요.';
  if (n>1 && !c.lead_source_id) return mode==='resume'?'가장 먼저 읽힐 경험을 골라 보세요.':'먼저 읽혔으면 하는 경험 하나를 대표로 골라 보세요.';
  if (last?.length) return last.map(n => n+'번').join('·')+' 문항에도 쓴 경험이에요. 여기서는 다른 행동이 보이나요?';
  if (mode==='cover' && n>1 && !multiple) return '한 장면으로 답할 수 있다면 나머지는 빼도 좋아요.';
  if (multiple) return '문항에 필요한 사례마다 내가 한 일이 어떻게 다른지 확인해 보세요.';
  if (mode==='resume' && n>=4) return '비슷한 역할이 반복되면 차이를 가장 잘 보여 주는 항목만 남겨 보세요.';
  return '';
}

// 결과 칸만 있는 경험에만 제안한다. 직접 한 일이 다른 칸에 적혀 있을 수도 있다.
export function onlyResultRecorded(source?: Pick<SourceItem, 'kind' | 'blocks'>): boolean {
  if (source?.kind !== 'experience' || !source.blocks) return false;
  const b = source.blocks;
  const outcome = String(b.result_qual || b.result || '').normalize('NFC').trim();
  if (!outcome || /(?:^|\s)(?:제가|저는|내가|직접|본인이)(?:\s|$)/.test(outcome)) return false;
  return ![b.action, b.role, b.context, b.decision, b.story, b.summary, b.detail]
    .some(value => typeof value === 'string' && !!value.trim());
}
