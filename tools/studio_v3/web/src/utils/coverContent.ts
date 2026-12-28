// 서류에 저장할 content 를 만드는 한 곳. 저장 · 문항 전환 · 창 닫기가 같은 모양을 쓰게 해요.
// base(서버에 있던 값) 위에 화면의 값을 덮고, 화면이 모르는 칸은 그대로 남겨요.
export interface CoverFields {
  text: string;
  citedIds: string[];
  includeCreds: boolean;
  selectedPointIds: string[];
  appealLevel: number;
  styleTypeId: string;
  decisionTypeId: string;
  subtitle: boolean;
  coverPlan: unknown;
}

export interface ResumeFields {
  headline: string;
  summary: string;
  skills: string[];
  bullets: Record<string, any>;
  sourceOrder: string[];
  excludedIds: string[];
  clearLead?: boolean;
}

export function coverContent(
  base: Record<string, any> | null | undefined,
  f: CoverFields,
  extra?: Record<string, any>
): Record<string, any> {
  return {
    ...(base || {}),
    text: f.text,
    cited_source_ids: f.citedIds,
    include_credentials: f.includeCreds,
    selected_point_ids: f.selectedPointIds,
    appeal_level: f.appealLevel,
    style_type_id: f.styleTypeId,
    decision_type_id: f.decisionTypeId,
    subtitle: f.subtitle,
    cover_plan: f.coverPlan,
    ...(extra || {}),
  };
}

export function resumeContent(
  base: Record<string, any> | null | undefined,
  f: ResumeFields,
  extra?: Record<string, any>
): Record<string, any> {
  return {
    ...(base || {}),
    headline: f.headline,
    summary: f.summary,
    skills: f.skills,
    bullets_by_source: f.bullets,
    source_order: f.sourceOrder,
    excluded_source_ids: f.excludedIds,
    ...(f.clearLead ? { lead_source_id: '' } : {}),
    ...(extra || {}),
  };
}
