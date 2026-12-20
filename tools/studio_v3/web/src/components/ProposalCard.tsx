import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Check, Edit3, Sparkles, X } from 'lucide-react';
import { checkTargetIntel, type IntelEditSection } from '../api_intel_check';
import { proposalsApi } from '../api_proposals';
import type { OutputItem, SourceItem, TargetItem } from '../types';
import type { NumberCheckReport, PendingProposalItem } from '../types_proposals';
import { registerSaveGuard } from '../utils/saveGuard';
import { IntelCheckBadge } from './IntelCheckBadge';
import { NumberCheckBadge } from './NumberCheckBadge';
import { TargetIntelProposalEditor } from './TargetIntelProposalEditor';
import { PortfolioProposalDiff } from './PortfolioProposalDiff';
import { getSlideDisplayName } from '../utils/portfolioDiff';
import { ProposalModelTag } from './ProposalModelTag';
import './ProposalCard.css';

interface Props {
  proposal: PendingProposalItem;
  currentSource?: SourceItem | null;
  currentTarget?: TargetItem | null;
  currentOutput?: OutputItem | null;
  sources?: SourceItem[];
  blockLabels?: Record<string, string>;
  onDecided: (action: 'accept' | 'edit' | 'discard', res: any) => Promise<void> | void;
  onError: (msg: string) => void;
}

const KIND_TITLES: Record<string, string> = {
  'v3-source-card': '경험 카드 정리 제안',
  'v3-target-intel': '기업 분석 · 전략 제안',
  'v3-resume-patch': '맞춤 이력서 제안',
  'v3-portfolio-patch': '16:9 포트폴리오 제안',
};

function deepClone<T>(obj: T): T {
  return JSON.parse(JSON.stringify(obj ?? {}));
}

function listToLines(arr: any): string {
  return Array.isArray(arr) ? arr.map((x) => String(x ?? '').trim()).filter(Boolean).join('\n') : '';
}

function linesToList(val: string): string[] {
  return val
    .split('\n')
    .map((x) => x.trim())
    .filter(Boolean);
}

export const ProposalCard: React.FC<Props> = ({
  proposal,
  currentSource,
  currentTarget,
  currentOutput,
  sources = [],
  blockLabels = {},
  onDecided,
  onError,
}) => {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<any>(() => deepClone(proposal.data));
  const [busy, setBusy] = useState(false);
  const [liveNumbers, setLiveNumbers] = useState<NumberCheckReport | null>(proposal.number_check ?? null);
  const [intelFocusSection, setIntelFocusSection] = useState<IntelEditSection | null>(null);
  const [intelFocusIndex, setIntelFocusIndex] = useState<number | null>(null);
  const editWrapRef = useRef<HTMLDivElement>(null);
  const editBtnRef = useRef<HTMLButtonElement>(null);
  const originalJson = useMemo(() => JSON.stringify(proposal.data ?? {}), [proposal.data]);
  const isModifiedRef = useRef(false);
  isModifiedRef.current = editing && JSON.stringify(draft ?? {}) !== originalJson;

  const cancelEditing = () => {
    if (isModifiedRef.current) {
      if (!window.confirm('고쳐서 받기로 수정 중인 내용이 있어요. 고친 내용을 버리고 취소할까요?')) {
        return;
      }
    }
    setDraft(deepClone(proposal.data));
    setEditing(false);
    window.setTimeout(() => editBtnRef.current?.focus(), 0);
  };

  useEffect(() => {
    return registerSaveGuard(`proposal:${proposal.proposal_id}`, {
      isDirty: () => false,
      hasProposalEdit: () => isModifiedRef.current,
    });
  }, [proposal.proposal_id]);

  useEffect(() => {
    setDraft(deepClone(proposal.data));
    setEditing(false);
    setLiveNumbers(proposal.number_check ?? null);
  }, [proposal.proposal_id]);

  // 고쳐서 받기 편집 진입 시 첫 입력 칸에 초점을 두고, Esc로 취소하면 고친 내용이 있을 때만 확인한다
  useEffect(() => {
    if (!editing) return;
    window.setTimeout(() => {
      const firstField = editWrapRef.current?.querySelector<HTMLElement>('input, textarea, button');
      firstField?.focus();
    }, 0);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        cancelEditing();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [editing, proposal.data]);

  // 편집 중 숫자 검사 실시간 갱신(저장하지 않고 매번 다시 셈)
  useEffect(() => {
    if (!editing) return;
    if (proposal.kind === 'v3-target-intel') {
      const tid = proposal.target_ref?.target_id || currentTarget?.id;
      if (!tid) return;
      let alive = true;
      const timer = window.setTimeout(() => {
        checkTargetIntel(tid, draft)
          .then((rep) => {
            if (alive) setLiveNumbers(rep);
          })
          .catch(() => {});
      }, 350);
      return () => {
        alive = false;
        window.clearTimeout(timer);
      };
    }
    const kindMap: Record<string, 'source_card' | 'resume' | 'portfolio'> = {
      'v3-source-card': 'source_card',
      'v3-resume-patch': 'resume',
      'v3-portfolio-patch': 'portfolio',
    };
    const apiKind = kindMap[proposal.kind];
    if (!apiKind) return;
    let alive = true;
    const timer = window.setTimeout(() => {
      proposalsApi
        .checkNumbers({
          kind: apiKind,
          source_id: proposal.target_ref?.source_id || currentSource?.id,
          target_id: proposal.target_ref?.target_id || currentTarget?.id,
          output_id: proposal.target_ref?.output_id || currentOutput?.id,
          data: draft,
        })
        .then((rep) => {
          if (alive) setLiveNumbers(rep);
        })
        .catch(() => {});
    }, 350);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [editing, draft, proposal.kind, proposal.target_ref, currentSource?.id, currentTarget?.id, currentOutput?.id]);

  const sourceTitleMap = useMemo(() => {
    const m: Record<string, string> = {};
    for (const s of sources) m[s.id] = s.title;
    return m;
  }, [sources]);

  const { attachmentNameMap, imageChoices } = useMemo(() => {
    const nameMap: Record<string, string> = {};
    const imgs: { id: string; url: string; name: string }[] = [];
    for (const s of sources) {
      for (const att of s.attachments || []) {
        if (att?.url) {
          const cleanName = (att.name || '').trim() || '첨부 파일';
          nameMap[att.url] = cleanName;
          if (att.is_image) {
            imgs.push({ id: att.id, url: att.url, name: cleanName });
          }
        }
      }
    }
    return { attachmentNameMap: nameMap, imageChoices: imgs };
  }, [sources]);

  const handleAction = async (action: 'accept' | 'edit' | 'discard') => {
    if (busy) return;
    setBusy(true);
    try {
      const res = await proposalsApi.decide({
        scope_key: proposal.scope_key,
        message_id: proposal.message_id,
        proposal_id: proposal.proposal_id,
        action,
        ...(action === 'edit' ? { edited_data: draft } : {}),
      });
      setEditing(false);
      await onDecided(action, res);
    } catch (e: any) {
      onError(e?.message || '제안을 처리하지 못했어요.');
    } finally {
      setBusy(false);
    }
  };

  // ==================== 비교 행 계산 ====================
  const diffRows = useMemo(() => {
    const d = proposal.data || {};
    const rows: { key: string; label: string; before: string; after: string }[] = [];

    if (proposal.kind === 'v3-source-card') {
      const cur = currentSource;
      if (typeof d.title === 'string' && d.title.trim() && d.title.trim() !== (cur?.title || '').trim()) {
        rows.push({ key: 'title', label: '제목', before: cur?.title || '', after: d.title.trim() });
      }
      if (typeof d.org === 'string' && d.org.trim() && d.org.trim() !== (cur?.org || '').trim()) {
        rows.push({ key: 'org', label: '소속', before: cur?.org || '', after: d.org.trim() });
      }
      if (typeof d.period === 'string' && d.period.trim() && d.period.trim() !== (cur?.period || '').trim()) {
        rows.push({ key: 'period', label: '기간', before: cur?.period || '', after: d.period.trim() });
      }
      if (d.blocks && typeof d.blocks === 'object') {
        for (const [k, v] of Object.entries(d.blocks)) {
          const nextStr = String(v ?? '').trim();
          const prevStr = String(cur?.blocks?.[k] ?? '').trim();
          if (nextStr && nextStr !== prevStr) {
            rows.push({
              key: `block:${k}`,
              label: blockLabels[k] || k,
              before: prevStr,
              after: nextStr,
            });
          }
        }
      }
      if (Array.isArray(d.tags) && d.tags.length > 0) {
        const merged = Array.from(new Set([...(cur?.tags || []), ...d.tags.map((x: any) => String(x).trim()).filter(Boolean)]));
        const beforeStr = (cur?.tags || []).map((t) => `#${t}`).join(' ');
        const afterStr = merged.map((t) => `#${t}`).join(' ');
        if (afterStr !== beforeStr) {
          rows.push({ key: 'tags', label: '태그', before: beforeStr, after: afterStr });
        }
      }
      if (rows.length === 0) {
        rows.push({ key: 'none', label: '변경 요약', before: '지금 내용과 같아요', after: '바뀌는 칸이 없어요' });
      }
      return rows;
    }

    if (proposal.kind === 'v3-target-intel') {
      const curT = currentTarget;
      const curI = curT?.intel;
      const coName = d.company_summary?.name || '';
      if (coName && (!curT?.company || ['새 기업', '회사 미정'].includes(curT.company))) {
        rows.push({ key: 'co', label: '회사 이름', before: curT?.company || '', after: coName });
      }
      const dl = d.posting_breakdown?.deadline || '';
      if (dl && !curT?.deadline) {
        rows.push({ key: 'dl', label: '마감일', before: curT?.deadline || '', after: dl });
      }
      if (d.company_summary?.one_liner) {
        rows.push({
          key: 'one_liner',
          label: '기업 한 줄 요약',
          before: curI?.company_summary?.one_liner || '',
          after: d.company_summary.one_liner,
        });
      }
      if (d.strategy?.one_sentence) {
        rows.push({
          key: 'strategy',
          label: '핵심 지원 방향',
          before: curI?.strategy?.one_sentence || '',
          after: d.strategy.one_sentence,
        });
      }
      const recIds: string[] = Array.isArray(d.strategy?.recommended_source_ids) ? d.strategy.recommended_source_ids : [];
      if (recIds.length > 0) {
        const prevNames = (curT?.linked_source_ids || []).map((id) => sourceTitleMap[id]).filter(Boolean);
        const nextNames = recIds.slice(0, 4).map((id) => sourceTitleMap[id]).filter(Boolean);
        rows.push({
          key: 'linked',
          label: '추천 연결 경험',
          before: prevNames.join(', '),
          after: nextNames.join(', '),
        });
      }
      const mustKnows = Array.isArray(d.role_must_knows) ? d.role_must_knows : [];
      if (mustKnows.length > 0) {
        rows.push({
          key: 'must_knows',
          label: `직무 필수 핵심 (${mustKnows.length}건)`,
          before: (curI?.role_must_knows || []).map((x) => `· ${x.title}`).join('\n'),
          after: mustKnows.map((x: any) => `· ${x.title}`).join('\n'),
        });
      }
      const attackPts = Array.isArray(d.strategy?.attack_points) ? d.strategy.attack_points : [];
      if (attackPts.length > 0) {
        rows.push({
          key: 'attack',
          label: `공략 포인트 (${attackPts.length}건)`,
          before: (curI?.strategy?.attack_points || []).map((x) => `· ${x.title}`).join('\n'),
          after: attackPts.map((x: any) => `· ${x.title}`).join('\n'),
        });
      }
      const mustHaves = Array.isArray(d.posting_breakdown?.must_haves) ? d.posting_breakdown.must_haves : [];
      const niceHaves = Array.isArray(d.posting_breakdown?.nice_to_haves) ? d.posting_breakdown.nice_to_haves : [];
      const finCnt = Array.isArray(d.company_summary?.financial_series) ? d.company_summary.financial_series.length : 0;
      const discCnt = Array.isArray(d.company_summary?.recent_disclosures) ? d.company_summary.recent_disclosures.length : 0;
      rows.push({
        key: 'summary_counts',
        label: '함께 채워지는 분석 항목',
        before: curI ? '이전 기업 분석 있음' : '아직 분석 없음',
        after: `필수 요건 ${mustHaves.length}건 · 우대 ${niceHaves.length}건 · 재무 ${finCnt}건 · 공시 ${discCnt}건 (받으면 자소서 문항 기업 포인트도 함께 추천 선택돼요)`,
      });
      return rows;
    }

    if (proposal.kind === 'v3-resume-patch') {
      const curC = currentOutput?.content || {};
      if (d.headline !== undefined && String(d.headline) !== String(curC.headline || '')) {
        rows.push({ key: 'headline', label: '헤드라인', before: curC.headline || '', after: String(d.headline) });
      }
      if (d.summary !== undefined && String(d.summary) !== String(curC.summary || '')) {
        rows.push({ key: 'summary', label: '핵심 요약', before: curC.summary || '', after: String(d.summary) });
      }
      if (Array.isArray(d.skills)) {
        const beforeSk = Array.isArray(curC.skills) ? curC.skills.join(', ') : '';
        const afterSk = d.skills.join(', ');
        if (beforeSk !== afterSk) {
          rows.push({ key: 'skills', label: '핵심 역량 · 도구', before: beforeSk, after: afterSk });
        }
      }
      if (d.bullets_by_source && typeof d.bullets_by_source === 'object') {
        for (const [sid, lines] of Object.entries(d.bullets_by_source)) {
          const beforeStr = listToLines(curC.bullets_by_source?.[sid]);
          const afterStr = listToLines(lines);
          if (beforeStr !== afterStr) {
            rows.push({
              key: `blt:${sid}`,
              label: `경험 불릿 · ${sourceTitleMap[sid] || '연결된 경험'}`,
              before: beforeStr,
              after: afterStr,
            });
          }
        }
      }
      return rows;
    }

    if (proposal.kind === 'v3-portfolio-patch') {
      // 포트폴리오 비교는 전용 컴포넌트(PortfolioProposalDiff)에서 슬라이드 정체성·그림·설명·꼬리표까지 모두 표시
      return rows;
    }

    return rows;
  }, [proposal, currentSource, currentTarget, currentOutput, blockLabels, sourceTitleMap]);

  // ==================== 고쳐서 받기 편집 폼 ====================
  const renderEditor = () => {
    if (proposal.kind === 'v3-source-card') {
      const blocks = draft.blocks && typeof draft.blocks === 'object' ? draft.blocks : {};
      const blockKeys = Object.keys(blocks);
      return (
        <div className="prop-edit-stack" ref={editWrapRef}>
          {draft.title !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-title-${proposal.proposal_id}`}>제목</label>
              <input
                id={`prop-title-${proposal.proposal_id}`}
                className="input"
                value={draft.title || ''}
                onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              />
            </div>
          )}
          {draft.org !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-org-${proposal.proposal_id}`}>소속</label>
              <input
                id={`prop-org-${proposal.proposal_id}`}
                className="input"
                value={draft.org || ''}
                onChange={(e) => setDraft({ ...draft, org: e.target.value })}
              />
            </div>
          )}
          {draft.period !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-period-${proposal.proposal_id}`}>기간</label>
              <input
                id={`prop-period-${proposal.proposal_id}`}
                className="input"
                value={draft.period || ''}
                onChange={(e) => setDraft({ ...draft, period: e.target.value })}
              />
            </div>
          )}
          {blockKeys.map((bk) => (
            <div className="prop-edit-field" key={bk}>
              <label htmlFor={`prop-blk-${proposal.proposal_id}-${bk}`}>{blockLabels[bk] || bk}</label>
              <textarea
                id={`prop-blk-${proposal.proposal_id}-${bk}`}
                className="textarea"
                rows={3}
                value={blocks[bk] || ''}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    blocks: { ...blocks, [bk]: e.target.value },
                  })
                }
              />
            </div>
          ))}
          {Array.isArray(draft.tags) && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-tags-${proposal.proposal_id}`}>태그 (쉼표로 구분)</label>
              <input
                id={`prop-tags-${proposal.proposal_id}`}
                className="input"
                value={draft.tags.join(', ')}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    tags: e.target.value
                      .split(',')
                      .map((x) => x.trim())
                      .filter(Boolean),
                  })
                }
              />
            </div>
          )}
        </div>
      );
    }

    if (proposal.kind === 'v3-target-intel') {
      return (
        <div ref={editWrapRef}>
          <TargetIntelProposalEditor
            idPrefix={`prop-intel-${proposal.proposal_id}`}
            draft={draft}
            onChange={setDraft}
            sources={sources}
            report={liveNumbers as any}
            focusSection={intelFocusSection}
            focusIndex={intelFocusIndex}
            mode="proposal"
          />
        </div>
      );
    }

    if (proposal.kind === 'v3-resume-patch') {
      const bmap: Record<string, string[]> =
        draft.bullets_by_source && typeof draft.bullets_by_source === 'object' ? draft.bullets_by_source : {};
      return (
        <div className="prop-edit-stack" ref={editWrapRef}>
          {draft.headline !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-rhead-${proposal.proposal_id}`}>헤드라인</label>
              <input
                id={`prop-rhead-${proposal.proposal_id}`}
                className="input"
                value={draft.headline || ''}
                onChange={(e) => setDraft({ ...draft, headline: e.target.value })}
              />
            </div>
          )}
          {draft.summary !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-rsum-${proposal.proposal_id}`}>핵심 요약</label>
              <textarea
                id={`prop-rsum-${proposal.proposal_id}`}
                className="textarea"
                rows={3}
                value={draft.summary || ''}
                onChange={(e) => setDraft({ ...draft, summary: e.target.value })}
              />
            </div>
          )}
          {Array.isArray(draft.skills) && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-rsk-${proposal.proposal_id}`}>핵심 역량 · 도구 (쉼표로 구분)</label>
              <input
                id={`prop-rsk-${proposal.proposal_id}`}
                className="input"
                value={draft.skills.join(', ')}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    skills: e.target.value
                      .split(',')
                      .map((x) => x.trim())
                      .filter(Boolean),
                  })
                }
              />
            </div>
          )}
          {Object.entries(bmap).map(([sid, lines]) => (
            <div className="prop-edit-field" key={sid}>
              <label htmlFor={`prop-rblt-${proposal.proposal_id}-${sid}`}>
                경험 불릿 · {sourceTitleMap[sid] || '연결된 경험'} (한 줄에 하나씩)
              </label>
              <textarea
                id={`prop-rblt-${proposal.proposal_id}-${sid}`}
                className="textarea"
                rows={Math.max(2, Math.min(6, (Array.isArray(lines) ? lines.length : 1) + 1))}
                value={listToLines(lines)}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    bullets_by_source: { ...bmap, [sid]: linesToList(e.target.value) },
                  })
                }
              />
            </div>
          ))}
        </div>
      );
    }

    if (proposal.kind === 'v3-portfolio-patch') {
      const slides: any[] = Array.isArray(draft.slides) ? draft.slides : [];
      const updateSlide = (idx: number, patch: Record<string, any>) => {
        const next = slides.map((s, i) => (i === idx ? { ...s, ...patch } : s));
        setDraft({ ...draft, slides: next });
      };
      return (
        <div className="prop-edit-stack" ref={editWrapRef}>
          {draft.title !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-pt-${proposal.proposal_id}`}>포트폴리오 제목</label>
              <input
                id={`prop-pt-${proposal.proposal_id}`}
                className="input"
                value={draft.title || ''}
                onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              />
            </div>
          )}
          {draft.subtitle !== undefined && (
            <div className="prop-edit-field">
              <label htmlFor={`prop-ps-${proposal.proposal_id}`}>부제</label>
              <input
                id={`prop-ps-${proposal.proposal_id}`}
                className="input"
                value={draft.subtitle || ''}
                onChange={(e) => setDraft({ ...draft, subtitle: e.target.value })}
              />
            </div>
          )}
          {slides.map((sl, i) => (
            <div className="prop-diff-row" key={sl.id || i}>
              <div className="prop-diff-label">
                {i + 1}. {getSlideDisplayName(sl, sourceTitleMap)}
              </div>
              <div className="prop-edit-field">
                <label htmlFor={`prop-slt-${proposal.proposal_id}-${i}`}>제목</label>
                <input
                  id={`prop-slt-${proposal.proposal_id}-${i}`}
                  className="input"
                  value={sl.title || ''}
                  onChange={(e) => updateSlide(i, { title: e.target.value })}
                />
              </div>
              <div className="prop-edit-field">
                <label htmlFor={`prop-sls-${proposal.proposal_id}-${i}`}>부제</label>
                <input
                  id={`prop-sls-${proposal.proposal_id}-${i}`}
                  className="input"
                  value={sl.subtitle || ''}
                  onChange={(e) => updateSlide(i, { subtitle: e.target.value })}
                />
              </div>
              <div className="prop-edit-field">
                <label htmlFor={`prop-sltag-${proposal.proposal_id}-${i}`}>꼬리표 (쉼표로 구분)</label>
                <input
                  id={`prop-sltag-${proposal.proposal_id}-${i}`}
                  className="input"
                  value={Array.isArray(sl.tags) ? sl.tags.join(', ') : ''}
                  onChange={(e) =>
                    updateSlide(i, {
                      tags: e.target.value
                        .split(',')
                        .map((x) => x.trim())
                        .filter(Boolean),
                    })
                  }
                />
              </div>
              {sl.kind === 'project' && (
                <>
                  <div className="prop-edit-field">
                    <label htmlFor={`prop-slm-${proposal.proposal_id}-${i}`}>대표 성과</label>
                    <input
                      id={`prop-slm-${proposal.proposal_id}-${i}`}
                      className="input"
                      value={sl.metric || ''}
                      onChange={(e) => updateSlide(i, { metric: e.target.value })}
                    />
                  </div>
                  <div className="prop-edit-field">
                    <label htmlFor={`prop-sld-${proposal.proposal_id}-${i}`}>핵심 선택</label>
                    <input
                      id={`prop-sld-${proposal.proposal_id}-${i}`}
                      className="input"
                      value={sl.decision || ''}
                      onChange={(e) => updateSlide(i, { decision: e.target.value })}
                    />
                  </div>
                  <div className="prop-edit-field">
                    <label htmlFor={`prop-slb-${proposal.proposal_id}-${i}`}>핵심 줄 (한 줄에 하나씩)</label>
                    <textarea
                      id={`prop-slb-${proposal.proposal_id}-${i}`}
                      className="textarea"
                      rows={3}
                      value={listToLines(sl.bullets)}
                      onChange={(e) => updateSlide(i, { bullets: linesToList(e.target.value) })}
                    />
                  </div>
                  <div className="prop-edit-field">
                    <label htmlFor={`prop-slimg-${proposal.proposal_id}-${i}`}>그림</label>
                    <select
                      id={`prop-slimg-${proposal.proposal_id}-${i}`}
                      className="input"
                      value={sl.image_url || ''}
                      onChange={(e) => {
                        const nextUrl = e.target.value;
                        const pickedName = nextUrl ? attachmentNameMap[nextUrl] || '' : '';
                        updateSlide(i, {
                          image_url: nextUrl,
                          image_caption: nextUrl ? sl.image_caption || pickedName : '',
                        });
                      }}
                    >
                      <option value="">그림 없음</option>
                      {imageChoices.map((img) => (
                        <option key={img.id} value={img.url}>
                          {img.name}
                        </option>
                      ))}
                      {sl.image_url && !imageChoices.some((img) => img.url === sl.image_url) && (
                        <option value={sl.image_url}>{attachmentNameMap[sl.image_url] || '현재 첨부 그림'}</option>
                      )}
                    </select>
                  </div>
                  <div className="prop-edit-field">
                    <label htmlFor={`prop-slcap-${proposal.proposal_id}-${i}`}>그림 설명</label>
                    <input
                      id={`prop-slcap-${proposal.proposal_id}-${i}`}
                      className="input"
                      value={sl.image_caption || ''}
                      onChange={(e) => updateSlide(i, { image_caption: e.target.value })}
                    />
                  </div>
                </>
              )}
            </div>
          ))}
        </div>
      );
    }

    return null;
  };

  return (
    <section className="prop-card" role="region" aria-label={`AI 초안 — ${KIND_TITLES[proposal.kind] || '제안'}`}>
      <div className="prop-head">
        <div>
          <div className="prop-title-row">
            <span className="prop-badge">
              <Sparkles size={12} aria-hidden="true" /> AI 초안
            </span>
            <span className="prop-title">{KIND_TITLES[proposal.kind] || 'AI 제안'}</span>
            <ProposalModelTag agent={proposal.agent} model={proposal.model} />
          </div>
          <div className="prop-sub">받기 전에는 아직 저장되지 않아요. 바뀐 내용을 확인하고 골라 주세요.</div>
        </div>

        <div className="prop-actions">
          {!editing ? (
            <>
              <button
                type="button"
                className="prop-btn primary"
                disabled={busy}
                onClick={() => handleAction('accept')}
              >
                <Check size={13} aria-hidden="true" /> 받기
              </button>
              <button
                ref={editBtnRef}
                type="button"
                className="prop-btn"
                disabled={busy}
                onClick={() => {
                  setDraft(deepClone(proposal.data));
                  setEditing(true);
                }}
              >
                <Edit3 size={13} aria-hidden="true" /> 고쳐서 받기
              </button>
              <button
                type="button"
                className="prop-btn discard"
                disabled={busy}
                onClick={() => handleAction('discard')}
              >
                <X size={13} aria-hidden="true" /> 버리기
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                className="prop-btn primary"
                disabled={busy}
                onClick={() => handleAction('edit')}
              >
                <Check size={13} aria-hidden="true" /> 고친 대로 받기
              </button>
              <button
                type="button"
                className="prop-btn discard"
                disabled={busy}
                onClick={cancelEditing}
              >
                편집 취소
              </button>
            </>
          )}
        </div>
      </div>

      {proposal.kind === 'v3-target-intel' && liveNumbers?.basis === 'intel' ? (
        <IntelCheckBadge
          report={liveNumbers}
          mode="proposal"
          busy={busy}
          onEditSection={(sec, idx) => {
            if (!editing) {
              setDraft(deepClone(proposal.data));
              setEditing(true);
            }
            setIntelFocusSection(sec);
            setIntelFocusIndex(idx ?? null);
          }}
        />
      ) : (
        <NumberCheckBadge report={liveNumbers} />
      )}

      {editing ? (
        renderEditor()
      ) : proposal.kind === 'v3-portfolio-patch' ? (
        <PortfolioProposalDiff
          currentContent={currentOutput?.content || {}}
          proposedData={proposal.data || {}}
          sourceTitleMap={sourceTitleMap}
          attachmentNameMap={attachmentNameMap}
        />
      ) : (
        <div className="prop-diff-list">
          {diffRows.map((row) => (
            <div className="prop-diff-row" key={row.key}>
              <div className="prop-diff-label">{row.label}</div>
              <div className="prop-diff-grid">
                <div className="prop-diff-col">
                  <span className="prop-diff-tag">지금 글</span>
                  <div className={`prop-diff-val ${row.before ? '' : 'prop-diff-empty'}`}>
                    {row.before || '비어 있음'}
                  </div>
                </div>
                <div className="prop-diff-col">
                  <span className="prop-diff-tag after">제안 글</span>
                  <div className={`prop-diff-val after ${row.after ? '' : 'prop-diff-empty'}`}>
                    {row.after || '비어 있음'}
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {editing && (
        <div className="prop-footer">
          <span className="prop-edit-note">Esc 키를 누르면 편집을 취소할 수 있어요.</span>
          <button
            type="button"
            className="prop-btn discard"
            disabled={busy}
            onClick={cancelEditing}
          >
            편집 취소
          </button>
          <button
            type="button"
            className="prop-btn primary"
            disabled={busy}
            onClick={() => handleAction('edit')}
          >
            <Check size={13} aria-hidden="true" /> 고친 대로 받기
          </button>
        </div>
      )}
    </section>
  );
};
