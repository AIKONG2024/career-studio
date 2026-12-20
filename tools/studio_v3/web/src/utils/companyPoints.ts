import type { TargetIntel } from '../types';

export interface CompanyPoint {
  id: string;
  category: '공고 요건' | '직무 핵심' | '재무 · 사업' | '공시 · 투자';
  title: string;
  detail: string;
}

/**
 * 대시보드 기업분석(TargetIntel)에서 자소서 작성 시 체크해 녹일 수 있는 핵심 포인트 목록을 추출한다.
 * 백엔드 tools/studio_v3/ai.py 의 extract_company_points 와 동일한 ID 규칙을 사용한다.
 */
export function extractCompanyPoints(intel: TargetIntel | null | undefined): CompanyPoint[] {
  if (!intel) return [];
  const pts: CompanyPoint[] = [];

  const musts = intel.posting_breakdown?.must_haves || [];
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

  const roles = intel.role_must_knows || [];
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

  const cs = intel.company_summary;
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

/**
 * 문항 제목에서 유형을 판별해 자동으로 미리 체크해 둘 핵심 기업 포인트 ID(0~3개)를 추천한다.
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
  const q = (questionTitle || '').trim();

  const isCompanyMain =
    /지원\s*동기|지원한\s*(?:동기|이유)|지원\s*이유|지원하게|왜\s*지원|선택한\s*이유|입사\s*후|포부|기여\s*방안|목표와\s*계획|커리어\s*계획|10년|성장\s*계획|이루고\s*싶은|이슈|트렌드|시장\s*변화|미래|전망|산업/i.test(q);
  const isPureExp =
    /문제\s*해결|문제를\s*(?:직접\s*)?(?:발견|분석|파악|정의|해결|찾아|스스로)|비효율.*(?:개선|해결)|개선한\s*경험|난관|장애|병목|오류|협업|갈등|팀워크|소통|설득|의견\s*차이|도전|높은\s*목표|성취|열정|실패|좌절|한계|단점|약점|극복|실수|성장\s*과정|가치관|생활\s*신조|원칙|신념|직업관|성격의\s*장단점/i.test(q);
  const isCompetency =
    /(?:핵심|직무|본인의|자신\s*있는)\s*역량|역량과|역량\s*한\s*가지|핵심\s*강점|강점|전문성|적합성|경쟁력|준비해\s*온|프로젝트\s*경험|개발\s*경험|직무\s*경험/i.test(q);

  if (isCompanyMain) {
    const pref = ['mkt_risk', 'strat_focus', 'disc_0', 'role_0', 'mkt_edge', 'fin_trend', 'req_0'];
    const picked = pref.filter((id) => availSet.has(id)).slice(0, 3);
    return picked.length > 0 ? picked : avail.slice(0, 2);
  }
  if (isCompetency && !isPureExp) {
    const pref = ['role_0', 'req_0', 'strat_focus', 'mkt_risk', 'role_1'];
    const picked = pref.filter((id) => availSet.has(id)).slice(0, 2);
    return picked.length > 0 ? picked : avail.slice(0, 2);
  }
  return [];
}
