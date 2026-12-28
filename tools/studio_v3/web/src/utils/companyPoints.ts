import dictionary from '../../../../../방법/사전/문항유형.json' with { type: 'json' };
import type { TargetIntel } from '../types';

export interface CompanyPoint {
  id: string;
  category: '회사 발표' | '공고 업무' | '전략 · 공략' | '내 조사 메모' | '공고 요건' | '직무 핵심' | '재무 · 사업' | '공시 · 투자';
  title: string;
  detail: string;
}

function cleanStrategyLine(value: unknown, sourceTitles: string[]): string {
  if (typeof value !== 'string') return '';
  const normalized = value.replace(/\s+/g, '').toLowerCase();
  if (/\bsrc_[\w-]+/.test(value)) return '';
  for (const title of sourceTitles) {
    const clean = (title || '').trim();
    if (clean && normalized.includes(clean.replace(/\s+/g, '').toLowerCase())) return '';
  }
  return value.trim();
}

/**
 * 대시보드 기업분석(TargetIntel)에서 자소서 작성 시 체크해 녹일 수 있는 핵심 포인트 목록을 추출한다.
 * 백엔드 tools/studio_v3/ai_points.py 의 extract_company_points 와 동일한 ID 규칙을 사용한다.
 */
export function extractCompanyPoints(
  intel: TargetIntel | null | undefined,
  userResearchNotes = '',
): CompanyPoint[] {
  const safeIntel = intel && typeof intel === 'object' ? intel : ({} as TargetIntel);
  const pts: CompanyPoint[] = [];
  if (Array.isArray(safeIntel.research_items)) safeIntel.research_items.forEach((row, i) => {
    const citation = row?.citations?.[0];
    if (!citation || typeof row.text !== 'string' || !row.text.trim() || citation.quote !== row.text) return;
    const company = row.basis === 'company' && ['customer', 'solution', 'change', 'culture'].includes(row.kind);
    if (!company && !(row.basis === 'posting' && row.kind === 'duty')) return;
    const category = company ? '회사 발표' : '공고 업무';
    pts.push({ id: `fact_${i}`, category, title: Array.from(row.text).slice(0, 90).join(''),
      detail: `${Array.from(String(citation.title || category)).slice(0, 90).join('')} · ${row.text}` });
  });

  const musts = safeIntel.posting_breakdown?.must_haves || [];
  musts.forEach((m, i) => {
    // AI 가 요건을 글로만 줄 때도 서버(ai.py 의 extract_company_points)와 같은 규칙으로 받는다
    const raw: unknown = m;
    const txt = String((typeof raw === 'string' ? raw : (m as { text?: string })?.text) || '').trim();
    if (txt) {
      pts.push({
        id: `req_${i}`,
        category: '공고 요건',
        title: txt.slice(0, 90),
        detail: '채용 공고 필수 요건',
      });
    }
  });

  const roles = safeIntel.role_must_knows || [];
  roles.forEach((rmRaw, i) => {
    const raw: unknown = rmRaw;
    const rm = (typeof raw === 'string' ? { title: raw } : rmRaw || {}) as { title?: string; fact?: string; how_to_use?: string };
    const title = String(rm.title || '').trim();
    const fact = String(rm.fact || '').trim();
    const how = String(rm.how_to_use || '').trim();
    if (title) {
      const detail = (fact + (how ? ` · 활용: ${how}` : '')).trim();
      pts.push({
        id: `role_${i}`,
        category: '직무 핵심',
        title: title.slice(0, 90),
        detail: detail.slice(0, 280),
      });
    }
  });

  const cs = safeIntel.company_summary;
  const sFocus = (cs?.strategic_focus || []).map((x) => String(x || '').trim()).filter(Boolean);
  if (sFocus.length > 0) {
    pts.push({
      id: 'strat_focus',
      category: '재무 · 사업',
      title: `핵심 전략 방향: ${sFocus.slice(0, 3).join(' · ').slice(0, 72)}`,
      detail: sFocus.slice(0, 5).join(', ').slice(0, 240),
    });
  }
  const fin = (cs?.financial_series || []).filter((f) => f.period && (f.revenue_label || f.revenue_num));
  if (fin.length > 0) {
    if (fin.length >= 2) {
      const f0 = fin[0];
      const f1 = fin[fin.length - 1];
      const r0 = f0.revenue_label || `${f0.revenue_num}${f0.unit || ''}`;
      const r1 = f1.revenue_label || `${f1.revenue_num}${f1.unit || ''}`;
      const mNote =
        f0.margin_pct !== undefined && f1.margin_pct !== undefined
          ? ` (영업이익률 ${f0.margin_pct}% → ${f1.margin_pct}%)`
          : '';
      pts.push({
        id: 'fin_trend',
        category: '재무 · 사업',
        title: `최근 실적 흐름 (${f0.period} → ${f1.period})`,
        detail: `매출 ${r0} → ${r1}${mNote}`,
      });
    } else {
      const f0 = fin[0];
      const r0 = f0.revenue_label || `${f0.revenue_num}${f0.unit || ''}`;
      const op = f0.op_label ? ` · 영업이익 ${f0.op_label}` : '';
      pts.push({
        id: 'fin_trend',
        category: '재무 · 사업',
        title: `최근 실적 (${f0.period})`,
        detail: `매출 ${r0}${op}`,
      });
    }
  }

  const mix = (cs?.revenue_mix || []).filter((x) => x.segment);
  if (mix.length > 0) {
    const mixDesc = mix
      .slice(0, 3)
      .map((x) => (x.share_pct ? `${x.segment} ${x.share_pct}%` : x.segment))
      .join(', ');
    pts.push({
      id: 'rev_mix',
      category: '재무 · 사업',
      title: `사업부 매출 구조: ${mixDesc.slice(0, 75)}`,
      detail: mix
        .slice(0, 2)
        .map((x) => x.trend || '')
        .filter(Boolean)
        .join(' / ')
        .slice(0, 220),
    });
  }

  const cm = cs?.competitor_and_market;
  if (cm?.edge?.trim()) {
    pts.push({
      id: 'mkt_edge',
      category: '재무 · 사업',
      title: '경쟁사 대비 강점',
      detail: cm.edge.trim().slice(0, 240),
    });
  }
  if (cm?.risk?.trim()) {
    pts.push({
      id: 'mkt_risk',
      category: '재무 · 사업',
      title: '현재 업황 · 풀어야 할 과제',
      detail: cm.risk.trim().slice(0, 240),
    });
  }

  (cs?.recent_disclosures || []).slice(0, 3).forEach((d, i) => {
    const dt = (d.title || '').trim();
    if (dt) {
      pts.push({
        id: `disc_${i}`,
        category: '공시 · 투자',
        title: `[${d.source || '공시'}] ${dt.slice(0, 80)}`,
        detail: (d.impact || '').trim().slice(0, 220),
      });
    }
  });

  const strategy = safeIntel.strategy;
  const attacks = (strategy?.attack_points || [])
    .map((ap, i) => ({ i, ap }))
    .filter((entry) => entry.ap && typeof entry.ap === 'object');
  const sourceTitles = attacks.map(({ ap }) => String(ap.source_title || ''));
  const oneLine = cleanStrategyLine(strategy?.one_sentence, sourceTitles);
  if (oneLine) {
    pts.push({
      id: 'pos_one_line',
      category: '전략 · 공략',
      title: '핵심 포지셔닝',
      detail: oneLine.slice(0, 240),
    });
  }
  attacks.slice(0, 4).forEach(({ i, ap }) => {
    const title = cleanStrategyLine(ap.title, sourceTitles);
    if (title) {
      const detail = [
        cleanStrategyLine(ap.why_company_cares, sourceTitles),
        cleanStrategyLine(ap.how_to_frame, sourceTitles),
      ]
        .filter(Boolean)
        .join(' · ');
      pts.push({
        id: `atk_${i}`,
        category: '전략 · 공략',
        title: title.slice(0, 90),
        detail: detail.slice(0, 280),
      });
    }
  });
  const noteExcerpt = String(userResearchNotes || '').trim().replace(/\s+/g, ' ').slice(0, 260);
  if (noteExcerpt) {
    pts.push({
      id: 'user_notes',
      category: '내 조사 메모',
      title: '내가 직접 조사한 기업 메모',
      detail: noteExcerpt,
    });
  }

  return pts;
}

const BLANK_COVER_TITLE_RE = /^(?:새\s*(?:자소서\s*)?문항(?:을\s*적어\s*주세요\.?)?|새\s*항목|문항\s*\d+|제목\s*없음)$/;

/**
 * 자소서 문항 제목이 비어 있거나 아직 입력 전 플레이스홀더 상태인지 판별한다.
 * 백엔드 tools/studio_v3/ai.py 의 is_blank_cover_title 과 동일한 규칙.
 */
export function isBlankCoverTitle(title: string | null | undefined): boolean {
  const q = (title || '').trim();
  return !q || BLANK_COVER_TITLE_RE.test(q);
}

const omit = new RegExp(dictionary.writing.ignore, 'gu');
const rules = dictionary.writing.rules.map(r => ({...r, pattern: new RegExp(r.pattern, 'iu')}));

/** 저장이나 평가에 쓰지 않는 읽기 단서. 하나의 표현을 두 질문으로 세지 않는다. */
export function questionSignals(title: string): string[] {
  if (isBlankCoverTitle(title) || title.length > 4000) return [];
  const q = title.normalize('NFC').replace(omit, '');
  const found = rules.flatMap(({ name, pattern }) => {
    const hit = pattern.exec(q);
    if (!hit) return [];
    return [{ name, start: hit.index, end: hit.index + hit[0].length }];
  }).sort((a,b) => a.start - b.start || b.end - a.end);
  const visible: string[] = [];
  let end = 0;
  for (const item of found) {
    if (item.start < end) continue;
    visible.push(item.name);
    end = item.end;
  }
  return visible;
}

/**
 * 선택하는 사람이 참고할 기업 자료 후보를 제안한다. 적용 여부는 사용자가 결정한다.
 * 백엔드 tools/studio_v3/ai.py 의 recommend_default_point_ids 와 동일한 규칙을 사용한다.
 * 문항이 비어 있거나 플레이스홀더이거나 순수 경험·기타 문항이면 임의로 '지원동기'로 간주하지 않고 [] 를 반환한다.
 */
export function recommendDefaultPointIds(
  intel: TargetIntel | null | undefined,
  questionTitle: string,
): string[] {
  if (isBlankCoverTitle(questionTitle)) return [];
  const pts = extractCompanyPoints(intel);
  if (pts.length === 0) return [];
  const avail = pts.map((p) => p.id);
  const availSet = new Set(avail);
  const q = questionTitle.normalize('NFC').replace(omit, '');
  const relevance = new Set(rules.filter(rule => rule.pattern.test(q)).map(rule => rule.points));
  const isCompanyMain = relevance.has('company');
  const isCompetency = relevance.has('role');
  const company = pts.filter(p => p.category === '회사 발표').slice(0, 1).map(p => p.id);
  const duty = pts.filter(p => p.category === '공고 업무').slice(0, 1).map(p => p.id);

  if (isCompanyMain) {
    const pref = [...company, ...duty, 'atk_0', 'pos_one_line', 'mkt_risk', 'strat_focus', 'role_0', 'disc_0', 'mkt_edge', 'fin_trend', 'req_0'];
    const picked = pref.filter((id) => availSet.has(id)).slice(0, 3);
    return picked.length > 0 ? picked : avail.slice(0, 2);
  }
  if (isCompetency) {
    const pref = [...duty, ...company, 'atk_0', 'pos_one_line', 'role_0', 'req_0', 'strat_focus', 'mkt_risk', 'role_1'];
    const picked = pref.filter((id) => availSet.has(id)).slice(0, 2);
    return picked.length > 0 ? picked : avail.slice(0, 2);
  }
  return [];
}
