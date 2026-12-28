import type { PortfolioSlideLike as Slide } from './portfolioDiff';

type Deck = {title?: string; subtitle?: string; slides?: Slide[]};

// document_material.keep_unselected와 같은 규칙이다. 표시용 장과 실제로 보내는 변경분을 섞지 않는다.
export function portfolioProjection(current: Deck, patch: Deck) {
  const before = Array.isArray(current.slides) ? current.slides : [];
  const changes = Array.isArray(patch.slides) ? patch.slides : [];
  const next = before.slice();
  const rows: Slide[] = [];
  const order: number[] = [];
  const additions: Slide[] = [];
  const cover = before.find(s => s.kind === 'cover');
  const top: Pick<Slide,'title'|'subtitle'> = {};
  if (patch.title !== undefined) top.title = patch.title;
  if (patch.subtitle !== undefined) top.subtitle = patch.subtitle;
  const named = changes.findIndex(s => s.kind === 'cover' && !!cover?.id && s.id === cover.id);
  const firstCover = named >= 0 ? named :
    changes.filter(s=>s.kind === 'cover').length === 1 && before.filter(s=>s.kind === 'cover').length <= 1
      ? changes.findIndex(s=>s.kind === 'cover') : -1;
  if (firstCover < 0 && Object.keys(top).length) {
    if (cover?.id) next[before.indexOf(cover)] = {...cover, ...top};
    else if (!cover && String(top.title || '').trim()) {
      const taken = new Set([...before, ...changes].map(s=>s.id));
      let id = 's-cover';
      while (taken.has(id)) id += '-new';
      additions.push({kind:'cover', id, ...top});
    }
  }
  changes.forEach((raw, i) => {
    const change = i === firstCover ? {...raw, ...top} : raw;
    const matched = before.findIndex(s=>s.id && s.id === change.id);
    const alike = before.filter(s=>s.kind === change.kind && (s.source_id || '') === (change.source_id || ''));
    const k = matched >= 0 ? matched : alike.length === 1 ? before.indexOf(alike[0]) : -1;
    if (k < 0) {
      additions.push(change);
      rows.push(change);
      return;
    }
    const old = before[k];
    const {kind: _kind, id: _id, source_id: _source, ...fields} = change;
    const updated = {...old, ...fields};
    rows.push(updated);
    next[k] = updated;
    order.push(k);
  });
  if (order.length === before.length && !additions.length && new Set(order).size === before.length) {
    const projects = order.filter(i => before[i].kind === 'project' && before[i].source_id);
    const values = projects.map(i => next[i]);
    projects.sort((a,b)=>a-b).forEach((index, i)=>{ next[index] = values[i]; });
  }
  for (const s of additions) {
    if (s.kind === 'cover') next.unshift(s);
    else if (s.kind === 'project' && next[next.length-1]?.kind === 'closing') next.splice(next.length-1, 0, s);
    else next.push(s);
  }
  return {before, next, rows, firstCover, positions:rows.map(s=>next.indexOf(s)+1),
          hasCover:next.some(s=>s.kind === 'cover')};
}

// 고쳐서 받기도 이번에 건드린 칸만 보낸다. 빈 글이나 빈 목록으로 직접 지운 경우도 포함한다.
export function editPortfolioChange<T extends Deck>(patch: T, index: number, field: Partial<Slide>, cover: number): T {
  const slides = (patch.slides || []).map((s,i)=>i===index ? {...s, ...field} : s);
  const result = {...patch, slides};
  if (index === cover) {
    if (field.title !== undefined && patch.title !== undefined) result.title = field.title;
    if (field.subtitle !== undefined && patch.subtitle !== undefined) result.subtitle = field.subtitle;
  }
  return result;
}
